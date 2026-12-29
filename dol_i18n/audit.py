"""Review-oriented second scan. It never calls the primary extractor."""
from __future__ import annotations

import re
from html.parser import HTMLParser

from .macros import MACRO, display_spans

VISIBLE = {"title", "placeholder", "alt", "aria-label", "aria-description", "data-label"}
DISPLAY = re.compile(r"\b(?:textContent|innerText|innerHTML|outerHTML|title|hint|description|"
                     r"placeholder|alt|message|label|return|alert|confirm|prompt|append|"
                     r"createTextNode|insertAdjacentHTML|text|aria-label)\b", re.I)
STRING = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\\])*)\1""")
LETTERS = re.compile(r"[a-zA-Z\u3400-\u9fff]")
COMMENT = re.compile(r"<!--.*?-->|/\*.*?\*/|/%.*?%/|<style\b[^>]*>.*?</style\s*>", re.I | re.S)


def blank(m):
    return re.sub(r"[^\n]", " ", m.group())


# Preserve literal strings and line positions. Suppress comments and likely regex
# literals before looking for user-facing strings. This is not a JS parser.
JS_PART = re.compile(
    r"""(?P<quote>["'`])(?:\\[\s\S]|(?!(?P=quote))[^\\])*(?P=quote)"""
    r"|(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r"|(?P<regex>(?:^|[=(:,;!&|?{}\[]|\breturn)\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\\n\[])+/[a-z]*)",
    re.M
)


_JS_OVERRIDE = re.compile(
    r"""\bMacro\s*\.\s*(?:add|delete)\s*\(\s*["'](?P<name>\w+)["']\s*[,)]|""" + JS_PART.pattern, re.M)


def macro_overrides(text):
    """Literal registrations or removals in supplied scripts, excluding quoted examples."""
    if "Macro" in text:
        for match in _JS_OVERRIDE.finditer(text):
            if match["name"]:
                yield match["name"]


def mask_script(text):
    return JS_PART.sub(lambda m: m.group() if m["quote"] else blank(m), text)


class Attributes(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hits = {}

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and (key in VISIBLE or key == "value" and tag == "input"):
                if LETTERS.search(value):
                    self.hits.setdefault(self.getpos()[0], set()).add("attr:"+key)


def audit_unit(unit):
    covered = {row["line"] for row in unit.rows}
    stripped = mask_script(unit.source) if unit.kind == "js" else COMMENT.sub(blank, unit.source)
    html = Attributes()
    if unit.kind == "passage" and "<" in stripped:
        try:
            html.feed(MACRO.sub(blank, stripped))
            html.close()
        except (ValueError, AssertionError):
            yield dict(path=unit.path, name=unit.name, line=unit.first, state="manual",
                       signals=["html_parse"], kind=unit.kind)
    script = False
    for offset, line in enumerate(stripped.splitlines()):
        number = unit.first + offset
        signals = set(html.hits.get(offset+1, ()))
        stripped_line = line.strip()
        if not stripped_line:
            continue
        if "<<script" in line:
            script = True
        if unit.kind in ("js", "css") or script:
            if script:
                line = mask_script(line)
            if not stripped_line.startswith(("//", "/*", "*")):
                literals = [m.group(2) for m in STRING.finditer(line) if LETTERS.search(m.group(2))]
                if literals and (DISPLAY.search(line) or unit.kind == "css" and "content:" in line):
                    signals.add("script_text")
                elif literals and any(" " in s for s in literals):
                    signals.add("string_candidate")
            if "<</script>>" in line:
                script = False
        else:
            for m in MACRO.finditer(line):
                code = m.group(1).strip()
                if display_spans(code, passage=unit.name):
                    signals.add("macro_label")
                elif STRING.search(code) and re.match(r"(set|run)\s+", code):
                    signals.add("macro_candidate")
            if "[[" in line:
                signals.add("link")
            text = MACRO.sub("", line)
            text = re.sub(r"<[/!?a-zA-Z][^>]*>|\[\[.*?\]\]|&[\w#]+;|[$_][\w.]+", "", text)
            if LETTERS.search(text):
                signals.add("text")
        state = None
        if number not in covered and signals:
            state = "manual" if signals <= {"string_candidate", "macro_candidate"} else "missing"
        elif number in covered and not signals:
            state = "possible_nontext"
        elif signals and number in covered and any(s.startswith("attr:") for s in signals):
            state = "attribute_line"
        if state:
            yield dict(path=unit.path, name=unit.name, kind=unit.kind, line=number,
                       state=state, signals=sorted(signals))
