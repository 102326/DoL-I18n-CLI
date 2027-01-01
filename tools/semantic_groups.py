"""V0.8 offline review desk. Group notes do not grant per-position approval."""
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys

from semantic import (PINS, V1, compiled, dumps, ensure, groups, hashfile, inspect_mod,
                      lines, locate, read_json, read_lines, render, sha, utf16)
from semantic_review import RUN
from semantic_risk import BASE
from dol_i18n.common import safe_cell, write_csv, write_json
from dol_i18n.pipeline import checked
from dol_i18n.omission_migration import HIDDEN, TEXT_SHA

RISK = "d8251da6b28bd29a2eb03defc1750fadbd14e5cdf2d4a8bea1f5d71aee3db9fb"
HEADER = ["pair", "count", "split", "risk", "original", "old", "action", "note"]


def signature(x):
    return (x["category"], tuple(x["errors"]), tuple(x["flags"]), x["reference"], x.get("draft"))


def panel(items):
    return ("split" if len({signature(x) for x in items}) > 1 or
            any(x["category"] == "old_conflict" or x["flags"] or x["reference"] != "same"
                for x in items) else "compare")


def prepare(out):
    risk = Path("work/risk-v07-2/risk.jsonl")
    ensure(hashfile(risk) == RISK, "V0.7 drift")
    notes = {x["id"]: x for x in read_lines(risk)}
    root = Path("work/next138")
    cfg = read_json(root/"pair.json")
    folder = root/cfg["output"]/"runs"/RUN[:20]
    checked(folder, RUN, ["rows.jsonl"])
    members, texts = defaultdict(list), {}
    for r in read_lines(folder/"rows.jsonl"):
        x = notes.pop(r["id"], None)
        if not x:
            continue
        k = x["pair"]
        pair = x["risk"], r["original"], r["candidates"][0]
        ensure(texts.setdefault(k, pair) == pair, "group drift")
        members[k].append(dict(x, **{a: r[a] for a in
                            ("kind", "name", "pos", "line", "before_context", "after_context")}))
    ensure(not notes and len(members) == 31636, "population")
    keys = sorted(members, key=lambda k: (-len(members[k]), k))
    out.mkdir(parents=True, exist_ok=False)
    columns = ["pair", "id", "category", "flags", "errors", "reference", "kind", "name", "line",
               "pos", "before_context", "after_context", "draft", "remaining"]
    write_csv(out/"locations.csv", columns, (
        [safe_cell(str(x.get(field, ""))) for field in columns] for k in keys for x in members[k]))
    write_csv(out/"groups.csv", HEADER, (
        [k, len(members[k]), panel(members[k]), *map(safe_cell, texts[k]), "", ""] for k in keys))
    counts = Counter()
    for k in keys:
        n = len(members[k])
        if n > 1:
            tag = panel(members[k])
            counts[tag] += 1
            counts[tag+"_positions"] += n
            if len({x["name"] for x in members[k]}) > 1:
                counts["multiple_targets"] += 1
    write_json(out/"desk.json", dict(run=RUN, risk=RISK, counts=dict(counts),
                                    files={p: hashfile(out/p) for p in ("locations.csv", "groups.csv")}))
    print(counts)
    # Attach cases only after grouping. No use of trial coverage as an approval signal.
    path = root/cfg["new_host"]
    pkg = Path(read_json(Path("work/m2c/final.json"))["result"]["incremental"]["package"])
    ensure(hashfile(path) == PINS[V1] and hashfile(pkg) == BASE, "trial drift")
    host = compiled(path)
    table = locate(inspect_mod(pkg)[1], host, legacy=False)
    by_target = groups(table)
    selected, digests = [], {}
    for k in keys:
        _, f, t = texts[k]
        for x in members[k]:
            if x["risk"] != "pron_only" or not x.get("draft"):
                continue
            n, p, d = x["name"], x["pos"], x["draft"]
            if table.get(("passage", n, p, f), (None,))[0] != d:
                continue
            mode, = [name for name, wrapper in HIDDEN.items() if wrapper in d]
            ensure(d.replace(HIDDEN[mode], "", 1) == t, "old text drift")
            entries = by_target["passage", n]
            pos = p + sum(utf16(b)-utf16(a) for i, a, b in entries if i < p)
            selected.append((x["id"], k, n, p, f, pos, d, mode))
    ensure(len(selected) == 193 and len({(z[2], z[3]) for z in selected}) == 193, "sample")
    for n in {z[2] for z in selected} | {"Widgets Text", "Widgets", "Widgets variablesStatic"}:
        digests[n] = sha(render(host.passages[n], by_target["passage", n]))
    ensure(digests["Widgets Text"] == TEXT_SHA, "widget prerequisite")
    spec = read_json(Path("work/m2c/after-guard.json"))
    ensure(spec["pkg"] == BASE and spec["html"] == hashfile(Path("work/m2c/host/after.html"))
           and spec["hidden"] == HIDDEN, "carrier")
    spec.pop("initial")
    spec.update(trial=True, digests=digests, ids=[x[0] for x in selected],
                cases=[[[n, p, f, m] for _, _, n, p, f, _, _, m in selected],
                       [[n, p, d, m] for _, _, n, _, _, p, d, m in selected]])
    write_json(out/"trial-guard.json", spec)
    print("trial", len(selected), len({x[1] for x in selected}), len(digests))


def annotate(out, edits, dest):
    meta = read_json(out/"desk.json")
    ensure(meta["run"] == RUN and meta["risk"] == RISK, "wrong batch")
    for name in ("locations.csv", "groups.csv"):
        ensure(hashfile(out/name) == meta["files"][name], "edited baseline")
    csv.field_size_limit(16_000_000)

    def rows(path):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.reader(stream)

    original = rows(out/"groups.csv")
    changes = rows(edits)
    ensure(next(original) == next(changes) == HEADER, "header")
    expected = {x[0]: x for x in original}
    actions = {}
    for row in changes:
        ensure(len(row) == len(HEADER) and row[:-2] == expected.pop(row[0], [])[:-2], "changed group")
        action, note = row[-2:]
        ensure(action in ("", "revise", "defer", "reference"), "no approval here")
        if action or note:
            actions[row[0]] = (action, note)
    ensure(not expected, "missing group")
    source = rows(out/"locations.csv")
    ensure(next(source)[:2] == ["pair", "id"], "locations")
    records = [dict(pair=k, location=uid, text_opinion=actions[k][0], note=actions[k][1],
                    pending=True, flags=flags, category=cat)
               for k, uid, cat, flags, *_ in source if k in actions]
    lines(dest, records)
    print("opinions", len(actions), "pending positions", len(records))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        prepare(Path(sys.argv[1]))
    elif len(sys.argv) == 4:
        annotate(*map(Path, sys.argv[1:]))
    else:
        raise SystemExit("OUT [EDITED_GROUPS.csv NEW_NOTES.jsonl]")
