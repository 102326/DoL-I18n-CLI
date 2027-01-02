"""Offer suggestions or an explicit same-input draft. Never apply it to another batch."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re

from .common import (hashfile, read_json, read_lines, require, safe_cell,
                     sha, write_csv, write_lines)
from .matching import identity
from .pipeline import checked, snapshot
from .review import HARD, code_fingerprint, decisions, finalize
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
    state = read_json(folder/"manifest.json")["state"]
    rows = list(read_lines(folder/"rows.jsonl"))
    refs = list(read_lines(folder/"refs.jsonl"))
    finalize(run, rows, refs, path, units=read_lines(folder/"units.jsonl"), history=True)
    require(hashfile(path) == digest, "REVIEW_CHANGED", "旧审核表在读取过程中发生变化", 3)
    return run, state, rows, refs, digest


def _file_pair(state, path):
    # A full directory and a sample may have different roots. Compare the
    # selected file bytes, never infer equality from a version string alone.
    return tuple(state["inputs"][side].get(state["sources"][side]["prefix"] + path)
                 for side in ("old", "new"))


def _evidence(row, refs):
    # ref-N is local to an extraction scope. Keep the original index, binding,
    # candidates, context and every other field from the actual input.
    evidence = {k: v for k, v in row.items() if k not in ("translation", "decision", "refs", "code_fingerprint")}
    evidence["refs"] = [{k: v for k, v in refs[uid].items() if k != "id"} for uid in row["refs"]]
    return evidence


def exact_draft(cfg, run, data, path, workspace, pending):
    """Re-use an occurrence only across scopes of one pinned upgrade."""
    path = path.resolve()
    workspace = workspace or (path.parent.parent if path.parent.name == "review" else cfg.output)
    prior_run, prior, rows, refs, digest = _previous(path, Path(workspace), run)
    current_run, current = snapshot(cfg)
    require(current_run == run, "INPUT_CHANGED", "复核期间输入发生改变，请重新运行", 3)
    require(all(prior.get(k) == current[k] for k in ("schema", "version", "rules", "rule_sha256"))
            and all(current["inputs"].get(k) and current["inputs"][k] == prior["inputs"].get(k)
                    for k in ("old_host", "new_host", "mod"))
            and all(not s["inputs"].get(k) for s in (prior, current) for k in ("dictionary", "snapshot"))
            and all(current["sources"][side]["version"] and
                    current["sources"][side]["version"] == prior["sources"][side]["version"]
                    for side in ("old", "new")), "HISTORY_INPUT_CHANGED",
            "预填要求相同规则、两版版本号及编译 HTML、同一原包且无额外词典。跨版本请用 --from-review", 3)
    targets = {r["id"]: r for r in pending}
    previous_refs = {r["id"]: r for r in refs}
    current_refs = {r["id"]: r for r in data["refs"]}
    checks = PassageChecks.from_units(data["units"])
    seed = {}
    excluded = Counter()
    for old in rows:
        if old["decision"] not in ("approved","skipped"):
            continue
        row = targets.get(old["id"])
        if row is None:
            excluded["not_pending_here"] += 1
            continue
        pair = _file_pair(current, row["path"])
        if (not all(pair) or pair != _file_pair(prior, old["path"])
                or _evidence(old, previous_refs) != _evidence(row, current_refs)):
            excluded["evidence"] += 1
            continue
        if (row["kind"] != "passage" or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or row["pos"] < 0
                or HARD.intersection(row["issues"])):
            excluded["unsafe"] += 1
            continue
        if old["decision"] == "skipped":
            if row["refs"] or row["candidates"]:
                excluded["linked_skip"] += 1
                continue
            seed[row["id"]] = ("non_translatable" if old.get("code_fingerprint") else "skip", "")
        else:
            value = old["translation"]
            if ("ambiguous" in row["issues"] or safe_cell(value) != value or checks.check(row, value)):
                excluded["unsafe"] += 1
                continue
            seed[row["id"]] = ("approve", value)
    return seed, dict(source_run=prior_run, source_review_sha256=digest,
                      prefilled=dict(Counter(a for a, _ in seed.values())), excluded=dict(excluded))


def suggest(cfg, result, current, path, workspace, dry_run, *, units):
    path = path.resolve()
    if not workspace:
        workspace = path.parent.parent if path.parent.name == "review" else cfg.output
    run, state, prior, _, digest = _previous(path, Path(workspace), result["run"])
    version = state["sources"]["new"]["version"]
    counts = Counter(identity(r) for r in prior)
    checks = PassageChecks.from_units(units)
    targets = defaultdict(list)
    for row in current:
        targets[identity(row)].append(row)
    inherited = []
    code_counts = Counter()
    for old in prior:
        fp = old.get("code_fingerprint")
        if not fp:
            continue
        key = identity(old)
        matches = targets.get(key, ())
        if not matches:
            code_counts["missing"] += 1
        elif len(matches) != 1 or counts[key] != 1:
            code_counts["ambiguous"] += 1
        elif matches[0]["decision"] != "review" or code_fingerprint(matches[0], checks) != fp:
            code_counts["blocked"] += 1
        elif any(not old.get(field) or old[field] != matches[0].get(field)
                 for field in ("context", "body_hash")) or old["pos"] != matches[0]["pos"]:
            # Same operation can move into literal text or a different branch.
            code_counts["context_changed"] += 1
        else:
            row = matches[0]
            inherited.append(dict(run=result["run"], id=row["id"], action="non_translatable",
                                  translation="", original=row["original"], name=row["name"], path=row["path"],
                                  source_run=run, source_id=old["id"], source_review_sha256=digest,
                                  code_fingerprint=fp))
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
    code_path = directory/(stem+"-code-"+sha(str(inherited))[:16]+".jsonl")
    if not dry_run:
        if inherited:
            if code_path.exists():
                require(list(read_lines(code_path)) == inherited, "CODE_DRAFT_CHANGED",
                        "非显示指令草稿已修改，请先另存，未覆盖", 3)
            else:
                write_lines(code_path, inherited)
        write_lines(json_path, suggestions)
        write_csv(csv_path, FIELDS, ([safe_cell(str(item[k])) for k in FIELDS]
                                     for item in suggestions))
    return dict(code_count=len(inherited), code_excluded=dict(code_counts),
                code_draft=str(code_path) if inherited else "", count=len(suggestions), excluded=dict(excluded), source_run=run,
                context_changed=sum(item["context_changed"] for item in suggestions),
                conflicts=sum(item["candidate_conflict"] for item in suggestions),
                csv=str(csv_path), jsonl=str(json_path), persisted=not dry_run)
