"""Construct a fresh local package by changing a very small set of ZIP members."""
from __future__ import annotations

from collections import defaultdict
from copy import copy
from pathlib import PurePosixPath
from pkgutil import get_data
import re
import zipfile

from . import descriptions, elision, lower_names, pronouns
from .common import (OUTPUT, STORY, atomic, dumps, hashfile, members, read_json,
                     require, sha, utf16, write_json, write_lines)
from .dictionary import game_dep, inspect_mod, typeb
from .macros import Frame, MacroContext
from .review import finalize
from .sources import astrals, codepoint
from .validation import check, check_script, check_span

PROBE = "dol-i18n-p0-probe.js"


def target(item, group):
    if group == STORY:
        require(not item.get("js") and not item.get("css"),
                "MIXED_TARGET", "Passage 条目不能同时声明 JS/CSS", 3)
        return "passage", item["pN"]
    require(item.get("js") is True and not item.get("css") and item.get("fileName"),
            "UNSUPPORTED_OUTPUT", "此版本仅能确认 JS 输出类型，CSS 与其他输出需单独验证", 3)
    return "js", item["fileName"]


def compile_payload(base, rows, refs):
    # Preserve extensions when the old row remains identifiable.
    source = {r["new_id"]: r["raw"] for r in refs
              if r.get("new_id") and r["source"] == "mod" and "raw" in r}
    groups = {STORY: [], OUTPUT: []}
    for row in rows:
        if not row["translation"]:
            continue
        require(row["kind"] in ("passage", "js"), "UNSUPPORTED_OUTPUT",
                "仅支持可验证的 Passage/JS 目标", 3)
        entry = dict(source.get(row["id"], {}))
        entry.update(f=row["original"], t=row["translation"], pos=row["pos"],
                     fileName=PurePosixPath(row["path"]).name)
        if row["kind"] == "passage":
            entry["pN"] = row["name"]
            groups[STORY].append(entry)
        else:
            entry["js"] = True
            groups[OUTPUT].append(entry)
    for group in groups.values():
        group.sort(key=lambda x: (x.get("pN", ""), x["fileName"], x["pos"]))
    return {**base, "typeB": {**base["typeB"], **groups}}


