"""Explicit, fixed module review on top of V0.8. No changes to the full project ledger."""
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import csv
import sys

from semantic import (PINS, V0, V1, compiled, dumps, ensure, hashfile, inspect_mod, lines,
                      locate, read_json, read_lines, sha)
from semantic_review import RUN
from semantic_groups import RISK, BASE
from dol_i18n import pack
from dol_i18n.actor_module import scoped_run, matches
from dol_i18n.common import safe_cell, write_csv, write_json
from dol_i18n.config import Project, _resolve
from dol_i18n.mixed_migration import Scope
from dol_i18n.omission_migration import apply, normalized
from dol_i18n.pipeline import checked, snapshot
from dol_i18n.sources import codepoint
from dol_i18n.validation import check_span
from dol_i18n.widget_display import inventory

FIELDS = ["module", "group", "binding", "positions", "source", "old", "proposed", "action"]
GUARD = "22f3af7901fef54c61e071b9337264572ee8498b2ce762c95e42eb039c9666dc"


def compare(r, ref, draft, left, right):
    f, t = r["original"], ref["translation"]
    old, new = ref.get("old_host_pos", ref["pos"]), r["pos"]
    a, b = left.at(old, f), right.at(new, f)
    if not a or not b:
        def why(scope, pos):
            i = codepoint(scope.extra, pos)
            if not scope.blocks:
                return "no_block"
            if not any(start <= i and i+len(f) <= end for start, end, *_ in scope.blocks):
                return "outside_block"
            return "inactive_or_offset"
        return why(left, old) if not a else why(right, new)
    if a[0][:a[1]] != b[0][:b[1]]:
        return "prefix"
    result = apply(f, t, *b)
    ensure(result and result[1] == draft and not check_span(
        right.context, codepoint(right.extra, new), f, normalized(draft))[0], "call drift")
    return "eligible"


def prepare(folder, *, extended=False):
    path = Path("work/next138/pair.json").resolve()
    cfg = Project(**_resolve(path, read_json(path)))
    root = cfg.output/"runs"/RUN[:20]
    checked(root, RUN, ["rows.jsonl", "refs.jsonl", "units.jsonl"])
    risk, guard = Path("work/risk-v07-2/risk.jsonl"), Path("work/v08/trial-guard.json")
    pkg = Path(read_json(Path("work/m2c/final.json"))["result"]["incremental"]["package"])
    for file, digest in [(risk, RISK), (guard, GUARD), (pkg, BASE), (cfg.mod, PINS["old"]),
                         (cfg.old_host, PINS[V0]), (cfg.new_host, PINS[V1])]:
        ensure(hashfile(file) == digest, file.name)
    current, state = snapshot(cfg)
    prior = read_json(root/"manifest.json")["state"]
    ensure(all(state[k] == prior[k] for k in ("inputs", "sources", "names")), "project drift")
    run = scoped_run(current)
    notes = {x["id"]: x for x in read_lines(risk) if x["risk"] == "pron_only" and "draft" in x}
    rows = {r["id"]: r for r in read_lines(root/"rows.jsonl") if r["id"] in notes}
    ids = {i for r in rows.values() for i in r["refs"]}
    refs = {r["id"]: r for r in read_lines(root/"refs.jsonl") if r["id"] in ids}
    ensure(len(rows) == len(notes) == len(refs) == 244, "candidate drift")
    before, after = compiled(cfg.old_host), compiled(cfg.new_host)
    raw = locate(inspect_mod(cfg.mod)[1], before, legacy=True)
    prior_table = locate(inspect_mod(pkg)[1], after, legacy=False)
    left, right = inventory(before, extended=extended)[1], inventory(after, extended=extended)[1]
    admitted = set(read_json(guard)["ids"])
    reasons, selected, ledger = {}, [], []
    for uid, r in rows.items():
        rid, = r["refs"]
        ref = refs[rid]
        n, f, p = r["name"], r["original"], r["pos"]
        old = ref.get("old_host_pos", ref["pos"])
        ensure(ref["new_id"] == uid and not ref["reason"] and ref["name"] == n
               and ref["original"] == f and r["candidates"] == [ref["translation"]]
               and raw["passage", n, old, f][0] == ref["translation"], "source binding")
        draft = notes[uid]["draft"]
        why = compare(r, ref, draft, Scope(before, n, left), Scope(after, n, right))
        reasons[uid] = why
        if extended and uid not in admitted and why == "eligible":
            reasons[uid] = "new_scope_review"
        else:
            ensure((why == "eligible") == (uid in admitted), "V0.8 scope drift")
        if uid in admitted:
            ensure(prior_table["passage", n, p, f][0] == draft, "trial drift")
            selected.append(dict(r, actor_draft=draft, pair=str(notes[uid]["pair"])))
            ledger.append(ref)
    for (kind, n, pos, f), (value, _, idx) in prior_table.items():
        if (kind, n) != ("passage", "Widgets Text"):
            continue
        selected.append(dict(id="widget-"+str(idx), name=n, kind=kind, pos=pos, original=f,
                             actor_draft=value, pair="widgets", decision="review", issues=[],
                             candidates=[], translation="", previous="", line=0, path="base-system/text.twee"))
    names = {r["name"] for r in selected}
    units = [u for u in read_lines(root/"units.jsonl") if u["kind"] == "passage" and u["name"] in names]
    ensure(matches([[r["name"], r["pos"], r["original"], r["actor_draft"]] for r in selected], units),
           "module drift")
    return replace(cfg, output=folder.resolve()/"output"), run, dict(rows=selected, refs=ledger,
            units=units), reasons


