"""V0.16 frozen display module. Use ordinary validation, no actor exemptions."""
import json
import re
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from semantic_extraction import RUN, PINS, V0, V1
import semantic_workbench as desk
from dol_i18n import pack
from dol_i18n.actor_module import fixed_gender
from dol_i18n.common import (Problem, dumps, hashfile, read_json, read_lines, require,
                             sha, write_json, write_lines)
from dol_i18n.config import Project, _resolve
from dol_i18n.macros import MACRO, display_spans
from dol_i18n.pipeline import checked, snapshot
from dol_i18n.review import HARD
from dol_i18n.validation import PassageChecks, VARIABLE

PICKS = {
    "story": ["e1c0efabb5a527cbf03acd11", "cc36d9517f9adb67fa629390"],
    "option": ["85c15227a4dbe28e30ab0466", "a6dd7fceef4acfdb30ac511f", "6f8a861cb5bb3fa8b2bb22b9"],
    "link": ["cb494e959743e33aac3839f0", "0d79d866f50bef86a597bfa0", "67af7fb089ecff3bbedc9208"],
    "random": ["2ba5a2e28e3513fcf32b6930", "6103ec37a64968b185b5dbee"],
    "variable": ["631626343d29bd0bb282b939"],
}
ZH = re.compile(r"[\u3400-\u9fff，。！？、：；“”‘’「」『』…—（）·～]+")


def slots(kind, text):
    if kind in ("story", "variable"):
        prose = VARIABLE.sub("", text) if kind == "variable" else text
        require(re.fullmatch(r"[a-zA-Z .,!?]+", prose) or ZH.fullmatch(prose),
                "PROSE", "正文含非显示结构")
    if kind == "story":
        return ["", ""], [text]
    if kind == "variable":
        require(len(list(VARIABLE.finditer(text))) == 1, "VARIABLE", "变量个数不符")
        hit = VARIABLE.search(text)
        return ["", hit[0], ""], [text[:hit.start()], text[hit.end():]]
    hit = MACRO.match(text)
    require(hit and hit[1].startswith({"link": "link [[", "random": "print either(",
            "option": "option "}[kind]) and text[hit.end():] == ("<</link>>" if kind == "link" else ""),
            "SHAPE", "非固定显示宏")
    fixed, values, last = [], [], 0
    for start, end in display_spans(hit[1]):
        a, b = start+hit.start(1), end+hit.start(1)
        fixed.append(text[last:a])
        values.append(text[a:b])
        last = b
    fixed.append(text[last:])
    require(len(values) >= 2 if kind == "random" else len(values) == 1, "SLOTS", "缺少显示字段")
    return fixed, values


def project(c, fields):
    require(isinstance(fields, list) and len(fields) == len(c["fields"]) and
            any(re.search(r"[\u3400-\u9fff]", v) for v in c["fields"]) and
            all(isinstance(s, str) and (
                (s == old and c["kind"] == "variable" and s in ("", "。", "！", "？", "，"))
                or (ZH.fullmatch(s) and re.search(r"[\u3400-\u9fff]", s) and not fixed_gender(s)))
                for s, old in zip(fields, c["fields"])),
            "DISPLAY", "只接受中文显示正文，不能插入宏、变量或固定人物指代")
    if c["kind"] == "random":
        require(all(s == old or s not in c["fields"] for s, old in zip(fields, c["fields"])),
                "ORDER", "随机分支不能直接串换")
    return "".join(a+b for a, b in zip(c["fixed"], fields))+c["fixed"][-1]


def card(kind, original, old):
    fixed, english = slots(kind, original)
    prior, fields = slots(kind, old)
    if kind == "random":
        prior = [re.sub(r'^",\s*"$', '","', s) for s in prior]
        compare = [re.sub(r'^",\s*"$', '","', s) for s in fixed]
    else:
        compare = fixed
    require(compare == prior and len(fields) == len(english), "CONTROL", "旧译改变了非显示字段")
    c = dict(kind=kind, source=original, old=old, fixed=fixed, english=english, fields=fields,
             prefix="", parts=[], tags=[kind])
    c["draft"] = project(c, fields)
    return c


def sample(root):
    # Freeze strata before inspecting translations or applying slot validation.
    pools = {k: [] for k in PICKS}
    for r in read_lines(root/"rows.jsonl"):
        if (r["kind"] != "passage" or r["host"] not in ("trimmed", "exact")
                or len(r["refs"]) != 1 or len(r["candidates"]) != 1):
            continue
        text = r["original"]
        if text.startswith("<<option "):
            kind = "option"
        elif text.startswith("<<link [["):
            kind = "link"
        elif text.startswith("<<print either("):
            kind = "random"
        elif re.fullmatch(r"[a-zA-Z .,!?]+", text) and re.search("[a-zA-Z]{3}", text):
            kind = "story"
        elif VARIABLE.search(text) and re.fullmatch(r"[a-zA-Z .,!?]+", VARIABLE.sub("", text)):
            kind = "variable"
        else:
            continue
        pools[kind].append(r["id"])
    return {k: sorted(ids, key=lambda uid: sha("v17/"+uid))[:100] for k, ids in pools.items()}


