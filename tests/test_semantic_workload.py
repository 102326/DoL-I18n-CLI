"""Workload labels prioritize evidence. They do not grant any review action."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_workload import code_hint, classify


class WorkloadTest(unittest.TestCase):
    def label(self, text, kind="passage", source="absent", state="added", bucket="visible",
              candidates=None, role=None, errors=(), before=False):
        row = dict(kind=kind, original=text, candidates=candidates or [], state=state, issues=[],
                   refs=[], origin="primary")
        return classify(row, bucket, text, role, errors, False, source, before)

    def test_control_not_mixed(self):
        self.assertEqual(code_hint('<<case "idle">>'), "control")
        self.assertEqual(code_hint('<<set $nextPassage to "Town">>'), "state_key")
        self.assertEqual(code_hint("<<set $x to 0>><<unset _tmp>>"), "assignment")
        for phrase in ('<<case "idle">>Wait here.', '<<set _label to "Turn left">>',
                       '<<run alert("Stop")>>', '<<if $x>><<print "Stop">>'):
            self.assertIsNone(code_hint(phrase))

    def test_no_unconditional_reuse(self):
        for state, role, errors, expected in [
                ("ambiguous", "confirm", [], "old_conflict"),
                ("same", "confirm", ["macro"], "old_repair"),
                ("same", "hold", [], "old_boundary"),
                ("same", "confirm", [], "old_confirm")]:
            self.assertEqual(self.label("Go.", state=state, candidates=["走。"], role=role,
                                        errors=errors), expected)

    def test_absence_alone_is_not_new(self):
        text = "The light comes on."
        self.assertEqual(self.label(text), "new_plain")
        self.assertEqual(self.label(text, before=True), "rewrite_review")
        self.assertEqual(self.label(text, source="substring"), "rewrite_review")
        self.assertEqual(self.label(text, source="old_translation"), "old_lookup")
        self.assertEqual(self.label(text, state="ambiguous"), "rewrite_review")
        self.assertEqual(self.label(text, bucket="check"), "unknown")

    def test_script_needs_evidence(self):
        self.assertEqual(self.label('return "Normal";', kind="js"), "js_return_review")
        self.assertEqual(self.label('name: "Normal",', kind="js"), "data_key_review")
        self.assertEqual(self.label('alert("Notice");', kind="js"), "js_output_review")
        self.assertEqual(self.label('x = "id";', kind="js"), "js_unknown")