def replay(payload, units=None, *, actor_template=None):
    """Exact, fail-closed check. No fuzzy placement and no execution of user JavaScript."""
    tb = typeb(payload)
    addresses = defaultdict(list)
    for group in (STORY, OUTPUT):
        for item in tb[group]:
            key = target(item, group)
            addresses[key].append(item)
    require(addresses, "EMPTY_OUTPUT", "可验证的译文为零，未生成空包", 3)
    lookup = defaultdict(list)
    if units is not None:
        for unit in units:
            lookup[unit["kind"], unit["name"]].append(unit)
    reviewed = pronouns.reviewed_units(u for group in lookup.values() for u in group)
    person_labels = reviewed and pronouns.person_host(u for group in lookup.values() for u in group)
    shared = person_labels and pronouns.shared_host(u for group in lookup.values() for u in group)
    displays = elision.contexts(u for group in lookup.values() for u in group) if shared else {}
    lower = lower_names.Context(u for group in lookup.values() for u in group)
    # Recognize the fixed module only. Its presence never approves neighbouring text.
    from .actor_module import proven_subset, identity
    bodies = (u for group in lookup.values() for u in group)
    if actor_template is not None:
        from .actor_module import edited_bundle
        require(not tb[OUTPUT], "ACTOR_EDIT", "独立模块不能增加脚本", 4)
        actor_bundle = edited_bundle(tb[STORY], bodies, actor_template)
    else:
        actor_bundle = proven_subset(tb[STORY], bodies) if units is not None else set()
    protected = {e[0] for e in actor_bundle} - {"Widgets Text"}
    roles = set()
    targets = {}
    for key, entries in addresses.items():
        entries.sort(key=lambda x: x["pos"])
        body = None
        macros = None
        keys = None
        extra = []
        if units is not None:
            require(len(lookup[key]) == 1, "TARGET_COUNT", f"目标缺失或重复: {key}", 4)
            u = lookup[key][0]
            body = u["body"]
            extra = astrals(body)
            if key[0] == "passage":
                macros = MacroContext(body, key[1])
            elif key[0] == "js" and lower_names.CLOTHING.fullmatch(key[1]):
                keys = lower_names.key_positions(body)
            require(u["host"] not in ("missing", "different"), "HOST_DRIFT",
                    f"宿主与源码无法精确对齐: {key}", 4)
        cursor, end, fragments, signature = 0, 0, [], []
        deferred = 0
        for item in entries:
            pos, original = item["pos"], item["f"]
            require(pos >= end, "OVERLAP", f"同目标条目重叠: {key}", 4)
            end = pos + utf16(original)
            signature.append([pos, original, item["t"]])
            if body is not None:
                start = codepoint(extra, pos)
                require(start >= cursor and body.startswith(original, start),
                        "OFFSET_MISMATCH", f"{key} 的 UTF-16 位置 {pos} 未命中", 4)
                fragments.extend((body[cursor:start], item["t"]))
                cursor = start + len(original)
            if actor_bundle and macros and identity(item) in actor_bundle:
                errors = []
            elif macros:
                errors, _ = check_span(macros, start, original, item["t"],
                                       display_parents=displays.get(key[1]),
                                       person_labels=person_labels,
                                       reviewed=reviewed and u["host"] in pronouns.COMPILED)
            elif key[0] == "js":
                errors = check_script(key[1], pos, original, item["t"], keys)
            else:
                errors = check(original, item["t"], key[0])
            if (key == ("passage", pronouns.WIDGETS) and (body is None or shared)
                    and pronouns.shared_edit(pos, original, item["t"], errors)):
                errors = []
                deferred += int(body is None)
            if (key == ("passage", pronouns.WIDGETS) and (body is None or shared)
                    and descriptions.role_exact(pos, original, item["t"], errors)
                    and descriptions.has_prefix(entries)):
                errors = []
                deferred += int(body is None)
            if errors and key == ("passage", pronouns.WIDGETS) and original == descriptions.PREFIX:
                items = ((e["pos"], e["f"], e["t"]) for e in entries)
                hosts = None if body is None else lookup[("passage", descriptions.GENERATION)]
                other = descriptions.exact(pos, original, item["t"], other=True)
                if descriptions.allows(pos, original, item["t"], errors, items, hosts,
                                       shared if other else person_labels, other=other):
                    errors = []
                    deferred += int(body is None)
            if errors:
                role = lower_names.shape(*key, original, item["t"], errors, pos=pos)
                if role and (body is None or lower.allows(role, key[1], pos, original)):
                    roles.add(role)
                    errors = []
                    deferred += int(body is None)
            if body is None and key[0] == "passage" and errors:
                # A detached ZIP can prove literal structure only. Never use
                # this branch to approve a translation or verify a project.
                if ((key[1] != pronouns.WIDGETS and elision.positions(original, item["t"]))
                        or pronouns.change(key[1], original, item["t"], errors, person_labels=True)):
                    errors = []
                    deferred += 1
                # Generic standalone display slots would also accept swapped
                # labels or an edit to a different occurrence of "them".
                elif errors == ["macro"] and not (key[1] == pronouns.WIDGETS and (
                        original in pronouns.PERSON_LABELS or
                        any(original == src for _, src, _ in pronouns.SHARED.values()))):
                    errors = check(original, item["t"], frame=Frame(passage=key[1], standalone=True))
                    deferred += 1
            require(original and not errors, "UNSAFE_TEXT",
                    f"{key} 出现非法译文或空原文", 3, issues=errors)
        token = sha(dumps(key))
        item = dict(count=len(entries), signature=sha(dumps(signature)), kind=key[0], name=key[1])
        if deferred:
            item["context_deferred"] = deferred
        if body is not None:
            fragments.append(body[cursor:])
            final = "".join(fragments)
            if key[0] == "passage" and key[1] in protected:
                from .guard_migration import actor_trace
                from .omission_migration import normalized
                require(actor_trace(body) == actor_trace(normalized(final)), "MODULE_ORDER",
                        "合并后人物调用或控制顺序改变", 4)
            item.update(before=sha(body), after=sha(final))
        targets[token] = item
    lower_names.paired(roles)
    return targets


