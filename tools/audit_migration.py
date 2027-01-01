"""Offline TypeB migration audit. Never imports a new translation or issues an approval."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import zipfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dol_i18n.common import hashfile, read_json, read_lines, sha, dumps
from dol_i18n.dictionary import inspect_mod
from dol_i18n.macros import MACRO
from dol_i18n.pack import target, verify_receipt, compile_payload
from dol_i18n.pipeline import checked
from dol_i18n.review import finalize
from dol_i18n.sources import compiled
from dol_i18n.validation import PassageChecks


from dol_i18n.migration import ensure, locate, render, groups, risks, linked, propose


def audit(run, trial, review, old_mod, old_host, new_host, out):
    manifest = read_json(run/"manifest.json")
    token = manifest["run"]
    checked(run, token)
    state = manifest["state"]
    for key, path in (("old_host", old_host), ("new_host", new_host), ("mod", old_mod)):
        ensure(hashfile(path) == state["inputs"][key], key)
    receipt = read_json(trial.parent/"build.json")
    ensure(not receipt.get("sample") and not state.get("sample"), "full inputs required")
    before, after = compiled(old_host), compiled(new_host)
    base = inspect_mod(old_mod)[1]
    old = locate(base, before, legacy=True)
    strict = locate(inspect_mod(trial)[1], after, legacy=False)
    with zipfile.ZipFile(trial) as z:
        report = dict(sha256=hashfile(trial), entries=len(strict), dictionary_sha256=sha(z.read("i18n.json")))
    ensure(verify_receipt(trial, report, token, old_mod) == "trial", "expected strict trial")
    ensure(hashfile(review) == receipt["review"], "review changed")
    rows = list(read_lines(run/"rows.jsonl"))
    records = list(read_lines(run/"refs.jsonl"))
    units = list(read_lines(run/"units.jsonl"))
    ledger, stats = finalize(token, rows, records, review, units=units)
    ensure(stats == receipt["stats"], "strict baseline changed")
    ensure(sha(dumps(compile_payload(base, rows, records))) == report["dictionary_sha256"],
           "reconstructed strict dictionary does not match trial")
    shadow, candidates, chosen = propose(rows, records, units, ledger, base, before, after, old, strict)
    raw = dumps(shadow)
    out.mkdir(parents=True, exist_ok=False)
    with (out/"migration.jsonl").open("x", encoding="utf8") as stream:
        for row in candidates.values():
            stream.write(json.dumps(row, ensure_ascii=False)+"\n")
    result = dict(whole_dictionary_sha256=sha(raw), whole_entries=len(strict)+len(chosen),
                  whole_flags=Counter(f for k in chosen for f in candidates[k]["flags"]),
                  whole_strict_errors=sum(bool(candidates[k]["strict"]) for k in chosen),
                  run=token, trial=report["sha256"], old=len(old), baseline=len(strict),
                  proposed=len(strict)+len(candidates), extra=len(candidates), ledger=hashfile(out/"migration.jsonl"),
                  flags=Counter(f for r in candidates.values() for f in r["flags"]),
                  strict_errors=sum(bool(r["strict"]) for r in candidates.values()),
                  same_output=sum(r["same_output"] for r in candidates.values()))
    (out/"summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "trial", "review", "old_mod", "old_host", "new_host", "out"):
        parser.add_argument(arg, type=Path)
    audit(**vars(parser.parse_args()))
