"""Run only user-selected checks. Model text is never a command."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .workspace import File, FinchError, Project, clean, digest

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
FAILED = (
    re.compile(r"^(?:FAIL|ERROR): (\S+(?: \([^)]+\))?)"),
    re.compile(r"^(?:FAILED|ERROR)\s+(\S+::[^\n]+?)(?: - |$)"),
    re.compile(r"^\s*(?:not ok \d+ - |✗ |× |FAIL\s+)([^\n]+)"),
)
NO_TESTS = re.compile(
    r"(?im)^(?:Ran 0 tests? in |no tests ran\b|no test files found\b|(?:#|ℹ) tests 0$)"
)


class Deadline(FinchError):
    pass


@dataclass(frozen=True)
class Verdict:
    failed: frozenset[str]
    feedback: str
    exits: tuple[int, ...]
    duration: float = 0

    @property
    def passed(self):
        return not self.failed and bool(self.exits) and all(x == 0 for x in self.exits)


def diagnostic(output: str, limit=2500) -> str:
    lines = [s[:700] for s in output.splitlines() if s.strip() and not re.fullmatch(r"[=_.-]+", s)]
    if len("\n".join(lines)) <= limit:
        return "\n".join(lines)
    # Keep locations and assertion details even if a verbose test summary follows.
    signals = [
        s
        for s in lines
        if re.search(r"FAIL|ERROR|Error:|Assert|File \"|::|Expected|Actual|not ok", s)
    ]
    selected = "\n".join(dict.fromkeys(signals)) or "\n".join(lines)
    return (selected[: limit * 2 // 3] + "\n...\n" + "\n".join(lines)[-limit // 3 :])[:limit]


def failures(output: str, status: int, index: int) -> set[str]:
    if not status and not NO_TESTS.search(output):
        return set()
    ids = set()
    for line in output.splitlines():
        for pattern in FAILED:
            if m := pattern.match(line):
                ids.add(f"{index}:" + m[1][:240])
                break
    return ids or {f"{index}:check" if status else f"{index}:no-tests"}


def parse_check(raw: str) -> list[str]:
    if clean(raw) != raw:
        raise FinchError("Do not put credentials in a check command")
    try:
        args = shlex.split(raw)
    except ValueError as e:
        raise FinchError("Invalid check quoting") from e
    if not args or any(s in {"&&", "||", "|", ";", "<", ">"} for s in args):
        raise FinchError("Supply each check separately as an executable and arguments")
    return args


def sandbox(work: Path, argv: list[str], timeout: float) -> list[str]:
    bwrap = shutil.which("bwrap")
    if not bwrap or not sys.platform.startswith("linux") or not Path("/usr/bin/prlimit").exists():
        raise FinchError("Offline checks require Linux, bubblewrap and prlimit. See --trust-check.")
    args = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
    ]
    for name in ("/bin", "/sbin", "/lib", "/lib64"):
        if os.path.islink(name):
            args += ["--symlink", os.readlink(name), name]
        elif os.path.isdir(name):
            args += ["--ro-bind", name, name]
    if argv[0] == "node" and (node := shutil.which("node")):
        # Expose just the executable when Node lives under a version manager.
        binary = Path(node).resolve()
        if not binary.is_relative_to("/usr"):
            args += ["--ro-bind", str(binary), "/runtime/node"]
    args += [
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/tmp/home",
        "--ro-bind",
        str(work),
        "/work",
        "--chdir",
        "/work",
        "--setenv",
        "HOME",
        "/tmp/home",
        "--setenv",
        "PATH",
        "/runtime:/usr/local/bin:/usr/bin:/bin",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "PYTHONDONTWRITEBYTECODE",
        "1",
        "--setenv",
        "PYTEST_ADDOPTS",
        "-p no:cacheprovider",
        "/usr/bin/prlimit",
        "--as=2147483648",
        "--nproc=64",
        "--fsize=33554432",
        "--cpu=" + str(max(1, int(timeout) + 1)),
        "--",
        *argv,
    ]
    return args


def execute(work: Path, argv: list[str], timeout: float, trust: bool):
    args = argv if trust else sandbox(work, argv, timeout)
    if not trust and argv[0] == "python":
        args[-len(argv)] = "python3"
    env = {
        k: os.environ[k]
        for k in ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "PATHEXT")
        if k in os.environ
    }
    env.update(HOME=str(work), PYTHONDONTWRITEBYTECODE="1")
    try:
        proc = subprocess.Popen(
            args,
            env=env,
            cwd=work,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
        )
    except OSError as exc:
        raise FinchError("Cannot start verifier. Check the executable and runtime.") from exc
    head, tail = bytearray(), bytearray()

    def drain():
        with proc.stdout as stream:
            while data := stream.read(16384):
                n = min(len(data), 65536 - len(head))
                head.extend(data[:n])
                tail.extend(data[n:])
                if len(tail) > 65536:
                    del tail[:-65536]

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    timed = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed = True
    finally:
        if os.name == "posix":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        elif proc.poll() is None:
            proc.kill()
        proc.wait()
        reader.join(timeout=1)
    data = head + tail
    out = clean(ANSI.sub("", data.decode(errors="replace"))).replace(str(work), ".")
    if not trust and (out.startswith(("bwrap:", "prlimit:")) or proc.returncode in (126, 127)):
        raise FinchError("Cannot run check in offline environment. " + out[:320])
    if timed:
        return 124, out + "\nCheck timed out"
    return proc.returncode, out


def identity(state: dict[str, str]):
    return digest(
        b"".join(n.encode() + b"\0" + digest(s.encode()).encode() for n, s in sorted(state.items()))
    )


def test_count(output):
    """Approximate the executed suite size, excluding explicitly skipped cases."""
    counts = re.findall(r"(?m)^Ran (\d+) tests? in ", output)
    if counts:
        skips = re.findall(r"(?m)^(?:OK|FAILED) \([^\n]*?\bskipped=(\d+)", output)
        return max(0, sum(map(int, counts)) - sum(map(int, skips)))
    tap = re.findall(r"(?m)^(?:#|ℹ) tests (\d+)\s*$", output)
    if tap:
        skipped = re.findall(r"(?m)^(?:#|ℹ) (?:skipped|todo) (\d+)\s*$", output)
        return max(0, sum(map(int, tap)) - sum(map(int, skipped)))
    # Count only summary lines, not arbitrary assertions mentioning "passed".
    for line in reversed(output.splitlines()):
        summary = line.strip("= ")
        if re.fullmatch(r"\d+ [\w-]+(?:, \d+ [\w-]+)* in [0-9.]+s(?: \([0-9:]+\))?", summary):
            groups = re.findall(
                r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b", summary
            )
            if groups:
                return sum(
                    int(n) for n, k in groups if k in {"passed", "failed", "error", "errors"}
                )
    return None


class Verifier:
    def __init__(self, project: Project, checks, *, trust=False, timeout=30, deadline=float("inf")):
        self.project = project
        self.commands = [parse_check(s) for s in checks]
        if not self.commands:
            raise FinchError("At least one check is required")
        self.trust = trust
        self.timeout = timeout
        self.deadline = deadline
        self.minimum = {}
        self.fixture = None

    def __call__(self, state):
        start = time.monotonic()
        failed = set()
        messages = []
        exits = []
        for i, cmd in enumerate(self.commands, 1):
            with tempfile.TemporaryDirectory(prefix="finch-check-") as td:
                work = Path(td) / "project"
                self.project.stage(state, work)
                if self.fixture:
                    name, data = self.fixture
                    with (work / name).open("xb") as f:
                        f.write(data)
                left = self.deadline - time.monotonic()
                if left <= 0:
                    raise Deadline("Task deadline reached")
                status, out = execute(work, cmd, min(left, self.timeout), self.trust)
                if time.monotonic() >= self.deadline:
                    raise Deadline("Task deadline reached during verification")
                exits.append(status)
                ids = failures(out, status, i)
                count = test_count(out)
                if state == self.project.original and count is not None:
                    self.minimum.setdefault(i, count)
                expected = self.minimum.get(i, 0)
                if not status and expected and (count or 0) < expected:
                    ids.add(f"{i}:test-count")
                    out += f"\nExpected at least {expected} checks, observed {count or 0}."
                if not status and count == 0:
                    ids.add(f"{i}:no-tests")
                    out += "\nNo active tests reported."
                if self.fixture and count is None:
                    ids.add(f"{i}:no-count")
                failed.update(ids)
                if ids:
                    messages.append(f"Check {i} exited {status}\n{diagnostic(out)}")
        return Verdict(
            frozenset(failed),
            "\n".join(messages)[:5000],
            tuple(exits),
            round(time.monotonic() - start, 3),
        )


class Gate(Verifier):
    """A separate suite unavailable to the repair loop, even as failure feedback."""

    def __init__(self, project: Project, path: Path, **kwargs):
        path = path.resolve(strict=True)
        if path.is_relative_to(project.root):
            raise FinchError("Keep the gate suite outside the project directory")
        name = "_patchfinch_gate" + path.suffix
        if path.suffix == ".py":
            runtime = f'"{Path(sys.executable).as_posix()}"' if kwargs.get("trust") else "python3"
            command = runtime + " -m unittest -q _patchfinch_gate"
        elif path.suffix in (".js", ".cjs", ".mjs"):
            command = "node --test --test-reporter=tap " + name
        else:
            raise FinchError("Use a unittest .py or node:test .js, .cjs or .mjs gate")
        if (
            name.casefold() in {n.casefold() for n in project.files}
            or (project.base / name).exists()
        ):
            raise FinchError("Project conflicts with reserved gate filename " + name)
        data = File.read(path.parent, path.name).raw
        super().__init__(project, [command], **kwargs)
        self.fixture = name, data
        self.signature = {"suite": digest(data), "type": path.suffix}

    def evaluate(self, state, record):
        for label, version in (
            ("gate-baseline", self.project.original),
            ("gate", state),
            ("gate-confirm", state),
        ):
            verdict = self(version)
            record(label, verdict)
            if label != "gate-baseline" and not verdict.passed:
                return False
        return True
