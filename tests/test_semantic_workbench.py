import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_workbench import actions, catalog
from dol_i18n.common import Problem, utf16


class Workbench(unittest.TestCase):
    def setUp(self):
        prefix = "🍎\n<<if $ready>>\n"
        self.data = dict(units=[dict(name="Here", body=prefix+"Open\n<</if>>")],
                         rows=[dict(pair="12", id="one", name="Here", original="Open",
                                    actor_draft="打开", candidates=["开启"], pos=utf16(prefix),
                                    issues=["context_changed"], path="demo.twee", line=12)])
        self.payload = catalog("test", self.data)

    def test_context_and_group(self):
        c, = self.payload["cards"]
        self.assertEqual((c["old"], c["draft"]), ("开启", "打开"))
        self.assertEqual(c["parts"][0]["guards"], [["<<if $ready>>"]])
        self.assertIn("changed", c["tags"])
        self.data["rows"][0]["candidates"] = ["旧稿"]
        self.assertNotEqual(self.payload["batch"], catalog("test", self.data)["batch"])

    def test_replay(self):
        self.payload["cards"].append(dict(key="widgets"))
        def log(*events):
            return dict(mode="simulation", batch=self.payload["batch"],
                        events=[dict(keys=keys, action=a) for a, keys in events])
        yes = "approve_group"
        ok = log((yes, ["12"]), ("defer", ["12"]), ("undo", []), (yes, ["widgets"]))
        self.assertEqual(actions(self.payload, ok), {"12": yes, "widgets": yes})
        self.assertEqual(actions(self.payload, log((yes, ["12"]), ("", ["12"]))), {"12": ""})
        for bad in [dict(ok, mode="reviewed"), dict(ok, batch="other"), log(("undo", [])),
                    log((yes, ["12", "widgets"])), log(("skip", ["12"])),
                    log((yes, ["13"])), log((yes, ["12", "12"]))]:
            with self.assertRaises(Problem):
                actions(self.payload, bad)

    def test_edits_and_exceptions(self):
        from semantic_workbench import split_decisions
        from dol_i18n.omission_migration import HIDDEN
        from dol_i18n.actor_module import display_edit, display_tail

        draft = "<<He>>"+HIDDEN["his"]+"先看。<<he>>回去。"
        prefix, tail = display_tail(draft)
        self.assertEqual(tail, "先看。<<he>>回去。")
        edit = draft.replace("回去", "回去工作")
        self.assertTrue(display_edit(draft, edit))
        for bad in (draft.replace("<<his>>", "<<he>>"), draft.replace("他", "甲"),
                    draft.replace("<<he>>", ""), prefix+"<<he>>回去。",
                    draft+"她", draft+"$x", draft+"[[前往]]", draft+"\n", draft+"\0"):
            self.assertFalse(display_edit(draft, bad))

        row = dict(self.data["rows"][0], actor_draft=draft)
        rows = [row, dict(row, id="two", pos=120)]
        card = dict(key="12", prefix=prefix, draft=draft, parts=[dict(uid=r["id"]) for r in rows])
        payload = dict(batch="test", cards=[card])
        def trial(*steps):
            return actions(payload, dict(mode="simulation", batch="test", events=list(steps)))
        approve = dict(keys=["12"], action="approve_group")
        override = dict(keys=["12"], uid="one", action="confirm", value=edit)
        hold = dict(override, uid="two", action="hold", value=draft)
        self.assertEqual(trial(override, hold, approve)["@two"]["action"], "hold")
        log = trial(override, hold, approve, dict(hold, action="inherit"))
        sheet, overrides = split_decisions("test", rows, log)
        self.assertEqual(sheet[0][-1], "defer")
        self.assertEqual(overrides["one"]["value"], edit)
        self.assertEqual(overrides["two"]["value"], draft)
        self.assertEqual(trial(override, dict(override, action="edit"))["@one"]["action"], "edit")
        self.assertEqual(trial(override, dict(override, action="inherit"), dict(action="undo", keys=[])), trial(override))
        for corrupt in [dict(override, keys=["other"]), dict(override, uid="x"),
                        dict(override, value=draft+"<<run bad()>>")]:
            with self.assertRaises(Problem):
                trial(corrupt)