def desk(run, rows):
    batches = defaultdict(list)
    for row in rows:
        batches[row["pair"]].append(row)
    for pair, batch in sorted(batches.items()):
        stamp = sha(dumps([[x["id"], x["name"], x["pos"], x["original"], x["actor_draft"]] for x in batch]))
        if pair == "widgets":
            preview = ["Widgets Text", "", "Fixed dependency — see positions.jsonl"]
        else:
            values = {(x["original"], x["candidates"][0], x["actor_draft"]) for x in batch}
            ensure(len(values) == 1, "different drafts")
            preview = list(map(safe_cell, values.pop()))
        yield [run, pair, stamp, str(len(batch)), *preview, ""], batch


def expand(run, rows, edits):
    with edits.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        ensure(next(reader) == FIELDS, "header")
        submitted = {}
        for line in reader:
            ensure(len(line) == len(FIELDS) and line[1] not in submitted, "duplicate/shape")
            submitted[line[1]] = line
    result = []
    for expected, batch in desk(run, rows):
        line = submitted.pop(expected[1], [])
        ensure(line and line[:-1] == expected[:-1], "missing or changed group")
        ensure(line[-1] in ("", "defer", "approve_group"), "unknown action")
        if line[-1] == "approve_group":
            result.extend(dict(run=run, id=x["id"], action="approve", translation=x["actor_draft"])
                          for x in batch)
    ensure(not submitted, "unexpected group")
    return result


def main(folder, edits=None, mode=None):
    cfg, run, data, reasons = prepare(folder)
    print(run, Counter(reasons.values()), flush=True)
    rows = data["rows"]
    if edits is None:
        folder.mkdir(parents=True, exist_ok=False)
        write_csv(folder/"groups.csv", FIELDS, (g for g, _ in desk(run, rows)))
        lines(folder/"positions.jsonl", rows)
        write_json(folder/"scope.json", reasons)
        return
    build_module(folder, edits, mode, cfg, run, data)


