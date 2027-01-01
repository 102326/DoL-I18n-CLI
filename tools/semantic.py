"""V0.1 pinned offline experiment. No runtime, user decisions or AI."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena.build import catalog, edits, JOURNAL, TEXT, TEA
from audit_gaps import community
from dol_i18n.common import STORY, OUTPUT, dumps, hashfile, read_json, read_lines, sha, utf16
from dol_i18n.dictionary import inspect_mod
from dol_i18n.labels import TEXT_TAG
from dol_i18n.macros import MACRO
from dol_i18n.migration import ensure, groups, locate, render
from dol_i18n.mixed_migration import trace
from dol_i18n.pack import copy_zip, make_boot
from dol_i18n.sources import compiled
from dol_i18n.validation import check, TAG
from dol_i18n.widget_index import definitions

V0, V1, V2 = "0.5.12.13", "0.5.13.8", "0.5.14.8"
PINS = {
    V0: "9ecc02d91e481054bed564a4fe1975dd5c2e38edc051e9fac350ae5bebe282a5",
    V1: "f6659c9a6f93c252199d7e5793808d780a96ca62cec506031baa87ff1f17b9ec",
    V2: "9ec0fd7c0c27ccb5964005b6aa7e0479cb7cea25d4283db92495090dac40abf2",
    "old": "af3950ec751442dbf6af5dac42ae3cee0fea67fc1944a836ffc8c3a8e5407be3",
    "reference": "d5aeffd2a2c588da053ba739a9d46376f505d9f71f8b0c66143b572c12a04746",
    "food": "1a01a4ee1c278d576694412fb8f5eb068ab6057afa0301084cbdbeed05695c07",
}
LIMITS = dict(stable=250, moved=600, mixed=350, changed=180, control=180,
              lost_his=150, lost_he=150, lost_He=100, duplicate=100)
CALL = re.compile(r"<<(?:he|his|He|His|him|Him|person|persons)>>")
RISK = re.compile(r"""[<>{}\[\]$\\_\x60@|&~=]|''|//|\?\w|/\*|\*/|/%|%/|\r|\n""")
OPEN = re.compile(r'<!--|/\*|/%|"""|\{\{\{|\[\[|<<|</?[A-Za-z]')
CLOSE = {"<!--": "-->", "/*": "*/", "/%": "%/", '"""': '"""', "{{{": "}}}", "[[": "]]"}
BLOCK = set("script style nowiki html textarea pre code silently capture timed repeat defer done link "
            "button replace append prepend for linkappend linkreplace linkprepend addinlineevent "
            "type do event listbox".split())


def strip(text):
    return TEXT_TAG.sub("", CALL.sub("", text))


def shape(text):
    return not RISK.search(strip(text)) and all(CALL.fullmatch(t) or TEXT_TAG.fullmatch(t)
                                                for t in trace(text))


def message(name, file, source, target, role="line"):
    # Deliberately independent of source coordinates, version and translated bytes.
    uid = sha(dumps(["v0.1", name, role, source]))[:24]
    return dict(id=uid, name=name, file=file, role=role, source=source,
                translation=target, tokens=trace(source))


def candidates(host, name):
    body = host.passages.get(name, "")
    if name in host.untagged:
        return [("", 0, body)]
    if name in host.widgets:
        return [(w, v[0], v[2]) for w, v in definitions(body)[0].items()]
    return []


CONDITION = re.compile(r"<<(?:if|elseif|case|switch|personselect|personSelect|set \$pronoun)\s+[^\n]+?>>")


def guard_line(body, i):
    previous = body[:i].rstrip().split("\n")[-1].strip()
    return previous if CONDITION.fullmatch(previous) else ""


