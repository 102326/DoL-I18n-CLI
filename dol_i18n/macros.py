"""SugarCube macro boundaries and known display slots, without evaluation.

Offsets are into the original macro body. Keep the quotes and all non-display
bytes, including the condition, argument separators, destinations and setters.
"""
from __future__ import annotations

from bisect import bisect_right
import re
from typing import NamedTuple, Optional


_STRING = r'"(?:\\[^\r\n]|[^"\\\r\n])*"' r"|'(?:\\[^\r\n]|[^'\\\r\n])*'"
_TEMPLATE = r"\x60(?:\\[^\r\n]|[^\x60\\])*\x60"
_BRACKET = r"\[(?:[<>]?[Ii][Mm][Gg])?\["
_WIKI = _BRACKET + r"(?:[^\]\r\n]|\](?!\]))*\]\]"
_COMMENT = r"/\*(?:[^*]|\*(?!/))*\*/|//[^\n]*\n"
# A >> inside a quoted argument, wiki link or block comment is not an end
# delimiter. A pair of opening brackets alone can also start a JS matrix.
# Only consume it as wiki markup when the entire token matches.
MACRO = re.compile(
    rf"""<<((?:{_STRING}|{_TEMPLATE}|{_WIKI}|{_COMMENT}"""
    rf"""|[^"'\x60<>\[/]|<(?!<)|>(?!>)|(?!{_WIKI})\[|/(?![*/]))*)>>"""
)
LINK = re.compile(r"\[\[(.*?)\]\]")
_HEAD = re.compile(r"\s*(=|-|[a-zA-Z]\w*(?=\s|$))\s*")
_LITERAL = re.compile(_STRING)
_ARG = re.compile(rf"(?:{_STRING}|[a-zA-Z0-9_$][\w.$\[\]]*)(?=\s|$)", re.ASCII)
_SPACE = re.compile(r"\s*")
# Backticks in print expressions are template literals. Backticks in normal
# macro arguments instead evaluate the code inside them.
_RESULT = rf"(?:{_STRING}|{_TEMPLATE})"
_VALUE = re.compile(_RESULT)
_LIST = rf"\s*{_RESULT}(?:\s*,\s*{_RESULT})*(?:\s*,)?\s*"
_ARRAY = rf"\[{_LIST}\]"
_CHOICE = re.compile(
    rf"(?:[$_]\w+\s*\+\s*)?(?:either\s*\({_LIST}\)"
    rf"|{_ARRAY}(?:\[random\(\d+,\s*\d+\)\]|\.(?:pluck|random)\(\)))"
)
_OPEN_CHOICE = re.compile(rf"either\s*\(\s*(?:{_RESULT}\s*,\s*)*")
_TERM = rf"(?:{_RESULT}|[$_]\w+(?:\.\w+)*)"
_CONCAT = re.compile(rf"{_TERM}(?:\s*\+\s*{_TERM})+", re.ASCII)
_BRANCH = re.compile(rf"(.+?)\?\s*({_RESULT})\s*:\s*")
_CONDITION = re.compile(rf"(?:{_STRING}|[\w$.\[\](), \t!<>]|===?(?!=)|\?\.)+", re.ASCII)
_EXPRESSION_ARG = re.compile(rf"{_TEMPLATE}(?=\s|$)")
_TIPS = re.compile(rf"setup\.tips\.\w+\s+to\s+{_ARRAY}", re.ASCII)
_TIME_OR_PRICE = re.compile(r"\((?=[0-9? .:£-]*[:£])[0-9? .:£-]+\)")
_DYNAMIC_LINK = re.compile(r"""[(){}\[\]\x60$"\\;=+*/]|\.\w|(?<!\w)_\w""")

# SC button/link variants and DoL widgets with a literal first label. Notably,
# skill_difficulty also uses its label to look up a state key.
_FIRST = {
    "link", "button", "linkreplace", "linkappend", "linkprepend", "note", "dialog",
    "startOptionsComplexityButton", "settingsTabButton", "subsectionSettingsTabButton",
    "numberStepper", "insufficientQuantity", "hypnosisText", "possessedWord",
    "gagged_speech", "alarmstate",
}

