"""Reproduce the 50-sample CSV/snapshot shuffle experiment using only synthetic data."""
import argparse
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dol_i18n.common import write_csv, write_json
from dol_i18n.config import Project
from dol_i18n.demo import fixture, sample
from dol_i18n.pipeline import analyze, snapshot


def check(root, rounds, seed):
    rng = Random(seed)
    inputs = fixture(root)
    cfg = Project(old=inputs.old, new=inputs.new, mod=inputs.mod, output=inputs.output,
                  dictionary=root/"csv", snapshot=root/"snapshot")
    source, expected = sample(1), sample(2)
    groups = {}
    for n, ((path, name, original), translation) in enumerate(source.items()):
        rows, context = groups.setdefault(path, ([], []))
        key = f"prior_{n}"
        rows.append([key, original, translation])
        context.append(dict(key=key, filepath=path, passage=name, original=original, pos=2))

    for i in range(rounds):
        for path, (rows, context) in groups.items():
            rng.shuffle(rows)
            rng.shuffle(context)
            write_csv((cfg.dictionary/path).with_suffix(".csv"),
                      ["key", "original", "translation"], rows)
            write_json((cfg.snapshot/path).with_suffix(".json"), context)
        data, summary = analyze(cfg, snapshot(cfg)[1], lambda *args, **kwargs: None)
        actual = {(r["path"], r["name"], r["original"]): r["translation"] for r in data["rows"]}
        if len(data["rows"]) != len(expected) or actual.keys() != expected.keys():
            raise AssertionError(f"Round {i+1} lost or duplicated a sample")
        if summary["decisions"] != {"auto": 44, "review": 6}:
            raise AssertionError(f"Round {i+1} changed review counts")
        if summary["history"] != {"retained": 88, "unresolved": 12}:
            raise AssertionError(f"Round {i+1} changed the old Mod or CSV ledger")
        for key, text in actual.items():
            if text != source.get(key, "") or (text and text != expected[key]):
                raise AssertionError(f"Round {i+1} mismatched {key!r}")
    return dict(seed=seed, iterations=rounds, fixture_records=len(expected),
                checks=rounds*len(expected), mismatch=0, legacy_records_per_iteration=100)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=122850)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    with TemporaryDirectory() as folder:
        print(json.dumps(check(Path(folder), args.rounds, args.seed)))
