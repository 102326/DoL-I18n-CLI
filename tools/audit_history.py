"""Read-only three-version audit. Never turn suggestions into decisions."""
from collections import Counter, defaultdict
from pathlib import Path
import sys

from audit_gaps import community, compiled, ensure, hashfile, inspect_mod, locate, read_json, read_lines
from dol_i18n.history import _previous
from dol_i18n.matching import identity
from dol_i18n.pipeline import checked
from dol_i18n.review import HARD
from dol_i18n.validation import PassageChecks


def audit(receipt, sheet, workspace, trial, host, reference):
    result = read_json(receipt)["result"]
    folder = Path(result["folder"])
    run = result["run"]
    checked(folder, run, required=("rows.jsonl", "units.jsonl", "summary.json"))
    now = read_json(folder/"manifest.json")["state"]
    previous, state, prior, _, digest = _previous(sheet, workspace, run)
    ensure(state["sources"]["new"] == now["sources"]["old"]
           and state["inputs"]["new"] == now["inputs"]["old"]
           and state["inputs"]["new_host"] == now["inputs"]["old_host"], "middle game")
    ensure(hashfile(host) == now["inputs"]["new_host"], "target game")
    supplied = list(read_lines(Path(result["suggestions"]["jsonl"])))
    old_counts = Counter(map(identity, prior))
    rows = defaultdict(list)
    for row in read_lines(folder/"rows.jsonl"):
        rows[identity(row)].append(row)
    checks = PassageChecks.from_units(read_lines(folder/"units.jsonl"))
    counts, expected, review = Counter(), {}, []
    diagnostics, reasons = Counter(), Counter()
    for old in prior:
        if old["decision"] not in ("approved", "skipped"):
            continue
        key = identity(old)
        targets = rows.get(key)
        if not targets:
            status = "missing"
        elif old_counts[key] != 1 or len(targets) != 1:
            status = "ambiguous"
        else:
            row, = targets
            value = old["translation"]
            if old["decision"] == "skipped":
                status = row["decision"]
            elif (HARD.intersection(old["issues"] + row["issues"]) or checks.check(row, value)):
                status = "unsafe"
                reasons.update(checks.check(row, value))
            elif row["decision"] != "review":
                status = "already_selected" if row["translation"] == value else "selected_conflict"
            else:
                status = "suggest"
                changed = any(row[k] != old[k] for k in ("body_hash", "context"))
                conflict = any(t != value for t in row["candidates"])
                expected[old["id"]] = (row["id"], value, changed, conflict)
                same_pos = old["pos"] == row["pos"] and row["host"] in ("exact", "trimmed")
                diagnostics[changed, conflict, same_pos, bool(row["candidates"])] += 1
                review.append((row, value, changed, conflict))
        counts[old["decision"], status] += 1
    ensure(len(supplied) == len(expected) and all(
        r["source_review_sha256"] == digest and r["source_run"] == previous and r["target_run"] == run
        for r in supplied) and expected == {
            r["source_id"]: (r["target_id"], r["suggestion"], r["context_changed"], r["candidate_conflict"])
            for r in supplied}, "history drift")
    print(counts)
    print("candidate strata", diagnostics, "unsafe", reasons)
    # Freeze classification before opening the target trial and reference.
    meta = read_json(trial)["result"]["incremental"]
    pkg = Path(meta["package"])
    ensure(meta["run"] == run and hashfile(pkg) == meta["sha256"], "trial")
    game = compiled(host)
    live = locate(inspect_mod(pkg)[1], game, legacy=False)
    answer, excluded = community(reference, game)
    print("reference", hashfile(reference), len(answer), excluded)
    distribution, opportunities = Counter(), Counter()
    for row, text, changed, conflict in review:
        k = row["kind"], row["name"], row["pos"], row["original"]
        installed = "missing" if k not in live else "same" if live[k][0] == text else "different"
        comparison = "absent" if k not in answer else "same" if answer[k] == text else "different"
        distribution[changed, conflict, installed, comparison] += 1
        if not conflict and installed == "missing":
            opportunities[bool(row["candidates"]), comparison] += 1
    print("uninstalled without conflict (has candidate, comparison)", opportunities)
    print("empty candidates incl. markup", sum(len(t) for row, t, _, _ in review if not row["candidates"]))
    for key, total in sorted(distribution.items()):
        print(*key, total)


if __name__ == "__main__":
    audit(*map(Path, sys.argv[1:]))
