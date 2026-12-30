"""Conservative checks for structural changes in a translated line."""
from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser

from . import elision, lower_names, pronouns
from .audit import VISIBLE, JS_PART
from .common import utf16
from .macros import Frame, LINK, MACRO, MacroContext, display_spans, link_label, literal_at
from .sources import astrals, codepoint

VARIABLE = re.compile(r"(?<![A-Za-z0-9])(?:[$_][a-zA-Z_]\w*(?:\.\w+|\[[^\]\n]*\])*)", re.ASCII)
FORMAT = re.compile(r"\$\{[^{}]+\}|\{\{[^{}]+\}\}|\{(?:[0-9]+|[a-zA-Z_]\w*)(?::[^{}]+)?\}|"
                    r"%(?:\d+\$)?[+0-9.]*[dsifouxX]|\\(?:[nrtbfv'\"`\\]|x\w{2}|u\w{4})")
TAG = re.compile(r"</?[a-zA-Z][\w:-]*(?:\s+(?:[^'\"<>]|\"[^\"]*\"|'[^']*')*)?\s*/?>")
EMBEDDED = re.compile(
    rf"{MACRO.pattern}|{LINK.pattern}|{TAG.pattern}|(?a:{VARIABLE.pattern})|{FORMAT.pattern}"
    r"|\\.|[\\<>\[\]\x60]|@@|/\*|\*/|/%|%/|&#\w+;"
)


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes = []

    def handle_starttag(self, tag, attrs):
        self.nodes.append((tag, [(k, None if k in VISIBLE else v) for k, v in attrs]))

    def handle_endtag(self, tag):
        self.nodes.append(("/"+tag, []))


def _html(text):
    parser = Structure()
    parser.feed("".join(TAG.findall(MACRO.sub("", text))))
    parser.close()
    return parser.nodes


def _link(s):
    span = link_label(s)
    return (s[:span[0]], s[span[1]:]) if span else (s,)


def _label(value):
    if "<<" in value and "<<" in MACRO.sub("", value):
        return value
    return bool(value.strip()), tuple(m[0] for m in EMBEDDED.finditer(value))


def _fragment(original, translation, spans):
    """Only the proven literals may change. Re-lex the quotes in the candidate."""
    old, new = 0, 0
    for start, end in spans:
        fixed = original[old:start-1]
        if not translation.startswith(fixed, new):
            return False
        token = literal_at(translation, new+len(fixed))
        if not token or token[0][0] != original[start-1]:
            return False
        if _label(original[start:end]) != _label(token[0][1:-1]):
            return False
        old, new = end+1, token.end()
    return original[old:] == translation[new:]


def _macro(s, frame=Frame(), *, opening=False):
    # Preserve markup, nested code and substitutions in their own output slot.
    parts = []
    pos = 0
    for start, end in display_spans(s, passage=frame.passage, output=frame.output or frame.standalone,
                                    opening=opening):
        parts.extend((s[pos:start], _label(s[start:end])))
        pos = end
    return (*parts, s[pos:])


def _macros(text, frame):
    result = []
    pos = 0
    for m in MACRO.finditer(text):
        if "<<" in text[pos:m.start()]:
            # A nested icon can be the first complete tag on a stepper's
            # opening line. Inspect the entire outer tail below.
            break
        result.append(_macro(m[1], frame))
        pos = m.end()
    if "<<" in text[pos:]:
        if not frame.standalone:
            return text
        tail = text[pos:].partition("<<")[2]
        result.append(("open", _macro(tail, frame, opening=True)))
    return result


def _script(s):
    # Quoted display strings may change. Outside them the program must be identical.
    return JS_PART.sub(lambda m: m["quote"]*2 if m["quote"] else m.group(), s)


def check_script(name, pos, original, value, keys=None):
    errors = check(original, value, "js")
    if errors or not lower_names.CLOTHING.fullmatch(name):
        return errors
    if keys is None or pos < 0:  # A detached package can only see complete properties.
        keys, pos = lower_names.key_positions(original), 0
    for a, b in zip(JS_PART.finditer(original), JS_PART.finditer(value)):
        if a["quote"] and a[0] != b[0] and pos + utf16(original[:a.start()]) in keys:
            return ["clothing_key"]
    return []


