import unittest

from dol_i18n.actor_migration import PINS, TARGET, actor_rows, adapt, tables
from dol_i18n.common import Problem


class SharedActorTests(unittest.TestCase):
    def test_gate_closed_on_other_host_or_existing_target(self):
        for pins, existing in [(("other", *PINS[1:]), set()),
                               (PINS, {("passage", TARGET, 5, "text")})]:
            self.assertEqual(actor_rows(pins, None, None, {}, {}, [], existing), {})

    def test_dictionaries_are_data_only(self):
        def source(value):
            return {("passage", "Widgets variablesStatic", 0, "source"): (
                '<<set setup.NPCTypeList_cn_name to "bee,蜜蜂">>'
                '<<set setup.NPCTitleList_cn_name to "doctor,医生">>'
                f'<<set setup.NPCNameList_cn_name to "{value}">>', "group", 1)}
        maps = tables(source("Test,测试"))
        self.assertEqual(maps["Name"], {"Test": "测试"})
        for bad in ("Test,中文|Test,冲突", "Test,<<run f()>>", "Test,", "Test,中文$index"):
            with self.assertRaises(Problem):
                tables(source(bad))
        with self.assertRaises(Problem):
            tables({})
        expr = "$npc[$npcrow.indexOf($index)]"
        out = adapt("He", f"<<set _text_output to {expr}>>",
                    "<<set _text_output to setup.NPC_CN_NAME(...)>>", maps)
        self.assertIn("测试", out)
        self.assertNotIn("setup.", out)
        self.assertIn("|| "+expr, out)

    def test_keep_selection_and_avoid_wrong_actor(self):
        original = '<<set _text_output to "them">>'
        text = '<<set _text_output to (V.NPCList[0].gender ? "他们" : "它们")>>'
        self.assertEqual(adapt("him", original, text, {}), '<<set _text_output to "他们">>')
        self.assertEqual(adapt("his", original, '<<set _text_output to "">>', {}),
                         '<<set _text_output to "其中一个的">>')
        with self.assertRaises(Problem):
            adapt("person", original, "<<set _text_output to setup.other()>>", {})