def _probe_data(dictionary_hash):
    runtime = get_data("dol_i18n", "assets/probe.js").decode("utf-8")
    return runtime.replace("__DOL_DICTIONARY_HASH__", dictionary_hash).encode("utf-8")


def make_boot(base, game_version, version, probe=False):
    # Mirror the version and GameVersion updates in NumberSir's change_mod_version.js.
    require(game_version, "MISSING_VERSION", "请提供 --new-version 或 version 文件", 3)
    require(re.fullmatch(r"[0-9A-Za-z._+-]{1,120}", version)
            and re.search(r"(?:^|[-+])v"+re.escape(game_version)+r"(?:[-+]|$)", version),
            "MOD_VERSION", f"mod_version 必须含 v{game_version} 版本段", 3)
    require(version != base["version"], "VERSION_REUSED", "不要复用旧包版本号", 3)
    deps = [dict(d) for d in base.get("dependenceInfo", [])]
    for dep in deps:
        if dep["modName"] == "GameVersion":
            dep["version"] = "=" + game_version
    if not any(d["modName"] == "GameVersion" for d in deps):
        deps.append(dict(modName="GameVersion", version="="+game_version))
    boot = dict(base, version=version, dependenceInfo=deps)
    if probe:
        require(boot.get("scriptFileList_earlyload"), "NO_EARLYLOAD",
                "此壳没有 earlyload 脚本，无法接入诊断。只试普通包可用 build --trial", 3)
        boot["scriptFileList_earlyload"] = [PROBE] + list(boot["scriptFileList_earlyload"])
    return boot


def copy_zip(base, dest, changes):
    with zipfile.ZipFile(base, "r") as src, zipfile.ZipFile(dest, "w") as dst:
        names = members(src)
        require(PROBE.casefold() not in {k.casefold() for k in names}, "NESTED_PROBE",
                "请从原始未加诊断的 ModI18N 包开始", 3)
        dst.comment = src.comment
        for item in src.infolist():
            content = changes[item.filename] if item.filename in changes else src.read(item)
            dst.writestr(copy(item), content)
        for name in sorted(set(changes)-set(names)):
            dst.writestr(zipfile.ZipInfo(name), changes[name], compress_type=zipfile.ZIP_DEFLATED)


def verify_shell(base, candidate):
    original, old = inspect_mod(base)
    boot, new = inspect_mod(candidate)
    diagnostic = PROBE in boot.get("scriptFileList_earlyload", [])
    exception = {"boot.json", "i18n.json"}
    with zipfile.ZipFile(base) as a, zipfile.ZipFile(candidate) as b:
        names = set(members(a))
        require(PROBE not in names, "NESTED_PROBE", "对照壳已包含探针", 4)
        require(set(members(b)) == names | ({PROBE} if diagnostic else set()),
                "SHELL_MEMBERS", "存在非预期的新增或缺失成员", 4)
        for name in sorted(names - exception):
            require(sha(a.read(name)) == sha(b.read(name)),
                    "SHELL_CHANGED", f"壳成员内容发生变化: {name}", 4)
        if diagnostic:
            require(b.read(PROBE) == _probe_data(sha(b.read("i18n.json"))),
                    "PROBE_CHANGED", "探针代码或词典标记不匹配", 4)
    game = game_dep(boot)
    require(game.startswith("="), "VERSION_MISSING", "需要确切的 GameVersion", 4)
    allowed = make_boot(original, game[1:], boot["version"], diagnostic)
    require(allowed == boot, "BOOT_CHANGED", "boot.json 存在非预期修改", 4)
    require({k: v for k, v in old.items() if k != "typeB"} ==
            {k: v for k, v in new.items() if k != "typeB"}
            and {k: v for k, v in old["typeB"].items() if k not in (STORY, OUTPUT)} ==
            {k: v for k, v in new["typeB"].items() if k not in (STORY, OUTPUT)},
            "EXTENSION_CHANGED", "字典扩展字段发生变化", 4)
    return dict(checked=len(names-exception), diagnostic=diagnostic)


