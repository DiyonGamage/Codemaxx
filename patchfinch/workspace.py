"""A fixed input tree, an explicit disclosure boundary and optimistic concurrency checks."""

from __future__ import annotations

import codecs
import difflib
import hashlib
import ntpath
import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

MAX_TEXT = 2_000_000
IGNORE = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        ".tox",
        ".patchfinch",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".cache",
        ".aws",
        ".ssh",
        ".gnupg",
        ".config",
        ".kube",
        ".npmrc",
        ".netrc",
        ".pypirc",
    }
)
PRIVATE = re.compile(
    r"(^\.env($|\.)|\.(?:pem|key|p12|pfx|jks)$|^id_(?:rsa|ed25519)|"
    r"^(?:credentials|secrets?)(?:\.|$))",
    re.I,
)
SECRET = re.compile(
    r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|"
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})|"
    r"(?i:\b(?:api[_-]?key|password|secret|access_token|authorization)\s*[:=]\s*['\"]?(?:bearer\s+)?[^\s'\"]{10,})"
)


class FinchError(Exception):
    """A failure that can be reported to the user without an internal traceback."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean(text: str) -> str:
    key = os.environ.get("OPENAI_API_KEY")
    if key:
        text = text.replace(key, "[redacted]")
    return SECRET.sub("[redacted]", text)


def permitted(name: str) -> bool:
    return name.lower() not in IGNORE and not PRIVATE.search(name)


def windows_device(name: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def relative(name: str) -> str:
    if (
        not name.isprintable()
        or clean(name) != name
        or "\\" in name
        or ":" in name
        or PureWindowsPath(name).drive
        or any(
            p in {"", ".", ".."}
            or p.endswith((" ", "."))
            or not permitted(p)
            or windows_device(p)
            or re.search(r'[<>"|?*]', p)
            for p in name.split("/")
        )
    ):
        raise FinchError(f"Unsafe or private project path {name!r}")
    return name


def locate(root: Path, name: str, *, new=False) -> Path:
    path = root
    for part in relative(name).split("/"):
        path /= part
        if new and path == root / name and not os.path.lexists(path):
            return path
        try:
            info = path.lstat()
        except FileNotFoundError as e:
            raise FinchError(f"Missing path {name!r}") from e
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise FinchError(f"Linked path {name!r}")
        if path != root / name and not stat.S_ISDIR(info.st_mode):
            raise FinchError(f"Invalid parent for {name!r}")
    if new:
        raise FinchError(f"Create target already exists {name!r}")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise FinchError(f"Expected one regular file at {name!r}")
    return path


@dataclass(frozen=True)
class File:
    raw: bytes
    text: str
    mode: int
    new: bool = False

    @classmethod
    def read(cls, root: Path, name: str, new=False):
        path = locate(root, name, new=new)
        if new:
            return cls(b"", "", 0o644, True)
        with path.open("rb") as f:
            info = os.fstat(f.fileno())
            if not os.path.samestat(info, path.lstat()):
                raise FinchError(f"File changed while opening {name!r}")
            raw = f.read(MAX_TEXT + 1)
        if len(raw) > MAX_TEXT or b"\0" in raw:
            raise FinchError(f"Expected a UTF-8 text file up to {MAX_TEXT} bytes at {name!r}")
        text = raw.decode("utf-8-sig")
        plain = text.replace("\r\n", "")
        if "\r" in plain or ("\n" in plain and "\r\n" in text):
            raise FinchError(f"Mixed or unsupported line endings in {name!r}")
        if clean(text) != text:
            raise FinchError(f"Possible secret in {name!r}. Remove it before sharing this file.")
        return cls(raw, text.replace("\r\n", "\n"), info.st_mode & 0o777)

    def encode(self, text: str) -> bytes:
        if b"\r\n" in self.raw:
            text = text.replace("\n", "\r\n")
        result = (codecs.BOM_UTF8 if self.raw.startswith(codecs.BOM_UTF8) else b"") + text.encode()
        if len(result) > MAX_TEXT or b"\0" in result:
            raise FinchError("Proposed file is binary or too large")
        return result


def inventory(root: Path):
    """Skip links, secrets, dependencies and VCS state. Refuse silent partial copies."""
    total = count = 0

    def fail(exc):
        raise FinchError("Cannot read project directory") from exc

    for base, dirs, files in os.walk(root, onerror=fail):
        here = Path(base)
        dirs[:] = sorted(
            d
            for d in dirs
            if permitted(d)
            and not (here / d).is_symlink()
            and not getattr((here / d).lstat(), "st_file_attributes", 0) & 1024
        )
        for filename in sorted(files):
            if not permitted(filename):
                continue
            src = here / filename
            info = src.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                continue
            total += info.st_size
            count += 1
            if total > 128 * 1024 * 1024 or count > 12000:
                raise FinchError("Snapshot exceeds 128 MiB or 12,000 files. Choose a smaller root.")
            yield src.relative_to(root), src, info


def fingerprint(root: Path) -> str:
    h = hashlib.sha256()
    for name, path, info in inventory(root):
        h.update(os.fsencode(name.as_posix()) + b"\0")
        h.update((info.st_mode & 0o777).to_bytes(2))
        with path.open("rb") as f:
            h.update(hashlib.file_digest(f, "sha256").digest())
    return h.hexdigest()


def replace_file(path: Path, data: bytes, mode: int, *, create=False):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        if create:
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


class Project:
    def __init__(self, root: Path, cache: Path, edit, read=(), create=()):
        self.root = root.resolve(strict=True)
        self.base = cache.resolve() / "base"
        if not self.root.is_dir() or self.base.is_relative_to(self.root):
            raise FinchError("Choose a project directory outside the temporary workspace")
        if not (edit or create):
            raise FinchError("Specify at least one --edit or --create")
        names = [*edit, *create, *read]
        if len(set(n.casefold() for n in names)) != len(names):
            raise FinchError("Duplicate or case-conflicting file selection")
        for n in names:
            locate(self.root, n, new=n in create)
        self.base.mkdir(parents=True)
        for name, src, info in inventory(self.root):
            dest = self.base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest, follow_symlinks=False)
            if dest.is_symlink():
                raise FinchError("Source changed during snapshot")
            dest.chmod(info.st_mode & 0o777)
        self.version = fingerprint(self.base)
        if self.version != fingerprint(self.root):
            raise FinchError("Project changed during snapshot")
        # File inventory omits empty directories. Preserve explicitly authorized
        # parents even when their first project file has yet to be created.
        for name in create:
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
        self.files = {n: File.read(self.base, n, new=n in create) for n in (*edit, *create)}
        self.refs = {n: File.read(self.base, n).text for n in read}
        self.original = {n: f.text for n, f in self.files.items()}

    def changes(self, state):
        if set(state) != set(self.files):
            raise FinchError("File scope changed")
        return {n: f.encode(state[n]) for n, f in self.files.items() if f.text != state[n]}

    def stage(self, state, work):
        shutil.copytree(self.base, work)
        for name, data in self.changes(state).items():
            f = self.files[name]
            replace_file(work / name, data, f.mode, create=f.new)

    def install(self, state):
        changes = self.changes(state)
        if fingerprint(self.root) != self.version:
            raise FinchError("Project changed since the snapshot. Re-run on current sources.")
        done = []
        try:
            for name, data in changes.items():
                f = self.files[name]
                path = locate(self.root, name, new=f.new)
                if not f.new and path.read_bytes() != f.raw:
                    raise FinchError(f"Concurrent change to {name}")
                replace_file(path, data, f.mode, create=f.new)
                done.append(name)
        except BaseException:
            for name in reversed(done):
                path = locate(self.root, name)
                if path.read_bytes() != changes[name]:
                    raise FinchError(
                        f"Concurrent edit during rollback at {name}. Inspect the tree."
                    ) from None
                f = self.files[name]
                if f.new:
                    path.unlink()
                else:
                    replace_file(path, f.raw, f.mode)
            raise

    def diff(self, state):
        out = []
        for name, data in self.changes(state).items():
            f = self.files[name]
            before = f.raw.decode().splitlines(keepends=True)
            after = data.decode().splitlines(keepends=True)
            for line in difflib.unified_diff(
                before, after, fromfile="/dev/null" if f.new else "a/" + name, tofile="b/" + name
            ):
                out.append(
                    line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                )
        return "".join(out)
