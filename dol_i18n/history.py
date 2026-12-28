"""Recover verifiable suggestions without applying decisions to another batch."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re

from .common import (hashfile, read_json, read_lines, require, safe_cell,
                     sha, write_csv, write_lines)
from .matching import identity
from .pipeline import checked
from .review import HARD, decisions, finalize
from .validation import PassageChecks

FIELDS = ("path", "kind", "name", "line", "original", "suggestion", "context_changed",
          "candidate_conflict", "source_version", "target_version", "source_id", "target_id",
          "source_run", "target_run", "original_sha256", "source_context", "target_context",
          "source_review_sha256")


def _previous(path, workspace, current):
    digest = hashfile(path)
    records = decisions(path)
    try:
        first = next(records, None)
    finally:
        records.close()
    run = first.get("run") if isinstance(first, dict) else None
    require(isinstance(run, str) and re.fullmatch("[a-f0-9]{64}", run),
            "HISTORY_BATCH", "旧审核表需要完整的批次 ID", 3)
    require(run != current, "SAME_REVIEW_BATCH", "同批次进度请用 --review 查看", 3)
    folder = workspace / "runs" / run[:20]
    require((folder/"manifest.json").is_file(), "HISTORY_MISSING",
            "找不到旧批次。请用 --from-workspace 指定包含 runs 的旧输出目录", 3)
    # Old P0 runs predate groups.jsonl. Verify every file that this operation uses.
    checked(folder, run, required=("rows.jsonl", "refs.jsonl", "units.jsonl", "summary.json"))
    version = read_json(folder/"manifest.json")["state"]["sources"]["new"]["version"]
    rows = list(read_lines(folder/"rows.jsonl"))
    refs = list(read_lines(folder/"refs.jsonl"))
    finalize(run, rows, refs, path, units=read_lines(folder/"units.jsonl"), history=True)
    require(hashfile(path) == digest, "REVIEW_CHANGED", "旧审核表在读取过程中发生变化", 3)
    return run, version, rows, digest


def suggest(cfg, result, current, path, workspace, dry_run, *, units):
    path = path.resolve()
    if not workspace:
        workspace = path.parent.parent if path.parent.name == "review" else cfg.output
    run, version, prior, digest = _previous(path, Path(workspace), result["run"])
    counts = Counter(identity(r) for r in prior)
    checks = PassageChecks((u["name"], u["body"]) for u in units if u["kind"] == "passage")
    targets = defaultdict(list)
    for row in current:
        targets[identity(row)].append(row)
    suggestions = []
    excluded = Counter()
    for old in prior:
        if old["decision"] != "approved":
            continue
        key = identity(old)
        matches = targets.get(key, ())
        if not matches:
            excluded["missing"] += 1
            continue
        if counts[key] != 1 or len(matches) != 1:
            excluded["ambiguous"] += 1
            continue
        row = matches[0]
        if (HARD.intersection(row["issues"]) or HARD.intersection(old["issues"])
                or checks.check(row, old["translation"])):
            excluded["unsafe"] += 1
            continue
        if row["decision"] != "review":
            excluded["already_selected" if row["translation"] == old["translation"]
                     else "selected_conflict"] += 1
            continue
        conflict = any(value != old["translation"] for value in row["candidates"])
        suggestions.append(dict(
            path=row["path"], kind=row["kind"], name=row["name"], line=row["line"],
            original=row["original"], suggestion=old["translation"],
            context_changed=(old["context"], old["body_hash"]) != (row["context"], row["body_hash"]),
            candidate_conflict=conflict, source_version=version,
            target_version=result["sources"]["new"]["version"],
            source_run=run, target_run=result["run"], source_id=old["id"], target_id=row["id"],
            original_sha256=sha(row["original"]), source_context=old["context"],
            target_context=row["context"], source_review_sha256=digest))
    directory = cfg.output / "suggestions" / result["run"][:20]
    stem = run[:20] + "-" + digest[:16]
    csv_path, json_path = directory/(stem+".csv"), directory/(stem+".jsonl")
    if not dry_run:
        write_lines(json_path, suggestions)
        write_csv(csv_path, FIELDS, ([safe_cell(str(item[k])) for k in FIELDS]
                                     for item in suggestions))
    return dict(count=len(suggestions), excluded=dict(excluded), source_run=run,
                context_changed=sum(item["context_changed"] for item in suggestions),
                conflicts=sum(item["candidate_conflict"] for item in suggestions),
                csv=str(csv_path), jsonl=str(json_path), persisted=not dry_run)
