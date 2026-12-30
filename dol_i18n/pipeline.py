"""Content-addressed, local-only analysis. Recheck inputs before reusing a result."""
from __future__ import annotations

from pkgutil import get_data
import platform
import sys
import shutil
from collections import Counter

from . import __version__
from .common import (SCHEMA, RULES, atomic, dumps, hashfile, sha, read_json, read_lines,
                     require, write_json, write_lines)
from .dictionary import game_dep, inspect_mod, read_references
from .diffs import groups, report
from .matching import compare, account, identity
from .review import template, export
from .sampling import dictionary_snapshot, limit_inheritance, relevant, source_snapshot
from .sources import Corpus, detect_version, extract, inventory

TABLES = ("old", "rows", "retired", "unpaired", "refs", "ledger", "audit", "warnings", "units", "groups")
DICT_SUFFIXES = (".csv", ".json", ".jsonl")


def snapshot(cfg):
    cfg.guard()
    require(cfg.new, "MISSING_NEW", "请用 --new 指定新版源码目录或 ZIP")
    files = {}
    versions = {}
    for side in ("old", "new"):
        path = getattr(cfg, side)
        if path and cfg.sample:
            files[side], versions[side] = source_snapshot(
                path, getattr(cfg, side+"_version"), cfg.sample[side])
        elif path:
            files[side] = inventory(path)
            versions[side] = detect_version(path, getattr(cfg, side+"_version"), files[side])
    for key in ("dictionary", "snapshot"):
        path = getattr(cfg, key)
        if path:
            files[key] = (dictionary_snapshot(path, cfg.sample["old"]) if cfg.sample
                          else inventory(path, DICT_SUFFIXES))
    for key in ("old_host", "new_host", "mod"):
        path = getattr(cfg, key)
        if path:
            require(path.is_file(), "NOT_FILE", f"{key} 需要文件")
            files[key] = hashfile(path)
    # Names matter for a single-file dictionary or source, not just bytes.
    names = {k: getattr(cfg, k).name for k in files if getattr(cfg, k).is_file()}
    rule_files = ("extractors/base", "extractors/javascript", "extractors/twee",
                  "extractors/rules", "extractors/__init__", "audit", "branches", "descriptions", "macros", "pronouns", "sources",
                  "elision", "lower_names", "matching", "dictionary", "validation", "review", "sampling", "diffs", "pipeline", "common")
    rule_hash = sha("".join(sha(get_data("dol_i18n", name+".py")) for name in rule_files))
    state = dict(schema=SCHEMA, version=__version__, rules=RULES, rule_sha256=rule_hash, inputs=files,
                 sources=versions, names=names)
    if cfg.sample:
        state["sample"] = cfg.sample
    run = sha(dumps(state))
    return run, state


def _references(cfg, inputs, payload, old):
    if not cfg.sample:
        return read_references(cfg, inputs, payload), 0
    paths = set(cfg.sample["old"])
    excluded = 0
    def include(ref):
        nonlocal excluded
        keep = relevant(ref, paths, old.targets)
        if not keep:
            excluded += 1
        return keep
    refs = read_references(cfg, inputs, payload, include)
    return refs, excluded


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
    old = None
    if cfg.sample:
        notes.append("SAMPLE_TRIAL_ONLY")
        if not cfg.new_host:
            notes.append("SAMPLE_HOST_REQUIRED")
        old = extract(cfg.old, state["sources"]["old"], state["inputs"]["old"],
                      cfg.old_host, sampled=True)
    refs, excluded = _references(cfg, state["inputs"], payload, old)
    return dict(run=run, sources=state["sources"], notes=notes, refs=len(refs),
                sample=cfg.sample, excluded_refs=excluded,
                mod_version=boot["version"] if boot else None, game_dep=game_dep(boot or {}),
                python=platform.python_version(), executable=sys.executable, encoding=sys.stdout.encoding,
                output=str(cfg.output))