# Fields read by the respective display widgets. Museum names also construct
# passage destinations; challenge keys select logic. Neither is a label.
_TABLES = {
    ("Traits", "_traitLists"): {"title", "name", "text"},
    ("MuseumAntiques", "_museumAntiqueText"): {"journal", "journalName", "museum", "hint"},
    ("Widgets variablesStatic", "setup.hopelessCycleChallenges"): {"name", "desc1", "desc2"},
}
_ASSIGN = re.compile(r"([\w.]+)\s+(?:to|=)\s+([\[{])")
# A complete literal property on its own line. Skip comments and other strings
# as tokens so a lookalike property inside a template cannot open a slot.
_FIELD = re.compile(
    rf"^[ \t]*(\w+)[ \t]*:[ \t]*({_RESULT})[ \t]*,?[ \t]*\r?$|{_COMMENT}|{_RESULT}", re.M
)
_TEMP = re.compile(r"_text_output\s+(?:to|=|\+=)\s+(.+)", re.S)
_SLIDER = re.compile(rf"(?:(?:{_STRING}|[\w.$\[\]-]+)\s+){{5}}\{{")
_CALLBACK = re.compile(
    rf"(?P<value>^[ \t]*value:\s*\w+\s*=>\s*\{{)"
    rf"|^[ \t]*return[ \t]+(?:\w+[ \t]*[<>]=?[ \t]*\d+\s*\?\s*(?P<yes>{_RESULT})\s*:\s*)?"
    rf"(?P<label>{_RESULT})(?:;[ \t]*\r?$|(?=[ \t]*\r?\n[ \t]*\}}))"
    rf"|{_COMMENT}|{_RESULT}|=>|\bfunction\b|[{{}}/]", re.M
)
_INTERPOLATION = re.compile(r"\$\{(?:\w+|\d+\s*-\s*\w+)\}")

# Social -> relation-text. Match the complete, fixed data shape before
# selecting text. The same names in arbitrary objects or callbacks are opaque.
_RELATIONS = set("""_policeCrimeConfig _policeEvidenceConfig _orphanageMoodConfig
_teacherRepConfig _studentRepConfig _crossdressRepConfig _hermRepConfig _prisonMoodConfig
_guardRepConfig _inmateRepConfig _dockRepConfig _pirateStatusConfig _farmHorseRepConfig
_farmPigRepConfig _farmCattleRepConfig _farmDogRepConfig _farmSabotageConfig""".split())
_METRIC = r"(?:\$\w+(?:\.\w+)*|crimeSum(?:History|Current)\(\))"
_RELATION_HEADER = re.compile(
    rf'(_\w+Config)=\{{currentValue:{_METRIC},(?:secondaryValue:{_METRIC},)?'
    r'(?:preText:"",)?(?:postText:"",)?states:\['
)
_STATE = r'\{requiredValue:-?\d+,color:"",(?:preText:"",)?description:""(?:,postText:"")?\}'
_STATES = rf'{_STATE}(?:,{_STATE})*,?'
_GROUP = rf'\{{requiredValue:-?\d+,secondaryStates:\[{_STATES}\]\}}'
_LEVELS = re.compile(rf'(?:{_STATES}|{_GROUP}(?:,{_GROUP})*,?)\]\}}')
_DESCRIPTION = re.compile(rf'\b(?:preText|postText|description)\s*:\s*({_RESULT})|{_RESULT}')


def _relation_labels(args, start, opening):
    # Normalize for recognition only. Offsets and non-display bytes come
    # from the untouched original, including whitespace and quotation marks.
    shape = re.sub(r"\s+", "", _VALUE.sub('""', args))
    head = _RELATION_HEADER.match(shape)
    if not head or head[1] not in _RELATIONS:
        return []
    if opening:
        if head.end() != len(shape):
            return []
    elif not _LEVELS.fullmatch(shape, head.end()):
        return []
    return [(start+m.start(1)+1, start+m.end(1)-1) for m in _DESCRIPTION.finditer(args)
            if m[1] and "${" not in m[1]]


def _slider_labels(code, start):
    # Only the sixth argument's value callback returns HTML for showValue().
    # Do not infer anything from a return in a setter or nested function.
    options = _SLIDER.match(code, start)
    if not options:
        return []
    depth, active, labels = 1, False, []
    for token in _CALLBACK.finditer(code, options.end()):
        if token["value"]:
            if depth != 1:
                return []
            active = True
            depth += 1
        elif token[0] == "{":
            depth += 1
        elif token[0] == "}":
            depth -= 1
            if depth == 0:
                return labels
            if depth == 1:
                active = False
        elif token[0] == "/" or active and token[0] in ("=>", "function"):
            return []
        elif active and token["label"]:
            for side in ("yes", "label"):
                if token[side] and "${" not in _INTERPOLATION.sub("", token[side]):
                    labels.append((token.start(side)+1, token.end(side)-1))
    return []


