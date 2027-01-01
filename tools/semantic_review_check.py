"""Exercise review import on copies only. Never persist simulated decisions."""
import csv
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from semantic_review import collect, ensure, review, RUN
from dol_i18n.common import Problem, dumps, read_json, read_lines, write_csv


def simulate(pair, frozen, out, tmp):
    rows, cards, checks = collect(pair, frozen)
    plan = {c["id"]: c for c in cards}
    original = {r["id"]: r for r in rows}
    sheet = list(review.decisions(out/"review.csv"))
    ensure(len(sheet) == len({x["id"] for x in sheet}) == 510, "wrong batch")
    ensure(all(not x["action"] and not x["translation"] and plan[x["id"]]["queue"]
               in ("sensitive", "context") for x in sheet), "modified or unsafe worksheet")
    ensure(list(read_lines(out/"audit.jsonl")) == cards, "stale index")
    with (out/"hold.csv").open(encoding="utf-8-sig", newline="") as file:
        holds = list(csv.DictReader(file))
    ensure(len(holds) == 34 and {x["message"] for x in holds} ==
           {x["message"] for x in cards if x["queue"] == "hold"}, "missing holds")

    def replay(items, code=None):
        path = tmp/"SIMULATION-ONLY.csv"
        write_csv(path, sheet[0].keys(), ([r[k] for k in sheet[0]] for r in items))
        batch = [dict(r) for r in rows]
        try:
            review.apply(RUN, batch, [], path, checks)
        except Problem as exc:
            if code != exc.code:
                raise
            return
        ensure(not code, "unexpected acceptance")
        selected = {r["id"]: r["translation"] for r in batch if r["decision"] == "approved"}
        ensure(selected == {x["id"]: original[x["id"]]["candidates"][0]
                            for x in items if x["action"] == "accept"}, "decision drift")
        return path

    replay(sheet)
    first = [dict(x, action="accept" if x["queue"] == "context" else "") for x in sheet]
    replay(first)
    all_items = [dict(x, action="accept") for x in sheet]
    one = all_items[0]
    replay([one, one], "DUPLICATE_REVIEW")
    replay([dict(one, run="other")], "STALE_REVIEW")
    replay([dict(one, candidates="changed")], "REVIEW_DRIFT")
    replay([dict(one, original="changed")], "REVIEW_DRIFT")
    replay([dict(one, action="", translation="test")], "NO_ACTION")
    replay([dict(one, action="defer")])
    blocked = 0
    for card in cards:
        if card["queue"] == "hold":
            r = original[card["id"]]
            item = next(review.template(RUN, [r], (), ()))
            entry = dict(one, **{k: review.safe_cell(str(v)) for k, v in item.items()})
            entry["action"] = "accept"
            if card["errors"]:
                replay([entry], "TRANSLATION_INVALID")
                blocked += 1
            else:
                replay([entry])  # Known gap in the existing importer's display checks.
    ensure(blocked == 33, "hold split")
    sim = replay(all_items)
    # Independent process re-reads full project and decisions. No package is built.
    command = [sys.executable, "-B", "-X", "utf8", "-m", "dol_i18n", "validate",
               "-c", str(pair), "--resume", "--dry-run", "--json", "--review", str(sim)]
    result = tmp/"result.json"
    with result.open("wb") as f:
        status = subprocess.run(command, stdout=f).returncode
    res = read_json(result)
    if status or not res["ok"]:
        raise ValueError(res.get("error", {}).get("code", status))
    info = res["result"]
    ensure(info["run"] == RUN and info["cached"], "not the frozen batch")
    stats = info["validation"]
    ensure(stats["review_actions"] == 510 and stats["pending"] == 193695-510, "wrong balance")
    print("SIMULATION ONLY", dumps(stats))


if __name__ == "__main__":
    with TemporaryDirectory(dir=sys.argv[3]) as folder:
        simulate(*(Path(arg) for arg in sys.argv[1:]), Path(folder))