def select(before, after, old, payload):
    # Stratification uses only the two English hosts and the old translation.
    by = defaultdict(list)
    for (kind, name, pos, f), (t, group, i) in old.items():
        if kind == "passage" and name not in (TEA, TEXT, JOURNAL) and 25 <= len(f) <= 320:
            if shape(f) and re.search("[一-鿿]", t) and re.search("[A-Za-z]", strip(f)):
                by[name].append((pos, f, t, payload["typeB"][group][i]["fileName"]))
    buckets = defaultdict(dict)
    for name, items in by.items():
        a, b = before.passages[name], after.passages.get(name, "")
        if not b:
            continue
        lines = defaultdict(list)
        for line in b.splitlines():
            text = line.strip()
            if text and "<<" in text:
                lines[MACRO.sub("", text)].append(text)
        for pos, f, t, file in items:
            i = a.find(f)
            if i < 0 or not complete(a, i, f) or utf16(a[:i]) != pos:
                continue
            count = a.count(f)
            j = b.find(f)
            left, right = trace(f), trace(t)
            delta = Counter(left)-Counter(right)
            if count > 1:
                label = "duplicate"
            elif left != right:
                if sum(delta.values()) != 1 or Counter(right)-Counter(left):
                    continue
                label = "lost_"+next(iter(delta))[2:-2]
            elif not shape(t) or check(f, t):
                continue
            elif j < 0:
                variants = lines.get(MACRO.sub("", f), [])
                if len(variants) != 1 or trace(variants[0]) == left:
                    continue
                label = "changed"
            elif not complete(b, j, f) or b.count(f) != 1:
                continue
            elif guard_line(a, i) and guard_line(b, j) and guard_line(a, i) != guard_line(b, j):
                label = "control"
            elif left:
                label = "mixed"
            elif pos != utf16(b[:j]):
                label = "moved"
            elif a == b:
                label = "stable"
            else:
                continue
            if label in LIMITS:
                m = message(name, file, f, t)
                buckets[label][m["id"]] = (m, pos)
    for label, size in LIMITS.items():
        pool = buckets[label]
        print(label, len(pool), min(len(pool), size), flush=True)
        for uid in sorted(pool)[:size]:
            m, pos = pool[uid]
            yield m, dict(id=uid, cohort=label, baseline=pos)


def complete(body, i, f):
    return (not body[body.rfind("\n", 0, i)+1:i].strip()
            and not body[i+len(f):].split("\n", 1)[0].strip())


def locate_line(blocks, f):
    found = []
    for w, start, block in blocks:
        i = block.find(f)
        if i < 0:
            continue
        if block.find(f, i+1) >= 0 or found:
            return "multiple"
        found.append((w, start+i, block, i))
    return found[0] if found else "absent"


def opaque(block, i, f):
    # Do not allow lines inside multi-line macros, HTML attributes or callbacks.
    if not complete(block, i, f):
        return True
    at, stack = 0, []
    while marker := OPEN.search(block, at, i):
        if marker[0] in CLOSE:
            stop = CLOSE[marker[0]]
            end = block.find(stop, marker.end())
            if end < 0 or end+len(stop) > i:
                return True
            at = end+len(stop)
            continue
        macro = marker[0] == "<<"
        token = (MACRO if macro else TAG).match(block, marker.start())
        if not token or token.end() > i:
            return True
        at = token.end()
        head = (token[1] if macro else token[0][1:-1]).strip().lower()
        name = re.match(r"(/?)([a-z0-9_-]+)", head)
        if not name or name[2] not in BLOCK:
            continue
        key = (macro, name[2])
        if name[1]:
            if not stack or stack.pop() != key:
                return True
        elif not head.endswith("/") or macro:
            stack.append(key)
    return bool(stack)


def witness(blocks, f, line):
    hit = locate_line(blocks, f)
    if isinstance(hit, str):
        return dict(problem=hit)
    w, _, block, i = hit
    return dict(widget=w, opaque=line and opaque(block, i, f),
                before=sha(dumps(trace(block[:i]))), after=sha(dumps(trace(block[i+len(f):]))))


