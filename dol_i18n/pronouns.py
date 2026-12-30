"""Narrow Chinese pronoun rules for the reviewed DoL Widgets Text passage."""
from __future__ import annotations

import re

from .audit import macro_overrides
from .common import sha


# Compiled passage, identical in the reviewed 0.5.12.11 and 0.5.12.13 inputs.
# Re-audit the widgets and their scratch variables before adding another body.
WIDGET_SHA256 = "1ccc56bf65e64e0b4f936ea552db820d88e709cc3ec1ff065f509fef1c840325"
WIDGETS = "Widgets Text"
WIDGET_PATH = "base-system/text.twee"
COMPILED = ("exact", "trimmed")
_OPTIONAL = frozenset(("his", "he", "him", "himself", "hes"))
# These calls may change the selected actor or consume their introduction.
# Require every surviving token, including case, in its original order.
_ACTORS = frozenset("person1 person2 person3 person4 person5 person6".split())
_PRESERVED = _ACTORS | _OPTIONAL | frozenset(
    "He His Him Hers hers Hes He_Short person persons personname personsimple personssimple".split())
_CALL = re.compile(r"<<([a-zA-Z][a-zA-Z_0-9]*)>>")
_REDEFINITION = re.compile(r"""<<widget\s+["']?(?:""" + "|".join(sorted(_PRESERVED)) + r")\b")
_UNSAFE = re.compile(
    r"text_output|<<(?:widget|silently|capitalise|script|capture|timed|repeat|done|include|"
    r"replace|append|prepend|defer)\b|<(?:script|style|nowiki|code|pre)\b|\"\"\"", re.I)
_NONPROSE = re.compile(r'<(?:script|style|nowiki|code|pre|textarea)\b|"""', re.I)
# A missing closer must not make a known container look like a standalone call.
# Restrict this extra check to explicitly marked display edits.
_DISPLAY_CONTAINERS = frozenset(
    "nobr widget addinlineevent silently capture script replace append prepend "
    "linkappend linkprepend linkreplace done timed repeat type".split())
_EN = re.compile(r"""[A-Za-z0-9 \t.,!?'"“”‘’…\-–—:;()]*""")
_ZH = re.compile(r"""[\u3400-\u9fff0-9 \t，。！？、：；“”‘’「」『』…—（）·～.,!?'"()\-]*""")
_GENDER = re.compile("[他她它祂牠男女]")
_SET = re.compile(r"""<<set _text_output to "([A-Za-z' ]+)">>""")
# Each line appears once in person and once in personsimple in the pinned
# passage. Never translate the actor, description, role or selector itself.
PERSON_LABELS = {
    '<<set _text_output += ($npcadult is 1 ? "man" : "boy")>>':
        '<<set _text_output += ($npcadult is 1 ? "男人" : "男孩")>>',
    '<<set _text_output += ($npcadult is 1 ? "woman" : "girl")>>':
        '<<set _text_output += ($npcadult is 1 ? "女人" : "女孩")>>',
    '<<set _text_output += "person">>': '<<set _text_output += "人">>',
}
_PERSON_MACROS = frozenset("person personsimple set print if elseif else silently widget".split())
# Explicit review options, indexed in the pinned compiled UTF-16 passage.
# In particular, the third "them" belongs to another widget. The case and
# position are part of the proof. Never consult the gender of actor zero.
SHARED = {
    25492: ("his:n", '<<set _text_output to "the">>', '<<set _text_output to "对方">>'),
    27718: ("He:intro", '<<person>><<set _text_output to "The " + _text_output>>',
            '<<person>><<set _text_output to  "" + _text_output>>'),
    28792: ("His:n", '<<set _text_output to "The">>', '<<set _text_output to "对方">>'),
    31020: ("him:n", '<<set _text_output to "them">>', '<<set _text_output to "对方">>'),
    31081: ("him:t", '<<set _text_output to "them">>', '<<set _text_output to "他们">>'),
}


def shared_host(units):
    """Additional script check, after reviewed_units() and person_host()."""
    names = {"his", "His", "him", "He", "he", "capitalise", "personselect"}
    return all(names.isdisjoint(macro_overrides(u["body"])) for u in units if u["kind"] == "js")


def shared_edit(pos, original, translation, errors):
    return errors == ["macro"] and pos in SHARED and SHARED[pos][1:] == (original, translation)


# Compare the old translation. Never generate a string from this table.
_WORDS = {
    "he": "他", "his": "他", "him": "他", "he's": "他", "himself": "他自己",
    "she": "她", "her": "她", "hers": "她", "she's": "她", "herself": "她自己",
    "it": "它", "its": "它", "it's": "它", "itself": "它自己",
    "they": "他们", "them": "他们", "their": "他们", "theirs": "他们", "they're": "他们",
    "themself": "他们自己", "themselves": "他们自己", "the": "", "one": "其中一个", "one is": "其中一个",
}


def reviewed(passages):
    """Only a unique, compiled definition authorizes the DoL-specific changes."""
    found = False
    for name, body, host in passages:
        if name == WIDGETS:
            if found or host not in COMPILED or sha(body) != WIDGET_SHA256:
                return False
            found = True
        elif "<<widget" in body and _REDEFINITION.search(body):
            return False
    return found


