"""Search over model proposals. Only the verifier can declare a solution."""

from __future__ import annotations

import difflib
import itertools
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

from .checks import Deadline, Gate, Verdict, identity
from .client import TransportError
from .context import SYSTEM, BadReply, Edit, decode, materialize, prompt
from .workspace import FinchError, clean

State = dict[str, str]


@dataclass
class Options:
    steps: int = 4
    probes: int = 8
    context: int = 32000
    mode: str = "auto"
    focus: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    by_file: bool = False


@dataclass
class Trial:
    state: State
    verdict: Verdict
    changes: tuple[Edit, ...]
    source: str

    @property
    def cost(self):
        return sum(len(x.content) + x.end - x.start for x in self.changes)


@dataclass
class Result:
    status: str
    state: State
    events: list[dict]
    reason: str
    seconds: float
    attempts: int
    checks: int
    probes: int
    source: str

    @property
    def passed(self):
        return self.status == "verified"


def split(base, state):
    """Turn edits into contiguous line changes against an immutable base."""
    out = []
    for path, original in base.items():
        if state[path] == original:
            continue
        a = original.splitlines(keepends=True)
        b = state[path].splitlines(keepends=True)
        if len(a) + len(b) > 30000:
            out.append(Edit(path, "", 0, len(a), state[path]))
            continue
        matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=len(a) > 500)
        for op, i, j, k, stop in matcher.get_opcodes():
            if op != "equal":
                out.append(Edit(path, "", i, j, "".join(b[k:stop])))
    return tuple(out)


def merge(left, right):
    """Only graft independent changes. Shared ancestor edits are included once."""
    union = sorted(set(left) | set(right), key=lambda e: (e.path, e.start, e.end))
    for prev, cur in itertools.pairwise(union):
        if prev.path == cur.path and (prev.end > cur.start or prev.start == cur.start):
            return None
    return tuple(union)


def slices(edits):
    # O(n) suggestions, bounded by a global verification budget. Keep related
    # lines in one region together when the model already separated regions.
    if len(edits) < 2:
        return
    if len(edits) > 3:
        mid = len(edits) // 2
        yield edits[:mid]
        yield edits[mid:]
    for i in range(min(len(edits), 8)):
        yield edits[:i] + edits[i + 1 :]
    if len(edits) > 2:
        for e in edits[:8]:
            yield [e]


def syntax(base, state):
    for path, text in state.items():
        if path.endswith(".py") and base[path] != text:
            try:
                compile(text, path, "exec", dont_inherit=True)
            except SyntaxError as exc:
                # The next turn otherwise sees only the best working source. Show a
                # bounded fragment of the rejected line, without saving it to disk.
                version = f"{sys.version_info.major}.{sys.version_info.minor}"
                hint = f"Python {version} at {path}:{exc.lineno} column {exc.offset}: {exc.msg}"
                text = clean(exc.text or "").rstrip("\r\n")
                if text:
                    start = max(0, (exc.offset or 1) - 101)
                    hint += "\nRejected line (data only): " + repr(text[start : start + 230])
                if "f-string" in exc.msg.lower():
                    hint += "\nCompute nested expressions separately to avoid quoting conflicts."
                elif isinstance(exc, IndentationError):
                    hint += "\nUse consistent indentation relative to the start of the block."
                return clean(hint)
            except (ValueError, OverflowError, RecursionError) as exc:
                return clean(f"{path}: {exc}")
    return ""


