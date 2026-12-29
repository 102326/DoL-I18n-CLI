"""Change only a synthetic analysis, never rely on a git checkout or user data."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dol_i18n.cli import main
from dol_i18n.common import dumps, hashfile, read_json, sha, write_json, write_lines
from dol_i18n.config import Project
from dol_i18n.demo import fixture
from dol_i18n.pipeline import execute, report_files
from tools.check_shuffles import check


class CompareRuns(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cfg = fixture(self.root/"input")
        result, self.data = execute(cfg, SimpleNamespace(no_cache=True, dry_run=False), lambda *a, **kw: None)
        self.before = Path(result["folder"])
        self.after = self.root/"different rules"
        self.after.mkdir()
        self.state = read_json(self.before/"manifest.json")["state"]
        self.state["rule_sha256"] = sha("next version")
        self.summary = result["summary"]
        self.rows = {r["id"]: r for r in self.data["rows"]}
        self.refs = {r["id"]: r for r in self.data["refs"]}
        self.ledger = {r["id"]: r for r in self.data["ledger"]}

    def save(self, folder=None):
        folder = folder or self.after
        state = self.state if folder == self.after else read_json(folder/"manifest.json")["state"]
        for name in ("rows", "refs", "ledger"):
            write_lines(folder/(name+".jsonl"), self.data[name])
        write_json(folder/"summary.json", self.summary)
        write_json(folder/"manifest.json", dict(state=state, run=sha(dumps(state)), files=report_files(folder)))

    def compare(self, *extra, error=None):
        stdout = io.StringIO()
        with redirect_stdout(stdout), patch("dol_i18n.cli.project", side_effect=AssertionError("config")), \
                patch("dol_i18n.pipeline.extract", side_effect=AssertionError("source")):
            status = main(["compare-runs", str(self.before), str(self.after), *extra, "--json"])
        out = json.loads(stdout.getvalue())
        if error:
            self.assertNotEqual(status, 0)
            self.assertEqual(out["error"]["code"], error)
            return out["error"]
        self.assertEqual(status, 0, str(out)[:400])
        self.assertNotIn("Open", stdout.getvalue())
        self.assertNotIn("营业中", stdout.getvalue())
        self.assertNotIn("menu.twee", stdout.getvalue())
        return out["result"]

    def test_archived_inputs_only_independent_shuffles_and_renumbered_references(self):
        rng = Random(150)
        renumber = {"ref-"+str(i): "ref-"+str(51-i) for i in range(1, 51)}
        for name in ("rows", "refs", "ledger"):
            rng.shuffle(self.data[name])
            for r in self.data[name]:
                if name == "rows":
                    r["refs"] = [renumber[x] for x in r["refs"]]
                else:
                    r["id"] = renumber[r["id"]]
        self.save()
        (self.root/"input"/"v2").rename(self.root/"offline")
        def inventory():
            return {p: hashfile(p) for p in self.root.rglob("*") if p.is_file()}
        prior = inventory()
        result = self.compare()
        self.assertEqual(prior, inventory())
        self.assertNotEqual(result["before"], result["after"])
        for side in ("targets", "references"):
            counts = result[side]
            self.assertEqual(counts["unchanged_auto"], 44)
            self.assertEqual((counts["lost"], counts["gained"], counts["changed"]), (0, 0, 0))
        self.assertEqual(result["references"]["by_source"]["mod"]["before_auto"], 44)

    def test_equal_totals_cannot_hide_opposite_moves(self):
        for key, decision in (("ref-1", "review"), ("ref-45", "auto")):
            item = self.ledger[key]
            item["status"] = "retained" if decision == "auto" else "unresolved"
            self.rows[item["destination"]].update(decision=decision,
                translation=self.refs[key]["translation"] if decision == "auto" else "")
        self.save()
        result = self.compare()
        for side in ("targets", "references"):
            counts = result[side]
            self.assertEqual((counts["before_auto"], counts["after_auto"]), (44, 44))
            self.assertEqual((counts["lost"], counts["gained"], counts["changed"]), (1, 1, 0))
        self.assertEqual(result["references"]["examples"]["lost"][0]["before_id"], "ref-1")
        self.assertEqual(result["targets"]["examples"]["gained"][0]["id"], self.ledger["ref-45"]["destination"])
        self.assertEqual(self.compare("--limit", "0")["references"]["examples"], {})
        self.compare("--limit", "-1", error="ARGUMENT")

    def test_two_meanings_exchanged_and_host_position_drift(self):
        a, b = [self.rows[self.ledger[k]["destination"]] for k in ("ref-1", "ref-2")]
        self.assertEqual(a["original"], b["original"])
        a["translation"], b["translation"] = b["translation"], a["translation"]
        a["pos"] += 1
        for key in ("ref-1", "ref-2"):
            self.ledger[key]["status"] = "replaced"
        self.summary["history"] = dict(retained=42, replaced=2, unresolved=6)
        self.save()
        report = self.compare("--limit", "1")
        for side in ("targets", "references"):
            self.assertEqual(report[side]["changed"], 2)
            self.assertEqual(report[side]["changes"]["translation"], 2)
            self.assertEqual(report[side]["changes"]["position"], 1)
            self.assertEqual(len(report[side]["examples"]["changed"]), 1)
        self.assertEqual(report["references"]["transitions"]["retained->replaced"], 2)

    def test_redirected_source_without_target_count_change(self):
        a, b = self.ledger["ref-1"], self.ledger["ref-2"]
        a["destination"], b["destination"] = b["destination"], a["destination"]
        for entry in (a, b):
            self.refs[entry["id"]]["new_id"] = entry["destination"]
            self.rows[entry["destination"]]["refs"] = [entry["id"]]
            self.rows[entry["destination"]]["old_id"] = self.refs[entry["id"]]["old_id"]
            entry["status"] = "replaced"
        self.summary["history"] = dict(retained=42, replaced=2, unresolved=6)
        self.save()
        report = self.compare()
        self.assertEqual(report["targets"]["changes"], {"old_anchor": 2})
        self.assertEqual(report["references"]["changes"]["destination"], 2)

    def test_same_translation_at_a_different_source_location_is_not_unchanged(self):
        ref = self.refs["ref-1"]
        dest = self.rows[ref["new_id"]]
        ref["old_host_pos"] = ref["pos"]+1
        self.save()
        report = self.compare()
        self.assertEqual(report["references"]["changes"], {"old_position": 1})
        self.assertEqual(report["targets"]["changed"], 0)
        ref["old_id"] = dest["old_id"] = "1"*24
        self.save()
        report = self.compare()
        self.assertEqual(report["references"]["changes"], {"old_position": 1, "old_anchor": 1})
        self.assertEqual(report["targets"]["changes"], {"old_anchor": 1})
        dest["refs"] = ["ref-2"]
        self.save()
        self.compare(error="RUN_RECORDS")

    def test_a_changed_rewrite_is_visible_even_when_status_stays_replaced(self):
        for folder, word in ((self.before, "打开文件"), (self.after, "开启文件")):
            self.rows[self.ledger["ref-1"]["destination"]]["translation"] = word
            self.ledger["ref-1"]["status"] = "replaced"
            self.summary["history"] = dict(retained=43, replaced=1, unresolved=6)
            self.save(folder)
        report = self.compare()
        self.assertEqual(report["references"]["transitions"]["replaced->replaced"], 1)
        self.assertEqual(report["references"]["changes"], {"translation": 1})
        self.assertEqual(report["references"]["changed"], 1)

    def test_added_and_removed_targets_are_not_joined_by_text(self):
        row = self.rows[self.ledger["ref-45"]["destination"]]
        self.refs["ref-45"].pop("new_id")
        self.ledger["ref-45"]["destination"] = ""
        row.update(name="Elsewhere", refs=[])
        row["id"] = sha(dumps([row[k] for k in ("path", "kind", "name", "line", "position",
                                                "original", "context")]))[:24]
        self.save()
        report = self.compare()
        self.assertEqual((report["targets"]["added"], report["targets"]["removed"]), (1, 1))

    def test_different_data_or_scope_must_not_share_a_denominator(self):
        state = deepcopy(self.state)
        for edit in (dict(sample=dict(old=["x"], new=["x"])), dict(inputs=dict(state["inputs"], mod="f"*64)),
                     dict(names={}), dict(sources={})):
            self.state = dict(state, **edit)
            self.save()
            self.compare(error="RUN_INPUTS")

    def test_shared_targets_have_two_separate_sources_and_no_dictionary_is_valid(self):
        root = self.root/"multi"
        check(root, rounds=1, seed=8090)
        for sources in (True, False):
            opts = (dict(mod=root/"old.mod.zip", dictionary=root/"csv", snapshot=root/"snapshot")
                    if sources else {})
            cfg = Project(old=root/"v1", new=root/"v2", output=root/"output", **opts)
            run, _ = execute(cfg, SimpleNamespace(no_cache=True, dry_run=False), lambda *a, **kw: None)
            self.before = self.after = Path(run["folder"])
            report = self.compare()
            self.assertEqual(report["targets"]["unchanged_auto"], 44 if sources else 0)
            refs = report["references"]
            self.assertEqual(refs["total"], 100 if sources else 0)
            self.assertEqual(refs["unchanged_auto"], 88 if sources else 0)
            self.assertEqual(set(refs["by_source"]), {"dictionary", "mod"} if sources else set())
            for counts in refs["by_source"].values():
                self.assertEqual(counts["unchanged_auto"], 44)

    def test_damaged_or_inconsistent_archives_fail_closed(self):
        self.save()
        (self.after/"ledger.jsonl").write_text("{}", encoding="utf8")
        self.compare(error="BAD_CACHE")
        for name in ("rows", "ledger", "refs"):
            with self.subTest(name=name):
                self.data[name].append(self.data[name][0])
                self.save()
                self.compare(error="RUN_RECORDS")
                self.data[name].pop()
        self.summary["history"]["retained"] -= 1
        self.save()
        self.compare(error="RUN_COUNTS")
        self.summary["history"]["retained"] += 1
        self.ledger["ref-1"]["destination"] = self.ledger["ref-2"]["destination"]
        self.save()
        self.compare(error="RUN_RECORDS")
        self.ledger["ref-1"]["destination"] = self.refs["ref-1"]["new_id"]
        self.refs["ref-1"]["original"] = "Elsewhere"
        self.save()
        self.compare(error="RUN_REFERENCES")