def decide(m, blocks, body, allowed):
    f, t = m["source"], m["translation"]
    if "problem" in m["scope"]:
        return "skip", m["scope"]["problem"]
    if m["role"] == "line":
        if trace(f) != m["tokens"] or trace(t) != m["tokens"]:
            return "reject", "markers"
        if not shape(f) or not shape(t) or check(f, t):
            return "reject", "display_guard"
    elif allowed.get(m["id"]) != m:
        return "reject", "unknown_outlet"
    original = m["scope"]
    hit = locate_line(blocks, f)
    if hit == "multiple":
        return "skip", "multiple"
    if hit == "absent":
        if any(MACRO.sub("", line.strip()) == MACRO.sub("", f) and trace(line.strip()) != trace(f)
               for line in body.splitlines()):
            return "reject", "changed_macro"
        return "skip", "anchor_missing"
    w, i, block, local = hit
    if original["widget"] != w:
        return "reject", "widget_changed"
    current = witness(blocks, f, m["role"] == "line")
    if current["opaque"] or original["opaque"]:
        return "reject", "opaque_scope"
    if original != current and m["role"] == "line":
        return "reject", "scope_trace"
    return "emit", utf16(body[:i])


def lines(path, rows):
    with path.open("x", encoding="utf8") as file:
        for item in rows:
            print(dumps(item), file=file)


def compile_catalog(messages, host, allowed, origin=None):
    origins = {}
    receipts, proposals, scopes = {}, defaultdict(list), {}
    for m in messages:
        n, f, uid = m["name"], m["source"], m["id"]
        ensure(uid not in receipts, "duplicate message id")
        if n not in scopes:
            scopes[n] = candidates(host, n)
        status, detail = decide(m, scopes[n], host.passages.get(n, ""), allowed)
        receipt = receipts[uid] = dict(id=uid, name=n, status=status)
        if origin is not None and (status, detail) == ("reject", "scope_trace"):
            from semantic_scope import classify
            if n not in origins:
                origins[n] = candidates(origin, n)
            ensure(witness(origins[n], f, True) == m["scope"], "original witness")
            a = locate_line(origins[n], f)
            b = locate_line(scopes[n], f)
            proof = classify(a[2:], b[2:], f)
            receipt["scopeCheck"] = proof
            if proof == "sibling_only":
                status = receipt["status"] = "emit"
                detail = utf16(host.passages[n][:b[1]])
        if status == "emit":
            receipt["pos"] = detail
            proposals[n].append((uid, dict(pN=n, fileName=m["file"], f=f,
                                           t=m["translation"], pos=detail)))
        else:
            receipt["reason"] = detail
    packed = []
    for name, items in proposals.items():
        body = host.passages[name]
        entries = [(x["pos"], x["f"], x["t"]) for uid, x in items]
        conflict = any(p+utf16(f) > q for (p, f, _), (q, _, _) in zip(sorted(entries), sorted(entries)[1:]))
        if not conflict:
            result = render(body, entries)
            # Only the trusted, fixed arena expressions may change execution markers.
            privileged = [(x["pos"], x["f"], x["t"]) for uid, x in items if uid in allowed]
            conflict = trace(result) != trace(render(body, privileged))
        if conflict:
            for uid, _ in items:
                receipts[uid] = dict(id=uid, name=name, status="skip", reason="target_conflict")
        else:
            packed.extend(x for _, x in items)
    return receipts, sorted(packed, key=lambda r: (r["pN"], r["pos"]))


