"""Prove one plain prose edit unreachable from another arm of the same if."""
from __future__ import annotations

import re

from .macros import MACRO


_PROSE = re.compile(r"""[a-zA-Z0-9 \t.,!?"'“”‘’…—-]+""")
_BARE = re.compile(r"<<[a-zA-Z][a-zA-Z0-9_]*>>")
_UNSAFE = re.compile(
    r'''/\*|/%|<!--|"""|\{\{|@@|\\|`|''|//|\?[a-zA-Z]|'''
    r'''<<(?:widget|script|run|include|capture|silently|for|switch|case|default|endif|endlink|'''
    r'''timed|repeat|defer|done|replace|append|prepend|nobr|nowiki|html)\b''', re.I)
_SPAN = re.compile(r'<span class="[a-zA-Z0-9_-]+">[^<>]*</span>|<br>')


def _arms(lines, edit):
    """Return disjoint sibling ranges. Unknown boundaries invalidate the entire proof."""
    stack, result = [], {}
    seen = set()
    for i, line in enumerate(lines):
        tokens = MACRO.findall(line)
        rest = MACRO.sub("", line)
        if re.search(r"[<>\[\]]", _SPAN.sub("", rest)):
            return {}
        link = False
        for order, token in enumerate(tokens):
            if not token or "<<" in token or ">>" in token or token[0].isspace():
                return {}
            name = token.split()[0]
            if not re.fullmatch(r"/?[a-zA-Z][a-zA-Z_0-9]*", name):
                return {}
            # SugarCube also accepts <<endNAME>>. Do not treat arbitrary
            # standalone names beginning with "end" as container closers.
            if name.startswith("end") and name[3:] in seen:
                return {}
            seen.add(name)
            if name in ("link", "/link"):
                if link == (name == "link"):
                    return {}
                link = not link
                continue
            if name not in ("if", "elseif", "else", "/if"):
                if name.startswith("/") or name.lower() in ("if", "elseif", "else"):
                    return {}
                continue
            if (rest.strip() or order != 0 or len(tokens) > 2
                    or len(tokens) == 2 and not tokens[1].startswith("set ")
                    or name in ("if", "elseif") and not token[len(name):].strip()
                    or name in ("else", "/if") and token != name):
                return {}
            if name == "if":
                stack.append(([i], False))
                continue
            if not stack:
                return {}
            starts, has_else = stack.pop()
            if name != "/if":
                if has_else:
                    return {}
                starts.append(i)
                stack.append((starts, name == "else"))
            elif starts[0] < edit < i:
                changed = max(k for k in starts if k < edit)
                for arm, stop in zip(starts, starts[1:]+[i]):
                    if arm != changed:
                        for number in range(arm+1, stop):
                            result[number] = (starts[0], arm, changed, edit)
        if link:
            return {}
    return {} if stack else result


def siblings(old, new):
    """Use actual source and host text, never the truncated review previews."""
    for unit in (old, new):
        if (not unit.untagged or unit.host not in ("exact", "trimmed")
                or unit.header != ":: "+unit.name or unit.source.strip() != unit.body.strip()):
            return {}
    a, b = old.source.split("\n"), new.source.split("\n")
    if len(a) != len(b) or _UNSAFE.search(old.source) or _UNSAFE.search(new.source):
        return {}
    edits = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(edits) != 1:
        return {}
    edit = edits[0]
    if not all(_PROSE.fullmatch(s) and re.search("[a-zA-Z]", s) for s in (a[edit], b[edit])):
        return {}
    # Both lines are inert text. Every delimiter and executable token is unchanged.
    return _arms(b, edit)


def witness(arms, before, after, prior, row, translation):
    index = row["line"] - after.first
    if index not in arms or prior["line"] - before.first != index:
        return None
    text = row["original"]
    if (_BARE.findall(text) != _BARE.findall(translation) or _UNSAFE.search(translation)
            or text.startswith("<<") != translation.lstrip().startswith("<<")):
        return None
    for value in (text, translation):
        literal = _BARE.sub("", value)
        if re.search(r"[<>\[\]$_{}`\\]|@@|/\*|/%|\?[a-zA-Z]", literal):
            return None
    for unit, item in ((before, prior), (after, row)):
        pos = item["position"]
        if (unit.source[unit.source.rfind("\n", 0, pos)+1:pos].strip()
                or unit.source[pos+len(text):].split("\n", 1)[0].strip()
                or unit.source.find(text) != pos or unit.source.rfind(text) != pos
                or unit.body.find(text) != unit.body.rfind(text) or unit.locate(text, pos) != item["pos"]):
            return None
    return dict(zip(("block", "arm", "changed_arm", "edit"), (after.first+i for i in arms[index])))
