"""Recompute the reported denominators and check the published records, offline."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parent.parent / "results"


def read(name):
    return json.loads((DATA / (name + ".json")).read_text(encoding="utf8"))


def lines(name):
    return [
        json.loads(x) for x in (DATA / (name + ".jsonl")).read_text(encoding="utf8").splitlines()
    ]


def check(actual, expected, what):
    if actual != expected:
        raise ValueError(f"{what}: expected {expected!r}, got {actual!r}")


def format_study(names, expected):
    rows = {}
    for name in names:
        original = lines(name)
        retries = lines(name + "_retry")
        for index, records in enumerate((original, retries)):
            for r in records:
                key = r["task"], r["model"], r["mode"]
                if index:
                    check(rows[key]["stop"], "unavailable", "retry of completed cell")
                else:
                    check(key in rows, False, "duplicate original cell")
                rows[key] = r
    modes = {m for _, _, m in rows}
    paired = [
        (t, m)
        for t, m in sorted({(t, m) for t, m, _ in rows})
        if all(rows[t, m, f]["stop"] != "unavailable" for f in modes)
    ]
    for mode in sorted(modes):
        matching = [rows[t, m, mode] for t, m in paired]
        metrics = (
            sum(r["success"] for r in matching),
            len(matching),
            sum(r["chars"] for r in matching),
        )
        print(f"{mode:16} {metrics[0]}/{metrics[1]}   {metrics[2]:,} reply characters")
        check(metrics, expected[mode], mode)


def clients():
    primary = {}
    for name in ("finch", "claude", "claude-shell", "crossover"):
        rows = read(name)
        for arm in sorted({r["arm"] for r in rows}):
            trial = {r["task"]: r for r in rows if r["arm"] == arm}
            check(len(trial), 7, name + " tasks")
            if name in {"finch", "claude"}:
                primary[name] = trial
            values = trial.values()
            success = sum(
                r["stop"] == "success" and r["seconds"] <= 420 and r["full"] for r in values
            )
            counts = Counter(x["status"] for r in values for x in r["requests"])
            timing = median(r["seconds"] for r in values)
            print(
                f"{name}/{arm}  {success}/7 within time   median {timing}s   HTTP 503s {counts[503]}"
            )
            check(
                success,
                {
                    "finch": 6,
                    "claude": 5,
                    "claude-shell": 1,
                    "crossover": 6 if arm == "finch" else 1,
                }[name],
                name,
            )
    check(primary["finch"].keys(), primary["claude"].keys(), "paired clients")
    comparable = [
        t for t in primary["finch"] if all(arm[t]["stop"] == "success" for arm in primary.values())
    ]
    check(len(comparable), 5, "primary completed pairs")
    check(
        all(arm[t]["full"] for t in comparable for arm in primary.values()),
        True,
        "completed results",
    )


def controlled():
    variants = lines("isolation")
    check(len({tuple(x["reverted"]) for x in variants}), 128, "source subsets")
    singles = {r["reverted"][0]: set(r["failures"]) for r in variants if len(r["reverted"]) == 1}
    for r in variants:
        expected = set().union(*(singles[n] for n in r["reverted"]))
        check(set(r["failures"]), expected, "failure sets")
    records = lines("combine/verification")
    summary = read("combine/summary")
    check(len({r["sha256"] for r in records}), 127, "unique combinations")
    check(sum(not r["failed"] for r in records), 1, "passing output hashes")
    check(summary["pairs"], 127 * 126 // 2, "donor pairs")
    check(summary["exact_requested_union"], summary["pairs"], "exact unions")
    check(
        (summary["complete_and_passed"], summary["incomplete_and_passed"]),
        (966, 0),
        "pair outcomes",
    )
    print("128 source variants, 8,001 pairs, 127 distinct combinations, 966 complete passes")


def repairs():
    for n in ("repair-v1", "repair-v2"):
        rows = read(n)
        stats = (
            len(rows),
            sum(x["status"] == "verified" for x in rows),
            sum(x["full"] for x in rows),
        )
        check(stats, (7, 6, 4 if n == "repair-v1" else 5), n)
        print(f"{n}  {stats[1]}/7 public   {stats[2]}/7 full")
    pairs = read("donors")
    check(sum(i["received"] for p in pairs for i in p["inputs"]), 7, "usable donor replies")
    for name in ("whole", "search"):
        arm = [p["arms"][name] for p in pairs]
        check(
            (
                len(arm),
                sum(x["verified"] for x in arm),
                sum(x["success"] for x in arm),
                sum(x["probes"] for x in arm),
            ),
            (7, 4, 2, 0),
            "paired selector " + name,
        )
    print("Live donors  7/14 replies   both selectors 4/7 public and 2/7 full")


def retrieval():
    data = lines("history")
    check(len({(r["repo"], r["revision"]) for r in data}), 136, "unique history tasks")
    for arm, expected in (("raw", (54, 85)), ("locate", (78, 101))):
        counts = tuple(sum(0 < (r[arm] or 0) <= k for r in data) for k in [1, 3])
        check(counts, expected, arm)
        print(f"{arm:16} {counts[0]}/136 first   {counts[1]}/136 top three")


def budgets():
    data = read("budgets")
    for steps in (1, 3):
        rows = [r for r in data if r["steps"] == steps]
        check(len(set(r["task"] for r in rows)), 7, "budget tasks")
        check(
            Counter(r["status"] for r in rows),
            {"timeout": 5, "unavailable": 1, "verified": 1},
            "budget outcomes",
        )
        check(sum(r["full"] for r in rows), 0, "full passes")
        check({r["tokens"] * r["steps"] for r in rows}, {1536}, "requested tokens")
    check(
        Counter(x["status"] for r in data for x in r["requests"]),
        {200: 5, 503: 20, 0: 10},
        "transport results",
    )
    print("One and three turns   each 1/7 public, 0/7 full and 6/7 interrupted")


def node_pairs():
    data = read("node")
    paired = {x["task"] for x in data if x["full"] and x["turns"] == 1} & {
        x["task"] for x in data if x["full"] and x["turns"] == 2
    }
    check(len(paired), 3, "positive Node pairs")
    for steps, total in [(1, 3617), (2, 3676)]:
        rows = [r for r in data if r["turns"] == steps]
        check(len(rows), 6, "Node task count")
        check(sum(x["full"] for x in rows), 4, "Node passes")
        check(
            sum(x.get("chars", 0) for r in rows if r["task"] in paired for x in r["requests"]),
            total,
            "paired Node reply sizes",
        )
        for row in rows:
            if row["full"]:
                check(row["events"][-1]["kind"], "gate-confirm", "confirmation")
                check(
                    all(e["state"] == row["state"] and e["passed"] for e in row["events"][-2:]),
                    True,
                    "gate verdicts",
                )
    print("Node joint and file-scoped turns  4/6 each   3/3 matched")


def migrations():
    rows = read("migrations")
    check(len(rows), 3, "migration cases")
    check(sum(r["separate"] is not None for r in rows), 2, "matched replies")
    for row in rows:
        live = row["search"]
        other = row["separate"]
        if other is None:
            check(live["status"], "unavailable", "missing migration replies")
            continue
        check(
            (live["status"], live["source"], live["probes"]),
            ("verified", "combine", 1),
            "combined result",
        )
        check((len(row["replies"]), other["status"]), (2, "exhausted"), "paired result")

        def states(arm):
            return [
                (e["state"], e["failures"])
                for e in arm["events"]
                if e.get("kind") == "model" and e["event"] == "check"
            ]

        check(states(other), states(live), "same candidates")
        check([n for _, n in states(live)], [1, 2], "individual failure counts")
        check(
            [e["kind"] for e in live["events"][-5:]],
            ["combine", "confirm", "gate-baseline", "gate", "gate-confirm"],
            "external verification",
        )
    check(
        [r["search"]["status"] for r in read("migrations-joint")],
        ["verified"] * 3,
        "joint reference",
    )
    print("Coupled migrations  2 matched saves   1 unavailable   3/3 joint")


def gate_replay():
    rows = read("gate-replay")
    check(len(rows), 14, "primary answer replays")
    for name in ("finch", "claude"):
        original = {r["task"]: r for r in read(name)}
        for r in rows:
            if r["arm"] != name:
                continue
            expected = original[r["task"]]
            check(r["sha256"], expected["sha256"], "answer identity")
            check(r["public"] == "installed", expected["public"], "public result")
            check(r["gated"] == "installed", expected["full"], "gate result")
    check(sum(r["gated"] == "gate rejected" for r in rows), 2, "rejected false positives")
    print("External acceptance  11/14 installs   2 public false positives rejected")


def click_repairs():
    rows = read("click")
    check(len(rows), 5, "Click cases")
    check(sum(r["replayed"] for r in rows), 4, "reproduced Click cases")
    for r in rows:
        check(r["status"] == "verified", r["replayed"], "Click acceptance")
    missed = next(r for r in rows if not r["replayed"])
    check(sum(e["event"] == "syntax" for e in missed["events"]), 2, "Click syntax errors")
    later = read("click-followup")
    check(
        (later["task"], later["attempts"], later["replayed"]),
        (missed["task"], 1, True),
        "Click diagnostic",
    )
    print("Click   4/5 installed and replayed   one follow-up reported separately")


def installations():
    rows = lines("install-matrix")
    check(len({r["sha256"] for r in rows}), 127, "unique install candidates")
    for r in rows:
        defects = r["remaining"]
        expected = (
            "installed"
            if not defects
            else ("public rejected" if "seek" in defects else "gate rejected")
        )
        check(r["outcome"], expected, "install verdict")
    check(
        Counter(r["outcome"] for r in rows),
        {"installed": 1, "gate rejected": 63, "public rejected": 63},
        "installation matrix",
    )
    print("Installation matrix  63 public rejects   63 gate rejects   one complete installation")


def main():
    format_study(
        ["formats"], {"whole": (6, 7, 8011), "region": (7, 7, 4370), "search": (7, 7, 5498)}
    )
    format_study(["regions", "regions_glm"], {"function": (12, 14, 19858), "body": (13, 14, 11523)})
    controlled()
    clients()
    repairs()
    retrieval()
    budgets()
    node_pairs()
    migrations()
    gate_replay()
    click_repairs()
    installations()


if __name__ == "__main__":
    main()
