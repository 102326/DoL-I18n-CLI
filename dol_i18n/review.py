"""Import deliberate, run-bound decisions only. Review previews never become source data."""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

from .common import (Problem, dumps, sha, read_lines, require, safe_cell, utf16, write_csv,
                     write_lines)
from . import descriptions, lower_names, pronouns
from .matching import account
from .validation import PassageChecks

FIELDS = ("run", "id", "action", "translation", "path", "name", "line", "original",
          "previous", "candidates", "issues", "before_context", "after_context")
HARD = {"target_collision", "host_mismatch", "unsupported_target"}


# A negative translation decision is reusable only for whole, non-display
# operations. Quoted assignment values, nested calls and expressions stay out.
_STORE = r"(?:[$_][A-Za-z]\w*|Links)(?:\.[a-zA-Z_]\w*|\[\d+\])*"
_OPERATION = re.compile(
    rf'(?:<<set {_STORE} to (?:{_STORE}|true|false|\d+)>>|'
    r'<<case "[A-Za-z_][A-Za-z_0-9]*">>|<<run [A-Za-z_]\w*\(\)>>)')


def code_fingerprint(row, checks):
    from .sources import astrals, codepoint, offset16
    f = row["original"]
    if (row["kind"] != "passage" or row["origin"] != "primary" or row["refs"]
            or row["host"] not in ("trimmed", "exact") or row["candidates"]
            or HARD.intersection(row["issues"]) or not _OPERATION.fullmatch(f)):
        return None
    body = checks.bodies.get(row["name"], "")
    extra = astrals(body)
    i = codepoint(extra, row["pos"])
    if (i < 0 or offset16(extra, i) != row["pos"] or not body.startswith(f, i)
            or body[body.rfind("\n", 0, i)+1:i].strip() or body[i+len(f):].split("\n", 1)[0].strip()):
        return None
    return sha(dumps(["code-v1", row["path"], row["kind"], row["name"], f]))


def template(run, rows, refs, ledger):
    for row in rows:
        if row["decision"] == "auto":
            continue
        yield dict(run=run, id=row["id"], action="", translation="", path=row["path"],
                   name=row["name"], line=row["line"], original=row["original"],
                   previous=row["previous"], candidates=" | ".join(row["candidates"]),
                   issues=",".join(row["issues"]),
                   before_context=row.get("before_context",""), after_context=row.get("after_context",""))
    for ref, rec in zip(refs, ledger):
        if rec["status"] == "unresolved" and not rec["destination"] and not ref.get("sample_unmapped"):
            yield dict(run=run, id=ref["id"], action="", translation="",
                       path=ref["path"] or ref["filename"], name=ref["name"], line="",
                       original=ref["original"], previous="", candidates=ref["translation"],
                       issues="legacy_unmapped,"+(ref["reason"] or "no_match"),
                       before_context="", after_context="")


def pilot_items(records, limit=50):
    """Round-robin through issue types. Keep retirements in the complete review only."""
    groups = defaultdict(list)
    for item in records:
        issues = set(item["issues"].split(","))
        if item["id"].startswith("ref-") or HARD.intersection(issues) or "possible_nontext" in issues:
            continue
        group = next((code for code in ("edited", "moved", "audit_only", "added",
                      "ambiguous", "translation_conflict", "context_changed") if code in issues), "other")
        if len(groups[group]) < limit:
            groups[group].append(item)
    emitted = 0
    for i in range(limit):
        for group in groups.values():
            if i < len(group):
                yield group[i]
                emitted += 1
                if emitted == limit:
                    return


def export(path, items):
    if path.suffix.lower() == ".csv":
        def preview():
            for row in items:
                yield [safe_cell(str(row[k])) for k in FIELDS]
        write_csv(path, FIELDS, preview())
    else:
        require(path.suffix.lower() == ".jsonl", "REVIEW_TYPE", "审核表使用 .jsonl 或 .csv")
        write_lines(path, items)


