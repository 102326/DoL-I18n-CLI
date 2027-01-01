from types import SimpleNamespace
import unittest

from dol_i18n.actor_migration import PINS
from dol_i18n.common import STORY, utf16
from dol_i18n.mixed_migration import recover, tier, trace


class MixedTests(unittest.TestCase):
    def test_keep_side_effects_and_boundaries(self):
        f = "<<person2>><<He>> looks away."
        self.assertEqual(tier(f, 0, f, "<<person2>><<He>>看向一旁。"), "direct")
        for t in ("<<He>><<person2>>看向一旁。", "<<person2>>看向一旁。", "<<person2>><<He>>?name看向一旁。"):
            self.assertIsNone(tier(f, 0, f, t))
        self.assertNotEqual(trace(f), trace(f+"?name"))
        self.assertNotEqual(trace(f), trace(f+"$index"))

    def test_no_partial_call_or_prose_transfer(self):
        for f, t in [
            ("<<He>> says <<= either(", "<<He>>说 <<= either("),
            ("<<person>>.", "<<person>>走了。"),
            ("<<if $x>>Go<<else>><</if>>", "<<if $x>><<else>>走<</if>>"),
            ("<<He>> walks. /* note */", "<<He>>走。 /* 注 */"),
            ("<<He>> sees ?item", "<<He>>看见?item"),
            ('<<link [[Go|Home]]>><</link>>', '<<link [[走|Home]]>><</link>>'),
        ]:
            self.assertIsNone(tier(f, 0, f, t), f)

    def test_bind_context_and_offset(self):
        f, t = "<<he>> waves.", "<<he>>挥手。"
        prefix = "🌿<<if $x>>\n<<person1>>\n"
        pos = utf16(prefix)
        key = ("passage", "A", pos, f)
        row = dict(id="q", kind="passage", name="A", pos=pos, original=f, refs=["r"],
                   decision="review", origin="primary", host="exact", candidates=[t], path="test")
        ref = dict(group=STORY, source="mod", id="r", original=f, translation=t, raw=dict(f=f, t=t),
                   pos=pos, name="A", filename="test", index=0)

        def host(start, end):
            return SimpleNamespace(passages={"A": start+f+"\n<</if>>"+end}, widgets=set(), untagged={"A"})

        def run(start, occupied=(), pins=PINS):
            return recover(pins, host(prefix, "end"), host(start, "new"), {key: (t, STORY, 0)},
                           dict(rows=[row], refs=[ref]), [dict(id="r", status="unresolved")], occupied)
        self.assertFalse(run(prefix)[key][1]["whole"])
        self.assertFalse(run(prefix.replace("person1", "person2")))
        self.assertFalse(run(prefix.replace("$x", "$y")))
        self.assertFalse(run(prefix, [key]))
        self.assertFalse(run(prefix, pins=()))
        row["refs"].append("r")
        self.assertFalse(run(prefix))