def _unit_row(unit):
    result = dict(path=unit.path, kind=unit.kind, name=unit.name, body=unit.body,
                  host=unit.host, sha256=unit.body_hash)
    if unit.script_path:
        result["script_path"] = unit.script_path
    if unit.untagged and unit.header == ":: "+unit.name:
        result["untagged"] = True
    if unit.widget:
        result["widget"] = True
    return result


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
                         inputs[side], getattr(cfg, side+"_host"), sampled=bool(cfg.sample))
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
    refs, excluded = _references(cfg, inputs, payload, old)
    rows, retired = compare(old, new, refs, trusted, bool(cfg.old))
    if cfg.sample:
        limit_inheritance(rows, cfg.old_host, cfg.new_host, warnings)
        # Unseen in the new subset can mean moved outside it. Never request retirement.
        for ref in refs:
            if not ref.get("new_id"):
                ref["sample_unmapped"] = "new_unmatched" if ref.get("old_id") else "old_unverified"
    ledger = account(refs, rows)
    # A small line preview avoids exporting the whole old source to the reviewer.
    # Include nearby macros even when the primary extractor excluded them.
    todo = [r for r in rows if r["decision"] == "review"]
    for side, occurrence, context in ((old, "old_id", "before_context"), (new, "id", "after_context")):
        by_id = {r[occurrence]: r for r in todo if r[occurrence]}
        for r in todo:
            r[context] = ""
        for unit in side.units:
            lines = unit.source.splitlines()
            for r in unit.rows:
                if r["id"] not in by_id:
                    continue
                i = r["line"] - unit.first
                prev = lines[i-1].strip()[:120] if i else unit.header[:120]
                nxt = lines[i+1].strip()[:120] if i+1 < len(lines) else ""
                by_id[r["id"]][context] = prev + "  […]  " + nxt
    grouped = groups(map(vars, old.units), map(vars, new.units), todo)
    data = dict(old=list(old.rows()), rows=rows, refs=refs, groups=grouped,
                retired=[] if cfg.sample else retired, unpaired=retired if cfg.sample else [],
                ledger=ledger, audit=audit, warnings=warnings,
                units=[_unit_row(u) for u in new.units])
    repeats = [r for r in rows if r.get("repeat_count") and r["decision"] == "auto"]
    recognized = [r["pronouns"] for r in rows if r.get("pronouns") and r["decision"] == "auto"]
    mixed = [r["lower_calls"] for r in rows if r.get("lower_calls") and r["decision"] == "auto"]
    # PowerShell's default JSON reader rejects object keys differing only in case (He/he).
    calls = Counter(n for names in mixed for n in names)
    summary = dict(primary=count, targets=len(rows), unmatched_old=len(retired), review_groups=len(grouped),
                   exact_repeats=dict(groups=len({identity(r) for r in repeats}), entries=len(repeats)),
                   lower_names=dict(Counter(r["lower_name"] for r in rows
                                            if r.get("lower_name") and r["decision"] == "auto")),
                   lower_mixed=dict(rows=len(mixed), calls=sum(calls.values()),
                                    by_macro=[dict(name=n, count=c) for n, c in sorted(calls.items())]),
                   pronouns=dict(omission_rows=sum("omitted" in p for p in recognized),
                                 output_rows=sum("output" in p for p in recognized),
                                 description_rows=sum(bool(r.get("person_description")) for r in rows
                                                      if r["decision"] == "auto"),
                                 omitted=dict(Counter(k for p in recognized for k in p.get("omitted", ())))),
                   changes=dict(Counter(r["state"] for r in rows)),
                   origins=dict(Counter(r["origin"] for r in rows)),
                   decisions=dict(Counter(r["decision"] for r in rows)),
                   history=dict(Counter(r["status"] for r in ledger)),
                   typeb_projected=dict(Counter(entry["status"] for ref, entry in zip(refs, ledger)
                                                if "old_host_pos" in ref)),
                   reference_count=len(refs),
                   pending_chars=sum(len(r["original"]) for r in todo),
                   review_reasons=dict(Counter(s for r in todo for s in r["issues"])),
                   legacy_sources={k:dict(Counter(t["status"] for t in ledger if t["source"]==k))
                                   for k in sorted({t["source"] for t in ledger})},
                   audit=dict(Counter(a["state"] for a in audit if a["side"] == "new")),
                   warnings=dict(Counter(w["code"] for w in warnings)),
                   host="compiled_passages_and_js" if cfg.new_host else "source_only")
    if cfg.sample:
        summary["sample"] = dict(cfg.sample, excluded_refs=excluded, trial_only=True)
    return data, summary


def report_files(folder):
    return {p.name: hashfile(p) for p in sorted(folder.iterdir()) if p.is_file()
            and p.name != "manifest.json" and not p.name.startswith(".pending-")}


def checked(folder, run, required=None):
    manifest = read_json(folder/"manifest.json")
    require(isinstance(manifest,dict) and isinstance(manifest.get("files"),dict)
            and manifest.get("run") == run and sha(dumps(manifest.get("state"))) == run,
            "BAD_MANIFEST", "分析清单不匹配，请使用 --no-cache 重算", 3)
    if required is None:
        required = [t+".jsonl" for t in TABLES] + [
            "summary.json", "review.csv", "review.jsonl", "differences.txt"]
    for name in required:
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
    def write_preview(tmp):
        with tmp.open("w", encoding="utf-8-sig", newline="\n") as stream:
            report(stream, run, data["groups"])
    atomic(folder/"differences.txt", write_preview)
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
        result["differences"] = str(folder/"differences.txt")
        review_path = cfg.output/"review"/(run[:20]+".csv")
        if not review_path.exists():
            atomic(review_path, lambda p: shutil.copyfile(folder/"review.csv", p))
        result["review_file"] = str(review_path)
        pilot = review_path.with_name(run[:20]+"-pilot.csv")
        if not pilot.exists():
            from .review import pilot_items
            export(pilot, pilot_items(read_lines(folder/"review.jsonl")))
        result["pilot_file"] = str(pilot)
        write_json(cfg.output/"current.json", result)
    return result, data
