"""Short first-run workflow. The generated trial never counts as a full merge."""
from __future__ import annotations

import re
from pathlib import Path

from .common import (Problem, atomic, hashfile, read_json, require, safe_cell,
                     write_csv, write_json)
from .config import project
from .dictionary import inspect_mod
from .pack import build
from .pipeline import execute


def spot_checks(rows, limit=12):
    """Prefer two meanings of one phrase, approvals, scripts and diverse passages."""
    seen = {}
    chosen = {}
    for row in rows:
        if not row["translation"]:
            continue
        prior = seen.setdefault(row["original"], row)
        if prior["translation"] != row["translation"]:
            chosen[prior["id"]] = prior
            chosen[row["id"]] = row
            break
    for predicate in (lambda r: r["decision"] == "approved",
                      lambda r: r["kind"] == "js",
                      lambda r: r["origin"] != "primary"):
        used = set()
        for row in rows:
            if len(chosen) == limit:
                return chosen.values()
            key = row["kind"], row["name"]
            if row["translation"] and key not in used and predicate(row):
                chosen[row["id"]] = row
                used.add(key)
                if len(used) >= 2:
                    break
    for row in rows:
        if len(chosen) >= limit:
            break
        if row["translation"]:
            chosen[row["id"]] = row
    return chosen.values()


def handoff(config, cfg, result, rows, boot):
    trial = result["build"]
    ordinary, probe = trial["artifacts"]
    folder = Path(trial["directory"])
    spot = folder / "spot-check.csv"
    fields = ("kind", "name", "path", "line", "original", "translation", "decision", "id")
    write_csv(spot, fields, ([safe_cell(str(row[key])) for key in fields] for row in spot_checks(rows)))
    checklist = folder / "next.txt"
    versions = result["sources"]
    stats = trial["stats"]
    deps = [d["modName"] + " " + d["version"] for d in boot.get("dependenceInfo", [])
            if d["modName"] != "GameVersion"]
    config_arg = "'" + str(config).replace("'", "''") + "'"
    scope = result["summary"].get("sample")
    boundary = (f"局部样本　旧版 {len(scope['old'])} 个文件，新版 {len(scope['new'])} 个文件。"
                f"范围外 {scope['excluded_refs']} 条旧记录未参与对账。切勿覆盖原包。\n"
                if scope else "")
    notes = folder / "field-notes.txt"
    if not notes.exists():
        record_text = f"""本机实测记录　待填写。仅静态回放不能证明加载或交互通过。
批次 {result['run']}
构建 {folder.name}　试验字典 {trial['dictionary_sha256']}
版本 {versions['old']['version'] or '未知'} → {versions['new']['version']}
原包 {boot['version']}　普通副本 {ordinary['mod_version']}　诊断副本 {probe['mod_version']}
{boundary}本机环境与浏览器版本
加载器版本、Mod 组合和启用顺序
旧版原包对照
普通试验副本中抽查的界面、操作与前后状态
诊断副本的选包来源、首次和刷新后观测
中断或重新进入后的结果
切回原版原包后的结果
失败信息与最小复现
最终结论（通过 / 受阻 / 未验证）
"""
        atomic(notes, lambda p: p.write_bytes(record_text.encode("utf-8-sig")))
    guide = f"""本地试验包　{result['run'][:20]}　未验证实机加载
{boundary}源码 {versions['old']['version'] or '未知'} → {versions['new']['version']}
原包 {boot['version']}　依赖 {', '.join(deps) or '未列出'}
已选 {stats['selected']} 条　待审 {stats['pending']} 条　未解释旧记录 {stats['unexplained']} 条
定位依据 {result['summary']['host']}　计划抽查见同目录 spot-check.csv

使用独立的测试配置，保留原包和存档。每次只启用一个 ModI18N。
1. 旧版加载原包，确认原译正常，记录版本和 Mod 顺序。
2. 新版加载普通试验包，检查实际界面、交互及日志。
{ordinary['path']}
3. 切换到诊断包。加载完成后点右下角的“导出诊断”，确认文件已下载。刷新同一页后再导出一次。
{probe['path']}
4. 在 CLI 目录执行以下 PowerShell 命令。若下载位置不同请改成实际目录。
.\\dol-i18n.cmd verify -c {config_arg} --prepared --captures "$HOME\\Downloads"
同一词典有多组记录时，按首次、刷新后的顺序替换下面的文件名。
.\\dol-i18n.cmd verify -c {config_arg} --prepared --pair 'cold.json' 'hot.json'
5. 回到旧版和原包复核。下方的实测记录可填写，同一构建复跑会保留原记录。
实测记录 {notes}
分析目录 {result['folder']}
抽样审核 {result['pilot_file']}
分组差异 {result['differences']}
"""
    atomic(checklist, lambda p: p.write_bytes(guide.encode("utf-8-sig")))
    record = dict(status="ready", run=result["run"], build_id=folder.name,
                  profile=trial["profile"], receipt_sha256=hashfile(folder / "build.json"),
                  probe_sha256=probe["sha256"], config=str(config),
                  checklist=str(checklist), spot_check=str(spot), notes=str(notes))
    write_json(cfg.output / "prepared.json", record)
    return record


