"""Reviewed DoL lower-clothing display names. Never evaluate dictionary code."""
from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath
import re

from . import pronouns
from .common import require, sha
from .macros import MacroContext
from .sources import astrals, codepoint, offset16

# Exact compiler bodies from 0.5.12.11 and 0.5.12.13. Recheck the constructor,
# initialization, trimming and the name table before pinning another build.
TABLE = "clothing-lower.js"
PINS = {
    "base-clothing/clothing-lower.js": {"80c247d52c3920e5cb774452a506cc924dafa11f1f91d1520a362e95039e8efc"},
    "base-clothing/ClothesItem.js": {"dba0bd5b4118ca8b9df82ecbbe582f5ef1c15ea95e58c44a6265d6a1677eda28"},
    "base-clothing/init.js": {"5ff158120ba0cfa5a39f842fc7b5089411d4bdedeacd61e47a084807b1c5f631"},
    "03-JavaScript/ingame.js": {
        "9fce6c28800aae93e2315008c7da1afa5f21d6d0f274e538925f73ec79efa418",
        "e953734fc2aa8f86c72800040ce6f2e05d9af8ca1adb03dc4e038ced7948367e",
    },
}

NAME = "$worn.lower.name"
LOCAL = "$worn.lower.cn_name_cap"
# SugarCube's escaped print. No expression or identifier comes from the translator.
FALLBACK = ('<<- (typeof $worn.lower.cn_name_cap === "string" && '
            '$worn.lower.cn_name_cap) || $worn.lower.name>>')
_NAME = re.compile(r'name_cap: "[^"\\\r\n]+",')
_LINE = re.compile(r'^[ \t]*(' + _NAME.pattern + r')[ \t]*$', re.M)
_APPEND = re.compile(r'[ \t]*cn_name_cap:[ \t]*"([A-Za-z0-9\u3400-\u9fff]{1,64})",')
_EN = re.compile(r"""[a-zA-Z0-9 \t.,!?"'“”‘’…—–()-]*""")
_ZH = re.compile(r"""[\u3400-\u9fff0-9 \t，。！？、：；“”‘’「」『』…—（）·～.,!?"()-]*""")


def addition(original, value):
    """Preserve the complete English property, including its trailing comma."""
    if not _NAME.fullmatch(original) or not value.startswith(original):
        return False
    extra = _APPEND.fullmatch(value, len(original))
    return bool(extra and re.search(r"[\u3400-\u9fff]", extra[1]))


def guarded(original, translated):
    """Only one complete read surrounded by literal prose. No author-supplied code."""
    if original.count(NAME) != 1 or translated.count(LOCAL) != 1:
        return None
    left, right = original.split(NAME)
    a, b = translated.split(LOCAL)
    if (not _EN.fullmatch(left+right) or not _ZH.fullmatch(a+b)
            or not re.search("[a-zA-Z]", left+right) or not re.search(r"[\u3400-\u9fff]", a+b)
            or re.match(r"\.?[a-zA-Z0-9_(]", right) or re.match(r"[0-9(]", b)
            or re.search(r"""''|"{2}|\?[a-zA-Z]""", original+"\n"+translated)):
        return None
    return a+FALLBACK+b


def shape(kind, name, original, value, errors):
    """A detached ZIP can prove exactly this much, never the host or the position."""
    if (kind == "js" and name == TABLE and errors == ["script_structure"]
            and addition(original, value)):
        return "field"
    if (kind == "passage" and errors == ["variable", "macro", "delimiter"]
            and value.count(FALLBACK) == 1):
        if guarded(original, value.replace(FALLBACK, LOCAL)) == value:
            return "fallback"
    return None


class Context:
    """The actual compiled inputs, shared by matching, review and exact replay."""

    def __init__(self, units):
        self.fields = {}
        self.passages = {}
        scripts = defaultdict(list)
        for unit in units:
            if unit["kind"] == "js":
                scripts[unit["name"]].append(unit)
            elif (unit["kind"] == "passage" and unit.get("untagged")
                  and ("header" not in unit or unit["header"] == ":: "+unit["name"])
                  and unit.get("host") in pronouns.COMPILED and NAME in unit["body"]):
                self.passages[unit["name"]] = unit["body"]
        for path, hashes in PINS.items():
            group = scripts[PurePosixPath(path).name]
            if len(group) != 1:
                return
            unit = group[0]
            if (unit.get("path") != path or unit.get("script_path") != path
                    or unit.get("host") not in pronouns.COMPILED or sha(unit["body"]) not in hashes):
                return
        body = scripts[TABLE][0]["body"]
        extra = astrals(body)
        self.fields = {offset16(extra, m.start(1)): m[1] for m in _LINE.finditer(body)}

    def allows(self, role, name, pos, original):
        if not self.fields or pos < 0:
            return False
        if role == "field":
            return name == TABLE and self.fields.get(pos) == original
        if role != "fallback" or name not in self.passages or name == pronouns.WIDGETS:
            return False
        body = self.passages[name]
        start = codepoint(astrals(body), pos)
        if start < 0 or body.find(original) != start or body.rfind(original) != start:
            return False
        end = start+len(original)
        macros = MacroContext(body, name)
        return pronouns.direct_line(macros, start, end, macros.around(start, end))


def paired(roles):
    require("fallback" not in roles or "field" in roles, "LOWER_PROVIDER",
            "下装中文名读点缺少同包内已核对的字段，请恢复字段或移除对应读点", 3)
