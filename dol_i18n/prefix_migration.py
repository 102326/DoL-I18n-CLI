"""Trial-only evidence for a stable prefix of an untagged Passage."""
from collections import defaultdict
import re

from .common import sha
from .macros import MACRO
from .pronouns import _PRESERVED
from .validation import EMBEDDED

# Delayed or repeated execution could make later changes affect earlier text.
_UNSAFE = re.compile(
    r'<<\s*/?(?:for|repeat|capture|linkreplace|append|prepend|replace|include|script|'
    r'timed|defer|done|widget|silently|run|goto|addinlineevent|eventpool|type|'
    r'linkappend|linkprepend|next|back|return|do|redo|button)\b|'
    r'\b(?:eval|Wikifier)\s*\(|\x60|<script|<nowiki|"""|/\*|/%|<!--', re.I)
_NAME = re.compile(r'<<widget "([A-Za-z_]\w*)">>')
_ANY = re.compile(r"""<<\s*widget\s+["']?([A-Za-z_]\w*)""", re.I)
_LINK = re.compile(r"<<\s*(/?)\s*link\b", re.I)
_BARE = re.compile(r"<<([A-Za-z_]\w*)>>")


def renames(left, right):
    """Only bare calls to uniquely defined, byte-identical renamed widgets."""
    def index(host):
        defs = defaultdict(list)
        for n, body in host.passages.items():
            for m in _ANY.finditer(body):
                opening = _NAME.match(body, m.start())
                value = None
                if n in host.widgets and opening:
                    end = body.find("<</widget>>", opening.end())
                    if end >= 0 and not _ANY.search(body, opening.end(), end):
                        value = (n, opening[1], body[opening.end():end])
                defs[m[1].lower()].append(value)
        return {k: v[0] for k, v in defs.items() if len(v) == 1 and v[0]}

    a, b = index(left), index(right)
    return {a[k][1]: b[k][1] for k in a.keys() & b.keys()
            if a[k][1] not in _PRESERVED and b[k][1] not in _PRESERVED
            and a[k][0] == b[k][0] and a[k][1] != b[k][1] and a[k][2] == b[k][2]}


def stable_prefix(old, new, aliases):
    if old == new or _UNSAFE.search(old) or _UNSAFE.search(new):
        return None
    # Compare every opaque token, including later variables, branches and links.
    # A rename explains a later difference only; never rewrite the new host.
    before, after = ([m[0] for m in EMBEDDED.finditer(s)] for s in (old, new))
    if len(before) != len(after):
        return None
    used = {}
    for x, y in zip(before, after):
        if x == y:
            continue
        call = _BARE.fullmatch(x)
        if not call or call[1] not in aliases or y != "<<" + aliases[call[1]] + ">>":
            return None
        used[call[1]] = aliases[call[1]]
    scope = _common_prefix(old, new)
    return dict(scope, aliases=used) if scope else None


def _common_prefix(old, new):
    end = 0
    for a, b in zip(old.splitlines(True), new.splitlines(True)):
        if a != b:
            break
        end += len(a)
    if end == 0:
        return None
    return dict(prefix_end=end, prefix_sha256=sha(new[:end]))


def prefix_witness(scope, before, after, prior, row):
    f = row["original"]
    if (not before.untagged or not after.untagged or prior["pos"] != row["pos"]
            or prior["position"] != row["position"] or not f.strip() or "\n" in f):
        return None
    pos = row["position"] + after.shift
    if pos != prior["position"] + before.shift:
        return None
    body = after.body
    if (pos < 0 or not body.startswith(f, pos)
            or any(u.body.find(f) != pos or u.body.rfind(f) != pos for u in (before, after))):
        return None
    # A link body runs on a later click, not when this prefix is first rendered.
    depth = 0
    for tag in _LINK.finditer(body, 0, pos):
        depth += -1 if tag[1] else 1
        if depth < 0:
            return None
    if depth:
        return None
    # Preserve an extra complete line. Never use a truncated neighbor summary.
    end = body.find("\n", pos+len(f))
    following = body.find("\n", end+1)
    if not pos <= end < following < scope["prefix_end"] or not body[following:].strip():
        return None
    return dict(scope, old_pos=prior["pos"], offset=pos)


# Only display text read on first pass. Later actions may differ, so do not
# infer safety for delayed text, scripts, raw arguments, or reusable widgets.
_DELAY = re.compile(
    r'<<\s*/?\s*(?:linkreplace|click|mouseover|repeat|redo|type|cycle|listbox|'
    r'event|on|actions|linkappend|linkprepend|textbox|textarea|newcycle)\b|'
    r'<<\s*/\s*(?!(?:if|switch|link)\s*>>)|<<\s*end[A-Za-z_]\w*\b|'
    r'<(?:script|style|textarea|code|pre|html)\b|\\\r?\n|\{\{\{|@@', re.I)
_PROSE = re.compile(r"""[a-zA-Z0-9 \t.,!?'"“”‘’…\-–—:;()]+""")
_CHINESE = re.compile(r"""[\u3400-\u9fff0-9a-zA-Z \t，。！？、：；“”‘’「」『』…—（）·～.,!?'"()\-]+""")


def display_scope(old, new):
    if old == new or any(_UNSAFE.search(s) or _DELAY.search(s) for s in (old, new)):
        return None
    return _common_prefix(old, new)


def display_witness(scope, before, after, prior, row, text):
    f = row["original"]
    # Dynamic expressions (including nested macros) need separate ownership
    # and execution evidence. Do not import helpers from a reference package.
    # Standalone labels lack sentence context (e.g. a clothing term).
    if not (_PROSE.fullmatch(f) and _CHINESE.fullmatch(text)
            and re.search(r"[a-zA-Z][ \t]+[a-zA-Z]", f) and re.search("[\u3400-\u9fff]", text)):
        return None
    proof = prefix_witness(scope, before, after, prior, row)
    if not proof:
        return None
    pos, body = proof["offset"], after.body
    start = body.rfind("\n", 0, pos)
    end = body.find("\n", pos+len(f))
    if start < 0 or body[start+1:end].strip() != f.strip():
        return None
    low = body.rfind("\n", 0, start)+1
    high = body.find("\n", end+1)
    chunk = body[low:high]
    if (not all(v.strip() for v in chunk.split("\n"))
            or any(u.body.find(chunk) != u.body.rfind(chunk) for u in (before, after))):
        return None
    prefix = MACRO.sub("", body[:start])
    if ("<<" in prefix or prefix.rfind("<") > prefix.rfind(">")
            or prefix.rfind("[[") > prefix.rfind("]]") or "''" in text):
        return None
    return dict(proof, display_sha256=sha(chunk))
