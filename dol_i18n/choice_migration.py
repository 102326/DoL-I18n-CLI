"""Pinned trial: restore literal result slots inside a direct random print."""
from bisect import bisect_right
from collections import Counter
import re

from .actor_migration import PINS
from .common import STORY, sha
from .link_migration import active_macros
from .macros import MACRO, _CHOICE, _VALUE, MacroContext
from .prefix_migration import _PROSE, _CHINESE
from .sources import astrals, codepoint, offset16
from .validation import check_span

_PRINT = re.compile(r"(?:print\s+|=\s*)(either\s*\(.*|\[.*)", re.S)
_TAIL = re.compile(r"\[random\(0,\s*(\d+)\)\]$")
_META = re.compile(r"\?[a-zA-Z_]|''")


def choice(text):
    macro = MACRO.fullmatch(text)
    if not macro:
        return
    output = _PRINT.fullmatch(macro[1].strip())
    if not output or not _CHOICE.fullmatch(output[1]):
        return
    values = list(_VALUE.finditer(text))
    if len(values) < 2:
        return
    if output[1].startswith("either"):
        mode = "either"
    elif output[1].endswith(".pluck()"):
        mode = "pluck"
    else:
        tail = _TAIL.search(output[1])
        if not tail or tail[1] != str(len(values)-1):
            return
        mode = "random"
    return mode, values


def changed_slots(call, offset, f, t):
    if offset < 0 or not f or not call.startswith(f, offset):
        return
    result = call[:offset]+t+call[offset+len(f):]
    left, right = choice(call), choice(result)
    if not left or not right or left[0] != right[0] or len(left[1]) != len(right[1]):
        return
    i = j = 0
    delta = []
    for index, (a, b) in enumerate(zip(left[1], right[1])):
        if call[i:a.start()+1] != result[j:b.start()+1]:
            return
        i, j = a.end()-1, b.end()-1
        if a[0] == b[0]:
            continue
        x, y = a[0][1:-1], b[0][1:-1]
        if (a.start()+1 < offset or i > offset+len(f) or not _PROSE.fullmatch(x)
                or not _CHINESE.fullmatch(y) or _META.search(x) or _META.search(y)
                or not re.search("[a-zA-Z]", x) or not re.search("[\u3400-\u9fff]", y)):
            return
        delta.append(index)
    if delta and call[i:] == result[j:]:
        return left[0], len(left[1]), delta


class Index:
    def __init__(self, body, name):
        self.body = body
        self.extra = astrals(body)
        self.calls = {m.start(): m[0] for m in active_macros(body) if choice(m[0])}
        self.starts = list(self.calls)
        self.context = MacroContext(body, name)

    def anchor(self, pos, f):
        i = codepoint(self.extra, pos)
        index = bisect_right(self.starts, i)-1
        if index < 0 or offset16(self.extra, i) != pos:
            return
        start = self.starts[index]
        call = self.calls[start]
        if call.startswith(f, i-start) and self.body.find(call) == self.body.rfind(call):
            return call, i-start


def recover(pins, before, after, old, data, ledger, occupied):
    if pins != PINS:
        return {}
    refs = {}
    for ref, rec in zip(data["refs"], ledger):
        if (ref.get("group") != STORY or ref["source"] != "mod" or ref.get("reason")
                or ref["id"] != rec["id"] or rec["status"] != "unresolved"):
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        if old.get(("passage", ref["name"], pos, ref["original"])) == (
                ref["translation"], STORY, ref["index"]):
            refs[ref["id"]] = ref, pos
    names = {n for n, body in after.passages.items() if n in before.passages
             and any(s in body for s in ("either", "[random(", ".pluck()"))}
    cache, found = {}, {}
    uses, keys = Counter(), Counter()
    for row in data["rows"]:
        n, f = row["name"], row["original"]
        if n not in names or row["kind"] != "passage":
            continue
        key = "passage", n, row["pos"], f
        keys[key] += 1
        if (key in occupied or row["decision"] != "review" or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or len(row["candidates"]) != 1):
            continue
        linked = [refs[i] for i in row["refs"] if i in refs]
        if len(linked) != 1:
            continue
        ref, pos = linked[0]
        t = ref["translation"]
        if (ref["name"] != n or ref["original"] != f or t not in row["candidates"]
                or row["path"].split("/")[-1] != ref["filename"]):
            continue
        if n not in cache:
            cache[n] = Index(before.passages[n], n), Index(after.passages[n], n)
        left, right = cache[n]
        point = right.anchor(row["pos"], f)
        if not point or point != left.anchor(pos, f):
            continue
        call, offset = point
        change = changed_slots(call, offset, f, t)
        if not change or check_span(right.context, codepoint(right.extra, row["pos"]), f, t)[0]:
            continue
        uses[ref["id"]] += 1
        mode, count, slots = change
        found[key] = (dict(ref["raw"], pos=row["pos"]), dict(
            id=row["id"], ref=ref["id"], name=n, pos=row["pos"], old_pos=pos,
            mode=mode, call=sha(call), offset=offset, count=count, slots=slots))
    return {k: entry for k, entry in found.items() if keys[k] == uses[entry[1]["ref"]] == 1}
