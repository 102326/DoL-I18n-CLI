"""Pinned trial only. Copy one explicit wiki label, never the destination or body."""
from collections import Counter
import re

from .actor_migration import PINS
from .common import STORY, sha
from .macros import MACRO, link_label
from .prefix_migration import _PROSE, _CHINESE
from .sources import astrals, codepoint

_LINK = re.compile(r"<<link \[\[([^|\[\]<>]+)\|([A-Za-z0-9 ':-]+)\]\]>>")
_END = "<</link>>"
_OPAQUE = re.compile(r'<!--|/\*|/%|"""|<<|<(?i:script|style|nowiki)\b')
_PAIRS = {"<!--": "-->", "/*": "*/", "/%": "%/", '"""': '"""'}


def label(f, t):
    a, b = _LINK.search(f), _LINK.search(t)
    if not a or not b or f.count("[[") != 1 or t.count("[[") != 1:
        return
    if f[:a.start(1)] != t[:b.start(1)] or f[a.end(1):] != t[b.end(1):]:
        return
    if not (_PROSE.fullmatch(a[1]) and _CHINESE.fullmatch(b[1]) and
            re.search("[a-zA-Z]", a[1]) and re.search("[\u3400-\u9fff]", b[1])):
        return
    for m in (a, b):
        x = m[1]
        if (re.search(r"\?[a-zA-Z_]|''", x) or x.strip() in {"true", "false", "null", "undefined"}
                or link_label(x+"|"+m[2]) != (0, len(x))):
            return
    return a


def active_macros(body):
    """Skip comments, scripts and quoted arguments in the pinned passages."""
    pos = 0
    while token := _OPAQUE.search(body, pos):
        if token[0] in _PAIRS:
            closer = _PAIRS[token[0]]
            end = body.find(closer, token.end())
            if end < 0:
                break
            pos = end+len(closer)
            continue
        m = MACRO.match(body, token.start())
        if not m:
            break
        pos = m.end()
        name = m[1].strip().split()[:1]
        if name and name[0] in ("script", "html", "nowiki"):
            closer = "<</"+name[0]+">>"
            end = body.find(closer, pos)
            if end < 0:
                break
            pos = end+len(closer)
        else:
            yield m


def calls(body):
    """Index complete, unnested calls."""
    spans = {}
    active = None
    for m in active_macros(body):
        if m[1].strip().split()[:1] == ["link"]:
            if active is not None:
                break
            active = m.start()
        elif m[0] == _END and active is not None:
            spans[active] = m.end()
            active = None
    return spans


def recover(pins, before, after, old, data, ledger, occupied):
    if pins != PINS:
        return {}
    refs = {}
    variants = {}
    for ref, rec in zip(data["refs"], ledger):
        if (ref.get("group") != STORY or ref["source"] != "mod" or ref.get("reason")
                or ref["id"] != rec["id"] or rec["status"] != "unresolved"):
            continue
        f, t = ref["original"], ref["translation"]
        if "<<link [[" not in f:
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        if old.get(("passage", ref["name"], pos, f)) == (t, STORY, ref["index"]):
            refs[ref["id"]] = ref, pos
    for (kind, n, _, f), (t, *_) in old.items():
        if kind == "passage" and "<<link [[" in f:
            variants.setdefault((n, f), set()).add(t)
    cache, found = {}, {}
    uses, keys = Counter(), Counter()
    for row in data["rows"]:
        n, f = row["name"], row["original"]
        if row["kind"] != "passage" or (n, f) not in variants:
            continue
        key = "passage", n, row["pos"], f
        keys[key] += 1
        if (key in occupied or row["decision"] != "review" or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or len(variants[n, f]) != 1):
            continue
        candidates = [refs[i] for i in row["refs"] if i in refs]
        if len(candidates) != 1:
            continue
        ref, pos = candidates[0]
        t = ref["translation"]
        if (ref["name"] != n or ref["original"] != f or t not in row["candidates"]
                or row["path"].split("/")[-1] != ref["filename"]):
            continue
        uses[ref["id"]] += 1
        a = label(f, t)
        if not a or any(a[2] not in host.passages for host in (before, after)):
            continue
        if n not in cache:
            cache[n] = [(body, astrals(body), calls(body)) for body in
                        (before.passages[n], after.passages[n])]
        matches = []
        for (body, extra, index), point in zip(cache[n], (pos, row["pos"])):
            start = codepoint(extra, point)
            at = start+a.start()
            if (not body.startswith(f, start) or body.find(f) != body.rfind(f) or at not in index):
                break
            matches.append(body[at:index[at]])
        if len(matches) != 2 or matches[0] != matches[1]:
            continue
        mode = "empty" if f == a[0]+_END else "surrounding"
        found[key] = (dict(ref["raw"], pos=row["pos"]), dict(
            id=row["id"], ref=ref["id"], name=n, pos=row["pos"], old_pos=pos,
            mode=mode, call=sha(matches[0]), destination=sha(a[2])))
    return {k: entry for k, entry in found.items() if keys[k] == uses[entry[1]["ref"]] == 1}
