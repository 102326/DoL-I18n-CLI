import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_groups import HEADER, panel, annotate, RUN, RISK, hashfile, write_csv, write_json, read_lines


class GroupTest(unittest.TestCase):
    def test_split(self):
        a = dict(category="old_repair", errors=["macro"], flags=[], reference="same")
        self.assertEqual(panel([a, a]), "compare")
        for delta in (dict(category="old_conflict"), dict(reference="different"), dict(errors=["html"]),
                      dict(flags=["indexed_actor"]), dict(draft="different")):
            self.assertEqual(panel([a, dict(a, **delta)]), "split")

    def test_notes_are_not_decisions(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            r = ["1", "2", "split", "actor", "Test", "示例", "", ""]
            write_csv(p/"groups.csv", HEADER, [r])
            write_csv(p/"locations.csv", ["pair", "id", "category", "flags"],
                      [["1", "a", "old_repair", "[]"], ["1", "b", "old_conflict", "[]"]])
            write_json(p/"desk.json", dict(run=RUN, risk=RISK,
                       files={n: hashfile(p/n) for n in ("groups.csv", "locations.csv")}))
            edits, result = p/"edits.csv", p/"notes.jsonl"
            for bad in ([], [r, r], [r[:-2]+["approve", ""]], [r[:5]+["changed", "", ""]]):
                write_csv(edits, HEADER, bad)
                with self.assertRaises(ValueError):
                    annotate(p, edits, result)
                self.assertFalse(result.exists())
            write_csv(edits, HEADER, [r[:-2]+["reference", "check actor"]])
            annotate(p, edits, result)
            rows = list(read_lines(result))
            self.assertEqual([x["location"] for x in rows], ["a", "b"])
            self.assertTrue(all(x["pending"] and "decision" not in x for x in rows))
            self.assertEqual(rows[1]["category"], "old_conflict")