def reviewed_units(units):
    return reviewed((u["name"], u["body"], u.get("host")) for u in units if u["kind"] == "passage")


def person_host(units):
    """Additional provenance for the two append sites, after reviewed()."""
    found = False
    for unit in units:
        if unit["kind"] == "passage" and unit["name"] == WIDGETS:
            if found or unit.get("path") != WIDGET_PATH or not unit.get("widget"):
                return False
            found = True
        elif unit["kind"] == "js" and not _PERSON_MACROS.isdisjoint(macro_overrides(unit["body"])):
            return False
    return found


def change(passage, original, translation, errors, *, person_labels=False):
    """Describe a possible exception. A detached ZIP can prove only this shape."""
    if errors == ["macro"] and passage == WIDGETS:
        if person_labels and original in PERSON_LABELS and PERSON_LABELS[original] == translation:
            return {"output": "person_label"}
        m = _SET.fullmatch(original)
        if m and m[1].lower() in _WORDS and translation == (
                '<<set _text_output to "' + _WORDS[m[1].lower()] + '">>'):
            return {"output": m[1]}
    if errors != ["macro", "delimiter"] or passage == WIDGETS:
        return None
    a, b = _CALL.split(original), _CALL.split(translation)
    before, after = a[1::2], b[1::2]
    # A partial removal of one of several identical calls is ambiguous.
    missing = set(before) - set(after)
    if (not missing or not missing <= _OPTIONAL or not set(after) <= _PRESERVED
            or [word for word in before if word not in missing] != after):
        return None
    # Keep standalone possessives, unresolved objects and sentence fragments.
    # A subject/determiner must introduce visible prose, not a second call.
    if ({"him", "himself"} & missing and not set(after) - _ACTORS) or any(
            word in missing and word in ("he", "his", "hes") and not re.match(r"[ \t]+[A-Za-z]", tail)
            for word, tail in zip(before, a[2::2])):
        return None
    # A change of speaker in the middle can make an omitted possessive
    # ambiguous even when the surviving tokens have exactly the same order.
    actors = [name for name in before if name in _ACTORS]
    if actors and (actors != before[:1] or bool(a[0].strip()) != bool(b[0].strip())
                   or translation.rstrip().endswith("<<" + actors[0] + ">>")):
        return None
    source, text = "".join(a[::2]), "".join(b[::2])
    if (not _EN.fullmatch(source) or not re.search("[A-Za-z]", source)
            or not _ZH.fullmatch(text) or not re.search("[\u3400-\u9fff]", text)
            or _GENDER.search(text) or re.search(r"""\?[A-Za-z]|''|"{2}""", original + "\n" + translation)):
        return None
    return {"omitted": [word for word in before if word in missing]}


def _narration(macros, start, extra=None):
    """Limit surrounding containers to ordinary control flow, never unknown payloads."""
    body = macros.body
    tags = []
    close = set() if extra is None else set(_DISPLAY_CONTAINERS)
    prev = 0
    for a, b in zip(macros.starts, macros.ends):
        if body.find("<<", prev, a) != -1:
            return False
        parts = body[a+2:b-2].split(None, 1)
        if not parts:
            return False
        name = parts[0]
        if name.startswith("/"):
            close.add(name[1:])
        tags.append((a, name))
        prev = b
    if body.find("<<", prev) != -1:
        return False
    stack = []
    inside_widget = False
    for pos, name in tags:
        if name.startswith("/"):
            if not stack or stack[-1][1] != name[1:]:
                return False
            opening, parent = stack.pop()
            if opening < start < pos:
                if parent not in ("if", "for", "switch", "nobr") and parent not in (extra or ()):
                    return False
                if parent == "widget":
                    inside_widget = True
                if parent == "addinlineevent" and not any(k == "widget" for _, k in stack):
                    return False
        elif name in close or name in ("if", "for", "switch", "link", "button"):
            stack.append((pos, name))
    return not stack and ("widget" not in (extra or ()) or inside_widget)


def direct_line(macros, start, end, frame, *, display_parents=None):
    """Check a whole line and its surrounding containers before editing pronouns."""
    body = macros.body
    if frame.left or frame.right or frame.literals is not None:
        return False
    stop = body.find("\n", end)
    if (body[body.rfind("\n", 0, start)+1:start].strip()
            or body[end:stop if stop >= 0 else None].strip()):
        return False
    if frame.passage == WIDGETS:
        return True
    # Deleting an old call needs the whole scratch-consumer exclusion. The
    # opt-in display form keeps every write, even inside a reviewed widget.
    if (_UNSAFE if display_parents is None else _NONPROSE).search(body):
        return False
    # A visibly plain line can still be inside an outer link, tag or comment.
    for left, right in (("[[", "]]"), ("/*", "*/"), ("/%", "%/"), ("<!--", "-->"),
                        ("{{{", "}}}"), ("<", ">"), ("<<link", "<</link"), ("<<button", "<</button")):
        if body.rfind(left, 0, start) > body.rfind(right, 0, start):
            return False
    return _narration(macros, start, display_parents)
