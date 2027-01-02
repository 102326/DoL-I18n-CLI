import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_display import card, project
from semantic_workbench import actions
from dol_i18n.actor_module import display_edit
from dol_i18n.common import Problem
from dol_i18n.omission_migration import HIDDEN


class DisplayTest(unittest.TestCase):
    def test_structural_rebinding(self):
        c = card("random", '<<print either("A","B", "C")>>', '<<print either("甲", "乙", "丙")>>')
        self.assertEqual(project(c, ["甲", "乙", "第三"]), '<<print either("甲","乙", "第三")>>')
        for fields in (["乙", "甲", "丙"], ["甲"], ["甲", "乙", "<<run x()>>"]):
            with self.assertRaises(Problem):
                project(c, fields)
        for kind, source, bad in (
            ("story", "Go <<run x()>>", "走"),
            ("random", '<<print either("A","B")>>', '<<print either("甲")>>'),
            ("option", '<<option "A" "a">>', '<<option "甲" "b">>'),
            ("option", '<<option "A">>', '<<option "甲">>'),
            ("link", '<<link [[Go|Home]]>><</link>>', '<<link [[走|Away]]>><</link>>'),
            ("variable", 'Page $page now.', '第$page2页。'),
            ("variable", 'Page $page <<run x()>>', '第$page页。'),
        ):
            with self.assertRaises(Problem):
                card(kind, source, bad)

    def test_variable_edges(self):
        c = card("variable", "The $food.", "点了$food。")
        self.assertEqual(project(c, ["选择了", "。"]), "选择了$food。")
        for a in [["", "。"], ["选择了", ""], ["选择了", "$bad"]]:
            with self.assertRaises(Problem):
                project(c, a)
        with self.assertRaises(Problem):
            card("variable", "The $food.", "$food。")

    def test_gender_and_drift(self):
        c = card("story", "Wait.", "等待。")
        prefix = "<<He>>"+HIDDEN["his"]
        for text in ["其他工作。", "其他人继续。"]:
            self.assertEqual(project(c, [text]), text)
            self.assertTrue(display_edit(prefix+"工作。", prefix+text))
        for text in ["他继续。", "尤其他。", "其他她。", "其她人。", "$state", "", "走。\\n继续。"]:
            with self.assertRaises(Problem):
                project(c, [text])
            self.assertFalse(display_edit(prefix+"工作。", prefix+text))

    def test_import_uses_bound_fields(self):
        c = card("variable", "Page $page now.", "第$page页。")
        c.update(key="k", parts=[dict(uid="u")])
        payload = dict(cards=[c], batch="a")
        def decide(fields):
            e = dict(keys=["k"], action="confirm", uid="u", value=json.dumps(fields))
            return actions(payload, dict(mode="simulation", batch="a", events=[e]), project=project)
        self.assertIn("@u", decide(["请翻到第", "页。"]))
        for fields in (["翻页。"], ["第$other", "页。"], {"0":"页"}, ["第", ""]):
            with self.assertRaises(Problem):
                decide(fields)
