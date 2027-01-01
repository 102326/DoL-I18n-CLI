from types import SimpleNamespace
import unittest

from dol_i18n.actor_migration import PINS
from dol_i18n.common import STORY, utf16

from dol_i18n.mixed_migration import recover, trace
from dol_i18n.omission_migration import HIDDEN, apply, normalized, plan


class OmissionTests(unittest.TestCase):
    def test_preserve_call_and_unknown_output(self):
        for name, lead, end, noun in [
            ("his", " takes ", " hat.", "其中一个的"),
            ("he", " says ", " agrees.", "其中一个"),
        ]:
            f = "<<He>>"+lead+"<<"+name+">>"+end
            t = "<<He>>"+("拿起帽子。" if name == "his" else "说同意。")
            mode, actual = apply(f, t, f, 0)
            self.assertEqual(name, mode)
            self.assertEqual(trace(f), trace(normalized(actual)))
            self.assertEqual(actual.replace(HIDDEN[name], ""), t)
            self.assertIn('"'+noun+'"].includes(_text_output)>>_text_output', actual)
            self.assertEqual(actual.count("<<"+name+">>"), 1)
            self.assertIsNone(apply(f, t, "prefix"+f, 6))
            self.assertIsNone(apply(f, t, f+"<<person2>>", 0))

    def test_ownership_and_state(self):
        f = "<<He>> takes <<his>> hat."
        t = "<<He>>拿起帽子。"
        for lead in (" tells you about ", " says. ", " <<person2>> ", " <<set _x to 1>> ",
                     " takes <<his>> coat and ", " ?name "):
            self.assertIsNone(plan(f.replace(" takes ", lead), t))
        for other in ("拿起帽子。", "<<He>>拿起他的帽子。", "<<He>>拿起你的帽子。", "<<He>>拿起$hat。"):
            self.assertIsNone(plan(f, other))
        self.assertIsNone(plan("<<He>> leaves.", "走了。"))
        self.assertIsNone(plan("<<his>> hat.", "帽子。"))

    def test_held_is_not_installed(self):
        f, t = "<<He>> raises <<his>> hand.", "<<He>>举起手。"
        prefix = "🌿<<if $x>>\n<<person1>>\n"
        pos = utf16(prefix)
        key = ("passage", "A", pos, f)
        row = dict(id="q", kind="passage", name="A", pos=pos, original=f, refs=["r"],
                   decision="review", origin="primary", host="exact", candidates=[t], path="test")
        ref = dict(group=STORY, source="mod", id="r", original=f, translation=t, raw=dict(f=f, t=t),
                   pos=pos, name="A", filename="test", index=0)

        def host(start, end):
            return SimpleNamespace(passages={"A": start+f+"\n<</if>>"+end}, widgets=set(), untagged={"A"})

        def run(start=prefix, occupied=(), pins=PINS):
            result = {}
            mixed = recover(pins, host(prefix, "end"), host(start, "new"), {key: (t, STORY, 0)},
                            dict(rows=[row], refs=[ref]), [dict(id="r", status="unresolved")],
                            occupied, omissions=result, reserved={key})
            self.assertFalse(mixed)
            return result

        self.assertEqual(run()[key][0]["t"].replace(HIDDEN["his"], ""), t)
        self.assertFalse(run(occupied={key}))
        self.assertFalse(run(prefix.replace("person1", "person2")))
        self.assertFalse(run(pins=()))
        row["refs"].append("r")
        self.assertFalse(run())
