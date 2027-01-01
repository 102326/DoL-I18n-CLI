"""Pinned ClothesItem descriptions only. Preserve the English lookup identity."""
from collections import Counter
import re

from .actor_migration import PINS
from .common import OUTPUT, require, sha
from .feat_migration import _UNSAFE
from .sources import astrals, offset16
from .validation import check_script

_FILES = {"clothing-"+slot+".js": slot.replace("-", "_") for slot in
          "face feet handheld hands head legs lower under-upper upper".split()}
_ITEM = re.compile(r"^\t\tnew ClothesItem\(\{\n.*?^\t\t\}\),$", re.M | re.S)
_DESC = re.compile(r'description: "([^"\\\r\n]+)",')


def fields(body, slot):
    head = "\tconst clothing = [\n"
    if body.count(head) != 1 or body.count("setup.clothes."+slot+" = clothing;") != 1:
        return {}
    start = body.index(head)+len(head)
    end = body.find("\n\t];", start)
    if end < 0:
        return {}
    extra = astrals(body)
    records = {}
    counts = Counter()
    items = list(_ITEM.finditer(body, start, end))
    if len(items) != body.count("new ClothesItem("):
        return {}
    for m in items:
        block = m[0]
        props = {}
        for line in re.finditer(r"^\t\t\t(index|slot|name|variable|modder|description): (.*)$", block, re.M):
            if line[1] in props:
                return {}
            props[line[1]] = line
        if set(props) != {"slot", "index", "name", "variable", "description"}:
            return {}
        if props["slot"][2] != f'"{slot}",' or not re.fullmatch(r"\d+,", props["index"][2]):
            return {}
        var = props["variable"][2]
        if not re.fullmatch(r'"[^"\\]+",', var):
            return {}
        counts[var] += 1
        d = props["description"]
        f = d[0].lstrip()
        if _DESC.fullmatch(f) and props["name"][2] != '"naked",':
            pos = offset16(extra, m.start()+d.start(1))
            records[pos, f] = var, sha(block)
    return {k: v for k, v in records.items() if counts[v[0]] == 1}


def recover(pins, before, after, old, data, ledger, occupied):
    if pins != PINS:
        return {}

    def catalog(host):
        return {n: fields(host.lookup("js", n)[0], slot) for n, slot in _FILES.items()}

    left, right = catalog(before), catalog(after)
    refs = {}
    for ref, rec in zip(data["refs"], ledger):
        n = ref["name"]
        if (n not in left or ref.get("group") != OUTPUT or ref["filename"] != n
                or ref["source"] != "mod" or ref.get("reason") or rec["id"] != ref["id"]
                or rec["status"] != "unresolved"):
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        f = ref["original"]
        if (pos, f) in left[n] and old.get(("js", n, pos, f)) == (ref["translation"], OUTPUT, ref["index"]):
            refs[ref["id"]] = ref, pos
    found = {}
    for row in data["rows"]:
        n, pos, f = row["name"], row["pos"], row["original"]
        k = "js", n, pos, f
        if (row["kind"] != "js" or n not in right or row["path"] != "base-clothing/"+n
                or row["decision"] != "review" or row["origin"] != "primary" or k in occupied
                or row["issues"] not in (["context_changed"], ["ambiguous"])
                or row["host"] not in ("exact", "trimmed") or (pos, f) not in right[n]):
            continue
        identity = right[n][pos, f]
        options = (refs[uid] for uid in row["refs"] if uid in refs)
        hits = [(ref, p) for ref, p in options
                if ref["name"] == n and ref["original"] == f and left[n][p, f] == identity]
        if len(hits) != 1:
            continue
        ref, old_pos = hits[0]
        t = ref["translation"]
        text = _DESC.fullmatch(t)
        if (row["candidates"] != [t] or not text or not re.search("[\u3400-\u9fff]", text[1])
                or _UNSAFE.search(text[1]) or check_script(n, pos, f, t)):
            continue
        require(k not in found, "DESCRIPTION_DUPLICATE", "服装描述目标重复", 4)
        found[k] = dict(ref["raw"], pos=pos), dict(
            id=row["id"], ref=ref["id"], pos=pos, old_pos=old_pos, slot=_FILES[n],
            block=identity[1], repeated=len(row["refs"]) > 1)
    require(len({v["ref"] for _, v in found.values()}) == len(found),
            "DESCRIPTION_REUSED", "服装描述重复引用", 4)
    return found
