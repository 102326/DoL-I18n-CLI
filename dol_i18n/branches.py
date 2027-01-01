"""Local evidence for sibling if arms and unchanged widget definitions."""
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


# Only complete, line-delimited widget definitions. Never infer a boundary from
# the two neighbouring preview lines or from a closing tag alone.
_WIDGET = re.compile(r'(?m)^<<widget "([a-zA-Z_]\w*)"(?: container)?>>|<</widget>>[ \t]*$')
_UNCERTAIN = re.compile(
    r'<<\s*(?:include|script|run|timed|defer|repeat|done|replace|capture|append|prepend|for)\b'
    r'|\b(?:Wikifier|eval)\s*\(|<<\s*endwidget\b', re.I)
_LITERAL = re.compile(r"""[\w \t.,!?:'"“”‘’…—，。！？、：；（）()-]+""")


def _widgets(unit):
    if not unit.widget or unit.host not in ("exact", "trimmed") or unit.source.strip() != unit.body.strip():
        return {}
    source = unit.source
    marks = list(_WIDGET.finditer(source))
    if (not marks or len(marks) % 2 or
            len(re.findall(r"<<\s*/?\s*widget\b", source, re.I)) != len(marks)):
        return {}
    blocks = {}
    end = 0
    for start, close in zip(marks[::2], marks[1::2]):
        name = start[1]
        gap = source[end:start.start()]
        if (not name or name in blocks or close[1] or
                not re.fullmatch(r"(?:\s|<!--[^<>\n]*-->|/\*[^*\n]*\*/)*", gap)):
            return {}
        end = close.end()
        block = source[start.start():end]
        if any(block.count(a) != block.count(b) for a, b in
               (("<!--", "-->"), ("/*", "*/"), ("/%", "%/"))):
            return {}
        blocks[name] = (start.start(), end, block, gap)
    return {} if source[end:].strip() else blocks


_FIELD = r"_[A-Za-z]\w*(?:\.\w+)*"
_READ = re.compile(rf"print {_FIELD}(?: or {_FIELD})*")
_LINK = re.compile(r"link \[\[([\w .'-]+)\|[\w .'-]+\]\]")


def _effects(line):
    """Keep executable tokens verbatim except simple reads and static link destinations."""
    rest = _SPAN.sub("", MACRO.sub("", line))
    if re.search(r"[<>\[\]{}$]|@@|/\*|/%|\*/|%/|\x60", rest) or _UNCERTAIN.search(line):
        return None
    effects = []
    for token in MACRO.findall(line):
        if _READ.fullmatch(token):
            continue
        link = _LINK.fullmatch(token)
        effects.append(("link", link[1]) if link else token)
    return effects


def widget_scopes(old, new):
    """Restrict the proof to unchanged definitions before the first edit."""
    if old.path != new.path or old.header != new.header:
        return []
    a, b = _widgets(old), _widgets(new)
    if not a or list(a) != list(b) or any(a[n][3] != b[n][3] for n in a):
        return []
    changed = [n for n in a if a[n][2] != b[n][2]]
    if not changed:
        return []
    # Do not infer independence from missing literal edges for new code,
    # deferred execution or dynamic dispatch in the edited lines.
    for n in changed:
        left, right = a[n][2].splitlines(), b[n][2].splitlines()
        if len(left) != len(right) or left[0] != right[0]:
            return []
        for x, y in zip(left, right):
            if x != y:
                original = _effects(x)
                if original is None or original != _effects(y):
                    return []
    # A literal call in either direction (also through a local helper) makes
    # the definitions related. This does not establish global reachability.
    related = set(changed)
    edges = {}
    for n in a:
        bodies = a[n][2] + "\n" + b[n][2]
        edges[n] = set(re.findall(r"<<\s*([a-zA-Z_]\w*)\b", bodies)) & a.keys()
    while True:
        more = {n for n in a if edges[n] & related}
        more.update(m for n in related for m in edges[n])
        if more <= related:
            break
        related.update(more)
    return [(start, end, name, changed) for name, (start, end, block, _) in b.items()
            if end <= b[changed[0]][0] and name not in related and not _UNCERTAIN.search(block)]


def widget_witness(scopes, before, after, prior, row, translation):
    text, pos = row["original"], row["position"]
    if (not scopes or prior["position"] != pos or prior["pos"] != row["pos"]
            or not all(_LITERAL.fullmatch(t) and not _UNSAFE.search(t) and "_" not in t
                       for t in (text, translation))):
        return None
    for start, end, name, changed in scopes:
        if start < pos and pos + len(text) < end:
            for unit in (before, after):
                if (unit.source.find(text) != pos or unit.source.rfind(text) != pos
                        or unit.body.find(text) != unit.body.rfind(text)
                        or unit.locate(text, pos) != row["pos"]):
                    return None
            return dict(widget=name, changed=changed, start=start, end=end)
    return None
