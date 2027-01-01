"""V0.6 read-only census of the frozen V0.5 batch. No decisions or package writes."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

from semantic import PINS, V0, V1, MACRO, compiled, ensure, hashfile, lines, read_json, read_lines, trace
from semantic_review import RUN
from audit_gaps import containing, frame
from dol_i18n import focus, review
from dol_i18n.common import dumps, write_json
from dol_i18n.pipeline import checked
from dol_i18n.validation import PassageChecks

# Conservative cues, never a permanent non-translatable decision.
CONTROL = re.compile(r"""(?:if|elseif|switch|case)\s+[^<>\n]+|else|/(?:if|switch|widget)|widget\s+['"]\w+['"]""")
KEY = re.compile(r"""(?:\$location|\$nextPassage|\$leftaction|\$rightaction|\$enemytype|\$position|\$phase)\s+(?:to|=)\s+["'][\w .-]+["']""")
PROP = re.compile(r"""(?:name|nameCap|name_cap|singular|plural|type|index|category|pattern_name|recipe_name|id|key)\s*:""")
UI = re.compile(r"""\b(?:alert|confirm|prompt)\s*\(|\.(?:innerText|textContent|innerHTML)\s*=|^(?:description|title|label|tooltip)\s*:""")
DRAFT = re.compile(r"""[A-Za-z][A-Za-z ,.!?:;'"’“”…()—-]*""")
SUSPICIOUS = re.compile(r"""(?:^|\s)(?:function|return|const|let|var|setup|undefined)\b|[{}=]|=>|\.\w+\(""")
ACCEPTED = "13462b6b55dd4dc37f6fbd094c8f8e63255d852bda65a60db9000d3ba6d28128"


def code_hint(text):
    """Only complete macro sequences. One unsupported member vetoes the whole hint."""
    parts = list(MACRO.finditer(text))
    if not parts or MACRO.sub("", text).strip():
        return None
    kinds = set()
    for m in parts:
        body = m[1].strip()
        if CONTROL.fullmatch(body) and not re.search(r"\(|\x60|\[\[", body):
            kinds.add("control")
        elif body.startswith("set ") and KEY.fullmatch(body[4:]):
            kinds.add("state_key")
        elif re.fullmatch(r"(?:set|unset)\s+[$_]\w+(?:\.\w+)*[\w.$\[\]\s=><!+*/-]*", body):
            kinds.add("assignment")
        else:
            return None
    return "state_key" if "state_key" in kinds else "control" if "control" in kinds else "assignment"


def classify(row, bucket, visible, role, errors, fingerprint, source, visible_before):
    f = row["original"]
    if row["candidates"]:
        if len(row["candidates"]) != 1 or row["state"] == "ambiguous" or review.HARD.intersection(row["issues"]):
            return "old_conflict"
        if errors:
            return "old_repair"
        if role == "hold":
            return "old_boundary"
        if role == "confirm":
            return "old_confirm"
        if (bucket == "visible" and row["issues"] == ["context_changed"] and
                len(row["refs"]) == 1 and not trace(f) and not trace(row["candidates"][0])
                and DRAFT.fullmatch(f) and not SUSPICIOUS.search(f)
                and re.search("[一-鿿]", row["candidates"][0]) and role not in ("sensitive", "context")):
            return "old_plain"
        return "old_review"
    if bucket == "blocked":
        return "unknown"
    if row["kind"] == "js":
        if PROP.match(f):
            return "data_key_review"
        if re.fullmatch(r"""return\s+["'][^"'\n]+["'];?""", f):
            return "js_return_review"
        if UI.search(f):
            return "js_output_review"
        return "js_unknown"
    if fingerprint:
        return "code_rule"
    if bucket not in ("script", "visible") and not row.get("guard"):
        kind = code_hint(f)
        if kind:
            return kind
    if bucket == "visible" and not SUSPICIOUS.search(visible):
        if source == "old_translation":
            return "old_lookup"
        if source == "old_source":
            return "old_unbound"
        if source != "absent" or visible_before or row["state"] != "added":
            return "rewrite_review"
        if (row["origin"] == "primary" and DRAFT.fullmatch(f) and not trace(f)
                and len(re.findall("[A-Za-z]+", f)) >= 3 and not row["refs"]):
            return "new_plain"
        return "new_mixed"
    if re.search(r"""["'\x60][A-Za-z][^"'\x60\n]*\s+[A-Za-z]""", f):
        return "literal_review"
    return "unknown"


