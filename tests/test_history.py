"""Review an adjacent revision without replaying earlier approvals."""
import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dol_i18n.cli import main
from dol_i18n.common import hashfile, read_lines, write_lines
from dol_i18n.demo import fixture


class ReviewHistory(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = fixture(self.root)
        self.config = self.root / "history" / "pair.json"
        self.path = self.cfg.new / "game/a/menu.twee"
        self.base = ["--old", self.cfg.old, "--new", self.cfg.new,
                     "--file", "a/menu.twee"]
        self.first = self.cli("sample", *self.base)
        self.form = Path(self.first["pilot_file"]).with_suffix(".jsonl")
        translations = {"FileAction": "打开", "ShopStatus": "营业中", "Save": "保存文件"}
        self.answers = [dict(r, action="approve", translation=translations[r["name"]])
                        for r in read_lines(Path(self.first["folder"])/"review.jsonl")
                        if r["name"] in translations]
        write_lines(self.form, self.answers)
        self.prior_hash = hashfile(self.form)
        (self.cfg.new / "version").write_bytes(b"2.0.1")

    def cli(self, *args, code=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            rc = main(["--json", "-c", str(self.config), *map(str, args)])
        self.assertEqual(rc, code, stream.getvalue()[:600])
        return json.loads(stream.getvalue())["error" if rc else "result"]

    def test_review_is_advisory_and_keeps_distinct_meanings(self):
        current = self.cli("run")
        self.assertNotEqual(current["run"], self.first["run"])
        edited = Path(current["review_file"])
        edited.write_bytes(edited.read_bytes() + b"\r\n")
        before = hashfile(edited)
        result = self.cli("review", "--from-review", self.form)
        suggestions = result["suggestions"]
        self.assertEqual(suggestions["count"], 3)
        items = list(read_lines(Path(suggestions["jsonl"])))
        values = {r["name"]: r["suggestion"] for r in items}
        self.assertEqual((values["FileAction"], values["ShopStatus"]), ("打开", "营业中"))
        for r in items:
            self.assertEqual(r["source_run"], self.first["run"])
            self.assertEqual(r["source_version"], "2.0.0")
            self.assertEqual(r["target_version"], "2.0.1")
            self.assertEqual(r["target_run"], result["run"])
            self.assertNotIn("action", r)
            self.assertEqual(len(r["original_sha256"]), 64)
        self.assertEqual(self.cli("validate", "--review", suggestions["csv"], code=2)["code"],
                         "REVIEW_FIELDS")
        self.assertEqual(self.cli("validate", "--review", suggestions["jsonl"], code=3)["code"],
                         "STALE_REVIEW")
        self.assertEqual(self.cli("validate")["validation"]["selected"], 0)
        self.assertEqual(hashfile(edited), before)
        self.assertEqual(hashfile(self.form), self.prior_hash)

    def test_changes_and_ambiguous_rows_do_not_leak(self):
        data = self.path.read_bytes()
        data = data.replace(b":: FileAction\n", b":: FileAction [other]\n")
        data = data.replace(b":: ShopStatus\n  Open", b":: ShopStatus\n  Open\n  Open")
        data = data.replace(b"Save file", b"Save a copy")
        self.path.write_bytes(data)
        out = self.cli("review", "--from-review", self.form)["suggestions"]
        items = list(read_lines(Path(out["jsonl"])))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "FileAction")
        self.assertTrue(items[0]["context_changed"])
        self.assertEqual(out["excluded"], {"ambiguous": 1, "missing": 1})

    def test_prior_batch_and_evidence_required(self):
        (self.cfg.new/"version").write_bytes(b"2.0.0")
        self.assertEqual(self.cli("review", "--from-review", self.form, code=3)["code"],
                         "SAME_REVIEW_BATCH")
        (self.cfg.new/"version").write_bytes(b"2.0.1")
        source = Path(self.first["folder"])/"rows.jsonl"
        source.write_bytes(source.read_bytes()+b"\n")
        self.assertEqual(self.cli("review", "--from-review", self.form, code=3)["code"], "BAD_CACHE")

    def test_prior_label_cannot_be_suggested_as_a_program_key(self):
        self.path.write_bytes(self.path.read_bytes().replace(
            b":: FileAction\n  Open", b":: FileAction\n<<run choose(\n  Open\n)>>"))
        result = self.cli("review", "--from-review", self.form)["suggestions"]
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["excluded"], {"unsafe": 1})

    def test_prior_macro_context_is_verified(self):
        source = Path(self.first["folder"])/"units.jsonl"
        source.write_bytes(source.read_bytes()+b"\n")
        self.assertEqual(self.cli("review", "--from-review", self.form, code=3)["code"], "BAD_CACHE")

    def test_partial_review_resume_is_explicit(self):
        (self.cfg.new/"version").write_bytes(b"2.0.0")
        status = self.cli("review", "--review", self.form)
        self.assertEqual(status["validation"]["selected"], 3)
        self.assertEqual(status["validation"]["pending"], 25)
        self.assertEqual(self.cli("review")["validation"]["pending"], 28)
        self.assertEqual(hashfile(self.form), self.prior_hash)

    def test_context_preview_and_mixed_batches_are_checked(self):
        for field in ("before_context", "after_context", "issues"):
            with self.subTest(field=field):
                write_lines(self.form, [dict(self.answers[0], **{field: "changed"})])
                self.assertEqual(self.cli("review", "--from-review", self.form,
                                          code=3)["code"], "REVIEW_DRIFT")
        write_lines(self.form, [self.answers[0], dict(self.answers[1], run="a"*64)])
        self.assertEqual(self.cli("review", "--from-review", self.form,
                                  code=3)["code"], "STALE_REVIEW")

    def test_conflicts_are_not_silently_applied(self):
        write_lines(self.form, [dict(self.answers[0], translation="另一种译文")])
        self.config = self.root/"next"/"pair.json"
        self.cli("sample", *self.base, "--mod", self.cfg.mod)
        output = self.cli("review", "--from-review", self.form)
        self.assertEqual(output["suggestions"]["conflicts"], 1)
        self.assertEqual(output["validation"]["selected"], 0)
        self.assertEqual(output["validation"]["pending"], 28)

    def test_cross_workspace_dry_run_and_stale_edits(self):
        prior = self.config.parent/".dol-i18n"
        self.config = self.root/"next"/"other.json"
        self.cli("sample", *self.base)
        elsewhere = self.root / "archived.jsonl"
        write_lines(elsewhere, self.answers)
        self.assertEqual(self.cli("review", "--from-review", elsewhere, code=3)["code"],
                         "HISTORY_MISSING")
        args = ["review", "--from-review", elsewhere, "--from-workspace", prior]
        dry = self.cli(*args, "--dry-run")
        self.assertEqual(dry["suggestions"]["count"], 3)
        self.assertFalse(Path(dry["suggestions"]["csv"]).exists())
        write_lines(elsewhere, [dict(self.answers[0], original="Wrong text")])
        self.assertEqual(self.cli(*args, code=3)["code"], "REVIEW_DRIFT")
        write_lines(elsewhere, [dict(self.answers[0], run="../not-a-batch")])
        self.assertEqual(self.cli(*args, code=3)["code"], "HISTORY_BATCH")