def describe(candidate, base=None, units=None, *, actor_template=None):
    boot, payload = inspect_mod(candidate)
    targets = replay(payload, units, actor_template=actor_template)
    with zipfile.ZipFile(candidate) as z:
        bad = z.testzip()
        require(bad is None, "ZIP_CRC", f"CRC 校验失败: {bad}", 4)
        dictionary_hash = sha(z.read("i18n.json"))
        if PROBE in z.namelist() or PROBE in boot.get("scriptFileList_earlyload", []):
            require(boot.get("scriptFileList_earlyload", [])[:1] == [PROBE] and
                    z.read(PROBE) == _probe_data(dictionary_hash),
                    "PROBE_CHANGED", "诊断脚本版本、签名或位置不符。请用当前 CLI 重新生成诊断包", 4)
    result = dict(path=str(candidate), sha256=hashfile(candidate),
                  dictionary_sha256=dictionary_hash, mod_version=boot["version"],
                  game_dep=game_dep(boot), target_count=len(targets),
                  entries=sum(r["count"] for r in targets.values()),
                  probe=PROBE in boot.get("scriptFileList_earlyload", []),
                  replay="exact" if units is not None else "structure_only")
    if units is None:
        result["context_deferred"] = sum(t.get("context_deferred", 0) for t in targets.values())
    if base:
        result["shell"] = verify_shell(base, candidate)
    return result, targets


def verify_receipt(candidate, report, run, base, receipt=None):
    """A valid ZIP can still have lost most of the dictionary after leaving this tool."""
    path = receipt or candidate.parent/"build.json"
    if not receipt and not path.exists():
        return "untracked"
    record = read_json(path)
    require(isinstance(record, dict) and record.get("run") == run and
            isinstance(record.get("artifacts"), list),
            "BUILD_BATCH", "构建清单与输入或规则版本不一致，请按本批次重新构建", 4)
    if base:
        require(hashfile(base) == record.get("mod"), "BUILD_BASE", "原壳与构建清单不符", 4)
    matches = [x for x in record["artifacts"] if isinstance(x,dict) and
               x.get("sha256") == report["sha256"] and
               x.get("dictionary_sha256") == report["dictionary_sha256"] and
               x.get("entries") == report["entries"]]
    require(len(matches) == 1 and record.get("profile") in ("merged","trial"),
            "BUILD_HASH", "文件或词条数与生成清单不符，可能被修改或漏项", 4)
    return record["profile"]


def output_version(cfg, game, fingerprint):
    if cfg.sample:
        return (cfg.mod_version or f"v{game}") + "-sample-" + fingerprint[:12]
    return cfg.mod_version or f"v{game}-p0-{fingerprint[:12]}"


