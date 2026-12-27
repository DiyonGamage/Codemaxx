"""Write a reviewable result. Replay treats the record and its patch as untrusted."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import __version__
from .checks import Gate, Verifier, identity
from .workspace import File, FinchError, Project, digest, relative


def save(
    project: Project, result, checks, *, model, requests, trust=False, protocol="chat", gate=None
):
    base = project.root / ".patchfinch"
    if base.is_symlink() or getattr(base, "is_junction", lambda: False)():
        raise FinchError("Run directory must not be a link")
    base.mkdir(mode=0o700, exist_ok=True)
    try:
        with (base / ".gitignore").open("x", encoding="utf-8") as f:
            f.write("*\n")
    except FileExistsError:
        pass
    path = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    changes = project.changes(result.state)
    diff = project.diff(result.state).encode()
    report = {
        "schema": 1,
        "version": __version__,
        "status": result.status,
        "reason": result.reason,
        "project": project.version,
        "candidate": identity(result.state),
        "source": result.source,
        "model": model,
        "protocol": protocol,
        "gate": gate.signature if gate else None,
        "checks": list(checks),
        "trusted": trust,
        "seconds": result.seconds,
        "attempts": result.attempts,
        "verifications": result.checks,
        "probes": result.probes,
        "events": result.events,
        "requests": requests,
        "patch_sha256": digest(diff),
        "files": {
            n: {
                "before": None if project.files[n].new else digest(project.files[n].raw),
                "after": digest(raw),
            }
            for n, raw in changes.items()
        },
    }
    (path / "candidate.patch").write_bytes(diff)
    (path / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return path


def replay(
    root: Path,
    folder: Path,
    cache: Path,
    edit,
    create,
    checks,
    *,
    trust=False,
    timeout=30,
    apply=False,
    gate_path=None,
):
    """Re-verify with an explicit file allowlist and caller-supplied commands."""
    if (folder / "report.json").stat().st_size > 4_000_000 or (
        folder / "candidate.patch"
    ).stat().st_size > 40_000_000:
        raise FinchError("Oversized replay record")
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    patch = (folder / "candidate.patch").read_bytes()
    if (
        not isinstance(report, dict)
        or not patch
        or report.get("schema") != 1
        or report.get("patch_sha256") != digest(patch)
    ):
        raise FinchError("Empty or invalid patch record")
    project = Project(root, cache, edit, create=create)
    if report.get("project") != project.version:
        raise FinchError("This project differs from the run's source snapshot")
    gate = Gate(project, gate_path, trust=trust, timeout=timeout) if gate_path else None
    if report.get("gate") is not None and (not gate or gate.signature != report["gate"]):
        raise FinchError("Replay requires the same external --gate suite")
    approved = set(project.files)
    files = report["files"]
    if not isinstance(files, dict) or not files or not set(files) <= approved:
        raise FinchError("Re-authorize every changed file with --edit or --create")
    # Apply in a disposable non-repository, never below the live checkout.
    with tempfile.TemporaryDirectory(prefix="finch-replay-") as td:
        work = Path(td) / "files"
        project.stage(project.original, work)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CEILING_DIRECTORIES": td,
        }
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        proc = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-p1", "-"],
            cwd=work,
            env=env,
            input=patch,
            capture_output=True,
            timeout=15,
        )
        if proc.returncode:
            raise FinchError("Patch no longer applies")
        state = project.original.copy()
        for name, info in files.items():
            if not isinstance(info, dict):
                raise FinchError("Malformed file metadata")
            f = File.read(work, relative(name))
            if digest(f.raw) != info["after"]:
                raise FinchError("Replayed output hash differs")
            state[name] = f.text
        if project.diff(state).encode() != patch:
            raise FinchError("Patch does not match authorized files")
    verify = Verifier(project, checks, trust=trust, timeout=timeout)
    verify(project.original)
    if not all(verify(state).passed for _ in range(2)):
        raise FinchError("Replayed candidate did not pass twice")
    if gate and not gate.evaluate(state, lambda *_: None):
        raise FinchError("Replayed candidate failed the separate gate suite")
    if apply:
        project.install(state)
    return state
