"""A work sheet over existing new-side rows. Hints never authorize a decision."""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

from .common import dumps, require, safe_cell, safe_name, sha
from .labels import caption
from .macros import MACRO, MacroContext, display_spans
from .matching import identity
from .review import FIELDS, HARD, template
from .sources import astrals, codepoint

# A preset, never a source path (all supported paths have an extension).
CHANGES = ("changes", 1, None)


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


def _hints(rows, units):
    hints = {r["id"]: hint(r) for r in rows}
    # An extracted line can be an argument deep inside a multi-line run/set.
    # Ask the same parser as validation instead of interpreting it as prose.
    pending = defaultdict(list)
    for row in rows:
        if hints[row["id"]] in ("text", "mixed"):
            pending[row["name"]].append(row)
    for unit in units:
        if unit["kind"] != "passage" or unit["name"] not in pending:
            continue
        body = unit["body"]
        macros, extra = MacroContext(body, unit["name"]), astrals(body)
        for row in pending[unit["name"]]:
            start = codepoint(extra, row["pos"])
            if start < 0 or not body.startswith(row["original"], start):
                hints[row["id"]] = "check"
                continue
            frame = macros.around(start, start + len(row["original"]))
            if frame.left or frame.right or frame.literals is not None:
                hints[row["id"]] = "mixed" if frame.literals else "check"
    return hints


def _delta(rows, old):
    """Count occurrence groups before filtering. A repeated addition has no safe winner."""
    counts = Counter(identity(r) for r in old)
    prior_text = {r["original"] for r in old}
    current = Counter(identity(r) for r in rows)
    result = {}
    for row in rows:
        key = identity(row)
        state = row["state"]
        if state == "ambiguous" and current[key] > counts[key]:
            state = "repeat_growth" if counts[key] else "repeat_new"
        elif state not in ("added", "edited", "moved"):
            continue
        result[row["id"]] = (state, counts[key], current[key], row["original"] in prior_text)
    return result


def focus(output, run, rows, selectors, *, export, old=None, units=(), draft=None):
    delta = _delta(rows, old) if CHANGES in selectors else None
    by_path = defaultdict(set)
    selectors = [s for s in selectors if s != CHANGES]
    for path, first, last in selectors:
        by_path[path].add((first, last))
    missing = set(selectors)
    chosen = []
    outside = 0
    for row in rows:
        path, line = row["path"], row["line"]
        matched = delta is not None and row["id"] in delta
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
    hints = _hints(pending, units)
    stats = dict(decisions=dict(Counter(r["decision"] for r in chosen)),
                 hints=dict(Counter(hints.values())), outside_pending=outside)
    prefix = ["hint"]
    if delta is not None:
        prefix += ["change", "old_count", "new_count", "seen_in_old", "link_label"]
        labels = {r["id"]:label for r in pending if hints[r["id"]] == "mixed" and (label := caption(r))}
        stats["link_labels"] = dict(rows=len(labels), distinct=len(set(labels.values())))
        stats["changes"] = dict(Counter(delta[r["id"]][0] if r["id"] in delta else "related"
                                        for r in chosen))
        stats["seen_elsewhere"] = sum(seen and not count for _, count, _, seen in delta.values())
    seed = {}
    if draft:
        seed, stats["reuse"] = draft(pending)
        prefix += ["source_run", "source_review_sha256"]
    if not export or not pending:
        return stats
    # Equivalent and overlapping selections share a sheet. Reopening it must
    # never replace user edits, nor silently apply them on the next invocation.
    key_data = sorted(hints)
    if delta is not None or draft:
        key_data = [key_data, prefix, stats.get("reuse")]
    key = sha(dumps(key_data))[:16]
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
        writer.writerow((*prefix, *FIELDS))
        for item in template(run, pending, (), ()):
            uid = item["id"]
            extra = [hints[uid]]
            if delta is not None:
                extra.extend(delta.get(uid, ("related", "", "", "")))
                extra.append(safe_cell(labels.get(uid, "")))
            if draft:
                if uid in seed:
                    item["action"], item["translation"] = seed[uid]
                    extra.extend([stats["reuse"]["source_run"], stats["reuse"]["source_review_sha256"]])
                else:
                    extra.extend(["", ""])
            writer.writerow([*extra, *(safe_cell(str(item[k])) for k in FIELDS)])
    stats["file_status"] = "created"
    return stats
