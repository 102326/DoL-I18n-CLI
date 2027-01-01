"""Regression tests for review continuity without any game assets."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_flow import actions, next_sheet, resume
from dol_i18n import review
from dol_i18n.common import Problem, hashfile, write_csv, write_json, write_lines


class FlowTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.src = self.work/"review.csv"
        self.dest = self.work/"next.csv"
        self.columns = ["run", "id", "action", "translation", "queue"]
        self.batch = [["test", k, "", "", q] for k, q in
                      [("a", "confirm"), ("b", "hold"), ("c", "context"), ("d", "sensitive")]]
        write_csv(self.src, self.columns, self.batch)
        records = self.work/"receipts.jsonl"
        write_lines(records, [dict(binding="hold", target="b")])
        write_json(self.work/"flow.json", dict(run="test", receipts=hashfile(records),
                                               sheet=hashfile(self.src)))

    def decision(self, name, key="a", action="accept"):
        path = self.work/name
        write_csv(path, self.columns, [["test", key, action, "", "confirm"]])
        return path

    def test_resume(self):
        prior = self.decision("first.csv")
        current = actions(prior, "test")
        stats = next_sheet(self.work, self.dest, current, 1)
        self.assertEqual(stats, dict(new=1, carried=1, queues={"context": 1}))
        self.assertEqual([r["id"] for r in review.decisions(self.dest)], ["c", "a"])
        self.assertEqual(resume(self.work, "test", self.dest, prior), current)
        with self.assertRaises(FileExistsError):
            next_sheet(self.work, self.dest, {}, 1)

    def test_missing_or_changed(self):
        prior = self.decision("first.csv")
        for sheet in (self.src, self.decision("changed.csv", action="skip")):
            with self.assertRaises(Problem) as exc:
                resume(self.work, "test", sheet, prior)
            self.assertEqual(exc.exception.code, "LOST_DECISION")

    def test_hold_cannot_be_relabelled(self):
        with self.assertRaises(Problem) as exc:
            resume(self.work, "test", self.decision("fake.csv", "b"), None)
        self.assertEqual(exc.exception.code, "HOLD_REVIEW")

    def test_defer_is_not_acceptance(self):
        prior = self.decision("later.csv", action="defer")
        self.assertEqual(resume(self.work, "test", prior, None)["a"][0], "defer")
        self.assertEqual(resume(self.work, "test", self.decision("ok.csv"), prior)["a"][0], "accept")

    def test_tampered_template(self):
        self.src.write_text("changed", encoding="utf8")
        with self.assertRaises(Problem) as exc:
            next_sheet(self.work, self.dest, {}, 1)
        self.assertEqual(exc.exception.code, "FLOW_DRIFT")
        self.assertFalse(self.dest.exists())

    def test_stale(self):
        with self.assertRaises(Problem) as exc:
            resume(self.work, "other", self.src, None)
        self.assertEqual(exc.exception.code, "FLOW_DRIFT")
