"""Single, indivisible 13.8 actor module. Never authorize a template in isolation."""
from .common import dumps, require, sha
from .validation import PassageChecks

PAYLOAD = "5d99507a890e7f88c33bee04275e37025b8814e7d00ba81aa8682d4de4a8a319"
BODIES = "6a74c927601fbbbca10b61799795523f5e84ddeb23a3d31c3ce9ba1eb4885964"


def scoped_run(snapshot):
    return sha(dumps(["actor-module-v09", snapshot, PAYLOAD, BODIES]))


def matches(entries, units):
    if len(entries) != 920 or sha(dumps(sorted(entries))) != PAYLOAD:
        return False
    names = {e[0] for e in entries}
    bodies = sorted([u["name"], sha(u["body"])] for u in units
                    if u["kind"] == "passage" and u["name"] in names and u["host"] in ("exact", "trimmed"))
    return sha(dumps(bodies)) == BODIES


def prove(entries, units):
    """Pin exact bytes, then independently check each call sequence and final Widget."""
    from .macros import MACRO
    from .omission_migration import HIDDEN, TEXT_SHA, normalized
    from .sources import astrals, codepoint

    units = list(units)
    if not matches(entries, units):
        return False
    widget = next(u["body"] for u in units if u["kind"] == "passage" and u["name"] == "Widgets Text")
    extra = astrals(widget)
    cursor, parts = 0, []
    for name, pos, source, text in sorted(entries):
        if name != "Widgets Text":
            if (sum(text.count(w) for w in HIDDEN.values()) != 1 or
                    MACRO.findall(source) != MACRO.findall(normalized(text))):
                return False
            continue
        i = codepoint(extra, pos)
        if i < cursor or not widget.startswith(source, i):
            return False
        parts.extend((widget[cursor:i], text))
        cursor = i + len(source)
    return sha("".join(parts) + widget[cursor:]) == TEXT_SHA


def display_tail(text):
    """Freeze everything through the reviewed hidden call, including string literals."""
    from .omission_migration import HIDDEN
    for token in HIDDEN.values():
        prefix, sep, tail = text.partition(token)
        if sep:
            return prefix+sep, tail
    return text, ""


def fixed_gender(text):
    import re
    from .pronouns import _GENDER
    # “尤其他” ends in the same two characters but still contains a pronoun.
    return _GENDER.search(re.sub("(?<!尤)其他", "", text))


def display_edit(draft, value):
    import re
    if value == draft:
        return True
    prefix, tail = display_tail(draft)
    if not tail or not value.startswith(prefix):
        return False
    # Each existing Han text span may change. Keep literal quotes and inline
    # macros byte-for-byte and prevent adding a fixed gender to a dynamic slot.
    def shape(text):
        return re.sub(r"[\u3400-\u9fff，。！？、：；“”‘’「」『』…—（）·～]+",
                      lambda m: "\0" if re.search(r"[\u3400-\u9fff]", m[0]) else m[0], text)
    edited = value[len(prefix):]
    return "\0" not in edited and not fixed_gender(edited) and shape(tail) == shape(edited)


def edited_bundle(entries, units, template):
    """Recheck the frozen base, then the exact position set and each local delta."""
    require(prove(template, units), "ACTOR_BASE", "原始人物模块证明不匹配", 4)
    originals = {(n, pos, f): draft for n, pos, f, draft in template}
    result = set()
    for entry in entries:
        n, pos, f, text = identity(entry)
        draft = originals.pop((n, pos, f), None)
        require(draft is not None and (text == draft or
                (n != "Widgets Text" and display_edit(draft, text))),
                "ACTOR_EDIT", "位置、动态逻辑或依赖发生变化", 4)
        result.add(identity(entry))
    require(not originals, "ACTOR_MISSING", "编辑模块缺少位置", 4)
    return result


class ActorChecks(PassageChecks):
    @classmethod
    def bound(cls, rows, units, *, editable=False):
        require(all(r["kind"] == "passage" and r["decision"] == "review" and not r["translation"]
                    for r in rows) and len({r["id"] for r in rows}) == len(rows)
                and prove([[r["name"], r["pos"], r["original"], r["actor_draft"]] for r in rows], units),
                "ACTOR_SCOPE", "独立人物模块的原文、位置、修复稿或 Widget 配套不完整", 3)
        checks = cls({})
        checks.editable = editable
        return checks

    def explicit(self, row, value):
        if self.editable and row["name"] != "Widgets Text" and display_edit(row["actor_draft"], value):
            return []
        return [] if row["actor_draft"] == value else ["actor_binding"]


def identity(entry):
    return entry["pN"], entry["pos"], entry["f"], entry["t"]


def proven_subset(entries, units):
    """One fixed contract inside a larger payload. No exemptions for its neighbours."""
    from .omission_migration import HIDDEN
    selected = [identity(e) for e in entries
                if e["pN"] == "Widgets Text" or any(w in e["t"] for w in HIDDEN.values())]
    return set(selected) if len(selected) == 920 and prove(selected, units) else set()


def preview_rows(rows, entries, *, deferred=()):
    """Return projected rows, leaving the review ledger untouched."""
    from .review import HARD
    from .omission_migration import HIDDEN
    todo = {(n, p, f): t for n, p, f, t in entries}
    require(len(todo) == len(entries), "MODULE_DUPLICATE", "模块位置重复", 3)
    output, ids = [], []
    for r in rows:
        k = r["name"], r["pos"], r["original"]
        if r["kind"] == "passage" and k in todo:
            value = todo.pop(k)
            require(r["decision"] == "review" and r["id"] not in deferred and not r["translation"]
                    and not HARD.intersection(r["issues"]),
                    "MODULE_CONFLICT", "已有决定或目标冲突，不能用模块覆盖", 3, row=r["id"])
            if k[0] != "Widgets Text":
                old = value
                for wrapper in HIDDEN.values():
                    old = old.replace(wrapper, "")
                require(r["candidates"] == [old], "MODULE_SOURCE", "原位置候选已改变", 3, row=r["id"])
            ids.append(r["id"])
            r = dict(r, translation=value)
        output.append(r)
    require(not todo, "MODULE_MISSING", "部分模块位置未找到，不能部分合并", 3)
    return output, ids
