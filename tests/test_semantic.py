"""Synthetic regression cases for the offline semantic experiment."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import semantic as sem


class SemanticTest(unittest.TestCase):
    def setUp(self):
        self.en = "Here is <<his>> bag."
        self.zh = "这是<<his>>的包。"

    def host(self, text):
        return SimpleNamespace(passages={"P": text}, widgets=set(), untagged={"P"})

    def run_case(self, before, after, translation=None, role="line"):
        m = sem.message("P", "p.twee", self.en, translation or self.zh, role)
        m["scope"] = sem.witness(sem.candidates(self.host(before), "P"), self.en, True)
        receipts, rows = sem.compile_catalog([m], self.host(after), {})
        r = receipts[m["id"]]
        self.assertEqual(len(rows), int(r["status"] == "emit"))
        return r.get("reason", r.get("pos"))

    def test_move(self):
        self.assertEqual(self.run_case(self.en, "😀\n"+self.en), 3)

    def test_changed(self):
        self.assertEqual(self.run_case(self.en, self.en.replace("his", "he")), "changed_macro")
        self.assertEqual(self.run_case(self.en, self.en, "这是包。"), "markers")
        self.assertEqual(self.run_case(self.en, self.en, role="outlet"), "unknown_outlet")

    def test_ambiguity(self):
        self.assertEqual(self.run_case(self.en, self.en+"\n"+self.en), "multiple")

    def test_context(self):
        text = "<<if $a>>\nSame.\n"+self.en+"\n<</if>>"
        self.assertEqual(self.run_case(text, text.replace("$a", "$b")), "scope_trace")
        for l, r in [("<<timed 1s>>", "<</timed>>"), ("<!--", "-->"), ('<a title="', '">')]:
            block = l+"\n"+self.en+"\n"+r
            self.assertEqual(self.run_case(block, block), "opaque_scope")
        commented = self.en+"\n<!-- other -->"
        self.assertEqual(self.run_case(self.en, commented), "scope_trace")
        self.assertEqual(self.run_case(commented, commented), 0)
