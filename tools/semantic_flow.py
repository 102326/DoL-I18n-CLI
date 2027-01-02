"""V0.5 offline project workflow. Catalog hints never supply review decisions."""
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
import sys

from semantic import (utf16, candidates, compile_catalog, compiled, dumps, hashfile, lines, message,
                      read_json, read_lines, witness)
from semantic_context import evidence, render
from semantic_review import route
from dol_i18n import pack, pipeline, review
from dol_i18n.common import Problem, require, safe_cell, write_csv, write_json
from dol_i18n.config import project
from dol_i18n.focus import boundaries
from dol_i18n.matching import account
from dol_i18n.validation import PassageChecks


def link(cfg, data, path):
    """Rebind against current inputs, never import an earlier positional receipt."""
    messages = {}
    for m in read_lines(path):
        if m["role"] != "line":
            continue  # arena-only display expressions
        require(m["id"] not in messages and m["id"] == message(
            m["name"], m["file"], m["source"], m["translation"])["id"],
            "CATALOG_ID", "重复或已变更的消息")
        messages[m["id"]] = m
    old, new = compiled(cfg.old_host), compiled(cfg.new_host)
    scopes = {}
    for m in messages.values():
        n = m["name"]
        if n not in scopes:
            scopes[n] = candidates(old, n)
        require(witness(scopes[n], m["source"], True) == m["scope"],
                "CATALOG_SCOPE", "旧宿主与目录不符", 3)
    receipts, _ = compile_catalog(messages.values(), new, {}, old)
    keys = {(m["name"], m["source"]): uid for uid, m in messages.items()}
    matches = defaultdict(list)
    for r in data["rows"]:
        if r["kind"] == "passage" and (uid := keys.get((r["name"], r["original"]))):
            matches[uid].append(r)
    rows = [r for group in matches.values() if len(group) == 1 for r in group]
    guards = boundaries(rows, data["units"])
    checks = PassageChecks.from_units(data["units"])
    refs = {r["id"]: r for r in data["refs"]}
    hints, cards, groups = {}, {}, {}
    for uid, rec in receipts.items():
        m = messages[uid]
        found = matches[uid]
        rec["binding"] = "ambiguous" if found else "missing"
        if len(found) != 1:
            continue
        row, = found
        value = m["translation"]
        rec["binding"] = "conflict"
        if (len(row["refs"]) != 1 or row["candidates"] != [value]
                or review.HARD.intersection(row["issues"])):
            continue
        ref = refs[row["refs"][0]]
        if (ref["translation"] != value or ref.get("new_id") != row["id"]
                or ref["original"] != m["source"] or ref["name"] != m["name"]):
            continue
        if rec["status"] == "emit":
            source = old.passages[m["name"]]
            pos = ref.get("old_host_pos", ref["pos"])
            start = 2*pos
            if (rec["pos"] != row["pos"] or pos < 0 or
                    source.encode("utf-16-le")[start:start+2*utf16(m["source"])] != m["source"].encode("utf-16-le")):
                continue
            rec["status"] = "compiled" if rec["pos"] == pos else "rebound"
        reason = rec.get("scopeCheck", rec.get("reason", rec["status"]))
        errors = checks.explicit(row, value)
        if row["decision"] == "auto":
            queue = "existing_auto" if row["translation"] == value else "existing_other"
        else:
            queue = route(row, value, reason, guards.get(row["id"]), errors)
            if queue == "context" and rec["status"] in ("compiled", "rebound"):
                queue = "confirm"
            if queue == "sensitive":
                c, bodies = evidence(m, (old, new))
                key = (m["name"], *bodies)
                cards[row["id"]] = dict(c, message=uid, id=row["id"], reason=reason,
                    path=row["path"], source_line=row["line"], group=groups.setdefault(key, len(groups)+1))
        rec.update(binding=queue, target=row["id"])
        hints[row["id"]] = (queue, reason, uid)
    return hints, receipts, cards, groups, messages


