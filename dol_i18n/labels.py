"""Expand explicitly reviewed link captions against the current source, offline."""
from __future__ import annotations

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .common import hashfile, require, safe_cell, write_csv
from .macros import MACRO, display_spans
from .review import FIELDS, HARD, decisions, finalize


def _span(text):
    """Only one explicit wiki destination. No inferred targets, setters or prose."""
    if (text.count("[[") != 1 or text.count("]]") != 1 or
            text.count("<<link ") != 1 or text.count("<</link>>") != 1):
        return None
    remainder = MACRO.sub("", text).strip()
    if remainder and not (re.match(r'\s*<span id="[\w-]+">', text) and
                          text.find("</span>") > text.find("<</link>>") and
                          re.fullmatch(r'<span id="[\w-]+">\s*</span>', remainder)):
        return None
    for macro in MACRO.finditer(text):
        match = re.fullmatch(r"link +\[\[([^\[\]|\r\n]+)\|([^\[\]|\r\n]+)\]\]", macro[1])
        if match and text.find("<</link>>") >= macro.end() and display_spans(macro[1]) == [match.span(1)]:
            return slice(macro.start(1) + match.start(1), macro.start(1) + match.end(1))
    return None


def caption(row):
    if row["kind"] != "passage" or HARD.intersection(row["issues"]):
        return ""
    text = row["original"]
    span = _span(text)
    return text[span] if span else ""


def expand(output, run, data, path, dry_run):
    """Keep all other rows, then submit the entire candidate to the normal importer."""
    require(path.suffix.lower() == ".csv", "REVIEW_TYPE", "请使用 --focus changes 导出的 CSV")
    digest = hashfile(path)
    table = list(decisions(path))
    rows = {r["id"]: r for r in data["rows"]}
    count = 0
    for item in table:
        if item["action"].strip().lower() != "label":
            continue
        uid, value = item["id"], item["translation"]
        require(item["run"] == run, "STALE_REVIEW", "标题审核表与当前批次不符", 3)
        require(uid in rows, "UNKNOWN_REVIEW", f"未识别审核记录 {uid}", 3)
        row = rows[uid]
        original, label = row["original"], caption(row)
        require(row["decision"] == "review" and label and item.get("link_label") == safe_cell(label)
                and all(k in item for k in FIELDS)
                and value.strip() and "\n" not in value and "\r" not in value
                and MACRO.findall(value) == MACRO.findall(label),
                "LABEL_INVALID", f"{uid} 请核对唯一的链接标题并保留其中的宏", 3)
        span = _span(original)
        candidate = original[:span.start] + value + original[span.stop:]
        slot = _span(candidate)
        require(slot and candidate[slot] == value and safe_cell(candidate) == candidate,
                "LABEL_INVALID", f"{uid} 只填标题，不能更改链接结构", 3)
        item.update(action="approve", translation=candidate)
        count += 1
    require(count, "LABEL_EMPTY", "请在要处理的行填 action=label 和标题译文")
    with TemporaryDirectory() as storage:
        temp = Path(storage) / "expanded.csv"
        write_csv(temp, list(table[0]), (r.values() for r in table))
        _, stats = finalize(run, data["rows"], data["refs"], temp, units=data["units"])
        require(hashfile(path) == digest, "REVIEW_CHANGED", "审核表在展开期间发生变化", 3)
        result = dict(expanded=count, source_sha256=digest, sha256=hashfile(temp))
        if not dry_run:
            dest = output / "review" / f"{run[:20]}-labels-{digest[:16]}.csv"
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                with dest.open("xb") as stream:
                    stream.write(temp.read_bytes())
                result["file_status"] = "created"
            except FileExistsError:
                require(dest.is_file() and hashfile(dest) == result["sha256"], "LABEL_EXISTS",
                        f"已有展开表内容不同，已保留。请先复核 {dest}", 3)
                result["file_status"] = "identical"
            result["csv"] = str(dest)
    return result, stats
