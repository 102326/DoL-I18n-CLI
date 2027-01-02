"""Local actor-module review workbench. Only simulated decisions reach the ordinary builder."""
from pathlib import Path
import sys
import json

import semantic_actor_module as actor
from semantic_desk import context
from dol_i18n.common import Problem, dumps, read_json, require, sha, write_csv, write_json
from dol_i18n.actor_module import display_tail, display_edit
from dol_i18n.sources import astrals, codepoint


def location(row, body):
    at = codepoint(astrals(body), row["pos"])
    text = row["original"]
    require(body.startswith(text, at), "POSITION", "正文定位不符")
    widget, guards = context(body, row)
    return dict(uid=row["id"], name=row["name"], path=row["path"], line=row["line"], pos=row["pos"],
                widget=widget, guards=guards, changed="context_changed" in row["issues"],
                before=body[:at].rstrip(" \t").rstrip("\n").split("\n")[-2:],
                after=body[at+len(text):].lstrip(" \t").lstrip("\n").split("\n")[:2])


def catalog(run, data):
    bodies = {u["name"]: u["body"] for u in data["units"]}
    cards = []
    for record, members in actor.desk(run, data["rows"]):
        _, key, stamp, *_ = record
        first = members[0]
        card = dict(key=key, stamp=stamp, count=len(members))
        if key == "widgets":
            card.update(tags=["widget"], source="Widgets Text", old="", draft="",
                        entries=[[r["pos"], r["original"], r["actor_draft"]] for r in members])
        else:
            parts = [location(r, bodies[r["name"]]) for r in members]
            tags = []
            if any(p["changed"] for p in parts):
                tags.append("changed")
            if any(p["guards"] is None for p in parts):
                tags.append("unknown")
            if len(parts) > 1:
                tags.append("repeat")
            card.update(prefix=display_tail(first["actor_draft"])[0], tags=tags or ["single"], source=first["original"],
                        old=first["candidates"][0], draft=first["actor_draft"], parts=parts)
        cards.append(card)
    return dict(batch=sha(dumps(["desk-15", run, cards])), cards=cards)


def actions(payload, log, *, project=None):
    require(isinstance(log, dict) and log.get("mode") == "simulation" and
            log.get("batch") == payload["batch"] and isinstance(log.get("events"), list),
            "BATCH", "非本批模拟记录")
    valid = {c["key"] for c in payload["cards"]}
    positions = {p["uid"]: c for c in payload["cards"] for p in c.get("parts", [])}
    decisions, history = {}, []
    for entry in log["events"]:
        require(isinstance(entry, dict), "ACTION", "无效操作")
        action, keys = entry.get("action"), entry.get("keys")
        if action == "undo":
            require(history and keys == [], "UNDO", "无操作可撤回")
            decisions = history.pop()
            continue
        if action in ("edit", "confirm", "hold", "inherit"):
            uid, value = entry.get("uid"), entry.get("value")
            require(isinstance(uid, str) and uid in positions and keys == [positions[uid]["key"]]
                    and isinstance(value, str) and value.startswith(positions[uid]["prefix"])
                    and len(value) <= 4096, "POSITION", "位置与审核组不匹配")
            if "fields" in positions[uid]:
                try:
                    fields = json.loads(value)
                except ValueError:
                    raise Problem("FIELDS", "无效显示字段") from None
                require(project and isinstance(fields, list) and len(fields) == len(positions[uid]["fields"])
                        and all(isinstance(v, str) and len(v) <= 160 for v in fields), "FIELDS", "显示字段数不符")
                if action == "confirm":
                    project(positions[uid], fields)
            elif action == "confirm":
                require(display_edit(positions[uid]["draft"], value), "EDIT", "人物调用或显示结构变化")
            history.append(decisions.copy())
            if action == "inherit":
                decisions.pop("@"+uid, None)
            else:
                decisions["@"+uid] = dict(action=action, value=value)
            continue
        require(action in ("approve_group", "defer", "") and isinstance(keys, list) and keys and
                all(isinstance(k, str) and k in valid for k in keys) and len(keys) == len(set(keys))
                and ("widgets" not in keys or len(keys) == 1), "ACTION", "组无效或混入运行依赖")
        history.append(decisions.copy())
        decisions.update(dict.fromkeys(keys, action))
    return decisions


def split_decisions(run, rows, decisions):
    """A group-only reader must not be able to approve an overridden member."""
    sheet, overrides = [], {}
    for rec, members in actor.desk(run, rows):
        action = decisions.get(rec[1], "")
        if any("@"+r["id"] in decisions for r in members):
            for row in members:
                key = "@"+row["id"]
                if key in decisions:
                    overrides[row["id"]] = decisions[key]
                elif action == "approve_group":
                    overrides[row["id"]] = dict(action="confirm", value=row["actor_draft"])
            action = "defer"
        sheet.append(rec[:-1]+[action])
    return sheet, overrides


def render(out, payload):
    template = Path(__file__).with_suffix(".html.in").read_text("utf8")
    html = template.replace("/*DATA*/", dumps(payload).replace("<", "\\u003c"))
    (out/"index.html").write_text(html, encoding="utf8")
    print(payload["batch"], len(payload["cards"]))


def main(out, log=None):
    out.mkdir(parents=True, exist_ok=False)
    cfg, run, data, _ = actor.prepare(out)
    payload = catalog(run, data)
    if log is None:
        render(out, payload)
        return
    decisions = actions(payload, read_json(log))
    sheet = out/"simulation.csv"
    grouped, exceptions = split_decisions(run, data["rows"], decisions)
    write_csv(sheet, actor.FIELDS, grouped)
    write_json(out/"exceptions.json", exceptions)
    actor.build_module(out, sheet, "simulation", cfg, run, data, exceptions=exceptions)


if __name__ == "__main__":
    try:
        main(*map(Path, sys.argv[1:]))
    except Problem as error:
        print(error.code, str(error), error.details, file=sys.stderr)
        sys.exit(error.status)