def build(cfg, args, result, data, *, actor_module=False, preview_module=None):
    if preview_module is not None:
        require(args.trial and not (cfg.sample or actor_module or args.probe),
                "MODULE_TRIAL_ONLY", "模拟模块只能在完整项目的 --trial 中预览", 3)
    from .pipeline import snapshot
    if cfg.sample:
        require(args.trial, "SAMPLE_TRIAL_ONLY", "局部样本只能构建 --trial 试验包", 3)
        require(cfg.new_host, "SAMPLE_HOST_REQUIRED",
                "局部样本尚无新版宿主定位证据。请在配置中补充 new_host 后重新对账", 3)
    require(cfg.mod, "MISSING_MOD", "构建需要 --mod 指向旧版明文 ModI18N ZIP")
    run = result["run"]
    review_hash = hashfile(args.review) if args.review else None
    if actor_module:
        from .actor_module import scoped_run
        require(not (cfg.sample or args.trial or args.probe), "ACTOR_SCOPE", "仅支持独立普通模块", 3)
    ledger, stats = finalize(run, data["rows"], data["refs"], args.review, units=data["units"],
                             actor_module=actor_module)
    require(not args.review or hashfile(args.review) == review_hash, "REVIEW_CHANGED",
            "读取过程中审核表变化，请关闭编辑器保存后重跑", 3)
    require(not args.review or stats["review_actions"] or
            not (stats["pending"] or stats["unexplained"]), "NO_REVIEW_ACTION",
            "提供的审核文件没有生效操作。请填写 action，或去掉 --review 仅用自动继承项", 3)
    require(args.trial or (stats["pending"] == 0 and stats["unexplained"] == 0),
            "REVIEW_REQUIRED", "尚有待审目标或未解释旧词条。可先 --trial 输出不完整测试副本", 3,
            **stats)
    original, base = inspect_mod(cfg.mod)
    rows = data["rows"]
    preview_ids = []
    if preview_module is not None:
        from .actor_migration import PINS
        from .actor_module import identity, preview_rows, prove
        require(cfg.old_host and cfg.new_host and
                tuple(map(hashfile, (cfg.old_host, cfg.new_host, cfg.mod))) == PINS,
                "MODULE_HOST", "模块不适用于这组输入", 3)
        digest = hashfile(preview_module)
        verify_shell(cfg.mod, preview_module)
        _, module = inspect_mod(preview_module)
        tb = typeb(module)
        entries = [identity(e) for e in tb[STORY]]
        require(not tb[OUTPUT] and prove(entries, data["units"]) and hashfile(preview_module) == digest,
                "MODULE_PROOF", "未识别的模块内容或输入已改变", 3)
        from .review import decisions
        deferred = {r["id"] for r in decisions(args.review)
                    if r["action"].strip().lower() == "defer"} if args.review else set()
        require(not args.review or hashfile(args.review) == review_hash, "REVIEW_CHANGED", "审核表已变化", 3)
        rows, preview_ids = preview_rows(rows, entries, deferred=deferred)
        stats.update(preview_only=len(preview_ids), preview_sha256=digest)
    payload = compile_payload(base, rows, data["refs"])
    anchor = None
    if actor_module == "edited":
        anchor = [(r["name"], r["pos"], r["original"], r["actor_draft"]) for r in rows]
    exact = replay(payload, data["units"], actor_template=anchor)
    raw = dumps(payload).encode("utf-8")
    fingerprint = sha(raw)
    game = result["sources"]["new"]["version"]
    version = output_version(cfg, game, fingerprint)
    if preview_ids:
        version = f"v{game}-UNREVIEWED-preview-{fingerprint[:12]}"
    boot = make_boot(original, game, version)
    probe_boot = make_boot(original, game, version+"-probe", True) if args.probe else None
    observed_run = snapshot(cfg)[0]
    require((scoped_run(observed_run) if actor_module else observed_run) == run, "INPUT_CHANGED", "构建前输入已改变，请重新对账", 3)
    profile = "trial" if args.trial else "merged"
    # Probe code and receipt are part of this build identity. A normal-only rebuild
    # must not make a previous diagnostic copy lose its matching receipt.
    build_id = sha(dumps([profile, boot, fingerprint, ledger, review_hash,
                          sha(_probe_data(fingerprint)) if args.probe else None]))[:16]
    folder = cfg.output/"packages"/run[:20]/build_id
    artifacts = []
    for probe in ([False, True] if args.probe else [False]):
        tag = profile + ("-probe" if probe else "")
        output = folder / f"ModI18N-{tag}.mod.zip"
        target_boot = probe_boot if probe else boot
        changes = {"boot.json": dumps(target_boot, True).encode("utf-8"), "i18n.json": raw}
        if probe:
            changes[PROBE] = _probe_data(fingerprint)
        def package(tmp):
            copy_zip(cfg.mod, tmp, changes)
            report, observed = describe(tmp, cfg.mod, data["units"], actor_template=anchor)
            require(observed == exact and report["dictionary_sha256"] == fingerprint,
                    "ROUND_TRIP", "ZIP 往返后字典不一致", 4)
            report["path"] = str(output)
            artifacts.append(report)
        if not args.dry_run:
            atomic(output, package)
    if not args.dry_run:
        write_json(folder/"targets.json", exact)
        write_lines(folder/"ledger.jsonl", ledger)
        write_lines(folder/"omitted.jsonl", (r for r in rows if not r["translation"]))
        if preview_ids:
            write_json(folder/"preview.json", dict(source=digest, pending=preview_ids))
        write_json(folder/"build.json", dict(run=run, profile=profile, artifacts=artifacts,
                                            stats=stats, mod=hashfile(cfg.mod),
                                            review=review_hash, sample=result["summary"].get("sample")))
    return dict(profile=profile, stats=stats, artifacts=artifacts, directory=str(folder),
                dictionary_sha256=fingerprint, persisted=not args.dry_run)
