import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from dol_i18n.common import Problem, read_lines, write_lines
from dol_i18n.history import suggest
from dol_i18n.review import apply
from dol_i18n.validation import PassageChecks


class CodeDecisions(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.sheet = self.folder/"source.jsonl"

    def decide(self, f, action, prefix="", **changes):
        row = dict(id="a", kind="passage", name="Here", original=f, pos=len(prefix),
                   path="a.twee", origin="primary", refs=[], candidates=[], previous="",
                   host="exact", issues=[], line=2, decision="review", translation="")
        row.update(changes)
        write_lines(self.sheet, [dict(run="one", id="a", action=action, translation="")])
        apply("one", [row], [], self.sheet, PassageChecks([("Here", prefix+f)]))
        return row

    def test_status_and_invalid_shapes(self):
        f = "<<set $phase to 1>>"
        self.assertEqual(self.decide(f, "DEFER")["decision"], "review")
        self.assertNotIn("code_fingerprint", self.decide(f, "skip"))
        for wrong in ("Open", '<<set _text to "Open">>', '<<run alert("Hello")>>',
                      "<<print $name>>", f+" Text", "<<link [[Open]]>>"):
            with self.assertRaises(Problem):
                self.decide(wrong, "non_translatable")
        for changes in (dict(prefix="Title "), dict(refs=["bound"]), dict(candidates=["标题"]),
                        dict(kind="js"), dict(host="missing"), dict(origin="audit")):
            with self.assertRaises(Problem):
                self.decide(f, "NON_TRANSLATABLE", **changes)

    def test_cross_version_recheck(self):
        f = '<<case "ready">>'
        old = self.decide(f, "non_translatable")
        new = self.decide(f, "defer")
        for r in (old, new):
            r.update(context="same", body_hash="same")
        new["id"] = "b"
        state = dict(sources=dict(new=dict(version="v1")))
        result = dict(run="two", sources=dict(new=dict(version="v2")))

        def generate(rows, body=f):
            with patch("dol_i18n.history._previous", return_value=("one", state, [old], [], "digest")):
                return suggest(SimpleNamespace(output=self.folder), result, rows, self.sheet, None,
                               False, units=[dict(kind="passage", name="Here", body=body)])

        for rows in ([new, new], [dict(new, name="Other")], [dict(new, pos=1)],
                     [dict(new, original='<<case "other">>')], [dict(new, refs=["r"])]):
            self.assertEqual(generate(rows)["code_count"], 0)
        for changes in (dict(context="changed"), dict(body_hash="changed"), dict(context=None)):
            blocked = generate([dict(new, **changes)])
            self.assertEqual(blocked["code_excluded"], {"context_changed": 1})
            self.assertEqual(blocked["code_count"], 0)
        for prefix in ("Moved\n", "<<if $other>>\n", "<pre>\n"):
            moved = dict(new, pos=len(prefix), context="changed", body_hash="changed")
            self.assertEqual(generate([moved], prefix+f)["code_excluded"], {"context_changed": 1})
        result_path = Path(generate([new])["code_draft"])
        self.assertEqual(new["decision"], "review")
        entry, = read_lines(result_path)
        self.assertEqual((entry["run"], entry["id"], entry["action"]), ("two", "b", "non_translatable"))
        write_lines(result_path, [])
        with self.assertRaises(Problem):
            generate([new])
        self.assertFalse(list(read_lines(result_path)))