def collect(pair, work, out):
    cfg = read_json(pair)
    root = pair.parent/cfg["output"]/"runs"/RUN[:20]
    meta = read_json(work/"flow.json")
    ensure(meta["run"] == RUN and hashfile(work/"receipts.jsonl") == meta["receipts"], "V0.5 flow")
    approved = work/"accepted.csv"
    ensure(hashfile(approved) == ACCEPTED, "approval batch")
    paths = {k: pair.parent/cfg[k] for k in ("old_host", "new_host", "mod")}
    for k, pin in (("old_host", V0), ("new_host", V1), ("mod", "old")):
        ensure(hashfile(paths[k]) == PINS[pin], k)
    checked(root, RUN, ["rows.jsonl", "units.jsonl", "ledger.jsonl", "old.jsonl", "refs.jsonl"])
    units = list(read_lines(root/"units.jsonl"))
    checks = PassageChecks.from_units(units)
    rows = [r for r in read_lines(root/"rows.jsonl") if r["decision"] == "review"]
    review.apply(RUN, rows, [], approved, checks)
    rows = [r for r in rows if r["decision"] == "review"]
    ids = {r["id"] for r in rows}
    ensure(len(ids) == len(rows) == 193692, "pending count")
    trial = read_json(work/"trial/verified.json")
    ensure(trial["stats"]["pending"] == len(rows) and trial["profile"] == "trial", "receipt")
    attached, orphan = {}, set()
    for item in read_lines(root/"ledger.jsonl"):
        if item["status"] == "unresolved":
            if not item["destination"]:
                orphan.add(item["id"])
            elif item["destination"] in ids:
                attached[item["id"]] = item["destination"]
    links = defaultdict(set)
    for r in rows:
        for ref in r["refs"]:
            links[ref].add(r["id"])
    ensure(len(attached)+len(orphan) == trial["stats"]["unexplained"] and
           all(links[k] == {v} for k, v in attached.items()) and
           all(ref in attached or ref in orphan for ref in links), "ledger mismatch")
    # Connect all co-referenced positions. Each component needs a choice per position.
    parent = {}
    def root_id(i):
        while i in parent and parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for ref_id in sorted(orphan):
        group = sorted(links.get(ref_id, ()))
        if group:
            first = root_id(group[0])
            for target in group:
                parent[root_id(target)] = first
    print("ledger", len(attached), len(orphan), flush=True)
    roles = {c["target"]:c["binding"] for c in read_lines(work/"receipts.jsonl") if "target" in c}
    guards = focus.boundaries(rows, units)
    buckets, visible = focus.display_rows(rows, units, guards)
    old = compiled(paths["old_host"])
    texts, skeletons = set(), set()
    for r in read_lines(root/"old.jsonl"):
        texts.add(r["original"])
        skeletons.add(frame(r["original"]))
    previous = defaultdict(set)
    legacy = []
    all_targets = {r["original"] for r in read_lines(root/"rows.jsonl")}
    for ref in read_lines(root/"refs.jsonl"):
        f, t = ref["original"], ref["translation"]
        if f != t and re.search("[一-鿿]", t):
            previous[f].add(t)
        if ref["id"] in orphan:
            legacy.append({"id":ref["id"], "targets":sorted(links.get(ref["id"], ())), "same_source_in_target": f in all_targets})
    ensure(len(legacy) == len(orphan), "legacy")
    needs = {r["original"] for r in rows if not r["candidates"]} - texts
    fragments = {v for v in visible.values() if len(v) >= 8}
    bodies = list(old.passages.values())+[s for v in old.scripts.values() for _, s in v]
    literals = containing(needs | fragments, bodies)
    print("visible",len(visible),"host probes",len(needs),flush=True)
    records = []
    for row in rows:
        uid, f = row["id"], row["original"]
        bucket = buckets.get(uid, "visible")
        row["guard"] = guards.get(uid)
        errors = checks.explicit(row, row["candidates"][0]) if len(row["candidates"]) == 1 else []
        fp = (not row["candidates"] and not row["guard"] and review.code_fingerprint(row, checks))
        source = ("old_translation" if f in previous else "old_source" if f in texts else
                  "substring" if f in literals else "absent" if f in needs else "unchecked")
        kind = classify(row, bucket, visible.get(uid, ""), roles.get(uid), errors,
                        fp, source, frame(f) in skeletons or visible.get(uid) in literals)
        records.append(dict(id=uid, category=kind, bucket=bucket, source=source,
                            cluster=root_id(uid) if uid in parent else None, errors=errors, old_options=len(previous.get(f, ())), role=roles.get(uid)))
    ensure(hashfile(approved) == ACCEPTED, "approvals changed")
    out.mkdir()
    lines(out/"pending.jsonl", records)
    lines(out/"legacy.jsonl", legacy)
    counts = Counter(r["category"] for r in records)
    summary = dict(run=RUN, approved=ACCEPTED, total=len(records), attached=len(attached), orphan=len(orphan),
                   clusters=len({root_id(i) for i in parent}), linked_targets=len(parent),
                   ambiguous_refs=sum(bool(r["targets"]) for r in legacy),
                   legacy_same=sum(r["same_source_in_target"] for r in legacy),
                   pending=hashfile(out/"pending.jsonl"), counts=dict(counts))
    write_json(out/"census.json",summary)
    print(dumps(summary))


if __name__ == "__main__":
    collect(*(Path(x) for x in sys.argv[1:]))
