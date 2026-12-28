"""Bounded, read-only source differences for the review queue."""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import unified_diff
import re

_HUNK = re.compile(r"^@@ -(\d+)(,\d+)? \+(\d+)(,\d+)? @@$")
MAX_LINES = 120
MAX_WIDTH = 240


def _lines(unit):
    return unit["header"].splitlines() + unit["source"].splitlines()


def _index(items):
    index = defaultdict(list)
    for item in items:
        index[item["path"], item["kind"], item["name"]].append(item)
    return index


def _diff(path, before, after, flags):
    """Trim equal ends before matching, preserving original unit-relative line numbers."""
    if len(before) > 1 or len(after) != 1:
        yield "# [unpaired: " + ", ".join(flags) + "]"
        return
    new = _lines(after[0])
    if not before:
        yield "--- /dev/null"
        yield "+++ after/" + path
        yield from ("+" + line for line in new)
        return
    old = _lines(before[0])
    if old == new:
        if before[0]["source"] != after[0]["source"]:
            yield "# [line_endings_changed]"
        else:
            yield "# [no_text_diff]"
        return
    start, end = 0, 0
    common = min(len(old), len(new))
    while start < common and old[start] == new[start]:
        start += 1
    while end < common - start and old[-1-end] == new[-1-end]:
        end += 1

    lo = max(0, start - 3)
    trim = max(0, end - 3)
    a, b = old[lo:len(old)-trim], new[lo:len(new)-trim]
    if max(len(a), len(b)) > 406 or sum(map(len, a)) + sum(map(len, b)) > 120000:
        # Avoid quadratic matching and show excerpts of both sides.
        flags.extend(("large_diff", "truncated"))
        yield f"# [large_diff] first changed line {start + 1}"
        yield "--- before/" + path
        yield from ("-" + line for line in old[start:min(start+55, len(old)-end)])
        yield "+++ after/" + path
        yield from ("+" + line for line in new[start:min(start+55, len(new)-end)])
        return

    def shift(m):
        return f"@@ -{lo+int(m[1])}{m[2] or ''} +{lo+int(m[3])}{m[4] or ''} @@"

    for line in unified_diff(a, b, "before/"+path, "after/"+path, lineterm=""):
        yield _HUNK.sub(shift, line) if lo else line


def groups(before, after, rows):
    old, new = _index(before), _index(after)
    pending = _index(r for r in rows if r["decision"] == "review")
    result = []
    for key in sorted(pending):
        path, kind, name = key
        items = sorted(pending[key], key=lambda r: (r["line"], r["id"]))
        flags = []
        for side, units in (("before", old[key]), ("after", new[key])):
            if len(units) != 1:
                flags.append(("duplicate_" if units else "missing_") + side)
        preview = []
        for line in _diff(path, old[key], new[key], flags):
            if len(preview) == MAX_LINES:
                flags.append("truncated")
                break
            if len(line) > MAX_WIDTH:
                line = line[:MAX_WIDTH] + "... [line truncated]"
                flags.append("truncated")
            preview.append(line)
        if "truncated" in flags:
            preview.append("# [truncated]")
        result.append(dict(path=path, kind=kind, name=name, ids=[r["id"] for r in items],
                           counts=dict(Counter(r["state"] for r in items)),
                           issues=sorted({issue for r in items for issue in r["issues"]}),
                           flags=sorted(set(flags)), truncated="truncated" in flags,
                           diff="\n".join(preview)))
    return result


def report(stream, run, items):
    """Write plain text, so a local preview can never execute HTML or JS."""
    print("待审段落与脚本　" + run, file=stream)
    print("仅供定位。差异行号相对本段，决定请填审核副本。", file=stream)
    for n, item in enumerate(items, 1):
        print(f"\n[{n}] {item['path']} · {item['kind']} · {item['name']}", file=stream)
        print("待审", len(item["ids"]), "条", item["counts"], file=stream)
        print("原因", ", ".join(item["issues"]), file=stream)
        if item["flags"]:
            print("提示", ", ".join(item["flags"]), file=stream)
        print(item["diff"], file=stream)
