"""Failures must stay out of the V0.3 reusable-candidate sheet."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_review import route


class SemanticReviewTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(decision="review", translation="", candidates=["旧译"], issues=["context_changed"])

    def test_review_is_not_inheritance(self):
        self.assertEqual(route(self.row, "旧译", "opaque_scope", None, []), "context")
        for reason in ("condition", "actor_signal", "state_signal", "widget_changed"):
            self.assertEqual(route(self.row, "旧译", reason, None, []), "sensitive")
        self.assertEqual(self.row["decision"], "review")
        self.assertEqual(self.row["translation"], "")

    def test_hold_precedes_queue(self):
        for reason in ("condition", "absent"):
            self.assertEqual(route(self.row, "旧译", reason, None, ["macro"]), "hold")
            self.assertEqual(route(self.row, "旧译", reason, "check", []), "hold")

    def test_fail_closed(self):
        for diff in (dict(candidates=[]), dict(candidates=["旧译", "另一版"]),
                     dict(candidates=["替换稿"]), dict(issues=["host_mismatch"]),
                     dict(decision="approved"), dict(decision="auto", translation="不同")):
            with self.assertRaises(ValueError):
                route(dict(self.row, **diff), "旧译", "condition", None, [])

    def test_auto_requires_existing_translation(self):
        row = dict(self.row, decision="auto", translation="旧译", issues=[])
        self.assertEqual(route(row, "旧译", "absent", None, []), "existing_auto")
        with self.assertRaises(ValueError):
            route(row, "旧译", "absent", "check", [])
