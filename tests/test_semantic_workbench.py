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
