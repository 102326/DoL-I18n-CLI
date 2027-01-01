"""Read-only follow-up to audit_gaps. Emit row IDs, never review decisions."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

from audit_slots import (compiled, inspect_mod, locate, ensure, checked, hashfile, read_json, read_lines,
                         dumps, community, triage, linked, plain, check_span, codepoint)
from audit_mixed import Unit, inventory, classify, tokens
from dol_i18n.mixed_migration import trace, tier
from dol_i18n.validation import check_script
from dol_i18n.sources import astrals, offset16

_FIELD = re.compile(r'(title|desc|hint): "([^"\\\r\n]+)",?')
_OBJECT = re.compile(r'^\t(?:"([^"\\\n]+)"|(\w+)): \{\n(?:\t\t[^\n]*\n)+\t\},?$', re.M)


def feats(host):
    """Screen only simple, one-level literals in the observed compiled layout."""
    body, _ = host.lookup("js", "feats.js")
    if not body or body.count("setup.feats = {\n") != 1:
        return {}
    start = body.index("setup.feats = {\n")
    end = body.find("\n};", start)
    if end == -1:
        return {}
    result = {}
    extra = astrals(body)
    for m in _OBJECT.finditer(body, start, end):
        key = m[1] or m[2]
        for line in re.finditer(r"^\t\t(.+)$", m[0], re.M):
            field = _FIELD.fullmatch(line[1])
            if field:
                point = offset16(extra, m.start()+line.start(1))
                result[point, line[1]] = (key, m[0], field[1])
    return result


def feat_field(before, after, hist, pos, f, t):
    if len(hist) != 1:
        return
    item = after.get((pos, f))
    other = before.get((next(iter(hist)), f))
    value = _FIELD.fullmatch(t)
    if (item and item == other and value and value[1] == item[2]
            and f.endswith(",") == t.endswith(",") and not trace(f) and not trace(t)
            and re.search(r"[\u3400-\u9fff]", t)):
        return item[2]


def change_window(old, new):
    """First to last changed line, relative to this unit. Interior may include unchanged lines."""
    if old == new:
        return "局部单元相同"
    a, b = old.split("\n"), new.split("\n")
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    x, y = len(a), len(b)
    while min(x, y) > i and a[x-1] == b[y-1]:
        x -= 1
        y -= 1

    def side(lines, end):
        if end == i:
            return "空"
        return f"{i+1}–{end} " + lines[i].strip()[:100]

    return f"旧 {side(a, x)} → 新 {side(b, y)}"


def review_indexes(records, out, run, windows):
    """Share diff navigation only. Never infer decisions across IDs."""
    groups = defaultdict(list)
    fields = defaultdict(list)
    for (_, name, pos, _), r in records.items():
        if "scope_pair" in r:
            groups[name, *r["scope_pair"]].append((pos, r))
        if "literal_field" in r:
            fields[name, r["literal_field"]].append(r["id"])

    def ids(items):
        return [r["id"] for _, r in sorted(items)]

    def index():
        for (name, old, new), items in groups.items():
            spans = defaultdict(list)
            for pos, r in sorted(items):
                spans[r["preceding_marks"]].append((pos, r))
            yield dict(type="context", run=run, window=windows[name, old, new], name=name, old_start_cp=old, new_start_cp=new,
                       spans=[ids(chunk) for chunk in spans.values()])
        for (name, field), items in fields.items():
            yield dict(type="field", name=name, field=field, ids=items)

    with out.open("x", encoding="utf8") as h:
        for item in index():
            print(dumps(item), file=h)


def literal_field(f, t):
    pattern = r'([a-zA-Z_]\w*): "([^"\\\r\n]+)"(,?)'
    a, b = re.fullmatch(pattern, f), re.fullmatch(pattern, t)
    if (a and b and a[1] == b[1] and a[3] == b[3] and not trace(f) and not trace(t)
            and re.search(r"[\u3400-\u9fff]", b[2])):
        return a[1]


def assess(pair, receipt, ref, gaps, out, index_out=None):
    result = read_json(receipt)["result"]
    meta, root = result["incremental"], Path(result["folder"])
    summary = read_json(gaps/"summary.json")
    ensure(summary["run"] == result["run"] == meta["run"], "run")
    checked(root, result["run"], ["refs.jsonl", "rows.jsonl"])
    state = read_json(root/"manifest.json")["state"]
    cfg = read_json(pair)
    paths = {k: pair.parent/cfg[k] for k in ("old_host", "new_host", "mod")}
    for k, path in paths.items():
        ensure(hashfile(path) == state["inputs"][k], k)
    pkg = Path(meta["package"])
    ensure(hashfile(pkg) == meta["sha256"] == summary["package"], "trial")
    ensure(hashfile(ref) == summary["reference"], "reference")
    a, b = (compiled(paths[k]) for k in ("old_host", "new_host"))
    old = locate(inspect_mod(paths["mod"])[1], a, legacy=True)
    now = locate(inspect_mod(pkg)[1], b, legacy=False)
    rows = {r["id"]: r for r in read_lines(gaps/"positions.jsonl")}
    missing = {}
    for row in read_lines(root/"rows.jsonl"):
        if row["id"] in rows:
            k = row["kind"], row["name"], row["pos"], row["original"]
            missing[k] = rows[row["id"]]
    ensure(len(missing) == len(rows) == summary["denominator"]-summary["common"], "IDs")
    by = defaultdict(dict)
    for (kind, n, p, f), (t, *_) in old.items():
        by[kind, n, f][p] = t
    candidates = {}
    for k in missing:
        kind, n, _, f = k
        options = set(by[kind, n, f].values())
        if len(options) == 1:
            candidates[k] = next(iter(options))
    anchors = linked(candidates, root, Path(result["build"]["directory"])/"ledger.jsonl", old, include_js=True)
    li, ri = inventory(a)[1], inventory(b)[1]
    old_feats, new_feats = feats(a), feats(b)
    prev = None
    records = {}
    windows = {}
    for k, cat, slot, _ in triage(a, b, old, now, missing):
        kind, n, pos, f = k
        r = missing[k]
        hist = by[kind, n, f]
        t = candidates.get(k)
        rec = records[k] = dict(id=r["id"], source=r["group"], slot=slot, kind=cat,
                                ambiguous="ambiguous" in r["issues"], linked=k in anchors,
                                context=r["only_context"], neighbors=r["neighbors"])
        if not hist:
            rec["route"] = r["group"]
            rec["plain"] = cat == "outside" and not trace(f) and "possible_nontext" not in r["issues"]
            rec["assist"] = bool(rec["plain"] and r["group"] not in ("other_target", "literal_no_entry")
                                 and r["issues"] == ["added", "untranslated"] and len(f.split()) >= 3
                                 and re.fullmatch("[A-Za-z ’'“”.,?!-]+", f))
            continue
        if t is None:
            rec["route"] = "alternatives"
            continue
        anchored = rec["linked"] and rec["context"] and rec["neighbors"]
        if kind == "js":
            rec["route"] = "js_changed" if check_script(n, pos, f, t) else "js_literal"
            if index_out and anchored and rec["route"] == "js_literal":
                field = literal_field(f, t)
                if field:
                    rec["literal_field"] = field
            if n == "feats.js" and rec["route"] == "js_literal" and rec["context"] and rec["neighbors"]:
                rec["feat"] = feat_field(old_feats, new_feats, hist, pos, f, t)
            continue
        if prev != n:
            left, right = Unit(a, n, li), Unit(b, n, ri)
            prev = n
        i = codepoint(right.extra, pos)
        rec["same_location"] = pos in hist and left.body == right.body
        rec["control"] = classify(f, t)
        rec["aligned"] = trace(f) == trace(t)
        rec["guard"] = not check_span(right.macros, i, f, t)[0]
        rec["simple"] = plain(f, t)
        if cat not in ("outside", "other_macro"):
            rec["route"] = "slot" if slot in ("literal", "direct_link", "same_widget", "same_choice") else "parameter"
        elif not rec["guard"] or not rec["aligned"]:
            rec["route"] = "actor" if rec["control"] == "person_delta" else "code"
        else:
            rec["route"] = "plain" if rec["simple"] else "prose"
        if rec["route"] not in ("plain", "prose", "slot"):
            continue
        # Explicitly distinguish whole unchanged units from similar nearby lines.
        j = anchors.get(k, next(iter(hist)) if len(hist) == 1 else pos if pos in hist else None)
        if j is None:
            continue
        x, y = left.at(j, f), right.at(pos, f)
        if not x or not y:
            continue
        old_block, u = x
        block, v = y
        rec["same_block"] = x == y
        rec["prefix"] = old_block[:u] == block[:v]
        rec["full_line"] = not (block[block.rfind("\n", 0, v)+1:v].strip()
                                or block[v+len(f):].split("\n", 1)[0].strip())
        marks = trace(block[:v])
        rec["prefix_trace"] = trace(old_block[:u]) == marks
        rec["eligible"] = rec["simple"] or bool(tier(block, v, f, t))
        if (index_out and anchored and rec["route"] in ("plain", "prose")
                and rec["prefix_trace"] and rec["full_line"] and rec["eligible"]):
            rec["scope_pair"] = [codepoint(left.extra, j)-u, i-v]
            rec["preceding_marks"] = len(marks)
            pair_key = (n, *rec["scope_pair"])
            if pair_key not in windows:
                windows[pair_key] = change_window(old_block, block)
    reference, _ = community(ref, b)
    ensure(records.keys() == missing.keys() == reference.keys()-now.keys(), "partition")
    counts = defaultdict(Counter)
    with out.open("x", encoding="utf8") as h:
        for k, rec in records.items():
            if k in candidates:
                rec["equal"] = candidates[k] == reference[k]
                rec["different_tokens"] = tokens(candidates[k]) != tokens(reference[k])
            counts[rec["route"]].update(n=1, same=int(rec.get("equal", False)))
            print(dumps(rec), file=h)
    if index_out:
        review_indexes(records, index_out, result["run"], windows)
    print(dumps(dict(counts)))


if __name__ == "__main__":
    assess(*(Path(p) for p in sys.argv[1:]))