def decisions(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            fields = reader.fieldnames or []
            require(len(set(fields)) == len(fields) and
                    {"run", "id", "action", "translation"} <= set(fields),
                    "REVIEW_FIELDS", "CSV 需唯一的 run,id,action,translation 列")
            for r in reader:
                require(None not in r and None not in r.values(), "REVIEW_COLUMNS", "CSV 列数不符")
                yield r
    elif path.suffix.lower() == ".jsonl":
        yield from read_lines(path)
    else:
        raise Problem("REVIEW_TYPE", "审核表使用 .jsonl 或 .csv")


def check_preview(item, reference, csv_file):
    # Compact JSONL can omit preview fields. When supplied, they must describe the
    # same source occurrence and candidate that the reviewer actually saw.
    for field, actual in reference.items():
        if field not in item:
            continue
        if csv_file:
            actual = safe_cell(str(actual))
        elif field == "line" and isinstance(item[field], str):
            actual = str(actual)  # A CSV row round-tripped through JSONL.
        require(item[field] == actual, "REVIEW_DRIFT",
                f"{item['id']} 的 {field} 已被改动", 3)


def apply(run, rows, refs, path, checks):
    by_id = {row["id"]: row for row in rows}
    by_ref = {ref["id"]: ref for ref in refs}
    retired = set()
    seen = set()
    if not path:
        return retired
    for i, item in enumerate(decisions(path), 1):
        require(isinstance(item, dict) and item.get("run") == run,
                "STALE_REVIEW", f"审核记录 {i} 与当前输入指纹不符", 3)
        key = item.get("id")
        require(isinstance(key, str) and (key in by_id or key in by_ref),
                "UNKNOWN_REVIEW", f"未识别审核记录 {i}", 3)
        require(key not in seen, "DUPLICATE_REVIEW", f"重复审核 {key}", 3)
        seen.add(key)
        action = item.get("action", "")
        value = item.get("translation", "")
        require(isinstance(action, str) and isinstance(value, str),
                "REVIEW_TYPE", f"{key} 操作和译文应为字符串")
        action = action.strip().lower()
        if not action:
            require(not value, "NO_ACTION", f"{key} 填了译文但未指定 approve", 3)
            continue
        csv_file = path.suffix.lower() == ".csv"
        if key in by_ref:
            ref = by_ref[key]
            require(not ref.get("sample_unmapped"), "SAMPLE_RETIRE",
                    "局部样本不能确认旧译退役。旧记录可能已移至范围外", 3)
            check_preview(item, dict(path=ref["path"] or ref["filename"], name=ref["name"],
                                     original=ref["original"], candidates=ref["translation"]), csv_file)
            require(action == "retire" and not value and not ref.get("new_id"),
                    "BAD_RETIRE", f"{key} 只能显式 retire 未映射旧记录", 3)
            retired.add(key)
            continue
        row = by_id[key]
        check_preview(item, dict(path=row["path"], name=row["name"], line=row["line"],
                                 original=row["original"], previous=row["previous"],
                                 issues=",".join(row["issues"]),
                                 before_context=row.get("before_context", ""),
                                 after_context=row.get("after_context", ""),
                                 candidates=" | ".join(row["candidates"])), csv_file)
        if action == "defer":
            require(not value and row["decision"] == "review", "BAD_DEFER", "暂缓只用于未决行，译文留空", 3)
            continue
        if action == "non_translatable":
            fingerprint = code_fingerprint(row, checks)
            require(not value and row["decision"] == "review" and fingerprint,
                    "BAD_CODE_ONLY", "只允许无绑定译文的独立非显示指令", 3)
            row.update(translation="", decision="skipped", code_fingerprint=fingerprint)
            continue
        if action == "accept":
            require(not value and len(row["candidates"]) == 1, "CANDIDATE_COUNT",
                    f"{key} 需要唯一候选且保留 translation 为空", 3)
            value = row["candidates"][0]
            action = "approve"
        if action == "skip":
            require(not value, "BAD_SKIP", f"{key} skip 时译文需留空", 3)
            row.update(translation="", decision="skipped")
        elif action == "approve":
            require(not HARD.intersection(row["issues"]), "TARGET_UNSAFE",
                    f"{key} 存在定位冲突，无法批准", 3)
            errors = checks.explicit(row, value)
            # A generated description is checked again with its companion
            # suffixes in finalize(), after *all* decisions have been read.
            if errors and checks.shared and value == descriptions.extend(row):
                errors = []
            if (checks.shared and descriptions.role_site(row)
                    and descriptions.role_exact(row["pos"], row["original"], value, errors)):
                errors = []  # Verify both the donor and the final prefix in finalize().
            require(not errors, "TRANSLATION_INVALID",
                    f"{key} 译文校验失败: {', '.join(errors)}", 3, issues=errors)
            row.update(translation=value, decision="approved")
        else:
            raise Problem("BAD_ACTION", f"{key} 需要 approve、accept、skip、non_translatable 或 defer", 3)
    return retired


def finalize(run, rows, refs, path=None, *, units, history=False, actor_module=False):
    roles = set()
    if not history or any(r.get("person_description") for r in rows):
        units = list(units)
    if not history and any(r.get("lower_name") for r in rows):
        lower = lower_names.Context(units)
    if actor_module:
        from .actor_module import ActorChecks
        require(not history, "ACTOR_SCOPE", "独立人物模块不接受历史审批", 3)
        checks = ActorChecks.bound(rows, units, editable=actor_module == "edited")
    else:
        checks = PassageChecks.from_units(units)
    retired = apply(run, rows, refs, path, checks)
    if actor_module:
        require(all(r["decision"] in ("review", "approved") for r in rows),
                "ACTOR_SCOPE", "不能跳过配套模块的任何位置", 3)
    selected = defaultdict(list)
    for r in rows:
        if r["translation"]:
            # Suggestions only use explicit old approvals. An unrelated auto
            # decision from a superseded rule set must not block that import.
            approved = r["decision"] == "approved"
            errors = [] if history and not approved else (
                checks.explicit if approved else checks.check)(r, r["translation"])
            if (approved and checks.shared and descriptions.role_site(r)
                    and descriptions.role_exact(r["pos"], r["original"], r["translation"], errors)
                    and r["translation"] == descriptions.role_option(rows, refs)):
                errors = []
            if r.get("person_description") and (not history or approved):
                entries = ((s["pos"], s["original"], s["translation"]) for s in rows
                           if s["kind"] == "passage" and s["name"] == pronouns.WIDGETS)
                require(r["kind"] == "passage" and r["name"] == pronouns.WIDGETS
                        and (not approved or checks.shared)
                        and descriptions.allows(r["pos"], r["original"], r["translation"], errors,
                                                entries, units, checks.person_labels, other=approved),
                        "TRANSLATION_INVALID", "人物描述缺少匹配的宿主、称呼或显示表达式", 3)
                errors = []
            if not history and r.get("lower_name"):
                role = lower_names.shape(r["kind"], r["name"], r["original"], r["translation"], errors, pos=r["pos"])
                require(role == r["lower_name"] and r["decision"] == "auto"
                        and lower.allows(role, r["name"], r["pos"], r["original"]),
                        "TRANSLATION_INVALID", f"{r['id']} 不符合下装中文名的结构或宿主约束", 3)
                roles.add(role)
                errors = []
            require(not errors and r["pos"] >= 0, "TRANSLATION_INVALID",
                    f"{r['id']} 未通过结构或位置校验", 3, issues=errors)
            selected[r["kind"], r["name"]].append(r)
    lower_names.paired(roles)
    for target, group in selected.items():
        end = 0
        for row in sorted(group, key=lambda r: r["pos"]):
            require(row["pos"] >= end, "OVERLAPPING_TEXT",
                    f"{target} 中出现重叠词条，请审核后只保留一个范围", 3, row=row["id"])
            end = row["pos"] + utf16(row["original"])
    ledger = account(refs, rows, retired)
    counts = Counter(r["decision"] for r in rows)
    history = Counter(r["status"] for r in ledger)
    actions = counts["approved"] + counts["skipped"] + len(retired)
    return ledger, dict(decisions=dict(counts), history=dict(history), review_actions=actions,
                        selected=counts["approved"] + counts["auto"],
                        pending=counts["review"], unexplained=history["unresolved"])
