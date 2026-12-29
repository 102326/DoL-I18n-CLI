"""A work sheet over existing new-side rows. Hints never authorize a decision."""
from __future__ import annotations

import csv
import re
from bisect import bisect_right
from collections import Counter, defaultdict

from .common import dumps, require, safe_cell, safe_name, sha
from .audit import COMMENT
from .macros import LINK, MACRO, MacroContext, display_spans, link_label
from .matching import identity
from .review import FIELDS, HARD, template
from .sources import astrals, codepoint
from .validation import FORMAT, TAG, VARIABLE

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


LATIN = re.compile(r"[A-Za-z]{2,}")
# A named object property may be a getter even without a SugarCube sigil.
# This is an advisory read only. Never resolve it in the translation tool.
OUTPUT = re.compile(r"\s*(?:print|[aA]|=|-)\s+(?:.*[$_][a-zA-Z_]|[a-zA-Z]\w*(?:\.[a-zA-Z_]\w*)+\s*$)", re.S)
SHELL = re.compile(
    rf"{COMMENT.pattern}|(?P<code><<(?P<widget>script|twinescript|compute)\b.*?>>.*?(?:<</(?P=widget)>>|\Z)"
    rf"|<script\b.*?>.*?(?:</script\s*>|\Z))|(?<!<){TAG.pattern}", re.I | re.S)


def boundaries(rows, units):
    """TypeB offsets are UTF-16. A line may be inside a script or a split tag."""
    by_name = defaultdict(list)
    for row in rows:
        if row["kind"] == "passage":
            by_name[row["name"]].append(row)
    guarded = {}
    for unit in units:
        if unit["kind"] != "passage" or unit["name"] not in by_name:
            continue
        body = unit["body"]
        spans = [m for m in SHELL.finditer(body) if m["code"] or "\n" in m[0]]
        if not spans:
            continue
        extra, ends = astrals(body), [m.end() for m in spans]
        for row in by_name[unit["name"]]:
            start = codepoint(extra, row["pos"])
            i = bisect_right(ends, start)
            if i < len(spans) and spans[i].start() < start + len(row["original"]):
                guarded[row["id"]] = "script" if spans[i]["code"] else "check"
    return guarded


def visible(text, name):
    """Approximate visible fragments, never evaluate macros, link targets or expressions."""
    dynamic = []

    def macro(m):
        body = m[1]
        spans = display_spans(body, passage=name)
        # A flag choosing two translated literals is not itself rendered.
        if OUTPUT.match(body) and (not spans or re.search(r"\+\s*[$_]|[$_][\w.]*\s*\+", body)):
            dynamic.append(m[0])
        return " " + " ".join(body[a:b] for a, b in spans) + " "

    def label(m):
        span = link_label(m[1])
        return m[1][slice(*span)] if span else " "

    text = MACRO.sub(macro, COMMENT.sub(" ", text))
    text = LINK.sub(label, MACRO.sub(" ", text))
    text = TAG.sub(" ", text)
    if "<<" in text or ">>" in text or "[[" in text or "]]" in text:
        return "", dynamic
    text = FORMAT.sub(" ", text)
    dynamic.extend(VARIABLE.findall(text))
    text = VARIABLE.sub(" ", text)
    text = re.sub(r"@@[^;\s]*;|&(?:#\d+|\w+);", " ", text)
    return " ".join(text.split()), dynamic


def display_rows(rows, units, guarded):
    """Check the same context at export and when expanding protected prose."""
    hints = _hints(rows, units)
    buckets, work = {}, {}
    for row in rows:
        uid = row["id"]
        if HARD.intersection(row["issues"]):
            buckets[uid] = "blocked"
        elif uid in guarded:
            buckets[uid] = guarded[uid]
        elif row["kind"] != "passage":
            buckets[uid] = "script"
        elif hints[uid] in ("check", "logic"):
            buckets[uid] = hints[uid]
        else:
            text, _ = visible(row["original"], row["name"])
            if LATIN.search(text) and not re.fullmatch(r"\d+(?:\.\d+)?(?:px|pt|em|rem|ms)", text):
                work[uid] = text
            else:
                buckets[uid] = "check"
    return buckets, work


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


def select(rows, selectors, old=None):
    if not selectors:
        return rows, 0, None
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
    return chosen, outside, delta


def focus(output, run, rows, selectors, *, export, old=None, units=(), draft=None):
    chosen, outside, delta = select(rows, selectors, old)
    pending = [r for r in chosen if r["decision"] == "review"]
    hints = _hints(pending, units)
    stats = dict(decisions=dict(Counter(r["decision"] for r in chosen)),
                 hints=dict(Counter(hints.values())), outside_pending=outside)
    prefix = ["hint"]
    if delta is not None:
        from .labels import caption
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