def prepare(cfg, result, data, out, catalog):
    run = result["run"]
    hints, receipts, cards, groups, messages = link(cfg, data, catalog) if catalog else ({},)*5
    ledger = account(data["refs"], data["rows"])
    counts = Counter()
    fields = ("queue", "reason", "message", *review.FIELDS)

    def sheet():
        rank = {"confirm": 0, "sensitive": 1, "context": 2, "hold": 3}
        ordered = sorted(data["rows"], key=lambda r: rank.get(hints.get(r["id"], ("",))[0], 4))
        stream = review.template(run, ordered, data["refs"], ledger)
        for i, row in enumerate(stream, 1):
            uid = row["id"]
            default = "legacy" if uid.startswith("ref-") else "other" if row["candidates"] else "no_candidate"
            queue, reason, key = hints.get(uid, (default, "", ""))
            counts[queue] += 1
            if uid in cards:
                cards[uid]["record"] = i
            yield [queue, reason, key, *(safe_cell(str(row[k])) for k in review.FIELDS)]

    out.mkdir()
    write_csv(out/"review.csv", fields, sheet())
    lines(out/"receipts.jsonl", receipts.values())
    lines(out/"context.jsonl", cards.values())
    if cards:
        page = "\n".join(render(list(cards.values()), groups, messages))
        (out/"index.html").write_text(page.replace("查 V0.3 review.csv", "查本批 review.csv", 1), encoding="utf8")
    return dict(run=run, queues=dict(counts), bindings=dict(Counter(r["binding"] for r in receipts.values())),
                auto=result["summary"]["decisions"].get("auto", 0), contexts=len(cards),
                receipts=hashfile(out/"receipts.jsonl"), sheet=hashfile(out/"review.csv"))


def actions(path, run):
    active = {}
    for r in review.decisions(path):
        require(r["run"] == run, "STALE_REVIEW", "审核表属于另一批次", 3)
        action = r["action"].strip().lower()
        if action:
            require(r["id"] not in active, "DUPLICATE_REVIEW", "重复决定", 3)
            active[r["id"]] = (action, r["translation"])
    return active


def resume(work, run, path, previous):
    state = read_json(work/"flow.json")
    require(state["run"] == run and state["receipts"] == hashfile(work/"receipts.jsonl"),
            "FLOW_DRIFT", "工作表来源或回执变更", 3)
    require(path or not previous, "NO_SHEET", "接续需要累计审核表", 3)
    current = actions(path, run) if path else {}
    if previous:
        for key, decision in actions(previous, run).items():
            require(key in current and (decision[0] == "defer" or current[key] == decision),
                    "LOST_DECISION", "累计表遗漏或更改了前次决定", 3)
    for rec in read_lines(work/"receipts.jsonl"):
        if rec["binding"] == "hold":
            require(current.get(rec["target"], ("",))[0] != "accept",
                    "HOLD_REVIEW", "隔离项需核对后显式处理，不能直接 accept", 3)
    return current


def next_sheet(work, dest, current, limit):
    """Carry decisions, never infer acceptance from a filled suggestion."""
    sheet = work/"review.csv"
    require(1 <= limit <= 1000 and dest.suffix.lower() == ".csv", "FLOW_NEXT", "下一批需为 CSV，数量 1～1000")
    digest = read_json(work/"flow.json")["sheet"]
    require(hashfile(sheet) == digest, "FLOW_DRIFT", "原工作表已修改，请使用未编辑的模板")
    pending, carried = [], []
    for item in review.decisions(sheet):
        key = item["id"]
        if key in current:
            action, text = current[key]
            require(safe_cell(text) == text, "UNSAFE_CELL", "译文可能触发表格公式，保留原表继续审核")
            carried.append(dict(item, action=action, translation=text))
        elif item["queue"] != "hold" and len(pending) < limit:
            pending.append(item)
        if len(pending) == limit and len(carried) == len(current):
            break
    require(len(carried) == len(current), "LOST_DECISION", "原工作表无法容纳所有决定，保留累计表")
    require(pending, "NO_NEXT", "无剩余普通项，请核查暂缓项和 hold 行")
    require(hashfile(sheet) == digest, "FLOW_DRIFT", "导出期间模板发生变化")
    import csv
    with dest.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(pending[0]))
        writer.writeheader()
        writer.writerows(pending+carried)
    return dict(new=len(pending), carried=len(carried), queues=dict(Counter(x["queue"] for x in pending)))


