"""Pinned, unapproved achievement display migration. No reference package input."""
from collections import Counter, defaultdict
import re

from .actor_migration import PINS
from .common import OUTPUT, require, sha
from .sources import astrals, offset16
from .validation import check_script

NAME = "feats.js"
_HEADER = re.compile(r'^\t(?:"([^"\\\n]+)"|(\w+)): \{$', re.M)
_OBJECT = re.compile(r'^\t(?:"([^"\\\n]+)"|(\w+)): \{\n(?:\t\t[^\n]*\n)+\t\},?$', re.M)
_FIELD = re.compile(r'(title|desc|hint): "([^"\\\r\n]+)",')
_UNSAFE = re.compile(r"""[<>\[\]{}$@&%\\\x60]|''|//|/\*|\?[A-Za-z_]|(?<!\w)_\w""")


def fields(body):
    head = "setup.feats = {\n"
    if body.count(head) != 1:
        return {}
    start = body.index(head)+len(head)
    end = body.find("\n};", start)
    if end < 0:
        return {}
    counts = Counter(m[1] or m[2] for m in _HEADER.finditer(body, start, end))
    extra = astrals(body)
    result = {}
    for m in _OBJECT.finditer(body, start, end):
        key = m[1] or m[2]
        if counts[key] != 1:
            continue
        names = Counter(re.findall(r'^\t\t(\w+):', m[0], re.M))
        for line in re.finditer(r"^\t\t(.+)$", m[0], re.M):
            field = _FIELD.fullmatch(line[1])
            if field and names[field[1]] == 1:
                pos = offset16(extra, m.start()+line.start(1))
                result[pos, line[1]] = key, field[1], sha(m[0])
    return result


def recover(pins, before, after, old, data, ledger, occupied, *, hints=False):
    if pins != PINS:
        return {}
    left, right = (fields(host.lookup("js", NAME)[0]) for host in (before, after))
    counts = Counter(f for kind, n, _, f in old if (kind, n) == ("js", NAME))
    refs = {}
    for ref, rec in zip(data["refs"], ledger):
        if (ref.get("group") != OUTPUT or ref["name"] != NAME or ref["filename"] != NAME
                or ref["source"] != "mod" or ref.get("reason") or rec["id"] != ref["id"]
                or rec["status"] != "unresolved"):
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        f = ref["original"]
        if counts[f] == 1 and old.get(("js", NAME, pos, f)) == (ref["translation"], OUTPUT, ref["index"]):
            refs[ref["id"]] = ref, pos
    matches = defaultdict(dict)
    for row in data["rows"]:
        if (row["kind"] != "js" or row["name"] != NAME or row["path"] != "04-Variables/feats.js"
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
        key, field, block = info
        translated = _FIELD.fullmatch(t)
        if (not translated or translated[1] != field or not re.search("[\u3400-\u9fff]", t)
                or _UNSAFE.search(translated[2]) or check_script(NAME, pos, f, t)
                or (field == "hint" and not hints)):
            continue
        require(field not in matches[key], "FEAT_DUPLICATE", "成就字段重复绑定", 4)
        matches[key][field] = (k, (dict(ref["raw"], pos=pos), dict(
            id=row["id"], ref=ref["id"], pos=pos, old_pos=old_pos,
            field=field, owner=sha(key), block=block)))
    return {k: item for batch in matches.values() if {"title", "desc"} <= batch.keys()
            for k, item in batch.values()}