def prepare(out, series=False):
    path = Path("work/v10/project.json").resolve()
    cfg = Project(**_resolve(path, read_json(path)))
    root = cfg.output/"runs"/RUN[:20]
    checked(root, RUN, ["rows.jsonl", "refs.jsonl", "units.jsonl"])
    run, state = snapshot(cfg)
    prior = read_json(root/"manifest.json")["state"]
    require(all(state[k] == prior[k] for k in ("inputs", "sources", "names"))
            and [state["inputs"][k] for k in ("old_host", "new_host", "mod")] ==
            [PINS[V0], PINS[V1], PINS["old"]], "INPUT", "固定输入已变")
    picks = sample(root) if series else PICKS
    types = {i: k for k, ids in picks.items() for i in ids}
    rows = {r["id"]: r for r in read_lines(root/"rows.jsonl") if r["id"] in types}
    require(rows.keys() == types.keys(), "SCOPE", "模块缺少位置")
    ids = {i for r in rows.values() for i in r["refs"]}
    refs = {r["id"]: r for r in read_lines(root/"refs.jsonl") if r["id"] in ids}
    names = {r["name"] for r in rows.values()}
    units = [u for u in read_lines(root/"units.jsonl") if u["kind"] == "passage" and u["name"] in names]
    checks = PassageChecks.from_units(units)
    groups, rejected = {}, {}
    for uid, kind in types.items():
        r = rows[uid]
        rid, = r["refs"]
        ref = refs[rid]
        try:
            require(r["kind"] == "passage" and r["host"] in ("trimmed", "exact") and
                    not HARD.intersection(r["issues"]) and r["candidates"] == [ref["translation"]]
                    and ref["original"] == r["original"] and ref.get("new_id") == uid and not ref["reason"],
                    "BINDING", "原位置或旧译不符")
            r.update(decision="review", translation="")
            c = card(kind, r["original"], ref["translation"])
            require(not checks.explicit(r, c["draft"]), "CHECK", "建议稿结构不符", row=uid)
            require(all(len(f) <= 160 for f in c["fields"]) and len(dumps(c["fields"])) <= 4096,
                    "LENGTH", "字段过长")
        except Problem as exc:
            if not series:
                raise
            rejected[uid] = exc.code
            continue
        key = sha(dumps([kind, c["source"], c["old"]]))[:24]
        group = groups.setdefault(key, dict(c, key=key))
        group["parts"].append(desk.location(r, checks.bodies[r["name"]]))
    if series:
        write_json(out/"sample.json", dict(picks=picks, rejected=rejected))
        rows = {k: v for k, v in rows.items() if k not in rejected}
        refs = {r["refs"][0]: refs[r["refs"][0]] for r in rows.values()}
        names = {r["name"] for r in rows.values()}
        units = [u for u in units if u["name"] in names]
    cards = list(groups.values())
    for c in cards:
        c["count"] = len(c["parts"])
        if c["count"] > 1:
            c["tags"].append("repeat")
        for field, tag in (("changed", "changed"), ("guards", "unknown")):
            if any(p[field] if field == "changed" else p[field] is None for p in c["parts"]):
                c["tags"].append(tag)
    payload = dict(batch=sha(dumps(["display16", run, cards])), cards=cards)
    data = dict(rows=list(rows.values()), refs=list(refs.values()), units=units)
    return replace(cfg, output=out.resolve()/"output", mod_version="v"+V1+"-display-simulation-"+payload["batch"][:10]), run, data, payload


def main(out, log=None, *, series=False):
    out.mkdir(parents=True, exist_ok=False)
    cfg, run, data, payload = prepare(out, series)
    if log is None:
        desk.render(out, payload)
        return
    decisions = desk.actions(payload, read_json(log), project=project)
    approved, spec = [], []
    for c in payload["cards"]:
        for p in c["parts"]:
            item = decisions.get("@"+p["uid"])
            if item:
                if item["action"] != "confirm":
                    continue
                fields = json.loads(item["value"])
            elif decisions.get(c["key"]) == "approve_group":
                fields = c["fields"]
            else:
                continue
            value = project(c, fields)
            approved.append(dict(run=run, id=p["uid"], action="approve", translation=value))
            spec.append(dict(name=p["name"], pos=p["pos"], kind=c["kind"], original=c["source"],
                             text=value, fields=fields, fixed=c["fixed"]))
    review = out/"simulation.jsonl"
    write_lines(review, approved)
    args = SimpleNamespace(review=review, trial=False, probe=False, dry_run=False)
    result = dict(run=run, sources={"new": {"version": V1}}, summary={})
    report = pack.build(cfg, args, result, data)
    artifact, = report["artifacts"]
    write_json(out/"receipt.json", dict(batch=payload["batch"], mode="simulation", scope="display-only",
                                        report=report, entries=spec, log=hashfile(log)))
    print(artifact["sha256"], report["stats"])


if __name__ == "__main__":
    try:
        series = sys.argv[1:2] == ["--series"]
        main(*map(Path, sys.argv[2 if series else 1:]), series=series)
    except Problem as error:
        print(error.code, str(error), error.details, file=sys.stderr)
        sys.exit(error.status)
