"""Trial-only display rows at the same offset inside an unchanged live Widget."""
from bisect import bisect_right
from collections import Counter
import re

from .actor_migration import PINS
from .branches import _UNCERTAIN
from .common import STORY, sha, require
from .macros import MACRO
from .prefix_migration import _PROSE, _CHINESE
from .pronouns import _PRESERVED
from .sources import astrals, codepoint, offset16
from .validation import EMBEDDED
from .widget_index import definitions

_LITERAL = re.compile(r'<<set _text_output to "([^"]+)">>')
_RAW = re.compile(r"""<<\s*(?:link|button|type|done|event|html|nowiki|capture|script|defer|textbox|addinlineevent)\b|"""
                  r'<script|<style|<textarea|<pre\b|<code\b|\[\[|"{3}|\x60|@@', re.I)
_NAME = re.compile(r"""<<\s*widget\s+["']?([a-zA-Z_]\w*(?:-\w+)*)""")


def inventory(host, *, extended=False):
    counts, index = Counter(), {}
    for name, body in host.passages.items():
        if "<<" not in body:
            continue
        blocks, opaque = definitions(body) if name in host.widgets else ({}, [])
        # New syntax is available to the review index first. Keep historical
        # automatic migration cohorts unchanged until each consumer is verified.
        if not extended and any("-" in key for key in blocks):
            blocks = {}
        if not blocks:
            keys = _NAME.findall(body)
            counts.update(keys if extended else (k.split("-", 1)[0] for k in keys))
            continue
        counts.update(blocks.keys())
        index[name] = blocks, opaque
    return counts, index


def output_leaf(block):
    # Allow only branch selectors, literal scratch writes and a final read.
    terminal = re.search(r'(?:<<print _text_output>>|<</silently>>_text_output)\s*<</widget>>$', block)
    if not terminal:
        return False
    code = block[:terminal.start()]
    if "_text_output" in _LITERAL.sub("", code):
        return False
    for m in MACRO.finditer(code):
        key = m[1].split()[:1]
        if _LITERAL.fullmatch(m[0]):
            continue
        if not key or key[0] not in ("widget", "/widget", "silently", "/silently", "switch",
                                    "/switch", "case", "default", "if", "else", "elseif", "/if"):
            return False
    return True


def neighborhood(body, extra, pos, f):
    start = codepoint(extra, pos)
    if start < 0 or not body.startswith(f, start) or "\n" in f:
        return None
    line = body.rfind("\n", 0, start)
    end = body.find("\n", start + len(f))
    if line < 0 or end < 0:
        return None
    low = body.rfind("\n", 0, line)+1
    high = body.find("\n", end+1)
    chunk = body[low:high if high >= 0 else len(body)]
    if not all(v.strip() for v in chunk.split("\n")) or body.find(chunk) != body.rfind(chunk):
        return None
    return chunk, start-low


def outside_links(block, at, f):
    """Fixed pair only. Match complete sibling link containers, never their payloads."""
    from .prefix_migration import _UNSAFE, _DELAY
    header = MACRO.match(block)
    if (not header or not re.fullmatch(r"""widget\s+["']\w+["']""", header[1])
            or not block.endswith("<</widget>>") or not block.startswith(f, at)
            or len(f.split()) < 3):
        return False
    body = block[header.end():-len("<</widget>>")]
    # endevent is a game widget in base-combat/end.twee, not an endNAME closer.
    if _UNSAFE.search(body) or _DELAY.search(body.replace("<<endevent>>", "")):
        return False
    rest = MACRO.sub("", body)
    if _RAW.search(rest) or re.search(r"<<|>>|\]\]|<[^>]*\bon\w+\s*=", rest, re.I):
        return False
    stack = []
    links = 0
    link_start = 0
    for m in MACRO.finditer(body):
        parts = m[1].split()
        if not parts or "<<" in m[1] or ">>" in m[1]:
            return False
        key = parts[0]
        if key in ("if", "switch", "link"):
            if key == "link":
                if "link" in stack or not re.fullmatch(r"link \[\[[^\[\]\r\n]+\]\]", m[1]):
                    return False
                links += 1
                link_start = header.end()+m.start()
            stack.append(key)
        elif key.startswith("/"):
            if key == "/link" and link_start <= at < header.end()+m.end():
                return False
            if len(parts) != 1 or not stack or stack.pop() != key[1:]:
                return False
        elif key in ("else", "elseif", "case", "default"):
            if not stack or stack[-1] != ("if" if key in ("else", "elseif") else "switch"):
                return False
        elif _RAW.search(m[0]) or key.lower().startswith("link"):
            return False
    return bool(links and not stack)


