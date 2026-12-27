"""Run the official Claude Code binary on a disposable benchmark fixture (Linux).

A private loopback listener inside bubblewrap can only reach the host's Unix
socket. The host forwards Messages POSTs unchanged to the configured API.
No test source or model text is persisted by the forwarder.
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# This part runs INSIDE bubblewrap. Forward the local HTTP connection byte-for-byte.
INSIDE = r"""
import os, socket, socketserver, subprocess, sys, threading
def pump(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    try:
        b.shutdown(socket.SHUT_WR)
    except OSError:
        pass
class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX) as host:
            host.connect("/relay")
            threading.Thread(target=pump, args=(self.request, host), daemon=True).start()
            pump(host, self.request)
with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Relay) as server:
    server.daemon_threads = True
    os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:" + str(server.server_address[1])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sys.exit(subprocess.call(sys.argv[1:]))
"""


class Local(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def get_request(self):
        sock, _ = super().get_request()
        return sock, ("localhost", 0)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Messages(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path.split("?")[0] != "/v1/messages":
            self.send_error(404)
            return
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size < 4_000_000:
            self.send_error(413)
            return
        body = self.rfile.read(size)
        data = json.loads(body)
        if data["model"] != self.server.model:
            self.send_error(400, "Unexpected model")
            return
        event = {"status": 0, "bytes": size, "tools": len(data.get("tools", []))}
        self.server.log.append(event)
        if len(self.server.log) > 24:
            self.send_error(400, "Benchmark request limit")
            return
        headers = {
            k: v
            for k, v in self.headers.items()
            if k.lower() in {"anthropic-version", "anthropic-beta", "content-type", "accept"}
        }
        headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
        headers["User-Agent"] = "PatchFinch-evaluation"
        url = self.server.base + self.path.removeprefix("/v1")
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            res = urllib.request.build_opener(NoRedirect()).open(req, timeout=120)
        except urllib.error.HTTPError as exc:
            res = exc
        except OSError:
            self.send_error(502)
            return
        with res:
            event["status"] = res.status
            if os.getenv("SHOW_STATUS"):
                print("Messages", event, flush=True)
            self.send_response(res.status)
            for k in ("Content-Type", "Retry-After", "request-id"):
                if k in res.headers:
                    self.send_header(k, res.headers[k])
            try:
                self.end_headers()
                while chunk := res.read1(65536):
                    self.wfile.write(chunk)
            except OSError:
                pass


def claude(project: Path, task: str, model: str, timeout: int, *, full_shell=False):
    binary = shutil.which(os.environ.get("CLAUDE_BIN", "claude"))
    if not binary:
        raise RuntimeError("Set CLAUDE_BIN to the official standalone Linux executable.")
    base = os.environ["OPENAI_BASE_URL"].rstrip("/")
    if not base.startswith("https://") or not base.endswith("/v1"):
        raise ValueError("Use an HTTPS provider with a /v1/messages endpoint.")
    with tempfile.TemporaryDirectory() as td:
        sock = str(Path(td, "relay").resolve())
        with Local(sock, Messages) as server:
            server.model, server.base, server.log = model, base, []
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            env = dict(
                HOME="/tmp/home",
                PATH="/usr/bin:/bin",
                LANG="C.UTF-8",
                CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                DISABLE_AUTOUPDATER="1",
                ANTHROPIC_API_KEY="placeholder",
                PYTHONDONTWRITEBYTECODE="1",
            )
            cmd = [
                "bwrap",
                "--unshare-all",
                "--die-with-parent",
                "--new-session",
                "--clearenv",
                "--ro-bind",
                "/usr",
                "/usr",
                "--symlink",
                "usr/lib",
                "/lib",
                "--symlink",
                "usr/lib64",
                "/lib64",
                "--symlink",
                "usr/bin",
                "/bin",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--tmpfs",
                "/tmp",
                "--dir",
                "/tmp/home",
                "--ro-bind",
                sock,
                "/relay",
                "--ro-bind",
                str(Path(binary).resolve()),
                "/claude",
                "--bind",
                str(project.resolve()),
                "/work",
                "--chdir",
                "/work",
            ]
            for k, v in env.items():
                cmd += ["--setenv", k, v]
            cmd += [
                "/usr/bin/python3",
                "-I",
                "-c",
                INSIDE,
                "/claude",
                "-p",
                "--bare",
                "--no-session-persistence",
                "--strict-mcp-config",
                "--model",
                model,
                "--output-format",
                "json",
                "--permission-mode",
                "dontAsk",
                "--tools",
                "Read,Edit,Write,Glob,Grep,Bash",
                "--allowedTools",
                (
                    "Read,Edit,Write,Glob,Grep,Bash"
                    if full_shell
                    else "Read,Edit,Write,Glob,Grep,Bash(python3 -m unittest:*)"
                ),
                "--",
                task,
            ]
            t = time.monotonic()
            try:
                run = subprocess.run(cmd, text=True, timeout=timeout, capture_output=True)
                try:
                    result = json.loads(run.stdout)
                except ValueError:
                    result = {"result": run.stderr[:500]}
                reason = "success" if run.returncode == 0 else "error"
            except subprocess.TimeoutExpired:
                reason, result = "timeout", {}
            finally:
                server.shutdown()
            details = {
                "stop": reason,
                "seconds": round(time.monotonic() - t, 2),
                "turns": result.get("num_turns"),
                "requests": server.log,
                "denials": len(result.get("permission_denials", []))
                if reason == "success"
                else None,
            }
            return details, result.get("result", "")
