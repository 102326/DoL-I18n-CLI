"""V0.2: only exclude bodies of mutually exclusive, enclosing if/switch arms."""
import re
from functools import lru_cache
from itertools import chain

from dol_i18n.macros import MACRO
from dol_i18n.mixed_migration import trace

# Refuse uncertain tokenization, loops, callbacks and alternative control syntax.
RISK = re.compile(r'<!--|/\*|/%|"""|\{\{\{|\\|<(?i:script|style|html|nowiki|textarea)\b|@@')
DYNAMIC = re.compile(r'/?(?:endif|endswitch|endlink|for|repeat|timed|done|defer|script|include|capture|'
                     r'append|prepend|html|nowiki|event|do|type|listbox|break|continue)\b', re.I)
WRAPS = set("link button linkreplace linkappend linkprepend replace addinlineevent silently nobr".split())
ARMS = {"if": ("elseif", "else"), "switch": ("case", "default")}
ACTOR = re.compile(r'person|pronoun|npc|actor|speaker|<<[hH](?:e|is|im)>>', re.I)
STATE = re.compile(r'[$_]\w|<<\s*(?:set|unset|run|print|remember|forget)\b', re.I)


@lru_cache(maxsize=96)
def parse(body):
    stack, groups = [], []
    unsafe = bool(RISK.search(body))
    raw = MACRO.sub("", body)
    unsafe |= bool(re.search(r"<(?!<)[a-zA-Z][^<>]*<<", body))
    unsafe |= bool(re.search(r"<<|>>|\[\[|\]\]|<[^>]*$", raw))
    for m in MACRO.finditer(body):
        token = m[1].strip()
        name = token.split()[:1]
        if not name or name[0].lower() in ("cases", "else-if") or token.startswith("else if "):
            return None
        name = name[0]
        if DYNAMIC.match(token):
            unsafe = True
        if name in ARMS or name in WRAPS:
            if name in ARMS and token == name:
                return None
            stack.append((name, [m]))
        elif name in ("elseif", "else", "case", "default"):
            if not stack or name not in ARMS.get(stack[-1][0], ()):
                return None
            if (name in ("elseif", "case")) != (token != name):
                return None
            marks = stack[-1][1]
            if marks[-1][1].strip() in ("else", "default"):
                return None
            marks.append(m)
        elif name.startswith("/") and name != "/widget":
            if not stack or stack[-1][0] != token[1:]:
                return None
            key, marks = stack.pop()
            if key in ARMS:
                groups.append(marks+[m])
        elif re.match(r"/?(?:if|else|elseif|switch|case|default)\b", token, re.I):
            return None
    return None if stack else (unsafe, groups)


def view(body, at, end):
    parsed = parse(body)
    if parsed is None:
        return None
    unsafe, groups = parsed
    path, cuts = [], []
    for group in reversed(groups):
        if not group[0].end() <= at < group[-1].start():
            continue
        switch = group[0][1].strip().split()[0] == "switch"
        for j, (left, right) in enumerate(zip(group, group[1:])):
            if switch and j == 0:
                if at < right.start():
                    return None
                continue
            if left.end() <= at < right.start():
                path.append(tuple(t[0] for t in group[:j+1]))
            else:
                cuts.append((left.end(), right.start()))
    # Retain every condition, the active arm, and code outside the enclosing if.
    chunks, last = [], 0
    for start, stop in sorted(cuts):
        chunks.append(body[last:start])
        last = stop
    chunks.append(body[last:])
    return unsafe, path, chunks, body[:at], body[end:]


def delta(a, b):
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end = 0
    while end < min(len(a), len(b))-start and a[-1-end] == b[-1-end]:
        end += 1
    return chain(a[start:len(a)-end], b[start:len(b)-end])


def classify(old, new, f):
    a, b = [view(text, i, i+len(f)) for text, i in (old, new)]
    if a is None or b is None:
        return "unparsed"
    if a[1] != b[1]:
        return "condition"
    if a[0] or b[0]:
        return "uncertain_context"
    if a[1] and a[2] == b[2] and old != new:
        return "sibling_only"
    if trace(a[3]) == trace(b[3]):
        return "suffix_only"
    changed = list(delta(trace(a[3]), trace(b[3])))
    if any(ACTOR.search(t) for t in changed):
        return "actor_signal"
    if any(STATE.search(t) for t in changed):
        return "state_signal"
    return "other_prefix"
