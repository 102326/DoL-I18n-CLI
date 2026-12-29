"""Read-only evidence for two inner slots. No rule here approves or rewrites text."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import PurePosixPath
import re

from . import lower_names, pronouns
from .audit import COMMENT, blank
from .common import dumps, read_json, read_lines, require, sha, utf16
from .dictionary import from_mod, game_dep, inspect_mod, read_references
from .macros import MACRO
from .matching import compare
from .pipeline import checked, snapshot
from .sampling import scope
from .sources import extract, offset16
from .validation import PassageChecks


SLOTS = ("under_lower", "genitals")
_WIDGET = re.compile(r"""widget\s+(?:"undies"|'undies'|undies)""")
_READ = re.compile(r"set[ \t]+_text_output[ \t]+(?:to|=)[ \t]+\$worn\.(under_lower|genitals)\.name")
_LOCAL = re.compile(r"set[ \t]+_text_output[ \t]+(?:to|=)[ \t]+\$worn\.(under_lower|genitals)\.cn_name_cap")
_USE = re.compile(r"\$worn\.(under_lower|genitals)\.name(?!\w)", re.ASCII)


def _fields(ref):
    return ref["kind"] == "js" and "cn_name_cap" in ref["translation"] and "cn_name_cap" not in ref["original"]


def _basename(name):
    return PurePosixPath(name.replace("\\", "/")).name


def _tables(payload, sample):
    """List hints from the old Mod without inferring ownership from a basename."""
    allowed = {_basename(p) for p in sample["old"]} if sample else None
    groups = defaultdict(Counter)
    qualified = 0
    for ref in from_mod(payload):
        name = ref["name"]
        if (not _fields(ref) or not lower_names.CLOTHING.fullmatch(name)
                or name == lower_names.TABLE or allowed is not None and _basename(name) not in allowed):
            continue
        if _basename(name) != name:
            qualified += 1
            continue
        group = groups[name]
        group["entries"] += 1
        group["append_only"] += int(lower_names.addition(ref["original"], ref["translation"]))
    return dict(mode="table_hints", automatic=False, non_basename_entries=qualified,
                tables=[dict(file=name, **groups[name]) for name in sorted(groups)])


def _paths(cfg, mappings):
    required = lower_names.dependencies("undies")
    for slot, path in mappings.items():
        name = PurePosixPath(path).name
        require(path == "base-clothing/"+name
                and lower_names.CLOTHING.fullmatch(name) and name.casefold() != lower_names.TABLE,
                "SLOT_TABLE", f"{slot} 需要独立的 base-clothing/clothing-*.js 相对路径")
        # A conflicting name can disprove a mapping. A matching name proves nothing.
        stem = re.sub("[-_]", "", name.casefold())
        require(not any(s != slot and s.replace("_", "") in stem for s in SLOTS),
                "SLOT_TABLE", f"{slot} 的表名指向另一槽")
    tables = list(mappings.values())
    paths = scope({side: sorted(required) + tables for side in ("old", "new")})
    if cfg.sample:
        for side in paths:
            require(set(paths[side]) <= set(cfg.sample[side]), "SAMPLE_SCOPE",
                    f"{side} 选样缺少必要文件，请单独准备检查配置",
                    missing=sorted(set(paths[side])-set(cfg.sample[side])))
    return paths


def _widget(corpus):
    units = corpus.targets.get(("passage", pronouns.WIDGETS), ())
    if len(units) != 1 or units[0].path != lower_names.WIDGET_PATH:
        return dict(status="missing_or_ambiguous"), {}
    unit, = units
    info = dict(host=unit.host, widget=unit.widget, sha256=unit.body_hash,
                outer_supported="undies" in lower_names.Context(map(vars, corpus.units)).supported)
    body = COMMENT.sub(blank, unit.body)
    tags = list(MACRO.finditer(body))
    starts = [i for i, m in enumerate(tags) if _WIDGET.fullmatch(m[1].strip())]
    if len(starts) != 1:
        return dict(info, status="missing_or_ambiguous"), {}
    reads = defaultdict(dict)
    checks = []
    begin = tags[starts[0]].end()
    for m in tags[starts[0]+1:]:
        code = m[1].strip()
        if code == "/widget":
            # Count unsupported reads too, including plain text and compound expressions.
            uses = Counter(_USE.findall(body, begin, m.start()))
            return dict(info, status="located", outfit_checks=checks, uses=dict(uses)), reads
        if re.match(r"widget\b", code):
            break
        pos = offset16(unit.extra, m.start())
        if code == "outfitChecks":
            checks.append(pos)
            # Earlier text inside a sibling branch, link, or delayed macro is
            # not evidence of an unconditional call. Only recognize a prefix.
            info["leading_check"] = bool(re.fullmatch(r"(?:\s|<<silently>>|<<nobr>>)*", body[begin:m.start()]))
        read = _READ.fullmatch(code)
        if read:
            reads[read[1]][pos] = unit.body[m.start():m.end()]
    return dict(info, status="incomplete"), {}


def _table(corpus, path):
    if not path:
        return dict(status="not_selected"), {}
    units = corpus.targets.get(("js", PurePosixPath(path).name), ())
    if len(units) != 1:
        return dict(status="missing_or_ambiguous"), {}
    unit, = units
    info = dict(host=unit.host, sha256=unit.body_hash)
    if unit.host not in pronouns.COMPILED or unit.path != path or unit.script_path != path:
        return dict(info, status="unverified"), {}
    positions = lower_names.field_positions(unit.body)
    return dict(info, status="located", properties=len(positions)), positions


def _assignment(ref, slot):
    match = MACRO.fullmatch(ref["translation"])
    write = _LOCAL.fullmatch(match[1].strip()) if match else None
    if write and write[1] != slot:
        return "cross_slot"
    if write and ref["translation"] == ref["original"].replace(".name", ".cn_name_cap"):
        return "same_slot"
    return "other_change"


def _provider(path, corpora, refs):
    tables, positions = {}, {}
    for side, corpus in corpora.items():
        tables[side], positions[side] = _table(corpus, path)
    name = PurePosixPath(path).name if path else None
    group = [r for r in refs if r["kind"] == "js" and r["name"] == name]
    fields = [r for r in group if _fields(r)]
    additions = [r for r in fields if lower_names.addition(r["original"], r["translation"])]
    # compare() marks the later overlapping record. The earlier occurrence at
    # the very same address must not be counted as independent evidence.
    issues = {r["reason"] for r in group if r["reason"] not in ("", "untranslated")}
    if any(r.get("overlap") for r in group):
        issues.add("old_overlap")
    if name and any(r["kind"] == "js" and _basename(r["name"]) == name and r["name"] != name for r in refs):
        issues.add("non_basename_target")
    if positions["old"] and positions["new"] and tables["old"]["sha256"] != tables["new"]["sha256"]:
        issues.add("table_changed")
    # For repeated properties, equal offsets alone cannot establish identity.
    by_text = defaultdict(list)
    for ref in additions:
        by_text[ref["original"]].append(ref)
    for text, records in by_text.items():
        old_positions = {p for p, v in positions["old"].items() if v == text}
        if len(old_positions) > 1 and (len({r["translation"] for r in records}) != 1
                or {r.get("old_host_pos", r["pos"]) for r in records} != old_positions):
            issues.add("repeat_unverified")
    aligned = 0
    for ref in additions:
        pos = ref.get("old_host_pos", ref["pos"])
        if not issues and not ref["reason"] and all(p.get(pos) == ref["original"] for p in positions.values()):
            aligned += 1
    return dict(table=path, hosts=tables, fields=len(fields), append_only=len(additions),
                table_issues=sorted(issues), aligned=aligned)


def _assignments(slot, spans, refs):
    for ref in refs:
        if ref["kind"] != "passage" or ref["name"] != pronouns.WIDGETS:
            continue
        pos = ref.get("old_host_pos", ref["pos"])
        end = pos + utf16(ref["original"])
        if not any(pos < start+utf16(text) and end > start for start, text in spans.items()):
            continue
        shape = _assignment(ref, slot) if spans.get(pos) == ref["original"] else "other_span"
        yield dict(index=ref["index"], pos=pos, shape=shape, issue=ref["reason"])


def _slot(slot, path, corpora, widgets, refs):
    provider = _provider(path, corpora, refs)
    reads = {side: list(spans.get(slot, {})) for side, (_, spans) in widgets.items()}
    assignments = list(_assignments(slot, widgets["old"][1].get(slot, {}), refs))
    blockers = ["provider_provenance_unverified", "runtime_unverified"]
    if not provider["aligned"]:
        blockers.append("no_aligned_field")
    if any(not info.get("outer_supported") for info, _ in widgets.values()):
        blockers.append("outer_context_unverified")
    if (len(reads["old"]) != 1 or reads["old"] != reads["new"]
            or any(info.get("uses", {}).get(slot) != 1 for info, _ in widgets.values())):
        blockers.append("read_missing_repeated_or_moved")
    if len(assignments) != 1 or assignments[0]["shape"] != "same_slot" or assignments[0]["issue"]:
        blockers.append("assignment_unverified")
    if any(len(info.get("outfit_checks", [])) != 1 or not info.get("leading_check") or not reads[side]
           or info["outfit_checks"][0] >= reads[side][0] for side, (info, _) in widgets.items()):
        blockers.append("prior_check_unverified")
    return dict(provider, reads=reads, assignments=assignments, blockers=blockers)


def inspect(cfg, under_lower, genitals, event):
    """Never broaden an existing sample, write a run, or ingest an external dictionary."""
    require(cfg.mod, "MISSING_MOD", "请在 -c 项目配置中指定旧版明文 ModI18N 包")
    mapping = {s: p.replace("\\", "/") for s, p in zip(SLOTS, (under_lower, genitals)) if p is not None}
    if not mapping:
        _, payload = inspect_mod(cfg.mod)
        return _tables(payload, cfg.sample)
    paths = _paths(cfg, mapping)
    project = replace(cfg, sample=paths, dictionary=None, snapshot=None)
    run, state = snapshot(project)
    boot, payload = inspect_mod(cfg.mod)
    corpora = {}
    for side in ("old", "new"):
        event("extract", side=side)
        corpora[side] = extract(getattr(project, side), state["sources"][side], state["inputs"][side],
                                getattr(project, side+"_host"), sampled=True)
    names = {PurePosixPath(p).name for p in mapping.values()} | {pronouns.WIDGETS}
    refs = read_references(project, state["inputs"], payload,
                           lambda r: r["name"] in names or r["kind"] == "js" and _basename(r["name"]) in names)
    old, new = corpora["old"], corpora["new"]
    trusted = bool(old.version and game_dep(boot) == "="+old.version)
    rows, _ = compare(old, new, refs, trusted)
    matched = Counter(r.get("lower_name") for r in rows if r["decision"] == "auto")
    widgets = {side: _widget(corpus) for side, corpus in corpora.items()}
    slots = {s: _slot(s, mapping.get(s), corpora, widgets, refs) for s in SLOTS}
    for slot, item in slots.items():
        # This command uses a restricted source scope. A match is not a full run.
        item["matched_fields"] = matched["field:"+slot]
        if item["matched_fields"]:
            item["blockers"].remove("provider_provenance_unverified")
    require(snapshot(project)[0] == run, "INPUT_CHANGED", "检查过程中输入改变，请重跑", 3)
    return dict(mode="static_only", automatic=False, input_id=sha(dumps([run, mapping])),
                versions=dict(old=old.version, new=new.version),
                mod_version=boot["version"], dependency_matches=trusted, paths=paths["old"],
                widgets={s: w[0] for s, w in widgets.items()}, slots=slots)


def _mixed_report(cases, summary, blocked):
    """Keep the previous denominator, even when a row now needs review."""
    flagged = {uid for ids in blocked.values() for uid in ids}
    calls = Counter(name for item in cases for name in item["calls"])
    split = [dict(name=name, count=n) for name, n in sorted(calls.items())]
    prior = summary.get("lower_mixed")
    require((prior is None and not cases) or
            (isinstance(prior, dict) and prior.get("rows") == len(cases)
             and prior.get("calls") == sum(calls.values()) and prior.get("by_macro") == split
             and len({c["id"] for c in cases}) == len(cases)),
            "BASELINE_MIXED", "混排目标或调用次数与原批次摘要不符", 3)
    for item in cases:
        item["flagged"] = item["id"] in flagged
    cases.sort(key=lambda c: (not c["undies_calls"], len(c["calls"]), c["id"]))
    return dict(rows=len(cases), calls=sum(calls.values()), by_macro=split,
                undies_rows=sum(bool(c["undies_calls"]) for c in cases),
                undies_calls=calls["undies"],
                undies_without_other_macros=sum(set(c["calls"]) == {"undies"} for c in cases),
                cases=cases)


def baseline(folder):
    """Screen existing automatic decisions. No source access or new matching."""
    manifest = read_json(folder/"manifest.json")
    require(isinstance(manifest, dict) and isinstance(manifest.get("run"), str),
            "BAD_MANIFEST", "需要 runs 下已有的分析批次目录", 3)
    run = manifest["run"]
    summary = checked(folder, run, required=("rows.jsonl", "units.jsonl", "summary.json"))
    selected = []

    def units():
        for u in read_lines(folder/"units.jsonl"):
            if (u["kind"] == "js" and lower_names.CLOTHING.fullmatch(u["name"])
                    or u["kind"] == "passage" and "$worn." in u["body"]):
                selected.append(u)
            yield u

    # Even a non-selected unit can shadow an outer macro.
    lower = lower_names.Context(units())
    names = Counter((u["kind"], u["name"]) for u in selected)
    checks = PassageChecks.from_units(selected)
    blocked = defaultdict(list)
    roles, cases = defaultdict(list), []
    automatic = total = inspected = 0
    for row in read_lines(folder/"rows.jsonl"):
        total += 1
        if row["decision"] != "auto":
            continue
        automatic += 1
        if row.get("lower_name") == "fallback" or row.get("lower_calls"):
            names_in_order = lower_names.calls(row["original"])
            require(row.get("lower_name") == "fallback" and names_in_order == row.get("lower_calls", []),
                    "BASELINE_MIXED", "混排目标的调用序列与原记录不符", 3)
            if names_in_order:
                left, _, _ = row["original"].partition(lower_names.NAME)
                cases.append(dict(id=row["id"], line=row.get("line"), pos=row["pos"], calls=names_in_order,
                                  before_read=len(lower_names.calls(left)), undies_calls=names_in_order.count("undies")))
        target = row["kind"], row["name"]
        if (target not in names and not row.get("lower_name")
                and not (row["kind"] == "passage" and "$worn." in row["original"])
                and not (row["kind"] == "js" and lower_names.CLOTHING.fullmatch(row["name"]))):
            continue
        require(names[target] == 1, "BASELINE_TARGET", "旧自动项对应的宿主缺少或重名", 3)
        inspected += 1
        errors = checks.check(row, row["translation"])
        if row.get("lower_name"):
            role = lower_names.shape(row["kind"], row["name"], row["original"], row["translation"], errors,
                                     pos=row["pos"])
            if role != row["lower_name"] or not lower.allows(role, row["name"], row["pos"], row["original"]):
                blocked["lower_context"].append(row["id"])
            else:
                roles[role].append(row["id"])
        else:
            for error in ("clothing_key", "worn_order", "worn_fragment"):
                if error in errors:
                    blocked[error].append(row["id"])
                    break
    require(total == summary["targets"] and automatic == summary["decisions"].get("auto", 0),
            "BASELINE_COUNT", "自动项或目标数与旧摘要不符", 3)
    for suffix in ["", *(":"+s for s in SLOTS)]:
        reads, fields = roles["fallback"+suffix], roles["field"+suffix]
        if reads and not fields:
            blocked["missing_provider"].extend(reads)
        if suffix and fields and not reads:
            blocked["missing_assignment"].extend(fields)
    return dict(mode="baseline_only", run=run, previous_auto=automatic, inspected=inspected,
                flagged=sum(map(len, blocked.values())), by_reason=dict(blocked),
                mixed=_mixed_report(cases, summary, blocked))


def describe(result):
    if result["mode"] == "baseline_only":
        lines = [f'只读复查旧批次 {result["run"][:20]}，未重新提取或计算复用率。',
                 f'原自动项 {result["previous_auto"]}    相关项 {result["inspected"]}    需复查 {result["flagged"]}']
        for reason, ids in result["by_reason"].items():
            lines.append(f'  {reason}    {len(ids)}    首个目标 {ids[0]}')
        mixed = result["mixed"]
        lines.append(f'旧批次混排 {mixed["rows"]} 行、{mixed["calls"]} 次调用，'
                     f'其中 undies {mixed["undies_rows"]} 行、{mixed["undies_calls"]} 次。')
        lines.append("用 --json 查看待核 ID 和混排复测清单。未检查其他规则或运行时表现。")
        return "\n".join(lines)
    if result["mode"] == "table_hints":
        lines = ["旧包文件线索    新增字段记录 / 仅追加文本形式"]
        for t in result["tables"]:
            lines.append(f'  {t["file"]}    {t["entries"]} / {t["append_only"]}')
        if result["non_basename_entries"]:
            lines.append(f'另有 {result["non_basename_entries"]} 条带目录的脚本键，未按文件名合并。')
        lines.append("请核对槽位来源后用 -c 指定项目，分别传入 --under-lower 和 --genitals 的相对路径。")
        return "\n".join(lines)
    versions = result["versions"]
    lines = [f'{versions["old"] or "?"} → {versions["new"] or "?"}    旧包 {result["mod_version"]}',
             "仅做静态检查，未生成译文。"]
    if not any(item["matched_fields"] for item in result["slots"].values()):
        lines.append("两个内层槽位都保留待审。")
    if not result["dependency_matches"]:
        lines.append("旧包 GameVersion 未与旧版源码精确对应。")
    for slot, item in result["slots"].items():
        lines.append(f'{slot}    {item["table"] or "未指定名称表"}')
        lines.append(f'  旧字段 {item["fields"]}    仅追加 {item["append_only"]}    两版对齐 {item["aligned"]}')
        if item["matched_fields"]:
            lines.append(f'  选定范围内与同槽回退赋值配对的字段 {item["matched_fields"]} 条，实际增量以完整分析为准。')
        lines.append(f'  赋值位置 UTF-16    {item["reads"]["old"]} → {item["reads"]["new"]}')
        for entry in item["assignments"]:
            lines.append(f'  旧包 #{entry["index"]}    {entry["shape"]}    {entry["issue"]}'.rstrip())
        lines.append("  待核    " + "  ".join(item["table_issues"]+item["blockers"]))
    lines.append("用 --json 查看两版宿主摘要和检查位置。字段对齐数不计入自动继承。")
    return "\n".join(lines)