def experiment(pair, lab, foods, out, frozen=None):
    cfg = read_json(pair)
    paths = {V0: pair.parent/cfg["old_host"], V1: pair.parent/cfg["new_host"], V2: lab,
             "old": pair.parent/cfg["mod"], "reference": pair.parent/"ModI18N-0.5.13.8-chs-auto-nightly.mod.zip",
             "food": foods}
    for key, path in paths.items():
        ensure(hashfile(path) == PINS[key], key)
    before, second = compiled(paths[V0]), compiled(paths[V1])
    old_shell, old_payload = inspect_mod(paths["old"])
    old = locate(old_payload, before, legacy=True)
    samples = list(select(before, second, old, old_payload))
    # Separate pre-existing hand-designed bindings from blind text comparisons.
    shell, reference = inspect_mod(paths["reference"])
    fixed = catalog(reference, read_json(foods))
    scopes = {}
    for name, file, f, t in edits(before, fixed, False):
        m = message(name, file, f, t, "outlet")
        body = before.passages[name]
        ensure(body.count(f) == 1, "outlet")
        samples.append((m, dict(id=m["id"], cohort="outlet", baseline=utf16(body[:body.index(f)]))))
    for m, meta in samples:
        n = m["name"]
        if n not in scopes:
            scopes[n] = candidates(before, n)
        m["scope"] = witness(scopes[n], m["source"], m["role"] == "line")
    ensure(1000 <= len(samples) <= 3000, "sample size")
    allowed = {m["id"]: m for m, _ in samples if m["role"] == "outlet"}
    out.mkdir()
    lines(out/"catalog.jsonl", (m for m, _ in samples))
    lines(out/"audit.jsonl", (meta for _, meta in samples))
    summary = dict(catalog=hashfile(out/"catalog.jsonl"), pins=PINS, versions={})
    if frozen:
        ensure(summary["catalog"] == hashfile(frozen/"catalog.jsonl") ==
               "f68596db70f962e42da8efd219950748f7bd6acdf52508bfa9827f0450e28361", "V0.1 sample drift")
        ensure(hashfile(out/"audit.jsonl") == hashfile(frozen/"audit.jsonl"), "stratum drift")
    for version in (V0, V1, V2):
        host = before if version == V0 else second if version == V1 else compiled(paths[V2])
        ensure(hashfile(out/"catalog.jsonl") == summary["catalog"], "catalog modified")
        messages = list(read_lines(out/"catalog.jsonl"))
        receipts, packed = compile_catalog(messages, host, allowed, before if frozen else None)
        # Historical coordinates are used only now to label movement.
        report = defaultdict(Counter)
        reasons = Counter()
        audit = {r["id"]: r for r in read_lines(out/"audit.jsonl")}
        data = {STORY: packed, OUTPUT: []}
        path = out/(version+".mod.zip")
        source = paths["old"] if version == V0 else paths["reference"]
        boot = make_boot(old_shell if version == V0 else shell, version, "v"+version+("-semantic-v02" if frozen else "-semantic-v01"))
        copy_zip(source, path, {"boot.json": dumps(boot).encode(), "i18n.json": dumps({"typeB": data}).encode()})
        actual, payload = inspect_mod(path)
        ensure(payload["typeB"] == data and actual == boot, "zip")
        located = locate(payload, host, legacy=False)
        for (_, n), items in groups(located).items():
            render(host.passages[n], items)
        answers = community(paths["reference"], host)[0] if version == V1 else {}
        for m in messages:
            uid = m["id"]
            r, meta = receipts[uid], audit[uid]
            s = report[meta["cohort"]]
            s["n"] += 1
            if r["status"] == "emit":
                r["status"] = "compiled" if r["pos"] == meta["baseline"] else "rebound"
                if version == V1 and m["role"] == "line":
                    key = ("passage", m["name"], r["pos"], m["source"])
                    r["comparison"] = ("missing" if key not in answers else
                                       "same" if answers[key] == m["translation"] else "different")
                    s[r["comparison"]] += 1
            else:
                reasons[r["reason"]] += 1
            s[r["status"]] += 1
        lines(out/(version+".receipts.jsonl"), receipts.values())
        print(version, len(packed), dumps(report), dumps(reasons), flush=True)
        summary["versions"][version] = dict(rows=len(packed), groups=report, reasons=reasons,
                                            zip=hashfile(path), targets=len(groups(located)))
    (out/"summary.json").write_text(dumps(summary, True), encoding="utf8")


if __name__ == "__main__":
    experiment(*(Path(arg) for arg in sys.argv[1:]))
