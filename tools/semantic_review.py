"""Frozen 13.8 study. Never turn a catalog entry into an approval."""
from collections import Counter
from itertools import groupby
from pathlib import Path
import sys

from semantic_check import index
from semantic import PINS, V1, compiled, dumps, ensure, hashfile, lines, read_json, read_lines
from dol_i18n import review
from dol_i18n.common import safe_cell, write_csv
from dol_i18n.focus import boundaries
from dol_i18n.pipeline import checked
from dol_i18n.validation import PassageChecks

RUN = "8fad54c7c85cd0a067df672c3a92058dd35c8299ef5cd9475ce6eee962708958"
FILES = {"catalog.jsonl": "f68596db70f962e42da8efd219950748f7bd6acdf52508bfa9827f0450e28361",
         "audit.jsonl": "ea9c6736bf954f92b75951f963ec59d549819b3af7319d726534d09c05ec846b",
         V1+".receipts.jsonl": "3244cf8bd90837afe22f9515836bf7dd0de003294825df2c709e737aec72d86e"}
RISK = {"condition", "actor_signal", "state_signal", "widget_changed"}


def route(row, value, reason, guarded, errors):
    ensure(row["candidates"] == [value] and not review.HARD.intersection(row["issues"]),
           "missing, changed or ambiguous candidate")
    if row["decision"] == "auto":
        ensure(row["translation"] == value and not errors and not guarded, "unsafe baseline")
        return "existing_auto"
    ensure(row["decision"] == "review" and not row["translation"], "unexpected decision")
    if errors or guarded:
        return "hold"
    return "sensitive" if reason in RISK else "context"


def collect(pair, frozen):
    for file, digest in FILES.items():
        ensure(hashfile(frozen/file) == digest, file)
    cfg = read_json(pair)
    base = pair.parent/cfg["output"]
    folder = base/"runs"/RUN[:20]
    ensure(read_json(base/"current.json")["run"] == RUN, "active batch changed")
    checked(folder, RUN, required=["rows.jsonl", "units.jsonl", "refs.jsonl"])
    inputs = read_json(folder/"manifest.json")["state"]["inputs"]
    for name, key in [("new_host", V1), ("mod", "old")]:
        ensure(inputs[name] == hashfile(pair.parent/cfg[name]) == PINS[key], name)
    host = compiled(pair.parent/cfg["new_host"])
    receipts = index(frozen/(V1+".receipts.jsonl"))
    strata = index(frozen/"audit.jsonl")
    panel = {uid: m for uid, m in index(frozen/"catalog.jsonl").items()
             if strata[uid]["cohort"] in ("stable", "mixed", "moved")
             and receipts[uid]["status"] in ("reject", "skip")}
    keys = {(m["name"], m["source"]): uid for uid, m in panel.items()}
    ensure(len(keys) == len(panel) == 558, "panel collision")
    rows = [r for r in read_lines(folder/"rows.jsonl")
            if r["kind"] == "passage" and (r["name"], r["original"]) in keys]
    ensure(len(rows) == len({(r["name"], r["original"]) for r in rows}) == len(panel), "binding")
    refs = {ref for r in rows for ref in r["refs"]}
    history = {r["id"]: r for r in read_lines(folder/"refs.jsonl") if r["id"] in refs}
    units = list(read_lines(folder/"units.jsonl"))
    checks = PassageChecks.from_units(units)
    guarded = boundaries(rows, units)
    cards = []
    for row in rows:
        name, f = row["name"], row["original"]
        uid = keys[name, f]
        m, receipt = panel[uid], receipts[uid]
        body = host.passages[name]
        ensure(body.count(f) == 1 and len(body[:body.index(f)].encode("utf-16-le")) == 2*row["pos"],
               "host drift")
        ref, = row["refs"]
        ensure(history[ref]["new_id"] == row["id"] and history[ref]["translation"] == m["translation"],
               "source drift")
        reason = receipt.get("scopeCheck", receipt["reason"])
        errors = checks.explicit(row, m["translation"])
        boundary = guarded.get(row["id"], "")
        queue = route(row, m["translation"], reason, boundary, errors)
        cards.append(dict(id=row["id"], message=uid, queue=queue, reason=reason,
                          widget=m["scope"].get("widget", ""), boundary=boundary,
                          errors=",".join(errors)))
    return rows, cards, checks


def worksheet(rows, cards, out):
    origin = {r["id"]: r for r in rows}
    items = []
    for c in cards:
        if c["queue"] == "existing_auto":
            continue
        item = next(review.template(RUN, [origin[c["id"]]], (), ()))
        items.append(dict(item, **c))
    def group(x):
        return x["path"], x["name"], x["widget"], x["queue"], x["reason"]
    def switches(seq):
        return sum(1 for _ in groupby(seq, group))
    active = [x for x in items if x["queue"] != "hold"]
    ordered = sorted(active, key=lambda x: (*group(x), x["line"]))
    out.mkdir()
    lines(out/"audit.jsonl", cards)
    # Diagnostic holds deliberately lack an importable action column.
    extra = ("queue", "reason", "widget", "message", "boundary", "errors")
    for name, records, fields in [
        ("review.csv", ordered, extra+review.FIELDS),
        ("hold.csv", [x for x in items if x["queue"] == "hold"],
         extra+("path", "name", "line", "original", "candidates", "before_context", "after_context"))]:
        write_csv(out/name, fields, ([safe_cell(str(x[k])) for k in fields] for x in records))
    stats = dict(queues=dict(Counter(c["queue"] for c in cards)), reasons=dict(Counter(
        x["reason"] for x in ordered)), source_runs=switches(active), grouped_runs=switches(ordered),
        distinct_sources=len({x["original"] for x in ordered}),
        draft_characters=sum(len(x["candidates"]) for x in ordered))
    print(dumps(stats))


if __name__ == "__main__":
    rows, cards, _ = collect(Path(sys.argv[1]), Path(sys.argv[2]))
    worksheet(rows, cards, Path(sys.argv[3]))
