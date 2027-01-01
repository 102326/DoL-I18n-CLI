"""Unreviewed, pinned mixed prose. Never infer that a bare macro is side-effect free."""
from collections import Counter
import re

from . import omission_migration as omission
from .actor_migration import PINS
from .common import STORY, require, sha
from .link_migration import active_macros
from .macros import MACRO, MacroContext, _VALUE
from .pronouns import _PRESERVED
from .sources import astrals, codepoint, offset16
from .validation import EMBEDDED, check_span
from .widget_display import inventory

_EXTRA = re.compile(r"\?[a-zA-Z_]\w*|''|//|\{\{|\}\}|<!--|-->", re.ASCII)
_PARENTS = re.compile(r"<<(?:link|button|capture|include|script|timed|repeat|replace|append|prepend|defer|for|run)\b|\[\[|<script")
_BARE = re.compile(r"<<[a-zA-Z]\w*>>")
_HAZARD = re.compile(r"\?[a-zA-Z_]|''|//|@@|\x60|[<>\[\]{}$\\]|(?<!\w)_\w|&[#A-Za-z]\w*;")


def trace(text):
    """Compare templates and inline formatting between opaque tokens too."""
    out = []
    end = 0
    for m in EMBEDDED.finditer(text):
        out.extend(_EXTRA.findall(text, end, m.start()))
        out.append(m[0])
        end = m.end()
    out.extend(_EXTRA.findall(text, end))
    return out


def prose_map(text):
    # Catch text moving into an empty arm or across a split translation row.
    parts = []
    start = 0
    for m in MACRO.finditer(text):
        if re.match(r"\s*/?(?:if|elseif|else|switch|case|default|for|silently|link|button)\b", m[1]):
            parts.append(text[start:m.start()])
            start = m.end()
    parts.append(text[start:])
    return [bool(re.search(r"[a-zA-Z\u3400-\u9fff]", EMBEDDED.sub("", part))) for part in parts]


def tier(block, at, f, t):
    if trace(f) != trace(t) or not MACRO.search(f):
        return
    if prose_map(f) != prose_map(t):
        return
    if any(re.search(r"<<|>>|\?[A-Za-z_]", MACRO.sub("", s)) for s in (f, t)):
        return
    if any(token in f+t for token in ("<!--", "/*", "/%", "<<silently", '"""', "\x60")):
        return
    if any("[[" in m or _VALUE.search(m) or re.search(
            r"\b(?:either|random|pluck|randomMany|pluckMany)\s*\(", m) for m in MACRO.findall(f)):
        return
    if not all(_BARE.fullmatch(x) for x in trace(f)):
        return "mixed"
    x, y = MACRO.sub(" ", f), MACRO.sub(" ", t)
    if not (re.search("[a-zA-Z]", x) and re.search("[\u3400-\u9fff]", y)
            and not _HAZARD.search(x) and not _HAZARD.search(y)):
        return "mixed"
    if not set(MACRO.findall(f)) <= _PRESERVED:
        return "bare"
    if (block[block.rfind("\n", 0, at)+1:at].strip() or block[at+len(f):].split("\n", 1)[0].strip()
            or _PARENTS.search(block)):
        return "person"
    return "direct"


class Scope:
    def __init__(self, host, n, index):
        self.body = host.passages[n]
        self.extra = astrals(self.body)
        self.context = MacroContext(self.body, n)
        self.live = {m.start() for m in active_macros(self.body)}
        self.blocks = (list(index[n][0].values()) if n in index else
                       [(0, len(self.body), self.body, "")] if n in host.untagged else [])

    def at(self, point, f):
        i = codepoint(self.extra, point)
        if offset16(self.extra, i) != point or not self.body.startswith(f, i):
            return
        if not all(i+m.start() in self.live for m in MACRO.finditer(f)):
            return
        for start, end, block, _ in self.blocks:
            if start <= i and i+len(f) <= end:
                return block, i-start


def recover(pins, before, after, old, data, ledger, occupied, *, omissions=None, reserved=()):
    if pins != PINS:
        return {}
    refs, options = {}, {}
    for (kind, n, _, f), (v, *_) in old.items():
        if kind == "passage" and "<<" in f:
            options.setdefault((n, f), set()).add(v)
    for ref, rec in zip(data["refs"], ledger):
        if (ref.get("group") != STORY or ref["source"] != "mod" or ref.get("reason")
                or ref["id"] != rec["id"] or rec["status"] != "unresolved"):
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        if old.get(("passage", ref["name"], pos, ref["original"])) == (
                ref["translation"], STORY, ref["index"]):
            refs[ref["id"]] = ref, pos
    candidates = {}
    for row in data["rows"]:
        n, f = row["name"], row["original"]
        key = "passage", n, row["pos"], f
        if row["kind"] != "passage" or key in occupied or len(options.get((n, f), ())) != 1:
            continue
        t, = options[n, f]
        if trace(f) == trace(t):
            if key in reserved:
                continue
        elif omissions is None or not omission.plan(f, t):
            continue
        ids = [i for i in row["refs"] if i in refs and refs[i][0]["filename"] == row["path"].split("/")[-1]
               and refs[i][0]["translation"] == t]
        if (key in candidates or len(ids) != 1 or row["decision"] != "review" or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or t not in row["candidates"]):
            candidates[key] = None
        else:
            candidates[key] = ids[0], row["id"]
    uses = Counter(v[0] for v in candidates.values() if v)
    left, right = inventory(before)[1], inventory(after)[1]
    found = {}
    previous = None
    for key, pair in sorted(candidates.items()):
        if not pair or uses[pair[0]] != 1:
            continue
        _, n, point, f = key
        uid, rid = pair
        ref, pos = refs[uid]
        t = ref["translation"]
        if ref["name"] != n or ref["original"] != f:
            continue
        if previous != n:
            x, y = Scope(before, n, left), Scope(after, n, right)
            previous = n
        a, b = x.at(pos, f), y.at(point, f)
        if not a or not b or a[1] != b[1] or a[0][:a[1]] != b[0][:b[1]]:
            continue
        if trace(f) != trace(t):
            result = omission.apply(f, t, *b)
            if not result:
                continue
            mode, value = result
            restored = omission.normalized(value)
            if trace(f) != trace(restored) or check_span(y.context, codepoint(y.extra, point), f, restored)[0]:
                continue
            omissions[key] = (dict(ref["raw"], pos=point, t=value), dict(
                id=rid, ref=uid, name=n, pos=point, old_pos=pos, mode=mode,
                whole=a[0] == b[0], prefix=sha(b[0][:b[1]]), tokens=sha(repr(trace(f)))))
            continue
        mode = tier(*b, f, t)
        if not mode or check_span(y.context, codepoint(y.extra, point), f, t)[0]:
            continue
        found[key] = (dict(ref["raw"], pos=point), dict(
            id=rid, ref=uid, name=n, pos=point, old_pos=pos, mode=mode,
            whole=a[0] == b[0], prefix=sha(b[0][:b[1]]), tokens=sha(repr(trace(f)))))
    require(len({z["id"] for _, z in found.values()}) == len(found),
            "MIXED_DUPLICATE", "正文行重复关联", 4)
    return found
