"""Chat Completions and Messages clients with a shared wall clock."""

from __future__ import annotations

import email.utils
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from .checks import Deadline
from .workspace import FinchError, clean


class TransportError(FinchError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def retry_delay(headers, attempt):
    value = headers.get("Retry-After") if headers else None
    if value:
        if value.isdigit():
            return float(value)
        try:
            return max(0, email.utils.parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            pass
    return min(40, 5 * 2**attempt)


def fetch(endpoint, payload, key, timeout):
    headers = {"Content-Type": "application/json", "User-Agent": "PatchFinch/0.1"}
    if endpoint.endswith("/messages"):
        headers["anthropic-version"] = "2023-06-01"
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(endpoint, data=payload, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            data = response.read(4_000_001)
            if len(data) > 4_000_000:
                return 502, None, None
            return response.status, None, json.loads(data)
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, exc.headers, None
    except (OSError, ValueError):
        return 0, None, None


def bounded_call(fn, timeout):
    """Limit total read time even when a server trickles data or DNS hangs."""
    result = queue.Queue(maxsize=1)

    def call():
        try:
            result.put(fn())
        except Exception:
            result.put((0, None, None))

    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    try:
        return result.get(timeout=timeout)
    except queue.Empty as exc:
        raise Deadline("Provider call exceeded the time allowance") from exc


@dataclass
class Client:
    base: str
    model: str
    tokens: int = 2048
    retries: int = 3
    timeout: float = 120
    protocol: str = "chat"
    fallbacks: tuple[str, ...] = ()
    preferred: int = field(default=0, init=False)
    requests: list = field(default_factory=list, init=False)

    def __post_init__(self):
        url = urllib.parse.urlsplit(self.base)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or "\\" in self.base
        ):
            raise FinchError("Set OPENAI_BASE_URL to a trusted HTTPS API root without credentials")
        self.models = (self.model, *self.fallbacks)
        if any(
            not label.strip() or clean(label) != label or not label.isprintable()
            for label in self.models
        ):
            raise FinchError("Set OPENAI_MODEL or pass a valid --model and fallback names")
        if len(set(self.models)) != len(self.models):
            raise FinchError("Choose distinct provider model names")
        if len(self.fallbacks) > self.retries:
            raise FinchError("Use --retries to allow at least one attempt for each fallback model")
        if not os.environ.get("OPENAI_API_KEY"):
            raise FinchError("Set OPENAI_API_KEY in the environment")
        if self.protocol not in ("chat", "messages"):
            raise FinchError("Choose chat or messages protocol")
        route = "/messages" if self.protocol == "messages" else "/chat/completions"
        self.endpoint = self.base.rstrip("/") + route

    def __call__(self, system, user, deadline):
        request = dict(
            stream=False,
            temperature=0,
            max_tokens=self.tokens,
            messages=[dict(role="user", content=user)],
        )
        if self.protocol == "messages":
            request["system"] = system
        else:
            request["messages"].insert(0, dict(role="system", content=system))
        key = os.environ.get("OPENAI_API_KEY")
        status = 0
        for attempt in range(self.retries + 1):
            start = time.monotonic()
            left = deadline - start
            if left <= 0:
                raise Deadline("Task deadline reached before request")
            index = (self.preferred + attempt) % len(self.models)
            label = self.models[index]
            request["model"] = label
            payload = json.dumps(request, ensure_ascii=False).encode()
            event = dict(model=label, status=0, bytes=len(payload))
            self.requests.append(event)
            timeout = min(self.timeout, left)
            try:
                status, headers, data = bounded_call(
                    lambda t=timeout, body=payload: fetch(self.endpoint, body, key, t), timeout
                )
            except Deadline:
                event["timed_out"] = True
                if not self.fallbacks or attempt == self.retries:
                    raise
                status, headers, data = 0, None, None
            finally:
                event["seconds"] = round(time.monotonic() - start, 3)
            event["status"] = status
            if status == 200:
                try:
                    if self.protocol == "messages":
                        answer = "\n".join(
                            c["text"] for c in data["content"] if c.get("type") == "text"
                        )
                        truncated = data.get("stop_reason") == "max_tokens"
                    else:
                        choice = data["choices"][0]
                        answer = choice["message"]["content"]
                        truncated = choice.get("finish_reason") == "length"
                    if isinstance(answer, str) and answer.strip():
                        self.preferred = index
                        event["chars"] = len(answer)
                        event["truncated"] = truncated
                        return answer
                except (KeyError, IndexError, TypeError, AttributeError):
                    pass
                raise TransportError("Provider did not return a text message")
            if status not in (0, 408, 425, 429, 500, 502, 503, 504) or attempt == self.retries:
                break
            wait = retry_delay(headers, attempt)
            if time.monotonic() + wait >= deadline:
                raise Deadline("Provider retry would exceed the task deadline")
            time.sleep(wait)
        raise TransportError(
            f"Provider request failed (HTTP {status})" if status else "Provider unavailable"
        )
