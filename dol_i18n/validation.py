"""Conservative checks for structural changes in a translated line."""
from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser

from . import pronouns
from .audit import VISIBLE, JS_PART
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


def check_span(macros, start, original, value, *, reviewed=False):
    """The same occurrence proof is required during analysis, review and replay."""
    end = start + len(original)
    frame = macros.around(start, end)
    errors = check(original, value, frame=frame)
    if reviewed and errors:
        proof = pronouns.change(macros.passage, original, value, errors)
        if proof and pronouns.direct_line(macros, start, end, frame):
            return [], proof
    return errors, None


class PassageChecks:
    """One index per passage. Never trust a CSV or package to declare its own context."""

    def __init__(self, bodies, *, reviewed=()):
        self.bodies = dict(bodies)
        self.indices = {}
        self.reviewed = frozenset(reviewed)

    @classmethod
    def from_units(cls, units):
        passages = [u for u in units if u["kind"] == "passage"]
        eligible = pronouns.reviewed_units(passages)
        return cls(((u["name"], u["body"]) for u in passages),
                   reviewed=(u["name"] for u in passages
                             if eligible and u.get("host") in pronouns.COMPILED))

    def check(self, row, value):
        return self.inspect(row, value)[0]

    def inspect(self, row, value, *, allow_pronouns=True):
        name = row["name"]
        if row["kind"] == "passage" and row["pos"] >= 0 and name in self.bodies:
            if name not in self.indices:
                body = self.bodies[name]
                self.indices[name] = MacroContext(body, name), astrals(body)
            macros, extra = self.indices[name]
            start = codepoint(extra, row["pos"])
            if start >= 0 and macros.body.startswith(row["original"], start):
                return check_span(macros, start, row["original"], value,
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
