"""The CLI is the single entry for humans, shell scripts and agents."""
from __future__ import annotations

import argparse
import csv
import sys
import zipfile
from pathlib import Path

from . import __version__
from .common import Problem, SCHEMA, dumps, hashfile, require
from .config import KEYS, project
from .demo import demo
from .focus import CHANGES, focus, selector
from .pack import build, describe, verify_receipt
from .pipeline import doctor, execute
from .review import finalize

COMMANDS = {
    "init": "新建项目配置，不覆盖已有配置",
    "sample": "只分析两版选定的文件，并保存范围供复跑",
    "prepare": "首次接入两版源码和旧包，保存配置，生成已核对条目的试验包",
    "doctor": "检查输入、版本、底库和原包",
    "run": "静态提取、对账和漏抓审计，可追加 --build",
    "extract": "生成或复用按文件及段落定位的提取记录",
    "compare": "生成变更分类、旧译去向和审核表",
    "compare-runs": "只读比较同一输入的两份分析，核对旧记录与目标行的自动处理变化",
    "audit": "查看独立漏抓检查结果",
    "inspect-undies": "只读核对两个内层名称槽，省略两张表时仅列旧包中的脚本线索",
    "review": "筛选增量、接续翻译、展开标题或编号正文、查看审核进度",
    "validate": "校验审核决定和待合并译文",
    "build": "换壳并重新读取校验，可追加 --trial 或 --probe",
    "verify": "检查已有包，可对照浏览器诊断 JSON",
    "report": "查看本批次摘要及报告文件",
    "demo": "在新目录运行 50 条自造中性样例",
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("ARGUMENT", message)


def global_options(p, suppress=False):
    options = {"default":argparse.SUPPRESS} if suppress else {}
    p.add_argument("-c", "--config", metavar="PATH", help="默认 ./dol-i18n.json", **options)
    p.add_argument("--json", action="store_true", help="stdout 只输出一个 JSON 对象", **options)
    p.add_argument("--events", action="store_true", help="stderr 输出 JSONL 进度", **options)


def parser():
    p = Parser(prog="dol-i18n", description="增量汉化离线对账、审核和 ModI18N 验证",
               epilog="初次使用  dol-i18n demo ./neutral-test")
    global_options(p)
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", required=True)
    for name, help_text in COMMANDS.items():
        sub = subs.add_parser(name, help=help_text, description=help_text)
        global_options(sub, True)
        if name == "demo":
            sub.add_argument("directory", type=Path, nargs="?", default=Path("neutral-test"))
            continue
        if name == "compare-runs":
            sub.add_argument("before", type=Path, help="原分析目录")
            sub.add_argument("after", type=Path, help="新分析目录")
            sub.add_argument("--limit", type=int, default=10, help="JSON 每类示例数，0 表示只看统计")
            continue
        if name == "inspect-undies":
            sub.add_argument("--mod", metavar="PATH", help="旧包路径。只列文件线索时可单独使用")
            sub.add_argument("--baseline", type=Path, metavar="RUN_DIR", help="只复查旧分析目录中的相关自动项")
            for slot in ("under-lower", "genitals"):
                sub.add_argument("--"+slot, metavar="PATH", help="相对 game/ 的该槽名称表 JS 路径")
            continue
        for key in KEYS:
            sub.add_argument("--"+key.replace("_", "-"), metavar=key.upper())
        sub.add_argument("--dry-run", action="store_true", help="运行分析但不落盘")
        if name in ("sample", "prepare"):
            sub.add_argument("--file", action="append", metavar="PATH",
                             help="两版共用的 game/ 相对路径，可重复")
            for side in ("old", "new"):
                sub.add_argument("--"+side+"-file", action="append", metavar="PATH",
                                 help=f"仅 {side} 侧增加的相对路径，可重复")
        if name not in ("init", "prepare", "sample"):
            sub.add_argument("--sources-only", action="store_true", help="忽略词典和 Mod，仅分析源码")
            sub.add_argument("--no-dictionary", action="store_true", help="保留原包，跳过外部词典及快照")
        if name in ("init", "doctor"):
            continue
        cache = sub.add_mutually_exclusive_group()
        cache.add_argument("--no-cache", action="store_true", help="重新生成分析结果")
        cache.add_argument("--resume", action="store_true", help="复用指纹一致的已完成分析（默认）")
        if name == "prepare":
            reviews = sub.add_mutually_exclusive_group()
            reviews.add_argument("--pilot", action="store_true", help="使用本批次编辑过的抽样表")
            reviews.add_argument("--review", type=Path, help="指定审核表 CSV/JSONL")
            sub.set_defaults(trial=True, probe=True)
        if name == "review":
            from .assist import MODES
            sub.add_argument("--assist", nargs="?", const="display", choices=MODES,
                             help="用 --review 接续本批决定。pronouns 单列共享指代输出，qa 复查已批准译文")
            sub.add_argument("--context-index", type=Path, help="配合 --assist contexts，指定本批 audit_routes 正文分组 JSONL")
            sub.add_argument("--limit", type=int, help="辅助表新增行数，默认 50，不截断已确认决定")
            sub.add_argument("--answers", type=Path, metavar="JSONL",
                             help="用 --assist drafts 回收本批编号译稿，逐行校验，只填建议")
            sub.add_argument("--focus", action="append", type=selector, metavar="changes|PATH[:FIRST[-LAST]]",
                             help="changes 查新增、改写、移动和重复增量。可重复指定新版文件或行段取并集")
            sub.add_argument("--reuse-exact", type=Path,
                             help="仅为 --focus 预填同两版、同宿主与原包的已核决定，仍需显式导入新表")
            sub.add_argument("--from-review", type=Path, help="已人工确认的旧批次 CSV/JSONL，仅生成建议")
            sub.add_argument("--from-workspace", type=Path, help="旧审核表对应的输出目录，内含 runs")
            current = sub.add_mutually_exclusive_group()
            current.add_argument("--expand-sheet", "--expand-labels", dest="expand_labels", type=Path, metavar="CSV",
                                 help="按新版展开 label 标题、slots 编号或 elide 省略稿。校验整表后另存可导入副本")
            current.add_argument("--pilot", action="store_true", help="检查当前批次抽样表的进度")
            current.add_argument("--review", type=Path, help="显式导入本批审核表 CSV/JSONL")
        if name in ("run", "build", "validate"):
            sub.add_argument("--review", type=Path, help="显式导入审核表 CSV/JSONL")
        if name == "run":
            sub.add_argument("--build", action="store_true", help="静态流程后构建及校验")
        if name == "build":
            sub.add_argument("--incremental", action="store_true",
                             help="完整双版本输入，生成严格试装包、未审兼容包及问题清单")
        if name in ("build", "run"):
            sub.add_argument("--trial", action="store_true", help="允许未完成的试验包，记录隔离项")
            sub.add_argument("--probe", action="store_true", help="额外生成可观测诊断副本")
        if name == "verify":
            packages = sub.add_mutually_exclusive_group(required=True)
            packages.add_argument("--package", type=Path, help="待验证的输出 ZIP")
            packages.add_argument("--prepared", action="store_true", help="核对当前项目的普通包和诊断包，回放诊断包")
            captures = sub.add_mutually_exclusive_group()
            captures.add_argument("--captures", type=Path, metavar="DIR",
                                  help="从指定目录核对本词典唯一一组原名下载，含冷热缓存检查")
            captures.add_argument("--runtime", type=Path, action="append", help="浏览器诊断 JSON，可重复传入")
            captures.add_argument("--pair", nargs=2, type=Path, metavar=("COLD", "HOT"),
                                  help="按顺序提供两次观测，自动核对缓存")
            sub.add_argument("--check-cache", action="store_true", help="核对一次 miss 后接一次 hit")
            sub.add_argument("--receipt", type=Path, help="默认读取包旁边的 build.json")
            sub.add_argument("--standalone", action="store_true", help="仅检查包结构，无需项目")
    return p


def dispatch(args, event):
    name = args.command
    if name == "demo":
        return demo(args.directory, event)
    if name == "compare-runs":
        from .regression import compare_runs
        require(not args.config, "ARGUMENT", "compare-runs 只读取两个分析目录，无需 -c")
        return compare_runs(args.before, args.after, args.limit, event)
    if name == "init":
        return project(args, init=True)
    if name == "verify" and args.pair:
        args.runtime, args.check_cache = args.pair, True
    if name == "verify" and args.standalone:
        require(not args.runtime and not args.receipt and not args.check_cache
                and not args.prepared and not args.captures, "RUNTIME_PROJECT",
                "运行时及清单校验需项目输入")
        return describe(args.package, Path(args.mod) if args.mod else None)[0]
    if name == "inspect-undies" and args.baseline:
        from .undies import baseline
        require(not any((args.config, args.mod, args.under_lower, args.genitals)), "BASELINE_OPTIONS",
                "--baseline 只读取指定的旧批次目录，请勿混用项目、旧包或名称表参数")
        return baseline(args.baseline)
    cfg = project(args)
    if name == "inspect-undies":
        from .undies import inspect
        return inspect(cfg, args.under_lower, args.genitals, event)
    if name == "sample":
        path = Path(args.config or "dol-i18n.json").resolve()
        require(path.is_file() or path.suffix.lower() == ".json",
                "CONFIG_FORMAT", "新项目配置请使用 .json 文件")
        result, _ = execute(cfg, args, event)
        if not path.exists() and not args.dry_run:
            project(args, init=True)
        result["config"] = str(path)
        return result
    if name == "prepare":
        from .prepare import prepare
        return prepare(cfg, args, event)
    if args.sources_only or args.no_dictionary:
        from dataclasses import replace
        cfg = replace(cfg, mod=None if args.sources_only else cfg.mod, dictionary=None, snapshot=None)
        require(not args.sources_only or name in ("extract","doctor","audit","compare","run","report","review"),
                "SOURCES_ONLY", "此操作需要词典或原包")
    if name == "doctor":
        return doctor(cfg)
    if name == "run":
        require(args.build or not (args.trial or args.probe), "BUILD_FLAG", "--trial/--probe 需搭配 --build")
    is_build = name == "build" or (name == "run" and args.build)
    incremental = getattr(args, "incremental", False)
    if incremental:
        require(not (args.probe or args.dry_run or cfg.sample) and cfg.old and cfg.old_host and cfg.new_host and cfg.mod,
                "INCREMENTAL_INPUT", "增量双包需要两版完整源码、HTML 和旧包，不支持样本、--probe 或 --dry-run")
        args.trial = True
    if name == "review":
        require(args.limit is None or (args.assist and args.assist != "qa" and args.limit > 0),
                "ASSIST_INPUT", "--limit 需搭配非 qa 的 --assist，且大于零")
        require(not args.assist or not (args.expand_labels or args.pilot or args.reuse_exact or args.from_review),
                "ASSIST_INPUT", "--assist 只接续 --review 本批决定，标题和编号请先展开")
        require((args.assist == "contexts") == bool(args.context_index),
                "ASSIST_INPUT", "--assist contexts 和 --context-index 须同时提供")
        require(args.assist != "qa" or args.review, "ASSIST_INPUT", "qa 需要 --review 指定本批审核表")
        require(not args.answers or args.assist == "drafts", "ASSIST_INPUT", "--answers 只配合 --assist drafts")
        require(not args.expand_labels or not (args.focus or args.reuse_exact or args.from_review),
                "LABEL_INPUT", "--expand-sheet 请单独传入编辑过的审核 CSV")
        require(not args.from_workspace or args.from_review or args.reuse_exact, "HISTORY_INPUT",
                "--from-workspace 需搭配 --from-review 或 --reuse-exact")
        require(not args.reuse_exact or (args.focus and not (args.from_review or args.review or args.pilot)),
                "HISTORY_INPUT", "--reuse-exact 需搭配 --focus，不能同时导入其他审核表")
    validation = name in ("validate", "review") or (name == "run" and args.review)
    need = ("rows","refs","units") if is_build or validation else (
        ("units",) if name == "verify" else ())
    if name == "review" and CHANGES in (args.focus or ()):
        require(cfg.old, "FOCUS_PAIR", "changes 需要两版源码，请提供 --old")
        need += ("old",)
    if name == "verify" and args.prepared:
        from .prepare import prepared_inputs
        result, data, args.package = prepared_inputs(cfg, args, event)
    else:
        result, data = execute(cfg, args, event, need)
    if is_build:
        event("build")
        result["build"] = build(cfg, args, result, data)
        if incremental:
            from .incremental import deliver
            event("incremental")
            result["incremental"] = deliver(cfg, result, data)
    elif validation:
        event("validate")
        if name == "review" and args.expand_labels:
            from .labels import expand
            result["labels"], result["validation"] = expand(cfg.output, result["run"], data,
                                                           args.expand_labels, args.dry_run)
            return result
        if name == "review" and args.pilot:
            from .prepare import pilot_path
            args.review = pilot_path(cfg.output, result["run"])
        assisting = name == "review" and args.assist
        digest = hashfile(args.review) if assisting and args.review else ""
        _, stats = finalize(result["run"], data["rows"], data["refs"], args.review, units=data["units"])
        result["validation"] = stats
        if assisting:
            from .assist import assist
            result["assist"] = assist(cfg.output, result["run"], data, args, digest)
        elif name == "review" and args.focus:
            draft = None
            if args.reuse_exact:
                from functools import partial
                from .history import exact_draft
                draft = partial(exact_draft, cfg, result["run"], data, args.reuse_exact, args.from_workspace)
            result["focus"] = focus(cfg.output, result["run"], data["rows"], args.focus,
                                    export=not args.dry_run and args.review is None,
                                    old=data.get("old"), units=data["units"], draft=draft)
        if name == "review" and args.from_review:
            from .history import suggest
            result["suggestions"] = suggest(cfg, result, data["rows"], args.from_review,
                                            args.from_workspace, args.dry_run, units=data["units"])
    elif name == "verify":
        event("verify")
        pkg, targets = describe(args.package, cfg.mod, data["units"])
        version = result["sources"]["new"]["version"]
        require(not version or pkg["game_dep"] == "="+version,
                "WRONG_GAME", "包的 GameVersion 与新版输入不符", 4)
        pkg["receipt"] = verify_receipt(args.package, pkg, result["run"], cfg.mod, args.receipt)
        if args.prepared:
            ordinary = result["ordinary"]
            require(pkg["probe"] and pkg["mod_version"] == ordinary["mod_version"]+"-probe"
                    and pkg["dictionary_sha256"] == ordinary["dictionary_sha256"]
                    and pkg["entries"] == ordinary["entries"] and pkg["receipt"] == "trial"
                    and pkg["target_count"] == ordinary["target_count"],
                    "PREPARED_RECEIPT", "诊断包与同批普通包不匹配", 4)
        if cfg.sample:
            require(pkg["receipt"] != "merged", "SAMPLE_TRIAL_ONLY",
                    "样本项目不能出具完整合并包的验收结论", 4)
        result["package"] = pkg
        if args.captures:
            from .observe import capture_pair
            args.runtime = capture_pair(args.captures, pkg)
            args.check_cache = True
        if args.runtime or args.check_cache:
            from .observe import verify_observations
            result["runtime"] = verify_observations(args, cfg.output, result, targets)
    return result


def human(name, result):
    print(f"dol-i18n {__version__}  ·  {name}")
    if name == "compare-runs":
        from .regression import describe
        print(describe(result))
        return
    if name == "inspect-undies":
        from .undies import describe
        print(describe(result))
        return
    if "summary" not in result:
        print(dumps(result, True))
        return
    summary = result["summary"]
    counts = summary["decisions"]
    if "sample" in summary:
        sample = summary["sample"]
        print(f"局部样本  {len(sample['old'])} → {len(sample['new'])} 个文件  "
              f"排除范围外旧记录 {sample['excluded_refs']} 条  仅可试验")
        if name == "sample" and result["persisted"]:
            print("选样配置", result["config"])
    print(f"批次 {result['run'][:20]}  {'已复用' if result['cached'] else '新分析'}"
          f"  {summary['host']}")
    print(f"提取 {summary['primary']['old']} → {summary['primary']['new']}  "
          f"自动处理 {counts.get('auto',0)}  待审 {counts.get('review',0)}  "
          f"未解释旧记录 {summary['history'].get('unresolved',0)}")
    lower = summary.get("lower_names")
    if lower:
        print(f"下装中文名  原样继承字段 {lower.get('field',0)} 条  "
              f"补充显示回退 {lower.get('fallback',0)} 条（改写单列，不计入原样继承）")
        mixed = summary.get("lower_mixed", {})
        if mixed.get("rows"):
            print(f"其中 {mixed['rows']} 条带宏，原位保留 {mixed['calls']} 次调用")
        for slot in ("under_lower", "genitals"):
            if lower.get("field:"+slot):
                print(f"undies {slot}  原样继承字段 {lower['field:'+slot]} 条  "
                      f"改写回退赋值 {lower['fallback:'+slot]} 条")
    if summary.get("typeb_projected"):
        print("旧包坐标校正（已计入旧记录统计）", dumps(summary["typeb_projected"]))
    repeats = summary.get("exact_repeats")
    if repeats and repeats["entries"]:
        print(f"重复原文逐处核实  {repeats['groups']} 组  {repeats['entries']} 条（已计入自动继承）")
    local = summary.get("changes", {}).get("unchanged_widget", 0)
    if local:
        print(f"未改动的独立 Widget 文案  {local} 条（已计入自动继承）")
    isolated = summary.get("changes", {}).get("independent_branch", 0)
    if isolated:
        print(f"仅互斥分支文案变化  {isolated} 条（已计入自动继承）")
    pronouns = summary.get("pronouns")
    if pronouns and (pronouns["omission_rows"] or pronouns["output_rows"]):
        print(f"人物指代  正文省略 {pronouns['omission_rows']} 条  输出文案 {pronouns['output_rows']} 条"
              "（已计入自动继承）")
    if pronouns and pronouns.get("description_rows"):
        print(f"人物描述  显示改写 {pronouns['description_rows']} 条（已计入改写，未覆盖原始描述）")
    for label, key in [("变更","changes"),("审计","audit"),("提示","warnings")]:
        if summary[key]:
            print(label, dumps(summary[key]))
    if result["persisted"]:
        print("分析目录", result["folder"])
    if "review_file" in result:
        print(f"待审分组 {summary['review_groups']}  差异预览", result["differences"])
        print("审核副本", result["review_file"])
        print("抽样副本", result["pilot_file"])
    if "validation" in result:
        progress = result["validation"]
        print(f"本次审核后  已选 {progress['selected']}  仍待审 {progress['pending']}  "
              f"有效操作 {progress['review_actions']}  未解释旧记录 {progress['unexplained']}")
    if "labels" in result:
        labels = result["labels"]
        print("按新版原文展开", labels["expanded"], "处，其中编号正文", labels["slots"], "处。已校验整表。")
        if labels.get("elided_slots"):
            print("保留调用、按已核中文值省略显示的编号", labels["elided_slots"], "处。")
        if "csv" in labels:
            print("请复核后用 --review 显式导入", labels["csv"])
    if "assist" in result:
        view = result["assist"]
        if "qa" in view:
            qa = view["qa"]
            print("已批准译文复看", qa["checked"], "有提示", qa["flagged"], dumps(qa["flags"]),
                  "未纳入复看的批准项", qa["other_approved"])
            if qa.get("elided_rows"):
                print("上述译文中", qa["elided_rows"], "条有省略，共", qa["elided_slots"],
                      "个编号。已知模板的异常回显单列，不重复报 dynamic。")
            if "csv" in qa:
                print("只读线索，需核实实际显示", qa["csv"], qa["file_status"])
        else:
            if "shared_host" in view:
                if view["shared_host"]:
                    print("共享指代建议按原状态分组", dumps(view["queues"]), "。留空沿用现状。请核对影响所有调用方的改动。")
                    print("其他已选段落译文中出现同名调用的条数", dumps(view["selected_mentions"]), "。实际分支需另核。")
                else:
                    print("未核实唯一且无已知覆盖的共享人物定义，不生成建议。")
            else:
                print("选区内待审", dumps(view["queues"]), "范围外待审", view["outside_pending"])
            print("符合筛选", view["eligible"], "本次列出", view["shown"], "沿用已有操作", view["carried"])
            if view["mode"] == "contexts":
                print("本表新行分组", view["shown_groups"], "。差异为定位提示，每条决定独立，留空仍待审。")
            if "draft_review" in view:
                triage = view["draft_review"]
                print("先列出无专项提示的", triage["without_hints"], "条，再列需专项复核的", triage["flagged"],
                      "条。提示可重叠", dumps(triage["flags"]))
            if "requests" in view:
                print("本地编号文案", view["requests"], "。保留原选区和审核输入，用 --answers 交回 key、draft 两列 JSONL。")
            if "drafts" in view:
                print("译稿检查", dumps(view["drafts"]), "建议正文与旧参考对比", dumps(view["wording"]))
                print("建议中需核对 his / His 归属的条数", view["owner_review"])
                if view.get("elided_slots"):
                    print("建议省略显示的编号", view["elided_slots"], "处。请逐个核对人物和物主。")
                print("same 只表示去掉编号和空白后文字一致。仍需核对位置、语义和动态输出。")
            if "csv" in view:
                print("已保留原副本" if view["file_status"] == "preserved" else "辅助审核副本", view["csv"])
                print("建议不生效。逐行确认 action 和 translation，label、slots 或 elide 先用 review --expand-sheet 展开。")
                print("用 --review 显式导入累计表，未回答行保持原状态。")
    if "focus" in result:
        view = result["focus"]
        print("所选新版目标", dumps(view["decisions"]), "范围外待审", view["outside_pending"])
        print("待审提示（需逐条确认）", dumps(view["hints"]))
        if "changes" in view:
            print("增量与补选", dumps(view["changes"]), "其中旧版别处有同文", view["seen_elsewhere"])
            print("可单填标题的待审行", view["link_labels"]["rows"], "不同标题", view["link_labels"]["distinct"])
        if "reuse" in view:
            reuse = view["reuse"]
            print("可预填决定", dumps(reuse["prefilled"]), "排除", dumps(reuse["excluded"]))
            print("预填未生效。请先复核副本，已有文件保留原编辑。")
        if "csv" in view:
            print("已保留原副本" if view["file_status"] == "preserved" else "局部审核副本", view["csv"])
            print("编辑后用 --review 显式导入。此表不含旧记录退役项。")
            if view.get("link_labels", {}).get("rows"):
                print("只翻链接标题时，填 action=label 和 translation，再用 review --expand-labels 表名。")
    if "suggestions" in result:
        hints = result["suggestions"]
        print(f"历史建议 {hints['count']} 条  上下文变化 {hints['context_changed']} 条  "
              f"与候选有差异 {hints['conflicts']} 条  排除 {dumps(hints['excluded'])}")
        if hints.get("code_count"):
            print("非显示指令可继承", hints["code_count"], "排除", dumps(hints["code_excluded"]))
            if hints["persisted"]:
                print("非显示专用草稿，使用 --review 显式接续，已有累计表时不要覆盖", hints["code_draft"])
        if hints["persisted"]:
            print("只读参考", hints["csv"])
            print("如需采用，请在本批审核副本用 approve 明确填写译文。")
    if "package" in result:
        pkg = result["package"]
        if "ordinary" in result:
            print("已核对普通包、配套诊断包及构建清单，两包共用同一份字典。")
        print(f"静态回放通过  {pkg['mod_version']}  {pkg['entries']} 条  清单 {pkg['receipt']}")
        if "runtime" not in result:
            print("未提供浏览器观测，尚未验证加载。")
    if "runtime" in result:
        runtime = result["runtime"]
        captures = runtime.get("observations", [runtime])
        version_source = captures[0]["game_source"]
        game = captures[0]["game"] or "未读到"
        if version_source:
            game += f"（{version_source}）"
        print(f"替换核对通过  {runtime['entries'].get('exact', 0)} 条  "
              f"游戏 {game}  加载器 {captures[0]['loader']}  "
              f"来源 {captures[0]['source']}  "
              f"缓存 {' → '.join(str(c['cache']) for c in captures)}")
        for capture in captures:
            if "record" in capture:
                print("观测记录", capture["record"])
        if runtime.get("checked_cache"):
            print("已核对两次加载环境、采集顺序及冷启动 miss → 热启动 hit。")
            if "record" in runtime:
                print("联合记录", runtime["record"])
        elif len(captures) > 1:
            print("仅逐份核对替换，未验收冷热顺序。环境变化字段", dumps(runtime["changed"]))
        print("还需在界面核对译文和实际操作，并确认回退。")
    if "build" in result:
        b = result["build"]
        print("构建", b["profile"], dumps(b["stats"]))
        for r in b["artifacts"]:
            print("诊断包" if r["probe"] else "普通包", r["path"])
    if "incremental" in result:
        inc = result["incremental"]
        print("严格试装包与兼容试验包二选一。仍待审核，不可发布。")
        print("兼容试验包", inc["package"])
        print("待处理清单", inc["queue"], dumps(inc["counts"]))
        if inc.get("visible_entries"):
            print("Widget 显示文本试迁移", inc["visible_entries"], "条，依据见", inc["visible"])
        if inc.get("actor_entries"):
            print("固定人物宏试迁移", inc["actor_entries"], "条，依据见", inc["actors"])
        if inc.get("display_entries"):
            print("首遍显示文本试迁移", inc["display_entries"], "条，依据见", inc["displays"])
        if inc.get("prefix_entries"):
            print("普通 Passage 前缀试迁移", inc["prefix_entries"], "条，依据见", inc["prefixes"])
        if inc.get("widget_entries"):
            print("未变 Widget 内试迁移", inc["widget_entries"], "条，依据见", inc["widgets"])
    if name == "prepare" and result.get("prepared"):
        prep = result["prepared"]
        print("项目配置", prep["config"])
        print("实测清单", prep["checklist"])
        print("实测记录", prep["notes"])
        print("抽查词条", prep["spot_check"])
        print("试验包仅含已核准的条目。普通包和诊断包请分开启用。")
    if name == "demo":
        print("中性样例逐条核对 50/50，未启动游戏。")
    if "sample" in summary and result["persisted"] and name in ("sample", "run", "report"):
        if summary["host"] == "source_only":
            print("未提供新版编译 HTML，当前只做静态分析。构建前需在配置中填写 new_host。")
        elif summary["review_reasons"].get("sample_old_unverified"):
            print("缺少旧版编译 HTML，旧译只作候选。请核对抽样表，或在配置中补充 old_host。")
    if not result["persisted"] and "ordinary" not in result:
        print("预览完成，未写入。")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    csv.field_size_limit(16 * 1024 * 1024)
    argv = sys.argv[1:] if argv is None else argv
    machine = "--json" in argv
    command = None
    try:
        args = parser().parse_args(argv)
        command = args.command
        def event(stage, **fields):
            if args.events:
                print(dumps(dict(stage=stage, **fields)), file=sys.stderr, flush=True)
        result = dispatch(args, event)
        if args.json:
            print(dumps(dict(schema=SCHEMA, ok=True, command=command, result=result)))
        else:
            human(command, result)
        return 0
    except Problem as exc:
        error = exc
    except KeyboardInterrupt:
        error = Problem("INTERRUPTED", "执行已中断，可重新运行原命令", 130)
    except (OSError, ValueError, csv.Error, zipfile.BadZipFile, RuntimeError, EOFError) as exc:
        error = Problem("INPUT_IO", str(exc))
    if machine:
        print(dumps(dict(schema=SCHEMA, ok=False, command=command, error=dict(
            code=error.code, message=str(error), details=error.details))))
    else:
        print(f"[{error.code}] {error}", file=sys.stderr)
        if error.details:
            print(dumps(error.details, True), file=sys.stderr)
    return error.status
