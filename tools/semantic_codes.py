"""Isolated simulation for two frozen runs. No project decisions are saved."""
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace
import csv
import sys

from semantic_extraction import RUN, PINS, V0, V1, partition
from dol_i18n.common import (read_json, read_lines, write_json, write_lines, write_csv,
                             require, safe_cell, dumps, sha)
from dol_i18n.history import suggest
from dol_i18n.pipeline import checked
from dol_i18n.review import apply, code_fingerprint
from dol_i18n.sources import astrals, offset16
from dol_i18n.validation import PassageChecks

OLD = "3c23145c296a6128295a6de9012d30f41cc32cb7d40064425fe1c0ef179a4e06"
FIELDS = ("run", "group", "action", "path", "name", "original", "count", "lines")


def collect(rows, checks):
    groups = defaultdict(list)
    for r in rows:
        if r["decision"] == "review" and (fp := code_fingerprint(r, checks)):
            groups[fp].append(r)
    controls = {}
    for name in {members[0]["name"] for members in groups.values()}:
        body = checks.bodies[name]
        extra = astrals(body)
        controls[name] = {(offset16(extra, i), f) for i, f, role, _ in partition(body, name)
                          if role == "control"}
    ready = {}
    held = {}
    for fp, members in groups.items():
        ok = all((r["pos"], r["original"]) in controls[r["name"]] for r in members)
        (ready if ok else held)[fp] = members
    return ready, held


def template(run, groups):
    for fp, members in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        first = members[0]
        ids = [(r["id"], r["context"], r["body_hash"], r["pos"]) for r in members]
        require(len({r["pos"] for r in members}) == len(members), "COLLISION", "重复位置")
        yield dict(zip(FIELDS, (run, sha(dumps([run, fp, ids])), "",
                   safe_cell(first["path"]), safe_cell(first["name"]), safe_cell(first["original"]),
                   str(len(ids)), " ".join(str(r["line"]) for r in members)))), members


def expand(run, groups, path):
    expected = {item["group"]: (item, members) for item, members in template(run, groups)}
    result = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        require(reader.fieldnames == list(FIELDS), "FIELDS", "组表列名变化")
        for record in reader:
            action = record.get("action")
            require(action in ("", "DEFER", "NON_TRANSLATABLE"), "ACTION", "未知决定")
            pair = expected.pop(record.get("group"), None)
            require(pair and record == dict(pair[0], action=action), "DRIFT", "组表漂移或重复")
            if action:
                result.extend(dict(run=run, id=r["id"], original=r["original"], action=action,
                                   translation="", source_group=record["group"]) for r in pair[1])
    require(not expected, "INCOMPLETE", "缺组请恢复并留空或暂缓")
    return result


def load(folder, run, version):
    checked(folder, run, ("rows.jsonl", "units.jsonl", "summary.json"))
    state = read_json(folder/"manifest.json")["state"]
    require(state["inputs"]["new_host"] == PINS[version] and
            state["sources"]["new"]["version"] == version, "HOST", "版本或宿主不符")
    return state


def simulate(root, run, out):
    rows = [r for r in read_lines(root/"rows.jsonl") if r["kind"] == "passage"]
    checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
    ready, held = collect(rows, checks)
    blank = out/"blank.csv"
    write_csv(blank, FIELDS, (r.values() for r, _ in template(run, ready)))
    trial = out/"simulated.csv"
    write_csv(trial, FIELDS, (dict(r, action="NON_TRANSLATABLE").values()
                              for r, _ in template(run, ready)))
    decisions = out/"simulated.jsonl"
    entries = expand(run, ready, trial)
    write_lines(decisions, entries)
    wanted = {r["id"] for group in ready.values() for r in group}
    require(len(entries) == len(wanted), "COUNT", "位置重复")
    apply(run, rows, [], decisions, checks)
    require({r["id"] for r in rows if r.get("code_fingerprint")} == wanted,
            "REPLAY", "模拟决定不一致")
    stats = dict(groups=len(ready), positions=len(wanted), held_groups=len(held),
                 held=sum(map(len, held.values())), saved=len(wanted)-len(ready))
    print(run[:8], stats, flush=True)
    return stats, decisions, ready, held


