import unittest
from types import SimpleNamespace

from dol_i18n.actor_module import preview_rows
from dol_i18n.common import Problem
from dol_i18n.omission_migration import HIDDEN
from dol_i18n.pack import build
from dol_i18n.widget_display import inventory
from dol_i18n.widget_index import definitions


class ModulePreview(unittest.TestCase):
    def test_new_widget_scope_is_not_automatic(self):
        stub = '<<widget "card-red">>test<</widget>>'
        text = "/* " + stub + " */\n" + stub
        host = SimpleNamespace(widgets={"Test"}, passages={"Test": text})
        self.assertNotIn("Test", inventory(host)[1])
        counts, index = inventory(host, extended=True)
        self.assertEqual(counts, {"card-red": 1})
        self.assertEqual(index["Test"][0]["card-red"][:3], (text.rindex(stub), len(text), stub))
        for bad in ("card-", "card--red", "-red", "card red"):
            self.assertFalse(definitions(stub.replace("card-red", bad))[0])
        self.assertFalse(definitions(stub+stub)[0])
        self.assertFalse(definitions(stub.replace("test", "<<bad><<set _x to 1>>"))[0])

    def test_separate_projection(self):
        row = dict(id="test", kind="passage", name="A", pos=5, original="<<He>> lifts <<his>> hand.",
                   decision="review", translation="", issues=["macro"], candidates=["<<He>>举手。"])
        draft = "<<He>>"+HIDDEN["his"]+"举手。"
        entry = ("A", 5, row["original"], draft)
        output, ids = preview_rows([row], [entry])
        self.assertEqual(ids, ["test"])
        self.assertEqual(output[0]["translation"], draft)
        self.assertEqual(row["translation"], "")
        self.assertEqual(output[0]["decision"], "review")
        for change in (dict(decision="approved"), dict(decision="skipped"), dict(pos=7),
                       dict(issues=["target_collision"]), dict(candidates=["其他"]), dict(translation="已有")):
            with self.assertRaises(Problem):
                preview_rows([dict(row, **change)], [entry])
        with self.assertRaises(Problem):
            preview_rows([row], [entry, entry])
        with self.assertRaises(Problem):
            preview_rows([row], [entry], deferred={"test"})

    def test_no_release_or_sample(self):
        for trial, sample in ((False, None), (True, {"old": []})):
            with self.assertRaises(Problem) as err:
                build(SimpleNamespace(sample=sample), SimpleNamespace(trial=trial, probe=False),
                      {}, {}, preview_module="x")
            self.assertEqual(err.exception.code, "MODULE_TRIAL_ONLY")
