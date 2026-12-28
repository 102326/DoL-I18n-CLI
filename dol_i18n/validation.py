"""Conservative checks for structural changes in a translated line."""
from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser

from .audit import MACRO, STRING, VISIBLE, JS_PART

VARIABLE = re.compile(r"(?<![A-Za-z0-9])(?:[$_][a-zA-Z_]\w*(?:\.\w+|\[[^\]\n]*\])*)", re.ASCII)
FORMAT = re.compile(r"\$\{[^{}]+\}|\{\{[^{}]+\}\}|\{(?:[0-9]+|[a-zA-Z_]\w*)(?::[^{}]+)?\}|"
                    r"%(?:\d+\$)?[+0-9.]*[dsifouxX]|\\(?:[nrtbfv'\"`\\]|x\w{2}|u\w{4})")
LINK = re.compile(r"\[\[(.*?)\]\]")
TAG = re.compile(r"</?[a-zA-Z][\w:-]*(?:\s+(?:[^'\"<>]|\"[^\"]*\"|'[^']*')*)?\s*/?>")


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
    body, _, setter = s.partition("][")
    if "->" in body:
        return ("->", body.rsplit("->", 1)[1], setter)
    if "<-" in body:
        return ("<-", body.split("<-", 1)[0], setter)
    if "|" in body:
        return ("|", body.rsplit("|", 1)[1], setter)
    return ("direct", body, setter)


def _macro(s):
    head = s.split(maxsplit=1)[0] if s.strip() else ""
    if head.lower() in ("link", "button", "linkreplace", "linkappend", "linkprepend",
                        "option", "note", "dialog", "tooltip", "print", "=", "-"):
        # Preserve program expressions and link destinations. A variable as first
        # argument must not cause the next quoted (destination) string to be masked.
        arg = s.lstrip()[len(head):].lstrip()
        if STRING.match(arg):
            s = STRING.sub(lambda m: m[1] + m[1], s, count=1)
        s = LINK.sub("[[...]]", s)
    return s


def _script(s):
    # Quoted display strings may change. Outside them the program must be identical.
    return JS_PART.sub(lambda m: m["quote"]*2 if m["quote"] else m.group(), s)


def check(original, translation, kind="passage"):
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
    if [_macro(m) for m in MACRO.findall(original)] != [_macro(m) for m in MACRO.findall(translation)]:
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