def display(block, at, f, t, opaque, start, *, linked_line=False):
    if _UNCERTAIN.search(block) or (_RAW.search(block) and not linked_line) or "''" in f+t:
        return None
    # SugarCube expands ?name templates even without <<...>> markup.
    if re.search(r"\?[a-zA-Z_]", f) or re.search(r"\?[a-zA-Z_]", t):
        return None
    left, right = _LITERAL.fullmatch(f), _LITERAL.fullmatch(t)
    end = at+len(f)
    if block[block.rfind("\n", 0, at)+1:end].strip() != f.strip() or block[end:].split("\n", 1)[0].strip():
        return None
    prefix = MACRO.sub("", block[:at])
    if prefix.rfind("<") > prefix.rfind(">"):
        return None
    if any(i < start+end and j > start+at and not (left and i == start+at and j == start+end)
           for i, j in opaque):
        return None
    if linked_line:
        if not outside_links(block, at, f):
            return None
        mode = "outside_link"
    elif left and right and output_leaf(block):
        f, t = left[1], right[1]
        mode = "terminal_output"
    elif not left and not right:
        mode = "line"
    else:
        return None
    if (_PROSE.fullmatch(f) and _CHINESE.fullmatch(t) and re.search("[a-zA-Z]", f)
            and re.search("[\u3400-\u9fff]", t)):
        return mode


def control_trace(body):
    """Only scratch literal values may change, never the sequence of operations."""
    return [None if _LITERAL.fullmatch(m[0]) else m[0] for m in EMBEDDED.finditer(body)]


def recover(pins, before, after, old, data, ledger, occupied):
    if pins != PINS:
        return {}
    a, x = inventory(before)
    b, y = inventory(after)
    wanted = {n for n in x.keys() & y.keys() if before.passages[n] != after.passages[n]}
    rows = {}
    for row in data["rows"]:
        if row["kind"] == "passage" and row["name"] in wanted:
            k = row["name"], row["pos"], row["original"]
            rows[k] = None if k in rows else row
    old_counts = Counter((n, f) for kind, n, _, f in old if kind == "passage" and n in wanted)
    indexes = {}
    found = {}
    for ref, rec in zip(data["refs"], ledger):
        n = ref["name"]
        if (n not in wanted or ref["source"] != "mod" or ref.get("group") != STORY or ref.get("reason")
                or rec["id"] != ref["id"] or rec["status"] != "unresolved"):
            continue
        if n not in indexes:
            blocks = x[n][0]
            indexes[n] = (list(blocks), [v[0] for v in blocks.values()],
                          astrals(before.passages[n]), astrals(after.passages[n]))
        names, starts, left, right = indexes[n]
        f, t = ref["original"], ref["translation"]
        pos = ref.get("old_host_pos", ref["pos"])
        if old.get(("passage", n, pos, f)) != (t, STORY, ref["index"]):
            continue
        i = codepoint(left, pos)
        idx = bisect_right(starts, i)-1
        if idx < 0:
            continue
        name = names[idx]
        if name in _PRESERVED or a[name] != 1 or b[name] != 1 or name not in y[n][0]:
            continue
        start, _, block, _ = x[n][0][name]
        dest, _, updated, _ = y[n][0][name]
        at = i-start
        if block != updated or not block.startswith(f, at):
            continue
        moved = offset16(right, dest+at)
        row = rows.get((n, moved, f))
        key = ("passage", n, moved, f)
        if (not row or key in occupied or row["decision"] != "review" or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or ref["id"] not in row["refs"]
                or row["state"] not in ("ambiguous", "context_changed") or t not in row["candidates"]
                or row["path"].split("/")[-1] != ref["filename"]):
            continue
        mode = display(block, at, f, t, x[n][1], start)
        if (not mode and row["issues"] == ["context_changed"] and row["refs"] == [ref["id"]]
                and row["candidates"] == [t] and old_counts[n, f] == 1
                and block.count(f) == 1 and _RAW.search(block)):
            window = neighborhood(before.passages[n], left, pos, f)
            if window and window == neighborhood(after.passages[n], right, moved, f):
                mode = display(block, at, f, t, x[n][1], start, linked_line=True)
        if not mode:
            continue
        require(key not in found, "WIDGET_CONFLICT", "同一显示位置重复绑定", 4)
        found[key] = (dict(ref["raw"], pos=moved), dict(id=row["id"], ref=ref["id"], name=n,
                     widget=name, block=sha(block), old_pos=pos, pos=moved, offset=at, mode=mode))
    return found
