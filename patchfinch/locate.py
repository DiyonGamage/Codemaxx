"""Rank candidate files locally. A match never grants edit or disclosure permission."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .workspace import MAX_TEXT, File, FinchError, clean, inventory

SOURCE = frozenset(
    ".py .pyi .js .mjs .cjs .ts .tsx .jsx .go .rs .rb .java .kt .php .lua .c .h .cpp .cs .swift .scala .vue .svelte .css .html .sh .sql .toml .yaml .yml".split()
)
TOKEN = re.compile(r"[a-zA-Z_][\w]*")
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_+")
DECLARE = re.compile(
    r"\b(?:class|def|function|fn|func|type|interface|const|struct|enum|trait)\s+([\w]+)"
)
STOP = set(
    "and any are can for from has its the this that with when which not should would may could how after before fix fixes allow add use using make return true false none self def class function error bug issue test tests".split()
)


def terms(text):
    for w in TOKEN.findall(text):
        parts = CAMEL.split(w)
        for part in [w, *parts] if len(parts) > 1 else parts:
            lower = part.casefold()
            if len(lower) > 2 and lower not in STOP:
                yield lower


@dataclass
class Evidence:
    path: str
    size: int
    counts: Counter
    path_hits: set
    definitions: dict
    mentions: dict


def evidence(path, source, query):
    names = set(terms(path)) & query
    counts = Counter()
    mentions = {}
    definitions = {}
    size = 0
    for line_no, line in enumerate(source.splitlines(), 1):
        for word in terms(line):
            size += 1
            if word in query:
                counts[word] += 1
                mentions.setdefault(word, line_no)
        for match in DECLARE.findall(line):
            for term in terms(match):
                if term in query:
                    definitions.setdefault(term, line_no)
    return Evidence(path, size, counts, names, definitions, mentions)


def rank(documents):
    """BM25 with extra evidence for matching declarations and filenames."""
    docs = list(documents)
    if not docs:
        return []
    avg = max(1, sum(d.size for d in docs) / len(docs))
    frequency = Counter(t for d in docs for t in d.path_hits | d.counts.keys())
    inverse = {t: math.log((len(docs) + 1) / (df + 0.5)) for t, df in frequency.items()}
    records = []
    for d in docs:
        weights = {}
        for word in sorted(d.path_hits | d.counts.keys()):
            count = d.counts[word]
            saturation = count * 2.2 / (count + 1.2 * (0.25 + 0.75 * d.size / avg))
            weights[word] = inverse[word] * (
                saturation + 3 * (word in d.path_hits) + 2 * (word in d.definitions)
            )
        if weights:
            matches = sorted(weights, key=lambda t: (-weights[t], t))
            line = next((d.definitions[t] for t in matches if t in d.definitions), None)
            if line is None:
                line = next((d.mentions[t] for t in matches if t in d.mentions), 1)
            records.append(
                dict(
                    path=d.path, line=line, score=round(sum(weights.values()), 5), terms=matches[:6]
                )
            )
    return sorted(records, key=lambda r: (-r["score"], r["path"]))


def suggest(root: Path, task: str, limit: int = 8):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise FinchError("Choose a project directory")
    query = set(terms(task))
    if not query or clean(task) != task:
        raise FinchError("Supply a descriptive task without credentials")
    docs = []
    skipped = 0
    for path, _, info in inventory(root):
        if path.suffix.lower() not in SOURCE or info.st_size > MAX_TEXT:
            continue
        try:
            source = File.read(root, path.as_posix()).text
        except (FinchError, UnicodeError):
            skipped += 1
            continue
        docs.append(evidence(path.as_posix(), source, query))
    return dict(indexed=len(docs), skipped=skipped, matches=rank(docs)[:limit])
