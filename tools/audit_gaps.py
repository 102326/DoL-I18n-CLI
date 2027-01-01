"""Offline TypeB coverage audit. The reference is never used to select a translation."""
from bisect import bisect_right
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dol_i18n.common import Problem, dumps, hashfile, read_json, read_lines
from dol_i18n.dictionary import inspect_mod
from dol_i18n.migration import ensure, locate
from dol_i18n.pack import target
from dol_i18n.pipeline import checked
from dol_i18n.sources import compiled, astrals, codepoint
from dol_i18n.validation import EMBEDDED


def community(file, host):
    excluded, cache, result = Counter(), {}, {}
    for group, items in inspect_mod(file)[1]["typeB"].items():
        for item in items:
            try:
                u = target(item, group)
            except Problem as err:
                if err.code != "UNSUPPORTED_OUTPUT":
                    raise
                excluded[err.code] += 1
                continue
            if u not in cache:
                body, ambiguous = host.lookup(*u)
                ensure(body and not ambiguous, "missing or ambiguous reference unit")
                cache[u] = body.encode("utf-16-le")
            raw = item["f"].encode("utf-16-le")
            hits = [p for p in range(item["pos"]-2, item["pos"]+3)
                    if p >= 0 and raw and cache[u].startswith(raw, p*2)]
            ensure(len(hits) == 1, "ambiguous reference offset")
            k = (*u, hits[0], item["f"])
            ensure(k not in result, "duplicate reference")
            result[k] = item["t"]
    return result, excluded


def frame(text):
    # A coarse clue only. Never equate matching visible words with equivalent logic.
    return " ".join(re.findall("[a-z0-9]+", EMBEDDED.sub(" ", text).lower()))


def containing(texts, bodies):
    """Find literal substrings in the compiled corpus without crossing unit boundaries."""
    by_start = defaultdict(set)
    short = set()
    for text in texts:
        if len(text) < 8:
            short.add(text)
        else:
            by_start[text[:8]].add(text)
    found = set()
    for body in bodies:
        short_hits = {x for x in short if x in body}
        found.update(short_hits)
        short -= short_hits
        for i in range(len(body)-7):
            bucket = by_start.get(body[i:i+8])
            if bucket:
                hits = {s for s in bucket if body.startswith(s, i)}
                found.update(hits)
                bucket -= hits
    return found


def line_map(a, b):
    old, new = a.splitlines(True), b.splitlines(True)
    ends, offset = [], 0
    for line in new:
        offset += len(line.encode("utf-16-le"))//2
        ends.append(offset)
    tags = {}
    for tag, i, j, x, y in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "insert" and not (i and i < len(old) and x and y < len(new)
                and old[i-1:i+1] == [new[x-1], new[y]]
                and all(v.strip() and old.count(v) == new.count(v) == 1 for v in (new[x-1], new[y]))):
            tag = "weak_insert"
        for idx in range(x, y):
            tags[idx] = tag
    return ends, tags


def capacity(old, now, missing, global_scope=False):
    """Reserve one old slot per already-built row before filling remaining positions."""
    def key(k):
        return k[3] if global_scope else (k[0], k[1], k[3])
    stock = Counter(map(key, old))
    stock.subtract(map(key, now))
    need = Counter(map(key, missing))
    return sum((stock & need).values())


def neighborhood(body, extra, pos, f):
    start = codepoint(extra, pos)
    if start < 0 or not body.startswith(f, start) or "\n" in f:
        return None
    line = body.rfind("\n", 0, start)
    end = body.find("\n", start + len(f))
    if line < 0 or end < 0:
        return None
    low = body.rfind("\n", 0, line)+1
    high = body.find("\n", end+1)
    chunk = body[low:high if high >= 0 else len(body)]
    if not all(v.strip() for v in chunk.split("\n")) or body.find(chunk) != body.rfind(chunk):
        return None
    return chunk, start-low