def build_module(folder, edits, mode, cfg, run, data, *, exceptions=None):
    rows = data["rows"]
    ensure(mode in ("simulation", "reviewed"), "choose simulation or reviewed")
    decisions = expand(run, rows, edits)
    if exceptions is not None:
        ensure(mode == "simulation", "position overrides require simulation")
        decisions = [d for d in decisions if d["id"] not in exceptions]
        for uid, override in exceptions.items():
            if override["action"] == "confirm":
                decisions.append(dict(run=run, id=uid, action="approve", translation=override["value"]))
    directory = folder/mode/sha(dumps(decisions))[:16]
    directory.mkdir(parents=True, exist_ok=False)
    review = directory/"expanded.jsonl"
    lines(review, decisions)
    cfg = replace(cfg, output=directory.resolve()/"output", mod_version="v"+V1+"-actor-"+mode+"-"+run[:10])
    args = SimpleNamespace(review=review, trial=False, probe=False, dry_run=False)
    result = dict(run=run, sources={"new": {"version": V1}}, summary={})
    report = pack.build(cfg, args, result, data, actor_module="edited" if exceptions is not None else True)
    write_json(directory/"receipt.json", dict(mode=mode, scope="actor-only", run=run,
                                             sheet=hashfile(edits), report=report))
    print(dumps(report["stats"]), report["artifacts"][0]["sha256"])


def audit(folder):
    """Measure the larger syntax index without enrolling any new positions."""
    cfg, run, _, reasons = prepare(folder, extended=True)
    counts = {}
    discovered = {}
    for version, host_path in ((V0, cfg.old_host), (V1, cfg.new_host)):
        host = compiled(host_path)
        old = inventory(host)[1]
        new = inventory(host, extended=True)[1]
        ensure(all(new.get(n) == block for n, block in old.items()), "old widget moved")
        diff = new.keys() - old.keys()
        discovered[version] = diff
        counts[version] = dict(total=len(host.widgets), previous=len(old), indexed=len(new),
                               gained_blocks=sum(len(new[n][0]) for n in diff))
    original = Path("work/v09/scope.json")
    ensure(hashfile(original) == "f91e9bd4fc973f0cf0ba729fbf8eb64b72a4e3f91adb0b9d640bceb50d5038de",
           "V0.9 baseline drift")
    baseline = read_json(original)
    ensure(set(baseline) == set(reasons), "scope population")
    cross = Counter((baseline[k], v) for k, v in reasons.items())
    stats = dict(run=run, inventory=counts,
                 transitions={a+" -> "+b: n for (a, b), n in sorted(cross.items())})
    records = []
    proposals = []
    notes = {x["id"]: x for x in read_lines(Path("work/risk-v07-2/risk.jsonl"))
             if reasons.get(x["id"]) == "new_scope_review"}
    root = Path("work/next138")
    frozen = root/read_json(root/"pair.json")["output"]/"runs"/RUN[:20]
    for row in read_lines(frozen/"rows.jsonl"):
        uid = row["id"]
        if row["kind"] == "passage" and row["name"] in discovered[V1]:
            counts[V1]["positions"] = counts[V1].get("positions", 0) + 1
        if uid in notes:
            proposals.append([safe_cell(str(s)) for s in (
                uid, notes[uid]["pair"], row["name"], row["line"], row["before_context"],
                row["original"], row["candidates"][0], notes[uid]["draft"], row["after_context"])])
        if uid in reasons:
            records.append(dict(id=uid, name=row["name"], line=row["line"], previous=baseline[uid],
                                current=reasons[uid]))
    folder.mkdir(parents=True, exist_ok=False)
    ensure(len(proposals) == len(notes), "new proposal drift")
    write_csv(folder/"new-review.csv",
              ["id", "pair", "name", "line", "before", "original", "old", "draft", "after"], proposals)
    write_json(folder/"summary.json", stats)
    lines(folder/"scope.jsonl", records)
    print(dumps(stats))

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--audit-scope":
        audit(Path(sys.argv[2]))
    elif len(sys.argv) == 2:
        main(Path(sys.argv[1]))
    elif len(sys.argv) == 4:
        main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    else:
        raise SystemExit("OUT [EDITED_GROUPS.csv simulation|reviewed]")
