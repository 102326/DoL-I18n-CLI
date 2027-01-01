"""Compare a finished offline census to the target community package, without updating it."""
from collections import Counter, defaultdict
from pathlib import Path
import sys
from semantic import PINS, V1, compiled, community, dumps, ensure, hashfile, read_json, read_lines
from semantic_review import RUN
from dol_i18n.common import write_json, write_csv, safe_cell


def compare(pair, folder, reference):
    cfg = read_json(pair)
    root = pair.parent/cfg["output"]/"runs"/RUN[:20]
    host = pair.parent/cfg["new_host"]
    meta = read_json(folder/"census.json")
    ensure(meta["run"] == RUN and meta["pending"] == hashfile(folder/"pending.jsonl"), "census drift")
    ensure(hashfile(host) == PINS[V1] and hashfile(reference) == PINS["reference"], "reference")
    ref, omitted = community(reference, compiled(host))
    pending = {r["id"]:r for r in read_lines(folder/"pending.jsonl")}
    by_category = defaultdict(Counter)
    distinct, coverage = defaultdict(set), defaultdict(Counter)
    work = []
    fresh, keyed = set(), set()
    codes = {"control", "code_rule", "assignment", "state_key"}
    old_targets = {r["original"] for r in read_lines(root/"old.jsonl")}
    old_rows = Counter()
    seen = set()
    relevant = Counter()
    for r in read_lines(root/"rows.jsonl"):
        if r["id"] not in pending:
            continue
        rec = pending.pop(r["id"])
        kind, f = rec["category"], r["original"]
        key = (r["kind"], r["name"], r["pos"], f)
        if key in ref:
            ensure(key not in seen, "reference double count")
            seen.add(key)
        result = ("no_ref" if key not in ref else "same" if ref[key] in r["candidates"] else
                  "different" if r["candidates"] else "reference_only")
        by_category[kind][result] += 1
        distinct[kind].add(f)
        if kind.startswith("old_") and r["candidates"]:
            old_rows["has_errors" if rec["errors"] else "clear"] += 1
        if r["candidates"]:
            coverage["candidate"][result] += 1
            if rec["errors"]:
                coverage["errors"][result] += 1
        else:
            coverage["empty"][result] += 1
            if key in ref:
                keyed.add(f)
                coverage["matched"][rec["source"]] += 1
                coverage["changes"][r["state"]] += 1
                if rec["source"] == "absent" and r["state"] == "added":
                    ensure(f not in old_targets, "old source incorrectly marked new")
                    fresh.add(f)
                    coverage["new_reference"][kind] += 1
            relevant[rec["source"]] += 1
        if kind in codes:
            coverage["code"][result] += 1
        if kind in ("old_plain","old_confirm","new_plain","new_mixed") or key in ref and not r["candidates"]:
            work.append([kind, result, rec["source"], r["id"], r["path"], r["name"], r["line"]])
    ensure(not pending and sum(sum(c.values()) for c in by_category.values()) == meta["total"], "missing IDs")
    report = dict(reference=len(ref), excluded=dict(omitted), overlap=len(seen),
                  unique={k:len(v) for k,v in distinct.items()}, compare=dict(by_category),
                  distinct_reference_only=len(keyed), distinct_new_reference=len(fresh),
                  coverage=dict(coverage), candidate_checks=dict(old_rows), unbound=dict(relevant))
    ensure(not (folder/"comparison.json").exists(), "comparison already recorded")
    write_csv(folder/"priority-index.csv", ["category","comparison","old_source","id","path","name","line"],
              ([safe_cell(str(v)) for v in item] for item in sorted(work)))
    write_json(folder/"comparison.json", report)
    print(dumps(report))


if __name__ == "__main__":
    compare(*(Path(v) for v in sys.argv[1:]))