def audit(pair, receipt, ref, out):
    cfg = read_json(pair)
    res = read_json(receipt)["result"]
    meta, root = res["incremental"], Path(res["folder"])
    ensure(res["run"] == meta["run"], "run mismatch")
    checked(root, res["run"], ["rows.jsonl", "old.jsonl"])
    state = read_json(root/"manifest.json")["state"]
    paths = {k: pair.parent/cfg[k] for k in ("old_host", "new_host", "mod")}
    for k, path in paths.items():
        ensure(hashfile(path) == state["inputs"][k], k)
    package = Path(meta["package"])
    ensure(hashfile(package) == meta["sha256"], "package changed")
    before, after = (compiled(paths[k]) for k in ("old_host", "new_host"))
    old = locate(inspect_mod(paths["mod"])[1], before, legacy=True)
    now = locate(inspect_mod(package)[1], after, legacy=False)
    reference, excluded = community(ref, after)
    missing = reference.keys() - now.keys()
    common = len(reference)-len(missing)
    by_unit, anywhere = defaultdict(dict), defaultdict(set)
    for (kind, name, pos, f), (t, *_) in old.items():
        by_unit[kind, name, f][pos] = t
        anywhere[f].add(t)
    absent = {f for *_, f in missing if f not in anywhere}
    frames = {frame(f) for f in absent}
    matched, extracted = set(), set()
    for row in read_lines(root/"old.jsonl"):
        f = row["original"]
        if f in absent:
            extracted.add(f)
        sig = frame(f)
        if len(sig) >= 8 and sig in frames:
            matched.add(sig)
    bodies = list(before.passages.values()) + [s for v in before.scripts.values() for _, s in v]
    literal = containing(absent - extracted, bodies) | extracted

    @lru_cache(maxsize=32)
    def lines(kind, name):
        return line_map(before.lookup(kind, name)[0], after.lookup(kind, name)[0])

    @lru_cache(maxsize=64)
    def extras(host, kind, name):
        return astrals(host.lookup(kind, name)[0])

    def neighbors(k):
        kind, name, pos, f = k
        prev = by_unit.get((kind, name, f), {})
        if len(prev) != 1:
            return False
        a = neighborhood(before.lookup(kind, name)[0], extras(before, kind, name), next(iter(prev)), f)
        return bool(a and a == neighborhood(after.lookup(kind, name)[0], extras(after, kind, name), pos, f))

    def category(k):
        kind, name, pos, f = k
        other = by_unit.get((kind, name, f))
        if other:
            if pos in other:
                return "same_pos", {other[pos]}
            if len(other) == 1:
                return "shift_single", set(other.values())
            return "shift_repeated", set(other.values())
        if f in anywhere:
            return "other_target", anywhere[f]
        if f in literal:
            return "literal_no_entry", set()
        if frame(f) in matched:
            return "changed_frame", set()
        body, amb = before.lookup(kind, name)
        if amb:
            return "unknown", set()
        if body is None:
            return "new_target", set()
        ends, tags = lines(kind, name)
        i = bisect_right(ends, pos)
        if i >= len(ends) or pos + len(f.encode("utf-16-le"))//2 > ends[i]:
            return "unknown", set()
        tag = tags[i]
        return {"insert": "anchored_insert", "weak_insert": "weak_insert",
                "replace": "changed_block"}.get(tag, "unknown"), set()

    rows = {}
    for r in read_lines(root/"rows.jsonl"):
        k = r["kind"], r["name"], r["pos"], r["original"]
        if k in missing:
            ensure(k not in rows, "duplicate extracted occurrence")
            rows[k] = r["id"], r["state"], r["issues"], r["candidates"]
    ensure(rows.keys() == missing, "extraction mismatch")
    out.mkdir(parents=True, exist_ok=False)
    stats = defaultdict(Counter)
    with (out/"positions.jsonl").open("w", encoding="utf8") as stream:
        for k in sorted(missing):
            kind, name, pos, f = k
            uid, state_name, issues, candidates = rows[k]
            cat, options = category(k)
            same = before.lookup(kind, name)[0] == after.lookup(kind, name)[0]
            markers = [m[0] for m in EMBEDDED.finditer(f)]
            consistent = len(options) == 1 and markers == [m[0] for m in EMBEDDED.finditer(next(iter(options)))]
            flags = dict(neighbors=neighbors(k), local=cat.startswith(("same_", "shift_")), exact=bool(options),
                         single=len(options)==1, unchanged_unit=same, tokens=consistent,
                         linked=bool(candidates), candidate_overlap=bool(options.intersection(candidates)),
                         only_context=issues == ["context_changed"],
                         repeated=len(by_unit.get((kind,name,f),{}))>1)
            flags["focus"] = kind == "passage" and flags["neighbors"] and flags["only_context"] and consistent
            # Only now score against the external answer, including alternatives.
            flags.update(hit=reference[k] in options, global_hit=reference[k] in anywhere.get(f, ()),
                         linked_hit=reference[k] in candidates,
                         reference_tokens=markers == [m[0] for m in EMBEDDED.finditer(reference[k])])
            if flags["focus"]:
                stats["focus"].update(n=1, **flags)
            rec = dict(id=uid, group=cat, state=state_name, issues=issues, kind=kind, **flags)
            print(dumps(rec), file=stream)
            for key in ("total", cat, "state:"+state_name, "kind:"+kind,
                        "reason:"+",".join(issues), "group:"+cat+":"+state_name):
                stats[key].update(n=1, **flags)
    ensure(stats["total"]["n"] == len(missing), "incomplete classification")
    result = dict(local_capacity=capacity(old, now, missing), global_capacity=capacity(old, now, missing, True),
                  run=res["run"], package=meta["sha256"], reference=hashfile(ref),
                  excluded=excluded, old=len(old), trial=len(now), denominator=len(reference),
                  common=common, equal=sum(now[k][0]==reference[k] for k in now.keys() & reference.keys()),
                  distinct=len({k[3] for k in missing}), stats=stats)
    (out/"summary.json").write_text(dumps(result, pretty=True)+"\n", encoding="utf8")
    print(common, result["equal"], stats["total"])


if __name__ == "__main__":
    audit(*(Path(p) for p in sys.argv[1:]))