def check_span(macros, start, original, value, *, reviewed=False, person_labels=False,
               display_parents=None):
    """The same occurrence proof is required during analysis, review and replay."""
    end = start + len(original)
    frame = macros.around(start, end)
    errors = check(original, value, frame=frame)
    if not errors and lower_names.changed_fragment(macros.body, start, end, value):
        return ["worn_fragment"], None
    if reviewed and errors:
        if display_parents is not None and not frame.output:
            hidden = elision.positions(original, value)
            if hidden and pronouns.direct_line(macros, start, end, frame, display_parents=display_parents):
                return [], {"elided": hidden}
        proof = pronouns.change(macros.passage, original, value, errors, person_labels=person_labels)
        if proof and pronouns.direct_line(macros, start, end, frame):
            return [], proof
    return errors, None


class PassageChecks:
    """One index per passage. Never trust a CSV or package to declare its own context."""

    def __init__(self, bodies, *, reviewed=(), keys=None, person_labels=False, shared=False, displays=None):
        self.bodies = dict(bodies)
        self.indices = {}
        self.reviewed = frozenset(reviewed)
        self.person_labels = person_labels
        self.shared = shared
        self.displays = displays or {}
        self.keys = keys or {}

    @classmethod
    def from_units(cls, units):
        units = list(units)
        passages, keys = [], {}
        for u in units:
            if u["kind"] == "passage":
                passages.append(u)
            elif u["kind"] == "js" and lower_names.CLOTHING.fullmatch(u["name"]):
                keys.setdefault(u["name"], set()).update(lower_names.key_positions(u["body"]))
        eligible = pronouns.reviewed_units(passages)
        person_labels = eligible and pronouns.person_host(units)
        shared = person_labels and pronouns.shared_host(units)
        return cls(((u["name"], u["body"]) for u in passages), keys=keys,
                   person_labels=person_labels, shared=shared,
                   displays=elision.contexts(units) if shared else None,
                   reviewed=(u["name"] for u in passages
                             if eligible and u.get("host") in pronouns.COMPILED))

    def check(self, row, value):
        return self.inspect(row, value)[0]

    def explicit(self, row, value):
        """Only deliberate decisions may use the extra shared display strings."""
        errors = self.inspect(row, value, explicit=True)[0]
        if (self.shared and row["kind"] == "passage" and row["name"] == pronouns.WIDGETS
                and row.get("path") == pronouns.WIDGET_PATH
                and pronouns.shared_edit(row["pos"], row["original"], value, errors)):
            return []
        return errors

    def inspect(self, row, value, *, allow_pronouns=True, explicit=False):
        name = row["name"]
        if row["kind"] == "js":
            return check_script(name, row["pos"], row["original"], value, self.keys.get(name)), None
        if row["kind"] == "passage" and row["pos"] >= 0 and name in self.bodies:
            if name not in self.indices:
                body = self.bodies[name]
                self.indices[name] = MacroContext(body, name), astrals(body)
            macros, extra = self.indices[name]
            start = codepoint(extra, row["pos"])
            if start >= 0 and macros.body.startswith(row["original"], start):
                return check_span(macros, start, row["original"], value,
                                  display_parents=self.displays.get(name) if explicit else None,
                                  person_labels=self.person_labels,
                                  reviewed=allow_pronouns and name in self.reviewed)
        return check(row["original"], value, row["kind"]), None


def check(original, translation, kind="passage", *, frame=Frame()):
    if not isinstance(translation, str) or not translation.strip():
        return ["empty"]
    if original.strip() == translation.strip():
        return ["untranslated"]
    errors = []
    if "\0" in translation or any(original.count(c) != translation.count(c) for c in "\r\n"):
        errors.append("line_break")
    for name, pattern in (("variable", VARIABLE), ("placeholder", FORMAT)):
        if Counter(pattern.findall(original)) != Counter(pattern.findall(translation)):
            errors.append(name)
    if kind in ("js", "css"):
        if _script(original) != _script(translation):
            errors.append("script_structure")
    left, right = frame.left, frame.right
    if left or right:
        original = left + original + right
        translation = left + translation + right
    if (kind == "passage" and "variable" not in errors and ("$worn." in original or "$worn." in translation)
            and lower_names.read_order(original) != lower_names.read_order(translation)):
        errors.append("worn_order")
    same_macros = (_fragment(original, translation, frame.literals) if frame.literals is not None
                   else _macros(original, frame) == _macros(translation, frame))
    if not same_macros:
        errors.append("macro")
    if [_link(m) for m in LINK.findall(original)] != [_link(m) for m in LINK.findall(translation)]:
        errors.append("link_target")
    if any(original.count(c) != translation.count(c) for c in ("<<", ">>", "[[", "]]")):
        errors.append("delimiter")
    try:
        if _html(original) != _html(translation):
            errors.append("html")
    except (ValueError, AssertionError):
        errors.append("html")
    return errors
