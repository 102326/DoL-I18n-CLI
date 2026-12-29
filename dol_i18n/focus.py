"""A work sheet over existing new-side rows. Hints never authorize a decision."""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

from .common import dumps, require, safe_cell, safe_name, sha
from .macros import MACRO, display_spans
from .review import FIELDS, HARD, template


def selector(spec):
    name, colon, lines = spec.partition(":")
    path = safe_name(name.replace("\\", "/"))
    if not colon:
        return path, 1, None
    match = re.fullmatch(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?", lines)
    require(match, "FOCUS_RANGE", "请用相对路径、路径:行号或路径:首行-末行")
    first, last = int(match[1]), int(match[2] or match[1])
    require(first <= last, "FOCUS_RANGE", "首行不能大于末行")
    return path, first, last


def hint(row):
    """Prioritise text, never treat a quoted assignment as harmless plumbing."""
    text = row["original"].strip()
    if row["kind"] != "passage" or HARD.intersection(row["issues"]):
        return "check"
    macro = MACRO.fullmatch(text)
    if macro:
        body = macro[1].strip()
        if row["candidates"] or display_spans(body, passage=row["name"]):
            return "mixed"
        if re.fullmatch(r"(?:if|elseif|switch|case|set|unset)\s+[\w.$\[\]\s=><!+-]+", body):
            return "logic"
        return "check"
    if "possible_nontext" in row["issues"]:
        return "check"
    if re.search(r"[<>{}\[\]$_]|@@", text) or "html" in row["issues"]:
        return "mixed"
    return "text"


def focus(output, run, rows, selectors, *, export):
    by_path = defaultdict(set)
    for path, first, last in selectors:
        by_path[path].add((first, last))
    missing = set(selectors)
    chosen = []
    outside = 0
    for row in rows:
        path, line = row["path"], row["line"]
        matched = False
        for first, last in by_path.get(path, ()):
            if first <= line and (last is None or line <= last):
                missing.discard((path, first, last))
                matched = True
        if matched:
            chosen.append(row)
        elif row["decision"] == "review":
            outside += 1
    require(not missing, "FOCUS_EMPTY", "部分范围没有提取到新版目标，请核对路径和行号",
            missing=[list(item) for item in selectors if item in missing])

    pending = [r for r in chosen if r["decision"] == "review"]
    hints = {r["id"]: hint(r) for r in pending}
    stats = dict(decisions=dict(Counter(r["decision"] for r in chosen)),
                 hints=dict(Counter(hints.values())), outside_pending=outside)
    if not export or not pending:
        return stats
    # Equivalent and overlapping selections share a sheet. Reopening it must
    # never replace user edits, nor silently apply them on the next invocation.
    key = sha(dumps(sorted(hints)))[:16]
    sheet = output / "review" / f"{run[:20]}-focus-{key}.csv"
    stats["csv"] = str(sheet)
    try:
        stream = sheet.open("x", encoding="utf-8-sig", newline="")
    except FileExistsError:
        require(sheet.is_file(), "FOCUS_PATH", "审核副本路径不是文件")
        stats["file_status"] = "preserved"
        return stats
    with stream:
        writer = csv.writer(stream)
        writer.writerow(("hint", *FIELDS))
        for item in template(run, pending, (), ()):
            writer.writerow([hints[item["id"]], *(safe_cell(str(item[k])) for k in FIELDS)])
    stats["file_status"] = "created"
    return stats
