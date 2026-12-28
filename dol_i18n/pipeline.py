"""Content-addressed, local-only analysis. Recheck inputs before reusing a result."""
from __future__ import annotations

import os
import platform
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from . import __version__
from .common import (SCHEMA, RULES, dumps, hashfile, sha, read_json, read_lines,
                     require, write_json, write_lines)
from .dictionary import game_dep, inspect_mod, read_references
from .matching import compare, account
from .review import template, export
from .sources import Corpus, detect_version, extract, inventory

TABLES = ("old", "rows", "retired", "refs", "ledger", "audit", "warnings", "units")
DICT_SUFFIXES = (".csv", ".json", ".jsonl")


def snapshot(cfg):
    cfg.guard()
    require(cfg.new, "MISSING_NEW", "请用 --new 指定新版源码目录或 ZIP")
    files = {}
    versions = {}
    for side in ("old", "new"):
        path = getattr(cfg, side)
        if path:
            files[side] = inventory(path)
            versions[side] = detect_version(path, getattr(cfg, side+"_version"), files[side])
    for key in ("dictionary", "snapshot"):
        path = getattr(cfg, key)
        if path:
            files[key] = inventory(path, DICT_SUFFIXES)
    for key in ("old_host", "new_host", "mod"):
        path = getattr(cfg, key)
        if path:
            require(path.is_file(), "NOT_FILE", f"{key} 需要文件")
            files[key] = hashfile(path)
    # Names matter for a single-file dictionary or source, not just bytes.
    names = {k: getattr(cfg, k).name for k in files if getattr(cfg, k).is_file()}
    state = dict(schema=SCHEMA, version=__version__, rules=RULES, inputs=files,
                 sources=versions, names=names)
    run = sha(dumps(state))
    return run, state


def doctor(cfg):
    run, state = snapshot(cfg)
    notes = []
    if not cfg.old:
        notes.append("NO_OLD_SOURCE")
    if not cfg.mod:
        notes.append("NO_MOD_SHELL")
    if not cfg.dictionary and not cfg.mod:
        notes.append("NO_TRANSLATIONS")
    if not cfg.new_host:
        notes.append("SOURCE_ONLY")
    if not state["sources"]["new"]["version"]:
        notes.append("NEW_VERSION_REQUIRED_FOR_BUILD")
    boot = payload = None
    if cfg.mod:
        boot, payload = inspect_mod(cfg.mod)
        if game_dep(boot) != "=" + state["sources"].get("old", {}).get("version", "?"):
            notes.append("MOD_OLD_VERSION_UNVERIFIED")
    refs = read_references(cfg, state["inputs"], payload)
    return dict(run=run, sources=state["sources"], notes=notes, refs=len(refs),
                mod_version=boot["version"] if boot else None, game_dep=game_dep(boot or {}),
                python=platform.python_version(), output=str(cfg.output))


def _unit_row(unit):
    return dict(path=unit.path, kind=unit.kind, name=unit.name, body=unit.body,
                host=unit.host, sha256=unit.body_hash)


def analyze(cfg, state, event):
    inputs = state["inputs"]
    corpora = {}
    warnings = []
    audit = []
    for side in ("old", "new"):
        if side not in inputs:
            corpora[side] = Corpus("")
            continue
        event("extract", side=side)
        corpus = extract(getattr(cfg, side), state["sources"][side],
                         inputs[side], getattr(cfg, side+"_host"))
        corpora[side] = corpus
        warnings.extend(dict(side=side, **w) for w in corpus.warnings)
        warnings.extend(dict(side=side, code="SKIPPED_UNIT", **w) for w in corpus.skipped)
        audit.extend(dict(side=side, **w) for w in corpus.audit)
    old, new = corpora["old"], corpora["new"]
    event("compare")
    count = {side: sum(1 for _ in c.rows()) for side, c in corpora.items()}
    boot, payload = inspect_mod(cfg.mod) if cfg.mod else ({}, None)
    trusted = bool(old.version and game_dep(boot) == "="+old.version)
    if cfg.mod and not trusted:
        warnings.append(dict(code="MOD_OLD_VERSION_UNVERIFIED", expected=old.version,
                             actual=game_dep(boot)))
    if not cfg.old:
        warnings.append(dict(code="NO_OLD_SOURCE"))
    refs = read_references(cfg, inputs, payload)
    rows, retired = compare(old, new, refs, trusted, bool(cfg.old))
    ledger = account(refs, rows)
    data = dict(old=list(old.rows()), rows=rows, retired=retired, refs=refs,
                ledger=ledger, audit=audit, warnings=warnings,
                units=[_unit_row(u) for u in new.units])
    summary = dict(primary=count, targets=len(rows), unmatched_old=len(retired),
                   changes=dict(Counter(r["state"] for r in rows)),
                   origins=dict(Counter(r["origin"] for r in rows)),
                   decisions=dict(Counter(r["decision"] for r in rows)),
                   history=dict(Counter(r["status"] for r in ledger)),
                   reference_count=len(refs),
                   audit=dict(Counter(a["state"] for a in audit if a["side"] == "new")),
                   warnings=dict(Counter(w["code"] for w in warnings)),
                   host="compiled_passages" if cfg.new_host else "source_only")
    return data, summary


def report_files(folder):
    return {p.name: hashfile(p) for p in sorted(folder.iterdir()) if p.is_file()
            and p.name != "manifest.json" and not p.name.startswith(".pending-")}


def checked(folder, run):
    manifest = read_json(folder/"manifest.json")
    require(manifest.get("run") == run and sha(dumps(manifest["state"])) == run,
            "BAD_MANIFEST", "分析清单不匹配，请使用 --no-cache 重算", 3)
    for name in [t+".jsonl" for t in TABLES] + ["summary.json","review.csv","review.jsonl"]:
        file = folder / name
        require(file.is_file() and hashfile(file) == manifest["files"].get(name),
                "BAD_CACHE", f"{name} 被修改，请保留编辑副本并用 --no-cache 重算", 3)
    return read_json(folder/"summary.json")


def persist(folder, run, state, data, summary):
    folder.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        write_lines(folder / (name+".jsonl"), data[name])
    for ext in ("csv", "jsonl"):
        export(folder / ("review."+ext),
               template(run, data["rows"], data["refs"], data["ledger"]))
    write_json(folder/"summary.json", summary)
    write_json(folder/"manifest.json", dict(run=run, state=state, files=report_files(folder)))


def execute(cfg, args, event, need=()):
    event("inventory")
    run, state = snapshot(cfg)
    folder = cfg.output/"runs"/run[:20]
    cached = not args.no_cache and (folder/"manifest.json").is_file()
    if cached:
        event("resume")
        summary = checked(folder, run)
        data = {key: list(read_lines(folder/(key+".jsonl"))) for key in need}
    else:
        data, summary = analyze(cfg, state, event)
        require(snapshot(cfg)[0] == run, "INPUT_CHANGED", "分析过程中输入已改变，请重跑", 3)
        if not args.dry_run:
            event("write")
            persist(folder, run, state, data, summary)
    result = dict(run=run, cached=cached, sources=state["sources"], summary=summary,
                  folder=str(folder), persisted=cached or not args.dry_run)
    if not args.dry_run:
        write_json(cfg.output/"current.json", result)
        review_path = cfg.output/"review"/(run[:20]+".csv")
        if not review_path.exists():
            review_path.parent.mkdir(exist_ok=True)
            with review_path.open("xb") as dest:
                with (folder/"review.csv").open("rb") as src:
                    shutil.copyfileobj(src, dest)
        result["review_file"] = str(review_path)
    return result, data
