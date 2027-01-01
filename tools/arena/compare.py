"""Compare saved observations independently of execution. No claims about whole-game health."""
import json
from pathlib import Path
import sys


def check(value, reason):
    if not value:
        raise ValueError(reason)


def compare(root, batches):
    for minor in (13, 14):
        ver = f"0.5.{minor}.8"
        spec = json.loads((root/ver/"spec.json").read_bytes())
        for arm in ("base", "typeb", "hybrid", "typeb-prior", "hybrid-prior"):
            key = f"{ver}-{arm}"
            path, = [p for batch in batches if (p := root/batch/(key+".json")).is_file()]
            record = json.loads(path.read_bytes())
            check((record["ver"], record["arm"]) == (ver, arm) and not record.get("failure"), key)
            p, info = record["probe"], record["info"]
            check(info["game"] == ver and not p["errors"] and not p["bad"], key+" assertions")
            check(p["summary"]["stable"] and p["summary"]["inventory"] == 170, key+" stability")
            check(p["intro"] == [1, "Arena", 0, "He", 0], key+" intro")
            negative = arm.endswith("-prior")
            check(p["summary"]["tea"] == ("prior" if negative else "en" if arm == "base" else "zh"), key)
            if arm == "base":
                base = p
                mods = info["mods"]
                check(not {"ArenaPrior", "ArenaDisplay", "ModI18N"}.intersection(mods), key)
                check(len(p["search"]) == 405 and all(k in ids for k, _, ids in p["search"]), key+" baseline")
            else:
                route = arm.split("-")[0]
                expected = (["ArenaPrior"] if negative else []) + ["ArenaDisplay" if route == "hybrid" else "ModI18N"]
                check(info["mods"] == mods + expected and record["ge"]["order"] == "matched", key+" order")
                check(dict(info["versions"])[expected[-1]] ==
                      ("1.0.0" if route == "hybrid" else "v"+ver+"-arena"), key+" version")
                check([x["sha256"] for x in record["installed"]] ==
                      [spec["packages"][n+".zip"] for n in ((["prior"] if negative else [])+[route])], key+" input")
                if route == "hybrid":
                    for n in spec["changes"][route]:
                        check(info["receipt"][n] == ("anchor" if negative and n.startswith("Passout ") else "applied"), key)
            for field in ("food", "search", "intro"):
                check(p[field] == base[field], key+" "+field)
            check(len(p["dialogue"]) == len(base["dialogue"]) == 3, key)
            for i, (row, old) in enumerate(zip(p["dialogue"], base["dialogue"])):
                for field in ("gender", "after", "who", "val", "last"):
                    check(row[field] == old[field], key+" "+field)
                check(row["after"] == ("her" if i == 1 else "his") and
                      row["last"] == ("quiet woman's" if i == 1 else "quiet man's"), key+" temp")
            if arm.startswith("typeb"):
                comparison = p["dialogue"]
            if arm.startswith("hybrid"):
                check(p["dialogue"] == comparison, key+" route difference")
            print(key, "business OK", len(p["search"]), "page errors/dialogs",
                  len(record["errors"]), len(record["dialogs"]))


if __name__ == "__main__":
    compare(Path(sys.argv[1]), sys.argv[2:])
