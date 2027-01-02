"""Frozen review usability pilot. All decisions stay in the local simulation."""
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys

from semantic_codes import RUN, V1, load, collect, template, expand, FIELDS
from semantic_scope import view
from dol_i18n.common import read_json, read_lines, write_csv, write_lines, write_json, sha, dumps, require
from dol_i18n.sources import astrals, codepoint, _source_files
from dol_i18n.validation import PassageChecks
from dol_i18n.review import apply
from dol_i18n.widget_index import definitions


def context(body, row):
    at = codepoint(astrals(body), row["pos"])
    code = row["original"]
    require(body.startswith(code, at), "BODY", "位置不符")
    unit, label = body, ""
    if "<<widget" in body:
        for name, (start, end, text, _) in definitions(body)[0].items():
            if start <= at < end:
                unit, label, at = text, name, at-start
                break
        if not label:
            return "", None
    # For a case label inspect the arm just after the label.
    end = at+len(code)
    frame = view(unit, end if code.startswith("<<case ") else at, end)
    if not frame or frame[0]:
        return label, None
    chain = [list(path) for path in frame[1]]
    if code.startswith("<<case ") and (not chain or chain[-1][-1] != code):
        return label, None
    return label, chain


def choose(ready, status):
    strata = defaultdict(list)
    for fp, members in ready.items():
        reasons = {status[r["id"]] for r in members}
        require(len(reasons) == 1, "GROUP", "组内复用结果不同")
        strata[reasons.pop(), members[0]["original"].split()[0]].append(fp)
    require(len(strata) == 12, "STRATA", "抽样层缺失")
    picked = [fp for values in strata.values() for fp in sorted(values)[:3]]
    picked.append(min(ready, key=lambda fp: (-len(ready[fp]), fp)))
    return {fp: ready[fp] for fp in dict.fromkeys(picked)}


def sample():
    root = Path("work/v10/cache/runs")/RUN[:20]
    state = load(root, RUN, V1)
    checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
    ready, _ = collect(read_lines(root/"rows.jsonl"), checks)
    with Path("work/v12-1/status.csv").open(encoding="utf-8-sig") as stream:
        status = {r["id"]: r["reason"] for r in csv.DictReader(stream)}
    groups = choose(ready, status)
    paths = {m[0]["path"] for m in groups.values()}
    source = Path(read_json(Path("work/v10/project.json"))["new"])
    files = {path: lines for path, lines, _, _ in _source_files(
        source, state["sources"]["new"]["prefix"], state["inputs"]["new"]) if path in paths}
    cards = []
    for item, members in template(RUN, groups):
        first = members[0]
        lines = files[first["path"]]
        parts = []
        for r in members:
            i = r["line"]-1
            require(lines[i].strip() == r["original"], "LINE", "源码行不一致")
            label, chain = context(checks.bodies[r["name"]], r)
            parts.append(dict(line=i+1, widget=label, guards=chain, start=max(0, i-8)+1,
                              text=[s.rstrip() for s in lines[max(0, i-8):i+9]]))
        cards.append(dict(key=item["group"], reason=status[first["id"]], name=first["name"],
                          file=first["path"], code=first["original"], parts=parts))
    cards.sort(key=lambda c: c["key"])
    return cards, groups, checks


def replay(cards, log):
    by_key = {c["key"]: c for c in cards}
    require(log["batch"] == sha(dumps(cards)), "BATCH", "样本漂移")
    state, history = {}, []
    for event in log["events"]:
        action, keys = event["action"], event["keys"]
        if action == "undo":
            require(history and not keys, "UNDO", "无可撤回操作")
            state = history.pop()
            continue
        require(action in ("NON_TRANSLATABLE", "DEFER", "") and keys and
                len(set(keys)) == len(keys) and set(keys) <= by_key.keys(), "EVENT", "非法选择")
        history.append(state.copy())
        for k in keys:
            require(action != "NON_TRANSLATABLE" or all(p["guards"] is not None for p in by_key[k]["parts"]),
                    "UNCERTAIN", "条件不明须暂缓")
            state[k] = action
    return state


def main(out, log=None):
    cards, groups, checks = sample()
    if log:
        state = replay(cards, read_json(log))
        out.mkdir(parents=True, exist_ok=False)
        sheet = out/"trial.csv"
        write_csv(sheet, FIELDS, (dict(item, action=state.get(item["group"], "")).values()
                                   for item, _ in template(RUN, groups)))
        entries = expand(RUN, groups, sheet)
        path = out/"trial.jsonl"
        write_lines(path, entries)
        rows = [dict(r) for members in groups.values() for r in members]
        apply(RUN, rows, [], path, checks)
        expected = {r["id"] for item, members in template(RUN, groups)
                    if state.get(item["group"]) == "NON_TRANSLATABLE" for r in members}
        require({r["id"] for r in rows if r["decision"] == "skipped"} == expected, "DRIFT", "回读不符")
        result = dict(actions=dict(Counter(state.get(c["key"]) or "pending" for c in cards)),
                      positions=dict(Counter(r["decision"] for r in rows)))
    else:
        out.mkdir(parents=True, exist_ok=False)
        data = dumps(dict(batch=sha(dumps(cards)), cards=cards)).replace("<", "\\u003c")
        html = Path(__file__).with_suffix(".html.in").read_text("utf8")
        (out/"index.html").write_text(html.replace("/*DATA*/", data), encoding="utf8")
        result = dict(groups=len(cards), positions=sum(len(c["parts"]) for c in cards),
                      uncertain=sum(any(p["guards"] is None for p in c["parts"]) for c in cards),
                      strata=dict(Counter(c["reason"] for c in cards)))
    write_json(out/"summary.json", result)
    print(result)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
