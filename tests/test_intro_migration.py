import unittest

from tools.intro_migration import HE, HIDDEN, INTRO, variants


class IntroTests(unittest.TestCase):
    def test_case(self):
        self.assertEqual(variants("<<He>> nods.", "<<he>>点头。")[:2], ("<<He>>点头。", ["case"]))

    def test_missing_first_has_separate_english_branch(self):
        text, _, _ = variants("<<He>> stops.", "停了。")
        self.assertEqual(text, INTRO + "<<He>> stops.<<else>>" + HIDDEN + "停了。<</if>>")

    def test_after_introduction(self):
        result, _, _ = variants("<<He>> nods. <<He>> stops.", "<<He>>点头。停了。")
        self.assertNotIn(INTRO, result)
        self.assertEqual(result.count(HIDDEN), 1)

    def test_no_crossing(self):
        for src, dst in [
            ("<<He>><<person3>>", "<<person3>><<He>>"),
            ("<<if $a>><<He>><</if>>", "<<if $b>>停下<</if>>"),
            ("<<He>> $npc", "停下"),
            ("<<He>> _text_output", "停下")]:
            self.assertIsNone(variants(src, dst)[0])
        result, _, _ = variants("<<He>><<person3>><<He>> stops.", "<<He>><<person3>>停下。")
        self.assertIn("<<person3>>" + INTRO, result)
