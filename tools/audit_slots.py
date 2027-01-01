"""Offline triage only. No translation decisions or changes to build inputs."""
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path
from itertools import zip_longest
import re
import sys

from audit_gaps import community, compiled, hashfile, inspect_mod, locate, read_json, ensure, dumps
from dol_i18n.common import read_lines, OUTPUT, STORY
from dol_i18n.pipeline import checked
from dol_i18n.macros import MACRO, MacroContext, _VALUE, _CHOICE, display_spans
from dol_i18n.sources import astrals, codepoint, offset16
from dol_i18n.validation import check_span
from dol_i18n.widget_display import inventory
from dol_i18n.prefix_migration import _PROSE, _CHINESE

RANDOM = re.compile(r"\b(?:either|random|pluck|randomMany|pluckMany)\s*\(")


def plain(x, y):
    return bool(_PROSE.fullmatch(x) and _CHINESE.fullmatch(y) and
                re.search("[a-zA-Z]", x) and re.search("[\u3400-\u9fff]", y) and
                not re.search(r"\?[a-zA-Z_]|''", x) and not re.search(r"\?[a-zA-Z_]|''", y))


def slots(text, name, output):
    spans = []
    for m in MACRO.finditer(text):
        for l, h in display_spans(m[1], passage=name, output=output):
            spans.append((m.start(1)+l, m.start(1)+h))
    return spans


def changes(left, right, name, output):
    """Compare complete macro envelopes, including delimiters and non-display slots."""
    a, b = slots(left, name, output), slots(right, name, output)
    if not a or len(a) != len(b):
        return
    x = y = 0
    delta = []
    for (l, h), (i, j) in zip(a, b):
        if left[x:l] != right[y:i]:
            return
        if left[l:h] != right[i:j]:
            delta.append((l, h, left[l:h], right[i:j]))
        x, y = h, j
    if left[x:] == right[y:] and delta:
        return delta


def subject(m, l, h):
    code = [m.body[s+2:e-2].strip() for s, e in zip(m.starts[l:h], m.ends[l:h])]
    for c in code:
        if RANDOM.search(_VALUE.sub("", c)):
            hit = re.fullmatch(r"(?:print|=|-)\s*(.*)", c, re.S)
            if hit and _CHOICE.fullmatch(hit[1]):
                return "either" if re.match(r"(?:[$_]\w+\s*\+\s*)?either", hit[1]) else "array"
            return "random_other"
    if any("[[" in c for c in code):
        return "wiki_arg"
    if any(_VALUE.search(c) for c in code):
        return "quoted_arg"
    return "other_macro" if code else "outside"