class Search:
    def __init__(
        self,
        original,
        refs,
        task,
        model,
        verify,
        *,
        options=None,
        deadline=float("inf"),
        progress: Callable | None = None,
    ):
        self.base = original.copy()
        self.refs = refs
        self.task = task
        self.model = model
        self.verify = verify
        self.config = options or Options()
        self.deadline = deadline
        self.progress = progress
        self.events = []
        self.trials = []
        self.seen = set()
        self.checks = 0
        self.extra = 0
        self.attempts = 0
        self.invalid = ""
        self.confirmed = None

    def log(self, event, **data):
        record = {"event": event, **data}
        self.events.append(record)
        if self.progress:
            self.progress(record)

    def remaining(self):
        if time.monotonic() >= self.deadline:
            raise Deadline("Task deadline reached")

    def test(self, state, source):
        self.remaining()
        result = self.verify(state)
        self.record_check(state, source, result)
        self.remaining()
        return result

    def record_check(self, state, source, result):
        self.checks += 1
        self.log(
            "check",
            kind=source,
            state=identity(state),
            passed=result.passed,
            failures=len(result.failed),
            exits=list(result.exits),
            seconds=result.duration,
        )

    def attempt(self, state, source, *, extra=False):
        self.remaining()
        key = identity(state)
        if key in self.seen:
            if not extra:
                self.log("duplicate", state=key)
                self.invalid = (
                    "This exact patch has already been checked. Try a different approach."
                )
            return None
        self.seen.add(key)
        if extra:
            self.extra += 1
        error = syntax(self.base, state)
        if error:
            self.log("syntax", kind=source, state=key)
            if not extra:
                self.invalid = "Syntax failure in your last proposal: " + error
            return None
        verdict = self.test(state, source)
        if verdict.passed:
            repeated = self.test(state, "confirm")
            if repeated.passed:
                self.confirmed = Trial(state, repeated, split(self.base, state), source)
                return self.confirmed
            verdict = repeated
            self.log("unstable", state=key)
        trial = Trial(state, verdict, split(self.base, state), source)
        self.trials.append(trial)
        return trial

    def rank(self, trial):
        baseline = self.trials[0].verdict.failed
        current = trial.verdict.failed
        # A patch introducing a different failure cannot displace a clean partial
        # repair. Retain it as a possible donor for the remaining attempts.
        return (len(current - baseline), len(current), not bool(trial.changes), trial.cost)

    def best(self):
        return min(self.trials, key=self.rank)

    def alternatives(self, prior, edits, candidate):
        if candidate:
            for other in sorted(self.trials[1:], key=self.rank):
                if other is candidate or not other.changes:
                    continue
                union = merge(candidate.changes, other.changes)
                if union and len(union) > max(len(candidate.changes), len(other.changes)):
                    yield materialize(self.base, union), "combine"
        changes = edits
        if len(changes) == 1 and changes[0].name == "<file>":
            changes = split(prior, materialize(prior, edits))
        if len(changes) <= 24:
            for group in slices(changes):
                yield materialize(prior, group), "isolate"

    def propose(self, feedback):
        best = self.best()
        part = self.attempts
        parts = self.config.parts
        task = self.task
        if part < len(parts):
            task += f"\nThis turn prioritize part {part + 1} of {len(parts)}: {parts[part]}"
        elif parts:
            task += "\nRepair remaining failures across the whole task."
        slots, body = prompt(
            best.state,
            self.refs,
            task,
            feedback,
            context=self.config.context,
            mode=self.config.mode,
            focus=self.config.focus,
            file_turn=part if self.config.by_file else None,
        )
        self.attempts += 1
        self.log(
            "request",
            attempt=self.attempts,
            regions=[slot.key for slot in slots.values()],
            chars=len(body) + len(SYSTEM),
        )
        reply = self.model(SYSTEM, body, self.deadline)
        self.remaining()
        try:
            edits = decode(reply, slots, best.state)
            proposed = materialize(best.state, edits)
        except BadReply as exc:
            self.log("format", attempt=self.attempts)
            return str(exc)
        self.invalid = ""
        candidate = self.attempt(proposed, "model")
        if self.confirmed:
            return ""
        for state, source in self.alternatives(best.state, edits, candidate):
            if self.extra >= self.config.probes:
                break
            self.attempt(state, source, extra=True)
            if self.confirmed:
                return ""
        winner = self.best()
        if winner is not best:
            self.log("retained", kind=winner.source, failures=len(winner.verdict.failed))
        note = self.invalid
        if candidate and candidate is not winner:
            note += (
                "\nThe last proposal was not retained. Fix the displayed version. Last failure:\n"
            )
            note += candidate.verdict.feedback[:850]
        if winner.verdict.failed == best.verdict.failed:
            note += "\nFailures did not decrease. Reconsider the cause or a different region."
        return note.strip()

    def gate_record(self, kind, verdict):
        state = self.base if kind == "gate-baseline" else self.confirmed.state
        self.record_check(state, kind, verdict)

    def run(self, gate: Gate | None = None, *, resume: State | None = None):
        start = time.monotonic()
        status = "exhausted"
        reason = "No confirmed repair within the proposal budget."
        try:
            if self.config.by_file and self.config.steps < len(self.base):
                raise FinchError("Use --steps to allow at least one turn per editable file")
            if len(self.config.parts) > self.config.steps:
                raise FinchError("Allow at least one --step per part using --steps.")
            if clean(self.task) != self.task or any(
                clean(p) != p or not p.strip() for p in self.config.parts
            ):
                raise FinchError("Possible secret in task. Remove it before sending.")
            baseline = self.test(self.base, "baseline")
            self.seen.add(identity(self.base))
            self.trials.append(Trial(self.base, baseline, (), "baseline"))
            if resume is not None:
                if set(resume) != set(self.base):
                    raise FinchError("Resumed files are outside the current selection")
                self.attempt(resume, "resume")
            feedback = self.best().verdict.feedback
            for _ in range(self.config.steps):
                if self.confirmed:
                    break
                self.remaining()
                note = self.propose(feedback)
                feedback = note + "\n" + self.best().verdict.feedback
            if self.confirmed:
                status, reason = "verified", "All checks passed twice on the same changed source."
                if gate:
                    if gate.evaluate(self.confirmed.state, self.gate_record):
                        reason = "Public checks and the separate gate suite each passed twice."
                    else:
                        status = "rejected"
                        reason = "The separate gate suite rejected the patch. Review the diff."
        except Deadline as exc:
            status, reason = "timeout", str(exc)
        except TransportError as exc:
            status, reason = "unavailable", str(exc)
        winner = self.confirmed or (self.best() if self.trials else None)
        return Result(
            status,
            winner.state if winner else self.base,
            self.events,
            reason,
            round(time.monotonic() - start, 3),
            self.attempts,
            self.checks,
            self.extra,
            winner.source if winner else "baseline",
        )
