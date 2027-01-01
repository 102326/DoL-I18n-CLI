"""Cross-check V0.1 receipts against raw UTF-16 slices and archived TypeB rows."""
from collections import Counter
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from semantic import PINS, STORY, V0, V1, V2, compiled, ensure, hashfile, read_json, read_lines


def index(path):
    rows = list(read_lines(path))
    result = {r["id"]: r for r in rows}
    ensure(len(rows) == len(result), "repeated ID")
    return result


def entries(path):
    with ZipFile(path) as archive:
        rows = json.loads(archive.read("i18n.json"))["typeB"][STORY]
    result = {(r["pN"], r["pos"], r["f"]): r["t"] for r in rows}
    ensure(len(result) == len(rows), "duplicate position/source")
    return result



def active_path(host, m):
    """Second check: snapshot active frames at the sentence, not sibling cuts."""
    from dol_i18n.link_migration import active_macros
    from dol_i18n.widget_index import definitions
    body = host.passages[m["name"]]
    if m["scope"]["widget"]:
        body = definitions(body)[0][m["scope"]["widget"]][2]
    ensure(body.count(m["source"]) == 1, "anchor")
    at = body.index(m["source"])
    stack, path = [], []
    for token in active_macros(body):
        key = token[1].split()[0]
        if key in ("if", "switch"):
            stack.append([token])
        elif key in ("case", "default", "elseif", "else"):
            stack[-1].append(token)
        elif key in ("/if", "/switch"):
            arms = stack.pop()
            if arms[0].start() < at < token.start():
                chosen = [t for t in arms if t.start() < at]
                stop = next((t for t in arms if t.start() > at), token)
                path.append((tuple(t[0] for t in chosen), body[chosen[-1].end():at],
                             body[at:stop.start()]))
    ensure(path and not stack, "no complete guard")
    # Outer active arms may contain edits in an inner sibling.
    return [p[0] for p in path], path[0][1:]


def verify(pair, lab, baseline, out, frozen=None):
    cfg = read_json(pair)
    ensure(hashfile(baseline) == "4183f901ef9f8211953a906f081e24b3579810d89bb5e61950cf6042518607ff",
           "M2 baseline")
    previous = entries(baseline)
    ref = pair.parent/"ModI18N-0.5.13.8-chs-auto-nightly.mod.zip"
    ensure(hashfile(ref) == PINS["reference"], "community")
    from semantic import community
    manifest = read_json(out/"summary.json")
    ensure(hashfile(out/"catalog.jsonl") == manifest["catalog"], "catalog")
    catalog, audit = index(out/"catalog.jsonl"), index(out/"audit.jsonl")
    ensure(catalog.keys() == audit.keys(), "sample mismatch")
    for v, path in [(V0, pair.parent/cfg["old_host"]), (V1, pair.parent/cfg["new_host"]), (V2, lab)]:
        ensure(hashfile(path) == PINS[v], "host")
        host = compiled(path)
        if v == V0:
            original = host
        if frozen:
            old = index(frozen/(v+".receipts.jsonl"))
            ensure(old.keys() == catalog.keys(), "frozen ids")
            changes = Counter()
            print(v, Counter(r["scopeCheck"] for r in index(out/(v+".receipts.jsonl")).values() if "scopeCheck" in r))
        if v == V1:
            answers = community(ref, host)[0]
        package = out/(v+".mod.zip")
        ensure(hashfile(package) == manifest["versions"][v]["zip"], "package")
        rows = entries(package)
        receipts = index(out/(v+".receipts.jsonl"))
        ensure(receipts.keys() == catalog.keys(), "incomplete receipts")
        counts, diff, blocked = Counter(), Counter(), Counter()
        for uid, m in catalog.items():
            f, name = m["source"], m["name"]
            body = host.passages.get(name, "")
            r, group = receipts[uid], audit[uid]["cohort"]
            status = r["status"]
            counts[status] += 1
            ok = status in ("compiled", "rebound")
            ensure(name == r["name"], "target")
            if frozen and "pos" in old[uid]:
                ensure(r == old[uid], "previous acceptance changed")
            if frozen and ok and "pos" not in old[uid]:
                ensure(old[uid].get("reason") == "scope_trace" and r["scopeCheck"] == "sibling_only",
                       "unexpected gain")
                ensure(group in ("mixed", "moved", "stable"), "negative emitted")
                ensure(active_path(original, m) == active_path(host, m), "active arm changed")
                changes[group, status] += 1
            if ok:
                start = 2*r["pos"]
                raw = f.encode("utf-16-le")
                ensure(body.encode("utf-16-le")[start:start+len(raw)] == raw, "offset")
                ensure(rows.pop((name, r["pos"], f)) == m["translation"], "translation")
                ensure((status == "compiled") == (r["pos"] == audit[uid]["baseline"]), "movement")
            else:
                ensure(status in ("skip", "reject") and r["reason"] and "pos" not in r, "reason")
            if group.startswith("lost_") or group == "duplicate" or (v == V1 and group in ("control", "changed")):
                ensure(not ok, "negative emitted")
                blocked[group, status] += 1
            if v == V1 and group in ("stable", "moved", "mixed"):
                ensure(body.count(f) == 1, "ambiguous panel")
                pos = len(body[:body.index(f)].encode("utf-16-le"))//2
                ensure(answers.get(("passage", name, pos, f)) == m["translation"], "reference drift")
                prior = previous.get((name, pos, f))
                diff["equal" if prior == m["translation"] else "other" if prior else "missing", ok] += 1
        ensure(not rows, "extra rows")
        print(v, counts, diff, changes if frozen else blocked)


if __name__ == "__main__":
    verify(*(Path(arg) for arg in sys.argv[1:]))