def _temporary(args, start):
    write = _TEMP.fullmatch(args)
    if not write:
        return []
    return _output(write[1], start + write.start(1))


def _assignment(args, start, passage, output):
    if output and args.startswith("_text_output"):
        return _temporary(args, start)
    if passage == "Widgets Tips" and _TIPS.fullmatch(args):
        return _literals(args, start)
    table = _ASSIGN.match(args)
    if not table or not args.endswith("]" if table[2] == "[" else "}"):
        return []
    fields = _TABLES.get((passage, table[1]))
    reasons = passage == "Widgets variablesStatic" and table[1] == "setup.badEndReasonText"
    if not fields and not reasons:
        return []
    return [(start + m.start(2)+1, start + m.end(2)-1) for m in _FIELD.finditer(args)
            if m[1] and (reasons or m[1] in fields) and "${" not in m[2]]


def link_label(body):
    """Return the label span within [[...]], never an implicit destination."""
    main = body.partition("][")[0]
    separators = list(re.finditer(r"->|<-|\|", main))
    if len(separators) != 1:
        return None
    sep = separators[0]
    if not main[:sep.start()].strip() or not main[sep.end():].strip():
        return None
    span = (sep.end(), len(main)) if sep[0] == "<-" else (0, sep.start())
    # The engine tries evalText on the wiki label. Keep expression-like labels
    # opaque; ordinary duration suffixes and unchanged nested widgets are common.
    label = main[slice(*span)]
    if _LITERAL.fullmatch(label):
        return span[0]+1, span[1]-1
    label = MACRO.sub("", label)
    return None if _DYNAMIC_LINK.search(_TIME_OR_PRICE.sub("", label)) else span


def _condition(expr):
    # The guard must end before '?'. A choice used *inside* a call or index
    # (lookup(flag ? "k1" : "k2")) supplies keys, not display strings.
    if not _CONDITION.fullmatch(expr):
        return False
    tokens = _LITERAL.sub("X", expr)
    if re.search(r"\bto\b", tokens):
        return False
    stack = []
    closers = {"(": ")", "[": "]"}
    for ch in tokens:
        if ch in closers:
            stack.append(closers[ch])
        elif ch in ")]" and (not stack or stack.pop() != ch):
            return False
    return not stack


def _output(expr, start):
    """Only literal results, never strings used to compute the result."""
    if expr.startswith("(") and expr.endswith(")"):
        inner = expr[1:-1]
        start += 1 + len(inner) - len(inner.lstrip())
        expr = inner.strip()
    if _VALUE.fullmatch(expr) or _CHOICE.fullmatch(expr) or _CONCAT.fullmatch(expr):
        return _literals(expr, start)
    pos, labels = 0, []
    while branch := _BRANCH.match(expr, pos):
        if not _condition(branch[1]):
            return []
        labels.extend(_literals(branch[2], start + branch.start(2)))
        pos = branch.end()
        if _VALUE.fullmatch(expr, pos):
            return labels + _literals(expr[pos:], start+pos)
    return []


def _literals(text, start):
    return [(start + m.start()+1, start + m.end()-1) for m in _VALUE.finditer(text)
            if "${" not in m[0]]


