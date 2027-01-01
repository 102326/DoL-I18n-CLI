"""Neutral counterexamples for advisory context, with no import or approvals."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_context import evidence, marker_change, signals


class ContextTest(unittest.TestCase):
    def card(self, left, right, tail=""):
        def host(text):
            return SimpleNamespace(passages={"P": text}, untagged={"P"})
        m = dict(name="P", source="Look.", translation="看。")
        end = "\nSame.\nLook.\nSame.\n<</if>>"
        c, _ = evidence(m, (host(left+end), host(right+end+tail)))
        self.assertNotIn("action", c)
        return c

    def test_guard_and_suffix(self):
        a, b = "<<if $a>>", "<<if $b>>"
        c = self.card(a, b)
        self.assertEqual(c["level"], "单行定位")
        self.assertNotEqual(c["old"]["guards"], c["new"]["guards"])
        self.assertEqual(self.card(a, b, "\n<<set $n to 1>>")["level"], "展开差异")

    def test_uncertain(self):
        c = self.card("<<if $a>>", "<<timed 1s>><</timed>><<if $b>>")
        self.assertEqual(c["level"], "查源码")

    def test_actor_property_and_call(self):
        changes = signals("<<money C.npc.A.love>>", "<<money C.npc.B.love>>")
        self.assertFalse(changes["actors"])
        self.assertTrue(changes["variables"])
        self.assertFalse(changes["operations"])
        self.assertTrue(signals("<<npc A>>", "<<npc B>>")["actors"])
        self.assertFalse(signals("", "<!-- <<person1>> -->")["actors"])

    def test_state_value_change(self):
        c = signals("<<set _n to 1>>", "<<set _n to 2>>")
        self.assertTrue(c["operations"])
        self.assertFalse(c["variables"])

    def test_order_arguments_and_duplicates(self):
        self.assertEqual(marker_change("<<he>><<his>>", "<<his>><<he>>"), "顺序变化")
        self.assertIn("<<his>>", marker_change("<<his>><<his>>", "<<his>>"))
        self.assertIn("<<person 2>>", marker_change("<<person 1>>", "<<person 2>>"))
