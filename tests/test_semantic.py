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

    def run_case(self, before, after, translation=None, role="line", local=False):
        m = sem.message("P", "p.twee", self.en, translation or self.zh, role)
        m["scope"] = sem.witness(sem.candidates(self.host(before), "P"), self.en, True)
        receipts, rows = sem.compile_catalog([m], self.host(after), {}, self.host(before) if local else None)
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

    def test_siblings(self):
        for start, arm, end in [
            ("<<if $a>>", "<<elseif $b>>", "<</if>>"),
            ("<<switch $a>><<case 1>>", "<<case 2>>", "<</switch>>"),
        ]:
            s = start+"<<set $x to 1>>"+arm+"\n"+self.en+"\n"+end
            t = s.replace("to 1", "to 22")
            self.assertEqual(self.run_case(s, t), "scope_trace")
            self.assertEqual(self.run_case(s, t, local=True), t.index(self.en))
            for edit in (t.replace("$a", "$z"), t.replace(arm, arm+"\n<<personselect 2>>"),
                         t.replace(arm, arm+"\n<<set _x to 3>>"), t+"<<set $x to 4>>"):
                self.assertEqual(self.run_case(s, edit, local=True), "scope_trace")

    def test_nested_and_delayed(self):
        s = "<<if $a>>\n<<if $b>>\n"+self.en+"\n<<else>><<he>><</if>><</if>>"
        t = s.replace("<<he>>", "<<his>>")
        self.assertEqual(self.run_case(s, t, local=True), s.index(self.en))
        for edit in (t.replace("$b", "$c"), t.replace("<<else>><<his>>", "<<else>><<timed 1s>>x<</timed>>"),
                     t.replace("<<else>><<his>>", "<<else>><<else>>"), t[:-7]):
            self.assertEqual(self.run_case(s, edit, local=True), "scope_trace")

    def test_preceding_branch_is_not_a_sibling(self):
        before = "<<if $a>><<npc Jordan>><<else>><<person1>><</if>>\n"+self.en
        for after in (before.replace("Jordan", "Robin"), before.replace("person1", "person2")):
            self.assertEqual(self.run_case(before, after, local=True), "scope_trace")

    def test_changed_earlier_case_and_quoted_marker(self):
        before = '<<switch $a>><<case 1>><<print "<<else>>">><<case 2>>\n'+self.en+'\n<</switch>>'
        self.assertEqual(self.run_case(before, before.replace("case 1", "case 3"), local=True),
                         "scope_trace")
