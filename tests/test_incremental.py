"""Two paths share the strict baseline and never merge review decisions."""
import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

from dol_i18n.cli import main
from dol_i18n.common import hashfile, read_json, write_json, STORY, OUTPUT
from dol_i18n.demo import fixture
from dol_i18n.incremental import introductions, portable


class Incremental(unittest.TestCase):
    def test_nested_is_not_a_direct_call(self):
        self.assertEqual(introductions('<<print "<<He>>">> <<he>> <<He>>'), 1)

    def test_portable_rejects_whole_affected_target(self):
        def row(name, f, t, pos=0):
            return dict(pN=name, fileName="a.twee", f=f, t=t, pos=pos)
        base = row("a", "OK", "好")
        extras = [row("a", "Hi", "你好", 3), row("a", "<<He>>", "<<he>>", 6),
                  row("b", "Test", "测试"), row("c", "Open", "打开")]
        strict = {"typeB": {STORY: [base], OUTPUT: []}}
        trial = {"typeB": {STORY: [base]+extras, OUTPUT: [{"test": True}]}}
        candidates = {("passage", r["pN"], r["pos"], r["f"]):
                      {"flags": ["link_target"] if r["pN"] == "c" else []} for r in extras}
        got, _ = portable(strict, trial, candidates, candidates.keys())
        self.assertEqual(got["typeB"], {STORY: [base, extras[2]], OUTPUT: []})

    def test_command_and_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            config = root/"dol-i18n.json"
            write_json(config, dict(read_json(config), old_host="v1.html", new_host="v2.html"))

            def call(*flags):
                out = io.StringIO()
                with redirect_stdout(out):
                    main(["build", "-c", str(config), "--json", *flags])
                return json.loads(out.getvalue())

            self.assertEqual(call("--incremental", "--probe")["error"]["code"], "INCREMENTAL_INPUT")
            self.assertEqual(call()["error"]["code"], "REVIEW_REQUIRED")
            first = call("--incremental")
            self.assertTrue(first["ok"], str(first)[:350])
            result = first["result"]
            inc = result["incremental"]
            self.assertFalse(inc["approved"])
            self.assertEqual(inc["strict"], hashfile(Path(result["build"]["artifacts"][0]["path"])))
            self.assertEqual(inc["sha256"], hashfile(Path(inc["package"])))
            q = Path(inc["queue"])
            with q.open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), sum(inc["counts"].values()))
            self.assertEqual(call("--incremental")["result"]["incremental"], inc)
            q.write_text("changed", encoding="utf8")
            self.assertEqual(call("--incremental")["error"]["code"], "INCREMENTAL_CHANGED")
            self.assertEqual(q.read_text(encoding="utf8"), "changed")
            self.assertEqual(call()["error"]["code"], "REVIEW_REQUIRED")