def main(out):
    previous = Path("work/assist/full/.dol-i18n")
    old = previous/"runs"/OLD[:20]
    new = Path("work/v10/cache/runs")/RUN[:20]
    a, b = load(old, OLD, V0), load(new, RUN, V1)
    require(a["inputs"]["new"] == b["inputs"]["old"], "SOURCE", "旧版输入不同")
    out.mkdir(parents=True, exist_ok=False)
    before, prior, source, _ = simulate(old, OLD, out/V0)
    after, _, target, held = simulate(new, RUN, out/V1)
    require((after["groups"], after["positions"]) == (14939, 18510), "BASE", "V0.11 批次不同")
    current = [r for r in read_lines(new/"rows.jsonl") if r["kind"] == "passage"]
    report = suggest(SimpleNamespace(output=out), dict(run=RUN, sources=b["sources"]),
                     current, prior, previous, False, units=read_lines(new/"units.jsonl"))
    draft = Path(report["code_draft"])
    checks = PassageChecks.from_units(read_lines(new/"units.jsonl"))
    apply(RUN, current, [], draft, checks)
    inherited = {r["id"] for r in current if r.get("code_fingerprint")}
    by_status = Counter()
    audit = []
    for fp, members in target.items():
        r = members[0]
        if fp not in source:
            status = "no_prior"
        elif len(members) != 1 or len(source[fp]) != 1:
            status = "repeated"
        elif any(source[fp][0][k] != r[k] for k in ("context", "body_hash", "pos")):
            status = "changed"
        else:
            status = "same" if r["id"] in inherited else "other_block"
        for m in members:
            require((m["id"] in inherited) == (status == "same"), "LEAK", "复用越界")
            audit.append((m["id"], fp, status))
            by_status[status] += 1
    require(by_status["same"] == len(inherited) == report["code_count"], "COUNT", "复用数不符")
    write_csv(out/"status.csv", ("id", "fingerprint", "reason"), audit)
    result = {V0: before, V1: after, "target": dict(by_status), "source_excluded": report["code_excluded"]}
    write_json(out/"summary.json", result)
    print(result)


def verify(out):
    """Read the two compiled games independently of cached unit positions."""
    from semantic import compiled, community, hashfile
    cfg = read_json(Path("work/v10/project.json"))
    roots = [Path("work/assist/full/.dol-i18n/runs")/OLD[:20], Path("work/v10/cache/runs")/RUN[:20]]
    with (out/"status.csv").open(encoding="utf-8-sig", newline="") as f:
        status = {r["id"]: r for r in csv.DictReader(f)}
    batches = []
    for version, side, root, run in zip((V0, V1), ("old", "new"), roots, (OLD, RUN)):
        load(root, run, version)
        game = Path(cfg[side+"_host"])
        package = (Path(cfg["mod"]) if side == "old" else
                   Path("work/next138/ModI18N-0.5.13.8-chs-auto-nightly.mod.zip"))
        require(hashfile(game) == PINS[version] and
                hashfile(package) == PINS["old" if side == "old" else "reference"],
                "INPUT", "对照输入变化")
        host = compiled(game)
        reference, _ = community(package, host)
        positions = {(n, pos) for kind, n, pos, _ in reference if kind == "passage"}
        ids = {r["id"] for r in read_lines(out/version/"simulated.jsonl")}
        if side == "new":
            require(ids == status.keys(), "COUNT", "回读位置集合不符")
        rows = {r["id"]: r for r in read_lines(root/"rows.jsonl") if r["id"] in ids}
        require(rows.keys() == ids, "MISSING", "缺少原位置")
        for r in rows.values():
            name, pos = r["name"], r["pos"]
            require((name, pos) not in positions and host.passages[name].encode("utf-16-le")
                    .startswith(r["original"].encode("utf-16-le"), 2*pos), "POSITION", "位置不符或与译文重合")
        batches.append((host, rows))
    (before, old), (after, new) = batches
    draft, = (out/"suggestions").rglob("*-code-*.jsonl")
    entries = list(read_lines(draft))
    reused = {r["id"] for r in entries}
    require(len(entries) == len(reused) and reused == {i for i, r in status.items() if r["reason"] == "same"},
            "DRAFT", "复用集合不符")
    for entry in entries:
        x, y = old[entry["source_id"]], new[entry["id"]]
        require(all(x[k] == y[k] for k in ("path", "name", "pos", "original", "context", "body_hash"))
                and before.passages[x["name"]] == after.passages[y["name"]], "BODY", "段落变化")
    with (out/V1/"blank.csv").open(encoding="utf-8-sig", newline="") as stream:
        groups = list(csv.DictReader(stream))
    stats = Counter(dict((r["fingerprint"], r["reason"]) for r in status.values()).values())
    require(sum(stats.values()) == len(groups), "GROUPS", "组数不符")
    print("verified", len(entries), "groups by reason", dict(stats))



if __name__ == "__main__":
    directory = Path(sys.argv[1])
    if sys.argv[2:] != ["--verify-only"]:
        main(directory)
    verify(directory)
