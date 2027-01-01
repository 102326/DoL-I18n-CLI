"""Measure candidate workload only. No translation import, approval or writes to the project ledger."""
from collections import Counter, defaultdict
from pathlib import Path
import sys

from audit_gaps import community, compiled, ensure, hashfile, inspect_mod, locate, read_json, read_lines
from semantic import PINS, V1, dumps
from semantic_review import RUN
from dol_i18n.common import write_json, write_csv, safe_cell
from dol_i18n.validation import PassageChecks


def check(pair, folder, reference, receipt):
    cfg = read_json(pair)
    root = pair.parent/cfg["output"]/"runs"/RUN[:20]
    host = pair.parent/cfg["new_host"]
    meta = read_json(folder/"census.json")
    ensure(meta["run"] == RUN and meta["pending"] == hashfile(folder/"pending.jsonl"), "census drift")
    ensure(hashfile(host) == PINS[V1] and hashfile(reference) == PINS["reference"], "reference")
    game = compiled(host)
    ref = community(reference, game)[0]
    package = Path(read_json(receipt)["result"]["incremental"]["package"])
    ensure(hashfile(package) == "4183f901ef9f8211953a906f081e24b3579810d89bb5e61950cf6042518607ff",
           "M2 compatibility baseline")
    prior = locate(inspect_mod(package)[1], game, legacy=False)
    pending = {r["id"]:r for r in read_lines(folder/"pending.jsonl")}
    checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
    result = defaultdict(Counter)
    watch = []
    for r in read_lines(root/"rows.jsonl"):
        rec = pending.pop(r["id"], None)
        if rec is None:
            continue
        key = (r["kind"], r["name"], r["pos"], r["original"])
        category = rec["category"]
        flag = ""
        if category in ("old_confirm", "old_plain") and ref.get(key) not in r["candidates"]:
            flag = "different" if key in ref else "missing_reference"
        if (not r["candidates"] and key not in ref and rec["source"] == "absent"
                and category not in ("control", "code_rule", "assignment", "state_key")):
            flag = "unseen_"+r["state"]
        if key in prior:
            same = prior[key][0] in r["candidates"]
            result["compat"][category] += 1
            if rec["errors"]:
                result["compat_error"]["same" if same else "modified"] += 1
        if not r["candidates"] and key in ref:
            errors = checks.explicit(r, ref[key])
            state = "repair" if errors else "clear"
            result["community_check"][state] += 1
            result[state][category] += 1
            if rec["source"] == "absent" and r["state"] == "added":
                result["fresh"][state] += 1
            if category == "new_plain" and errors:
                flag = "plain_structure"
            if errors:
                result["issues"].update(errors)
        if flag:
            result["watch"][flag] += 1
            watch.append([flag, category, r["id"], r["path"], r["name"], r["line"]])
    ensure(not pending and sum(result["community_check"].values()) == 7458, "incomplete")
    ensure(not (folder/"watch.csv").exists() and not (folder/"replay.json").exists(), "existing output")
    write_csv(folder/"watch.csv", ["flag", "category", "id", "path", "name", "line"],
              ([safe_cell(str(v)) for v in item] for item in sorted(watch)))
    write_json(folder/"replay.json", result)
    print(dumps(result))


if __name__ == "__main__":
    check(*(Path(v) for v in sys.argv[1:]))
