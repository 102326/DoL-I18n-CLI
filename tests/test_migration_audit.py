import unittest

from tools.audit_migration import linked, locate, render, risks
from dol_i18n.common import STORY


class Host:
    def __init__(self, body):
        self.body = body

    def lookup(self, kind, name):
        return self.body, []


class MigrationAudit(unittest.TestCase):
    def test_same_words_use_distinct_utf16_positions(self):
        rows = [dict(pN="Desk", pos=p, f="Open", t=t) for p, t in ((2, "打开"), (7, "营业中"))]
        body = "📚Open Open"
        got = locate({"typeB": {STORY: rows}}, Host(body), legacy=False)
        self.assertEqual(render(body, [(p, f, t) for (_, _, p, f), (t, _, _) in got.items()]),
                         "📚打开 营业中")
        with self.assertRaises(ValueError):
            render(body, [(2, "Open", "打开"), (3, "pen", "笔")])
        rows[0].update(f="a", pos=1)
        with self.assertRaises(ValueError):
            locate({"typeB": {STORY: rows}}, Host("aaa"), legacy=True)

    def test_repeat_cannot_take_other_occurrence_or_retired_entry(self):
        row = dict(state="ambiguous")
        ref = dict(old_id="id", source="mod", format="typeB", translation="营业中", group=STORY, index=3)
        ledger = dict(destination="", status="unresolved")
        entry = ("营业中", STORY, 3)
        self.assertTrue(linked(row, ref, ledger, entry))
        self.assertFalse(linked(row, ref, ledger, ("营业中", STORY, 1)))
        self.assertFalse(linked(row, ref, dict(ledger, status="retired"), entry))
        self.assertFalse(linked(row, ref, dict(ledger, destination="elsewhere"), entry))

    def test_preserve_strict_errors_and_flag_order_and_writes(self):
        flags = risks("passage", "<<He>> nods. <<person2>>", "<<person2>><<He>> 点头。", ["macro"])
        self.assertTrue({"macro", "actor", "call_sequence"} <= set(flags))
        flags = risks("passage", "<<set $x to 0>>", "<<set $x to 1>>", ["macro"])
        self.assertIn("write_tokens", flags)
        self.assertIn("balance", risks("passage", "Open", "<<if $open", []))
