import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_codes import FIELDS, collect, expand, template
from dol_i18n.common import Problem, write_csv
from dol_i18n.review import apply
from dol_i18n.validation import PassageChecks


class CodeGroups(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sheet = Path(tmp.name)/"trial.csv"
        self.op = "<<set $stage to 2>>"

    def data(self, gap):
        body = self.op + gap + self.op
        rows = [dict(id=str(i), original=self.op, name="Here", path="a.twee", kind="passage",
                     origin="primary", refs=[], candidates=[], issues=[], line=i+1, pos=p,
                     host="exact", decision="review", context="a", body_hash="b", previous="")
                for i, p in enumerate((0, len(self.op+gap)))]
        return rows, PassageChecks([("Here", body)])

    def test_whole_group_held_in_raw_block(self):
        rows, checks = self.data("\n<pre>\n")
        ready, held = collect(rows, checks)
        self.assertFalse(ready)
        self.assertEqual(list(held.values()), [rows])

    def test_group_integrity_and_defer(self):
        rows, checks = self.data("\n")
        ready, held = collect(rows, checks)
        self.assertFalse(held)
        (item, _), = template("one", ready)
        confirm = dict(item, action="NON_TRANSLATABLE")

        def trial(records):
            write_csv(self.sheet, FIELDS, (r.values() for r in records))
            return expand("one", ready, self.sheet)

        for bad in ([], [confirm, confirm], [dict(confirm, count="1")],
                    [dict(confirm, run="other")], [dict(confirm, original="Hello")],
                    [dict(confirm, action="skip")]):
            with self.assertRaises(Problem):
                trial(bad)
        self.assertEqual(trial([item]), [])
        self.assertEqual([r["id"] for r in trial([confirm])], ["0", "1"])
        from dol_i18n.common import write_lines
        path = self.sheet.with_suffix(".jsonl")
        write_lines(path, trial([dict(item, action="DEFER")]))
        apply("one", rows, [], path, checks)
        self.assertTrue(all(r["decision"] == "review" for r in rows))
        rows[1]["context"] = "changed"
        with self.assertRaises(Problem):
            trial([confirm])