def display_spans(code, *, passage="", output=False, opening=False):
    head = _HEAD.match(code)
    if not head:
        return []
    name, start = head[1], head.end()
    if name == "set" and passage == "Social":
        return _relation_labels(code[start:], start, opening)
    if opening:
        # Source-less structural inspection only. Require the recognisable
        # beginning of a literal choice list or the options object.
        if name in ("=", "-", "print") and _OPEN_CHOICE.fullmatch(code, start):
            return _literals(code[start:], start)
        if name != "numberStepper" or not code.rstrip().endswith("{"):
            return []
    if name in ("=", "-", "print"):
        return _output(code[start:].rstrip(), start)
    if name == "set":
        return _assignment(code[start:].rstrip(), start, passage, output)
    if name == "numberslider":
        return _slider_labels(code, start)
    if name in ("link", "button"):
        expression = _EXPRESSION_ARG.match(code, start)
        if expression:
            return _output(expression[0][1:-1], start+1)
        wiki = LINK.match(code, start)
        if wiki:
            span = link_label(wiki[1])
            return [(wiki.start(1)+span[0], wiki.start(1)+span[1])] if span else []
    if name not in _FIRST and name not in ("option", "insufficientStat", "fadeText", "pluralise"):
        return []
    first = _ARG.match(code, start)
    if not first:
        return []
    if name in _FIRST:
        return [(start+1, first.end()-1)] if _LITERAL.fullmatch(first[0]) else []
    # Restrict positional rules to unambiguous, whitespace-separated arguments.
    second = _ARG.match(code, _SPACE.match(code, first.end()).end())
    if not second:
        return []
    if name == "option":
        # A single label or a label followed by "selected" is also the value.
        value = second[0]
        if _LITERAL.fullmatch(value):
            if value[1:-1] == "selected" or "\\" in value:
                return []
        elif not re.fullmatch(r"true|false|null|undefined|[0-9]+", value):
            return []
        return [(start+1, first.end()-1)] if _LITERAL.fullmatch(first[0]) else []
    if name == "insufficientStat":
        slots = [second]
    elif name == "fadeText":
        slots = [first, second]
    else:
        # pluralise derives English inflection from the singular unless both
        # forms are supplied. Do not translate a lone stem.
        third = _ARG.match(code, _SPACE.match(code, second.end()).end())
        if not third:
            return []
        slots = [second, third]
    return [(m.start()+1, m.end()-1) for m in slots] if all(_LITERAL.fullmatch(m[0]) for m in slots) else []


class Frame(NamedTuple):
    left: str = ""
    right: str = ""
    passage: str = ""
    output: bool = False
    literals: Optional[tuple] = None
    standalone: bool = False


def literal_at(text, pos):
    return _VALUE.match(text, pos)


def _display_widget(body, tags):
    """Bounded DoL idiom: temporary output expressions, then a direct display.

    Keep assignments opaque if the same temporary acts as a condition, a
    lookup key, or an argument to another consumer. Never infer from its name.
    """
    writes = 0
    printed = False
    for code in tags:
        if code.startswith("set ") and _temporary(code[4:], 0):
            if printed:
                return False
            writes += 1
        elif code in ("print _text_output", "= _text_output"):
            if printed or not writes:
                return False
            printed = True
        elif not code or code.split(maxsplit=1)[0] not in {
                "widget", "/widget", "silently", "/silently", "if", "elseif", "else",
                "/if", "switch", "case", "default", "/switch"}:
            return False
    return printed and body.count("text_output") == writes+1


class MacroContext:
    """Find macros cut by the edges of a TypeB span (including mid-line spans)."""

    def __init__(self, body, passage=""):
        self.body = body
        self.passage = passage
        self.starts = []
        self.ends = []
        self.outputs = {}
        self.slots = {}
        widget = None
        for m in MACRO.finditer(body):
            self.starts.append(m.start())
            self.ends.append(m.end())
            if m[1].startswith("widget "):
                widget = len(self.starts)-1
            if widget is not None and m[1] == "/widget":
                block = body[self.starts[widget]:m.end()]
                if "_text_output" in block:
                    tags = (t[1].strip() for t in MACRO.finditer(block))
                    if _display_widget(block, tags):
                        self.outputs.update(dict.fromkeys(range(widget, len(self.starts)), widget))
                widget = None

    def around(self, start, end):
        i = bisect_right(self.starts, start)-1
        j = bisect_right(self.starts, end)-1
        output = i in self.outputs and self.outputs.get(j) == self.outputs[i]
        # Long tables may yield hundreds of rows. Index the outer macro once,
        # then compare complete quoted tokens in each interior row. Fall back
        # to the enclosing text if a row cuts a literal or a wiki label.
        if i >= 0 and i == j and self.starts[i] < start and end < self.ends[i]:
            base = self.starts[i]+2
            if i not in self.slots:
                code = self.body[base:self.ends[i]-2]
                self.slots[i] = display_spans(code, passage=self.passage, output=output)
            spans = []
            for a, b in self.slots[i]:
                a, b = base+a, base+b
                if a > end or b < start:
                    continue
                if a <= start or b >= end or self.body[a-1] not in "\"'\x60":
                    break
                spans.append((a-start, b-start))
            else:
                return Frame(literals=tuple(spans))
        left = self.body[self.starts[i]:start] if i >= 0 and self.ends[i] > start else ""
        right = self.body[end:self.ends[j]] if j >= 0 and self.starts[j] < end < self.ends[j] else ""
        return Frame(left, right, self.passage, output)