def pilot_path(output, run):
    path = output / "review" / (run[:20] + "-pilot.csv")
    require(path.is_file(), "NO_PILOT", "当前输入还没有抽样表，请先运行 sample 或 prepare")
    return path


def prepare(cfg, args, event):
    config = Path(args.config or "dol-i18n.json").resolve()
    require(config.is_file() or config.suffix.lower() == ".json",
            "CONFIG_FORMAT", "新项目配置请使用 .json 文件")
    require(cfg.old and cfg.new and cfg.mod, "PREPARE_INPUTS",
            "首次 prepare 需 --old、--new 和 --mod。没有原包时可以 run --sources-only")
    cfg.guard()
    require(cfg.old != cfg.new, "SAME_SOURCE", "两版源码指向相同路径，请核对 --old 和 --new")
    if not args.dry_run:
        # If this attempt stops mid-build, verification must not select an older trial.
        write_json(cfg.output / "prepared.json", dict(status="incomplete"))
    result, data = execute(cfg, args, event, ("rows", "refs", "units"))
    if not config.exists() and not args.dry_run:
        project(args, init=True)
    if args.pilot:
        args.review = pilot_path(cfg.output, result["run"])
    boot, _ = inspect_mod(cfg.mod, dictionary=False)
    try:
        event("build")
        result["build"] = build(cfg, args, result, data)
    except Problem as error:
        if not args.dry_run:
            error.details.update(config=str(config), pilot_file=result["pilot_file"],
                                 differences=result["differences"],
                                 warnings=result["summary"]["warnings"],
                                 reasons=result["summary"]["review_reasons"])
        raise
    if not args.dry_run:
        result["prepared"] = handoff(config, cfg, result, data["rows"], boot)
    return result


def prepared_package(output, run):
    pointer = output / "prepared.json"
    record = read_json(pointer) if pointer.is_file() else {}
    require(isinstance(record, dict) and record.get("status") == "ready" and
            record.get("profile") == "trial" and isinstance(record.get("build_id"), str) and
            re.fullmatch("[0-9a-f]{16}", record["build_id"]),
            "NO_PREPARED", "没有已完成的试验包，请先运行 prepare", 4)
    require(record.get("run") == run, "STALE_PREPARED", "当前输入已改变，请重新运行 prepare", 4)
    folder = output / "packages" / run[:20] / record["build_id"]
    receipt = folder / "build.json"
    package = folder / "ModI18N-trial-probe.mod.zip"
    require(receipt.is_file() and record.get("receipt_sha256") == hashfile(receipt)
            and package.is_file() and record.get("probe_sha256") == hashfile(package),
            "PREPARED_RECEIPT", "试验包或清单缺失或有改动，请复核原目录", 4)
    return package