def triage(a, b, old, now, reference):
    left, right = inventory(a), inventory(b)
    old_rows = defaultdict(list)
    for (kind, n, pos, f), (t, *_) in old.items():
        old_rows[kind, n, f].append((pos, t))
    reserved = Counter((k, n, f) for k, n, _, f in now)
    prev = None
    for key in sorted(reference.keys()-now.keys()):
        k, n, pos, f = key
        if k != "passage":
            yield key, "js", "separate", None
            continue
        if n != prev:
            prev = n
            body = b.passages[n]
            extra = astrals(body)
            m = MacroContext(body, n)
            blocks, opaque = right[1].get(n, ({}, []))
            names = list(blocks)
            starts = [v[0] for v in blocks.values()]
            old_extra = astrals(a.passages.get(n, ""))
        s = codepoint(extra, pos)
        e = s+len(f)
        l, h = bisect_right(m.ends, s), bisect_right(m.starts, e-1)
        cat = subject(m, l, h)
        if cat in ("outside", "other_macro"):
            yield key, cat, "separate", None
            continue
        hits = old_rows[k, n, f]
        if not hits:
            yield key, cat, "no_old", None
            continue
        options = {v for _, v in hits}
        if len(options) != 1:
            yield key, cat, "ambiguous", None
            continue
        v = next(iter(options))
        i, j = min(s, m.starts[l]), max(e, m.ends[h-1])
        x, y = body[i:j], body[i:s]+v+body[e:j]
        delta = changes(x, y, n, l+1 == h and l in m.outputs)
        if errors := check_span(m, s, f, v)[0]:
            status = "guard_" + ("macro" if "macro" in errors else "other")
        elif not delta:
            status = "mixed_or_outside"
        elif not all(s <= i+lo and i+hi <= e and plain(src, dst) for lo, hi, src, dst in delta):
            status = "complex"
        else:
            status = "literal"
            # Link label alone, explicit static destination, no setters.
            if cat == "wiki_arg" and re.fullmatch(
                    r"<<link \[\[[^|\[\]<>]+\|[\w ':-]+\]\]>><</link>>", f) and len(delta) == 1:
                status = "direct_link"
            idx = bisect_right(starts, s)-1
            if idx >= 0:
                w = names[idx]
                start, end, block, _ = blocks[w]
                other = left[1].get(n, ({}, []))[0].get(w)
                if (other and left[0][w] == right[0][w] == 1 and block == other[2] and
                        start <= i and j <= end and (i, j) in opaque and
                        MACRO.fullmatch(x) and MACRO.fullmatch(y) and
                        not reserved[k, n, f] and
                        (offset16(old_extra, other[0]+s-start), v) in hits):
                    status = "same_widget"
                    if cat in ("either", "array") and _CHOICE.fullmatch(
                            re.sub(r"^(?:print|=|-)\s*", "", x[2:-2].strip())):
                        status = "same_choice"
        yield key, cat, status, v


def linked(keys, root, ledger, old, *, include_js=False):
    """Count single row to single unresolved old record; reject duplicates."""
    refs, rows = {}, {}
    for ref, rec in zip_longest(read_lines(root/"refs.jsonl"), read_lines(ledger)):
        ensure(ref and rec, "ledger length")
        ensure(ref["id"] == rec["id"], "ledger drift")
        if (rec["status"] != "unresolved" or ref["source"] != "mod" or ref.get("reason")
                or ref.get("group") not in ((STORY, OUTPUT) if include_js else (STORY,))):
            continue
        group = ref["group"]
        kind = "passage" if group == STORY else "js"
        k = (kind, ref["name"], ref.get("old_host_pos", ref["pos"]), ref["original"])
        if old.get(k) == (ref["translation"], group, ref["index"]):
            refs[ref["id"]] = ref["filename"], ref["translation"], k[2]
    for row in read_lines(root/"rows.jsonl"):
        k = row["kind"], row["name"], row["pos"], row["original"]
        if k not in keys:
            continue
        ids = [i for i in row["refs"] if i in refs and refs[i][:2] == (row["path"].split("/")[-1], keys[k])]
        if (k not in rows and len(ids) == 1 and row["decision"] == "review"
                and row["origin"] == "primary" and row["host"] in ("exact", "trimmed")
                and keys[k] in row["candidates"]):
            rows[k] = ids[0]
        else:
            rows[k] = None
    uses = Counter(rows.values())
    return {k: refs[i][2] for k, i in rows.items() if i and uses[i] == 1}


def anchors(a, b, matched):
    """Unique complete call in both hosts. Still not a proof of caller context."""
    previous = None
    for key, old_pos in sorted(matched.items()):
        _, n, pos, f = key
        if n != previous:
            previous = n
            units = []
            for host in (a, b):
                body = host.passages[n]
                units.append((body, astrals(body), MacroContext(body, n)))
        envelopes = []
        for (body, extra, m), point in zip(units, (old_pos, pos)):
            start = codepoint(extra, point)
            end = start+len(f)
            lo = bisect_right(m.ends, start)
            hi = bisect_right(m.starts, end-1)
            if lo >= hi or not body.startswith(f, start):
                break
            i, j = min(start, m.starts[lo]), max(end, m.ends[hi-1])
            envelope = body[i:j]
            if body.find(envelope) != body.rfind(envelope):
                break
            envelopes.append((envelope, start-i))
        if len(envelopes) == 2 and envelopes[0] == envelopes[1]:
            yield key, envelopes[0][0]


