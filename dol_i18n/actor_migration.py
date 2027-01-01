"""Fixed TypeB trial for the reviewed 0.5.12.13 -> 0.5.13.8 actor widgets."""
import re

from .common import STORY, dumps, require, sha
from .pronouns import _PRESERVED
from .sources import astrals, codepoint, offset16

PINS = ("9ecc02d91e481054bed564a4fe1975dd5c2e38edc051e9fac350ae5bebe282a5",
        "f6659c9a6f93c252199d7e5793808d780a96ca62cec506031baa87ff1f17b9ec",
        "af3950ec751442dbf6af5dac42ae3cee0fea67fc1944a836ffc8c3a8e5407be3")
TARGET = "Widgets Text"
_BLOCK = re.compile(r'<<widget "(\w+)"(?: container)?>>.*?<</widget>>', re.S)
_TABLE = re.compile(r'<<set setup\.NPC(Name|Title|Type)List_cn_name to "([^"]+)">>')


def tables(old):
    """Only import literal dictionaries. No executable setup or wholesale JS patch."""
    result = {}
    for (kind, name, _, _), (text, *_) in old.items():
        if (kind, name) != ("passage", "Widgets variablesStatic"):
            continue
        for key, value in _TABLE.findall(text):
            pairs = {}
            for part in value.split("|"):
                if not part:
                    continue
                k, sep, v = part.partition(",")
                require(sep and re.fullmatch(r"[\w .'-]+", k) and re.fullmatch(r"[\u3400-\u9fff· ]+", v)
                        and pairs.get(k, v) == v, "ACTOR_TABLE", "人物映射有歧义或不是纯数据", 4)
                pairs[k] = v
            require(key not in result and pairs, "ACTOR_TABLE", "人物映射为空或重复", 4)
            result[key] = pairs
    require(result.keys() == {"Name", "Title", "Type"}, "ACTOR_TABLE", "缺少人物映射", 4)
    return result


def adapt(name, source, text, maps):
    # In the old translation him could read the wrong actor through NPCList[0].
    if name == "him" and "V.NPCList[0]" in text:
        return '<<set _text_output to "他们">>'
    if name in ("his", "His") and text == '<<set _text_output to "">>':
        return '<<set _text_output to "其中一个的">>'
    if "setup." not in text and "description_CN" not in text:
        return text

    def lookup(key, arg):
        # Spaces separate the array literal from SugarCube's [[link]] syntax.
        pairs = dumps(list(maps[key].items()))[1:-1]
        return f'(new Map([ {pairs} ]).get({arg}) || {arg})'

    npc = "$NPCList[$index]"
    if "$npc[" in source:
        value = lookup("Name", "$npc[$npcrow.indexOf($index)]")
    elif npc+".description" in source:
        value = lookup("Title", npc+".description")
        if npc+".role" in source:
            value += " + " + lookup("Title", npc+".role")
    elif npc+".type" in source:
        value = lookup("Type", npc+".type")
    elif "$description" in source:
        value = lookup("Title", "$description")
    else:
        require("$role" in source, "ACTOR_FORM", "未核对的人物表达式", 4)
        value = lookup("Title", "$role")
    op = "+=" if source.startswith("<<set _text_output +=") else "to"
    return f"<<set _text_output {op} {value}>>"


def actor_rows(pins, before, after, old, data, ledger, existing):
    if pins != PINS or any(k[:2] == ("passage", TARGET) for k in existing):
        return {}
    a, b = (host.passages[TARGET] for host in (before, after))
    blocks = []
    for body in (a, b):
        matches = [m for m in _BLOCK.finditer(body) if m[1] in _PRESERVED]
        scope = {m[1]: m for m in matches}
        require(len(matches) == len(scope) and scope.keys() == _PRESERVED,
                "ACTOR_SCOPE", "共享人物定义不完整", 4)
        blocks.append(scope)
    left, right = blocks
    require(all(left[n][0] == right[n][0] for n in left), "ACTOR_SCOPE", "人物定义已变化", 4)
    x, y = astrals(a), astrals(b)
    maps = tables(old)
    candidates = {(r["pos"], r["original"]): r for r in data["rows"]
                  if r["name"] == TARGET and r["kind"] == "passage"}
    refs = {(ref["group"], ref["index"]): (ref, rec) for ref, rec in zip(data["refs"], ledger)
            if ref["name"] == TARGET and ref["source"] == "mod"}
    found = {}
    for (kind, name, pos, f), (text, group, index) in old.items():
        if (kind, name) != ("passage", TARGET):
            continue
        start = codepoint(x, pos)
        for widget, block in left.items():
            if not block.start() <= start < block.end():
                continue
            at = start - block.start()
            dest = offset16(y, right[widget].start()+at)
            ref, rec = refs[group, index]
            row = candidates.get((dest, f))
            # One skipped or manually edited member disables this entire trial group.
            if not row or row["decision"] != "review" or rec["status"] != "unresolved":
                return {}
            require(group == STORY and block[0][at:at+len(f)] == f and ref["id"] == rec["id"]
                    and ref["id"] in row["refs"] and ref["translation"] == text
                    and ref.get("old_host_pos", ref["pos"]) == pos and text in row["candidates"]
                    and row["state"] in ("ambiguous", "context_changed"),
                    "ACTOR_BINDING", "人物定义与旧账本不一致", 4)
            t = adapt(widget, f, text, maps)
            k = (kind, name, dest, f)
            require(k not in found and not any(v in t for v in ("setup.", "V.NPCList", "_CN")),
                    "ACTOR_BINDING", "人物输出仍有未绑定依赖", 4)
            found[k] = (dict(ref["raw"], pos=dest, t=t),
                        dict(widget=widget, block=sha(block[0]), offset=at, old_pos=pos, pos=dest,
                             id=row["id"], ref=ref["id"], adapted=t != text))
            break
    require(len(found) == 93, "ACTOR_BINDING", "人物组条数不符", 4)
    return found
