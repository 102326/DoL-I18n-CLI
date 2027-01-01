from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_risk import category, suggestion, trace, omission, omission_only
from dol_i18n.validation import check


class RiskTests(unittest.TestCase):
    def classify(self, f, t):
        return category(f, t, "passage", check(f, t))

    def propose(self, f, t, body=None, category="old_repair"):
        return suggestion(f, t, self.classify(f, t), dict(category=category, bucket="visible"),
                          body or f, 0)

    def test_br(self):
        f, t = "Rain. Snow.", "下雨。<br>下雪。"
        self.assertEqual(self.propose(f, t), "下雨。下雪。")
        self.assertIsNone(self.propose(f, t, category="old_conflict"))
        self.assertIsNone(self.propose(f, t, f+"<<run go()>>"))
        for unsafe in ("下雨<br>下雪", "下雨。<br onclick='go()'>下雪。", "下雨。<br>$x"):
            self.assertIsNone(self.propose(f, unsafe))

    def test_actor(self):
        f, t = "<<He>> waves <<his>> hand.", "<<He>>挥了挥手。"
        self.assertEqual(self.classify(f, t), "pron_only")
        draft = self.propose(f, t)
        self.assertEqual(trace(f), trace(omission.normalized(draft)))
        self.assertTrue(check(f, draft))
        self.assertIsNone(self.propose(f, "<<He>>挥了挥他的手。"))
        self.assertIsNone(self.propose(f.replace("waves", "sees you wave"), t))
        self.assertEqual(self.classify("<<person1>>"+f, "<<person2>>"+t), "selector")

    def test_reorder(self):
        a = trace("<<he>><<set _x to 1>><<his>>")
        self.assertFalse(omission_only(a, [a[2], a[1]]))
        self.assertFalse(omission_only(a, [a[0], a[2]]))
        self.assertEqual(self.classify("<<he>><<his>>", "<<his>><<he>>"), "reorder")
        self.assertEqual(self.classify("<<if $x>><<his>><</if>>", "<<if $y>><</if>>"), "control")

    def test_literal_may_be_key(self):
        f = '<<set _x to "Hat">>'
        self.assertEqual(self.classify(f, '<<set _x to "帽子">>'), "set_literals")
        self.assertEqual(self.classify(f, '<<set _y to "帽子">>'), "write")
        self.assertIsNone(self.propose(f, '<<set _x to "帽子">>'))