def main(args):
    cfg = project(args)
    require(not cfg.sample and cfg.old_host and cfg.new_host and cfg.mod, "FLOW_INPUT",
            "需要双版源码、HTML 及旧版 ModI18N 包")
    work = args.work.resolve()
    replace(cfg, output=work).guard()
    # Reuse verified caches without rewriting current.json or any previous table.
    args.no_cache, args.dry_run, args.probe = False, True, False
    result, data = pipeline.execute(cfg, args, lambda _: None, ("rows", "refs", "units"))
    run = result["run"]
    if args.command == "prepare":
        require(not work.exists(), "EXISTS", "工作目录已存在，接续请用 check 或 build")
        stats = prepare(cfg, result, data, work, args.catalog)
        require(pipeline.snapshot(cfg)[0] == run, "INPUT_CHANGED", "准备期间输入改变", 3)
        write_json(work/"flow.json", stats)
        return stats
    digest = hashfile(args.review) if args.review else None
    current = resume(work, run, args.review, args.previous)
    if args.command == "check":
        _, stats = review.finalize(run, data["rows"], data["refs"], args.review, units=data["units"])
        require(not args.review or digest == hashfile(args.review), "REVIEW_CHANGED", "审核表已变化", 3)
        if args.next:
            require(args.next.resolve().parent == work, "FLOW_NEXT", "接续表应放在本次工作目录内")
            require(not args.next.exists(), "EXISTS", "接续表已存在，请使用新文件")
            stats["next"] = next_sheet(work, args.next, current, args.limit)
        return stats
    dest = args.out.resolve()
    require(not dest.exists(), "EXISTS", "输出目录已存在，请使用新的目录")
    target = replace(cfg, output=dest)
    target.guard()
    require(not args.review or digest == hashfile(args.review), "REVIEW_CHANGED", "审核表已变化", 3)
    args.dry_run = False
    built = pack.build(target, args, result, data, preview_module=getattr(args, "preview_module", None))
    path = Path(built["artifacts"][0]["path"])
    record = read_json(path.parent/"build.json")
    report, _ = pack.describe(path, cfg.mod, data["units"])
    profile = pack.verify_receipt(path, report, run, cfg.mod)
    require(record["review"] == digest and profile == built["profile"] and report["replay"] == "exact"
            and report["game_dep"] == "="+result["sources"]["new"]["version"]
            and report["entries"] == built["stats"]["selected"] + built["stats"].get("preview_only", 0), "FLOW_VERIFY", "构建回读不一致", 4)
    final = dict(profile=profile, stats=built["stats"], verified=report)
    write_json(dest/"verified.json", final)
    return final


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for cmd in ("prepare", "check", "build"):
        p = commands.add_parser(cmd)
        p.add_argument("-c", "--config", required=True)
        p.add_argument("work", type=Path)
        if cmd == "prepare":
            p.add_argument("--catalog", type=Path)
        else:
            p.add_argument("--review", type=Path)
            p.add_argument("--previous", type=Path)
            if cmd == "check":
                p.add_argument("--next", type=Path)
                p.add_argument("--limit", type=int, default=50)
            if cmd == "build":
                p.add_argument("--out", type=Path, required=True)
                p.add_argument("--trial", action="store_true")
                p.add_argument("--preview-module", type=Path, help="仅 --trial，预览固定人物模块，不写入审核")
    try:
        print(dumps(main(parser.parse_args())))
    except Problem as exc:
        print(dumps(dict(error=exc.code, message=str(exc), details=exc.details)), file=sys.stderr)
        sys.exit(exc.status)
