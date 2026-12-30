"""Expand explicitly reviewed captions and protected prose against the current source."""
from __future__ import annotations

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import elision
from .common import hashfile, require, safe_cell, write_csv
from .focus import boundaries, display_rows
from .macros import MACRO, display_spans
from .review import FIELDS, HARD, decisions, finalize
from .validation import EMBEDDED, FORMAT, VARIABLE

SLOT = re.compile(r"⟦[1-9][0-9]*⟧")
ELIDED = re.compile(r"⟦([1-9][0-9]*)省⟧")
TEXT_TAG = re.compile(r"""</?(?:span|div|br|p|i|b|strong|em|small|u|summary|li|ul|ol|del)\b"""
                      r"""(?:\s+class=(?:"[\w -]*"|'[\w -]*'))?\s*/?>""", re.I)
FROZEN = re.compile(r"\s*(?:[Hh]e|[Hh]is|[Hh]im|person|[aA]|print|=|-)(?:\s|$)")


def _tokens(text):
    """Expose prose only. Keep even pronouns and display expressions opaque."""
    if any(s in text for s in ("⟦", "⟧", "\r", "\n", "//", "''", "__", "~~", "^^", "==")):
        return []
    tokens = []
    for m in EMBEDDED.finditer(text):
        token = m[0]
        macro = MACRO.fullmatch(token)
        if macro:
            if not FROZEN.match(macro[1]) or display_spans(macro[1]):
                return []
        elif not (TEXT_TAG.fullmatch(token) or VARIABLE.fullmatch(token) or FORMAT.fullmatch(token)):
            return []
        tokens.append(token)
    return tokens


def protected(text):
    tokens = _tokens(text)
    if not tokens:
        return ""
    indices = iter(range(1, len(tokens)+1))
    return EMBEDDED.sub(lambda _: f"⟦{next(indices)}⟧", text)


def mixed_address(tokens, possessives=("<<his>>", "<<His>>")):
    """Possible mixed rendering in the reviewed n branch, not proof of a speaker."""
    shown = set(tokens)
    return not shown.isdisjoint(("<<he>>", "<<He>>")) and not shown.isdisjoint(possessives)


def _restore(original, value, *, elide=False):
    hidden = set(ELIDED.findall(value))
    if elide != bool(hidden):
        return None
    value = ELIDED.sub(r"⟦\1⟧", value)
    tokens = _tokens(original)
    if not tokens or SLOT.findall(value) != [f"⟦{i+1}⟧" for i in range(len(tokens))]:
        return None
    values = iter(tokens)
    candidate = SLOT.sub(lambda _: next(values), value)
    # Reject added control syntax, malformed markers and merged identifiers.
    if safe_cell(candidate) != candidate or _tokens(candidate) != tokens:
        return None
    if not elide:
        return candidate
    for i, token in enumerate(tokens, 1):
        if str(i) in hidden:
            if token not in elision.OUTPUT:
                return None
            tokens[i-1] = elision.OUTPUT[token]
    values = iter(tokens)
    candidate = SLOT.sub(lambda _: next(values), value)
    if elision.positions(original, candidate):
        return candidate
    return None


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


def title(text):
    span = _span(text)
    return text[span] if span else ""


def outside_label(original, old):
    """A caption alone cannot account for other Chinese text in an old entry."""
    span = _span(old)
    return bool(span and re.search(r"[\u3400-\u9fff]", old[:span.start]+old[span.stop:])
                and project(original, old[span]) != old)


def caption(row):
    if row["kind"] != "passage" or HARD.intersection(row["issues"]):
        return ""
    return title(row["original"])


def project(original, value):
    """Patch one literal caption only, using the current caller's markup."""
    span = _span(original)
    if (not span or not value.strip() or "\n" in value or "\r" in value
            or MACRO.findall(value) != MACRO.findall(original[span])):
        return None
    candidate = original[:span.start] + value + original[span.stop:]
    if title(candidate) == value and safe_cell(candidate) == candidate:
        return candidate
    return None


def expand(output, run, data, path, dry_run):
    """Keep all other rows, then submit the entire candidate to the normal importer."""
    require(path.suffix.lower() == ".csv", "REVIEW_TYPE", "请使用带 link_label 或 protected_text 的审核 CSV")
    digest = hashfile(path)
    table = list(decisions(path))
    rows = {r["id"]: r for r in data["rows"]}
    requested = [rows[d["id"]] for d in table
                 if d["action"].strip().lower() in ("slots", "elide") and d["id"] in rows]
    allowed = display_rows(requested, data["units"], boundaries(requested, data["units"]))[1] if requested else {}
    count = slots = elided = 0
    for item in table:
        action = item["action"].strip().lower()
        if action not in ("slots", "elide", "label"):
            continue
        uid, value = item["id"], item["translation"]
        require(item["run"] == run, "STALE_REVIEW", "审核表与当前批次不符", 3)
        require(uid in rows, "UNKNOWN_REVIEW", f"未识别审核记录 {uid}", 3)
        row = rows[uid]
        if action in ("slots", "elide"):
            original = row["original"]
            candidate = _restore(original, value, elide=action == "elide")
            require(row["decision"] == "review" and uid in allowed and candidate is not None
                    and not HARD.intersection(row["issues"]) and all(k in item for k in FIELDS)
                    and item.get("protected_text") == safe_cell(protected(original)),
                    "SLOTS_INVALID", f"{uid} 请核对编号和顺序，标省须用 elide 并保留人物指代，不能添加代码", 3)
            item.update(action="approve", translation=candidate)
            slots += 1
            elided += len(ELIDED.findall(value))
            continue
        original, label = row["original"], caption(row)
        require(row["decision"] == "review" and label and item.get("link_label") == safe_cell(label)
                and all(k in item for k in FIELDS),
                "LABEL_INVALID", f"{uid} 请核对唯一的链接标题并保留其中的宏", 3)
        candidate = project(original, value)
        require(candidate is not None,
                "LABEL_INVALID", f"{uid} 只填标题，不能更改链接结构", 3)
        item.update(action="approve", translation=candidate)
        count += 1
    require(count or slots, "LABEL_EMPTY", "请在要处理的行填 action=label、slots 或 elide 和译文")
    with TemporaryDirectory() as storage:
        temp = Path(storage) / "expanded.csv"
        write_csv(temp, list(table[0]), (r.values() for r in table))
        _, stats = finalize(run, data["rows"], data["refs"], temp, units=data["units"])
        require(hashfile(path) == digest, "REVIEW_CHANGED", "审核表在展开期间发生变化", 3)
        result = dict(expanded=count + slots, slots=slots, source_sha256=digest, sha256=hashfile(temp))
        if elided:
            result["elided_slots"] = elided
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
