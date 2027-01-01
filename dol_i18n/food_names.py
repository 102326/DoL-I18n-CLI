"""Trial migration of paired English food forms to one Chinese display name."""
from collections import Counter, defaultdict
import re

from .actor_migration import PINS
from .common import OUTPUT, require, sha
from .feat_migration import _UNSAFE
from .sources import astrals, offset16
from .validation import check_script

NAME = "foodstuff.js"
_ITEM = re.compile(r"^\t\t(\w+): \{\n.*?^\t\t\},$", re.M | re.S)
_FORM = re.compile(r'(singular|plural): "([^"\\\r\n]+)",')
_INDEX = re.compile(r"^\t\t\tindex: \d+,\n")


def fields(body, *, legacy):
    head = "\tsetup.foodstuff = {\n"
    if body.count(head) != 1:
        return {}
    start = body.index(head)+len(head)
    end = body.find("\n\t};", start)
    if end < 0:
        return {}
    extra = astrals(body)
    records = {}
    items = list(_ITEM.finditer(body, start, end))
    counts = Counter(m[1] for m in items)
    for item in items:
        key = item[1]
        if counts[key] != 1:
            continue
        block = item[0]
        # Only the old catalog's leading ordinal disappeared. Never edit the game.
        header, props = block.split("\n", 1)
        if legacy:
            props, total = _INDEX.subn("", props)
            if total != 1:
                continue
        names = Counter(re.findall(r"^\t\t\t(\w+):", props, re.M))
        if names["index"] or any(names[n] != 1 for n in ("singular", "plural", "name")):
            continue
        # Both filters split complete queries on spaces/underscores and match
        # any case-sensitive term in name/category or the two displayed forms.
        stable = re.findall(r'^\t\t\t(?:name|category): "([^"\\]+)",$', props, re.M)
        if len(stable) != 2 or names["category"] != 1:
            continue
        digest = sha(header+"\n"+props)
        for m in re.finditer(r"^\t\t\t((?:singular|plural): .*)$", block, re.M):
            field = _FORM.fullmatch(m[1])
            if field and any(term and term in value for term in re.split("[_ ]", field[2]) for value in stable):
                point = offset16(extra, item.start()+m.start(1))
                records[point, m[1]] = key, field[1], digest
    return records


def recover(pins, before, after, old, data, ledger, occupied):
    if pins != PINS:
        return {}
    left = fields(before.lookup("js", NAME)[0], legacy=True)
    right = fields(after.lookup("js", NAME)[0], legacy=False)
    refs = {}
    for ref, rec in zip(data["refs"], ledger):
        if (ref.get("group") != OUTPUT or ref["name"] != NAME or ref["filename"] != NAME
                or ref["source"] != "mod" or ref.get("reason") or rec["id"] != ref["id"]
                or rec["status"] != "unresolved"):
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        f = ref["original"]
        if (pos, f) in left and old.get(("js", NAME, pos, f)) == (ref["translation"], OUTPUT, ref["index"]):
            refs[ref["id"]] = ref, pos
    pairs = defaultdict(dict)
    for row in data["rows"]:
        if (row["kind"] != "js" or row["name"] != NAME or row["path"] != "04-Variables/foodstuff.js"
                or row["decision"] != "review" or row["origin"] != "primary"
                or row["issues"] != ["context_changed"] or row["host"] not in ("exact", "trimmed")
                or len(row["refs"]) != 1 or row["refs"][0] not in refs):
            continue
        ref, old_pos = refs[row["refs"][0]]
        pos, f, t = row["pos"], row["original"], ref["translation"]
        k = "js", NAME, pos, f
        info = right.get((pos, f))
        if (not info or info != left.get((old_pos, f)) or k in occupied or ref["original"] != f
                or row["candidates"] != [t]):
            continue
        owner, form, digest = info
        text = _FORM.fullmatch(t)
        if (not text or text[1] != form or not re.search("[\u3400-\u9fff]", text[2])
                or _UNSAFE.search(text[2]) or check_script(NAME, pos, f, t)):
            continue
        require(form not in pairs[owner], "FOOD_DUPLICATE", "食物名称字段重复绑定", 4)
        pairs[owner][form] = (text[2], k, (dict(ref["raw"], pos=pos), dict(
            id=row["id"], ref=ref["id"], pos=pos, old_pos=old_pos,
            field=form, owner=sha(owner), block=digest)))
    found = {}
    for pair in pairs.values():
        if len(pair) == 2 and pair["singular"][0] == pair["plural"][0]:
            for _, k, item in pair.values():
                found[k] = item
    return found