def static_link(text, host, f, v):
    """One wiki link and no setter in the opening tag. Exclude dynamic destinations."""
    links = [m for m in MACRO.finditer(text) if "[[" in m[1]]
    if len(links) != 1:
        return False
    link = re.fullmatch(r"link \[\[([^|\[\]<>]+)\|([\w ':-]+)\]\]", links[0][1])
    if not link or not re.fullmatch(r"[A-Za-z0-9 ':-]+", link[2]):
        return False
    call = links[0][0]
    if text.count(f) != 1 or not call.count(link[1]) == 1:
        return False
    translated = text.replace(f, v, 1)
    # Require the changed bytes to be confined to this one label.
    left, right = links[0].start(1)+link.start(1), links[0].start(1)+link.end(1)
    if not translated.startswith(text[:left]) or not translated.endswith(text[right:]):
        return False
    if not plain(link[1], translated[left:len(translated)-len(text[right:])]):
        return False
    body, ambiguous = host.lookup("passage", link[2])
    return body is not None and not ambiguous


def report(a, b, old, now, ref, root, ledger):
    results = list(triage(a, b, old, now, ref))
    candidates = {k: v for k, c, s, v in results
                  if s in ("literal", "direct_link", "same_widget", "same_choice")}
    matched = linked(candidates, root, ledger, old)
    anchor = dict(anchors(a, b, matched))
    counts = defaultdict(Counter)
    for key, cat, status, v in results:
        counts[cat][status] += 1
        if key in candidates:
            counts[cat]["plain"] += 1
            counts[cat]["equal"] += int(v == ref[key])
        if key in anchor:
            counts[cat]["anchor"] += 1
            counts[cat]["anchor_equal"] += int(v == ref[key])
            if cat == "wiki_arg" and all(static_link(anchor[key], host, key[-1], v) for host in (a, b)):
                counts[cat]["static_target"] += 1
                counts[cat]["static_equal"] += int(v == ref[key])
                if status == "direct_link":
                    counts[cat]["empty_body"] += 1
                    counts[cat]["empty_equal"] += int(v == ref[key])
            if cat in ("array", "either"):
                hits = [m for m in MACRO.finditer(anchor[key]) if RANDOM.search(_VALUE.sub("", m[1]))]
                if len(hits) == 1 and MACRO.fullmatch(anchor[key]):
                    counts[cat]["single_call"] += 1
                    counts[cat]["single_equal"] += int(v == ref[key])
        if key in matched:
            counts[cat][status+"_linked"] += 1
            counts[cat][status+"_linked_equal"] += int(v == ref[key])
    ensure(len(results) == len(ref.keys()-now.keys()), "incomplete partition")
    print(dumps(dict(counts)))


if __name__ == "__main__":
    pair, receipt, ref = map(Path, sys.argv[1:])
    cfg = read_json(pair)
    result = read_json(receipt)["result"]
    meta = result["incremental"]
    state = read_json(Path(result["folder"])/"manifest.json")["state"]
    paths = {k: pair.parent/cfg[k] for k in ("old_host", "new_host", "mod")}
    for k, path in paths.items():
        ensure(hashfile(path) == state["inputs"][k], k)
    package = Path(meta["package"])
    ensure(hashfile(package) == meta["sha256"], "package changed")
    a, b = (compiled(paths[k]) for k in ("old_host", "new_host"))
    old = locate(inspect_mod(paths["mod"])[1], a, legacy=True)
    now = locate(inspect_mod(package)[1], b, legacy=False)
    reference, excluded = community(ref, b)
    print(dumps(dict(reference=hashfile(ref), package=meta["sha256"], excluded=excluded,
                     total=len(reference), missing=len(reference.keys()-now.keys()))))
    root = Path(result["folder"])
    checked(root, result["run"], ["refs.jsonl", "rows.jsonl"])
    report(a, b, old, now, reference, root, Path(result["build"]["directory"])/"ledger.jsonl")
