"""Review an adjacent revision without replaying earlier approvals."""
import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dol_i18n.cli import main
from dol_i18n.common import hashfile, read_lines, write_csv, write_lines
from dol_i18n.demo import fixture
from dol_i18n.review import decisions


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

    def test_changed_rows_include_repeated_additions_but_not_the_whole_unit(self):
        self.path.write_bytes(self.path.read_bytes().replace(
            b":: FileAction\n  Open", b":: FileAction\n  Open\n  Open\n  New choice\n  New choice"))
        view = self.cli("review", "--focus", "changes")["focus"]
        self.assertEqual(view["changes"], {"repeat_new":2, "repeat_growth":2})
        items = list(decisions(Path(view["csv"])))
        self.assertEqual([x["old_count"] for x in items], ["1", "1", "0", "0"])
        self.assertTrue(all(x["new_count"] == "2" and x["name"] == "FileAction"
                            and not x["action"] for x in items))
        self.assertGreater(view["outside_pending"], 0)
        merged = self.cli("review", "--focus", "changes", "--focus", "a/menu.twee")["focus"]
        self.assertEqual(merged["changes"]["related"], view["outside_pending"])
        self.assertEqual(merged["outside_pending"], 0)
        self.assertEqual(sum(merged["changes"].values()), sum(merged["decisions"].values()))

    def test_same_input_draft_reuses_only_proven_decisions(self):
        inputs = ["--old", self.cfg.old, "--new", self.cfg.new, "--mod", self.cfg.mod,
                  "--old-host", self.root/"v1.html", "--new-host", self.root/"v2.html"]
        self.config = self.root/"local"/"pair.json"
        sample = self.cli("sample", *inputs, "--file", "b/menu.twee")
        sheet = Path(sample["review_file"]).with_suffix(".jsonl")
        items = [dict(item, action="approve" if item["name"] == "Cost" else "skip",
                      translation="单价" if item["name"] == "Cost" else "")
                 for item in read_lines(Path(sample["folder"])/"review.jsonl")
                 if item["name"] in ("Cost", "Sum", "AddA")]
        self.assertEqual(len(items), 3)
        write_lines(sheet, items)
        previous = hashfile(sheet)
        self.config = self.root/"all"/"pair.json"
        self.cli("init", *inputs)
        args = ["review", "--focus", "changes"]
        plain = self.cli(*args)["focus"]
        self.assertEqual(plain["changes"], {"added":2, "edited":2, "moved":2})
        reuse = [*args, "--reuse-exact", sheet]
        dry = self.cli(*reuse, "--dry-run")["focus"]
        self.assertNotIn("csv", dry)
        self.assertEqual(dry["reuse"]["prefilled"], {"approve":1,"skip":1})
        result = self.cli(*reuse)
        self.assertEqual(result["validation"]["review_actions"], 0)
        self.assertEqual(result["focus"]["reuse"]["source_review_sha256"], previous)
        draft = Path(result["focus"]["csv"])
        self.assertNotEqual(str(draft), plain["csv"])
        rows = {item["name"]:item for item in decisions(draft)}
        self.assertEqual(rows["Cost"]["translation"], "单价")
        self.assertEqual(rows["Cost"]["action"], "approve")
        self.assertEqual(rows["AddA"]["action"], "skip")
        self.assertEqual(rows["Sum"]["action"], "")  # skip would discard a linked record
        self.assertEqual(result["focus"]["reuse"]["excluded"], {"linked_skip":1})
        self.assertEqual(rows["Cost"]["source_run"], sample["run"])
        self.assertEqual(rows["Cost"]["source_review_sha256"], previous)
        self.assertFalse(rows["Sum"]["source_run"])
        self.assertEqual(self.cli(*args, "--review", draft)["validation"]["review_actions"], 2)
        self.assertEqual(self.cli("validate")["validation"]["review_actions"], 0)
        self.assertEqual(self.cli(*reuse, "--review", draft, code=2)["code"], "HISTORY_INPUT")
        # Same version, same compiled HTML, same occurrence IDs. Changing even
        # the file outside those passages makes the prior scope insufficient.
        src = self.cfg.new / "game/b/menu.twee"
        src.write_bytes(src.read_bytes() + b"\n")
        drift = self.cli(*reuse, "--dry-run")["focus"]["reuse"]
        self.assertFalse(drift["prefilled"])
        self.assertEqual(drift["excluded"], {"evidence":3})
        (self.root/"v2.html").write_bytes((self.root/"v2.html").read_bytes()+b" ")
        self.assertEqual(self.cli(*reuse, code=3)["code"], "HISTORY_INPUT_CHANGED")
        self.assertEqual(hashfile(sheet), previous)

    def test_changes_respect_enclosing_macros_and_require_two_sources(self):
        raw = self.path.read_bytes().replace(
            b":: FileAction\n", b':: FileAction\n<<run configure({\n  items: 0,\n})>>\n')
        self.path.write_bytes(raw)
        view = self.cli("review", "--focus", "changes")["focus"]
        items = list(decisions(Path(view["csv"])))
        self.assertEqual([(r["original"], r["hint"]) for r in items],
                         [('<<run configure({', "check"), ("items: 0,", "check")])
        self.config = self.root/"single.json"
        self.cli("init", "--new", self.cfg.new)
        self.assertEqual(self.cli("review", "--focus", "changes", code=2)["code"], "FOCUS_PAIR")

    def test_label_sheet_preserves_current_destinations_actions_and_unanswered_rows(self):
        links = [
            '<<link [[Next|North]]>><<set $step to 2>><</link>>',
            '<span id="route"><<link [[Next|South]]>><</link>></span><<refresh>>',
            '<<icon>><<link [[Show <<who>>|Info]]>><<pass 10>><</link>>',
            '<<link [[Next|East]]>><</link>>',
            '<<link [[One|A]]>><</link>><<link [[Two|B]]>><</link>>',
            '<<link [[Name]]>><</link>>',
            '<<link [[$dynamic|Help]]>><</link>>',
            'Another choice',
        ]
        self.path.write_bytes(self.path.read_bytes() +
                              ("\n:: Routes\n" + "\n".join(links) + "\n").encode())
        view = self.cli("review", "--focus", "changes")["focus"]
        sheet = Path(view["csv"])
        table = [x for x in decisions(sheet) if x["name"] == "Routes"]
        self.assertEqual([x["link_label"] for x in table],
                         ["Next", "Next", "Show <<who>>", "Next", "", "", "", ""])
        self.assertEqual(view["link_labels"], {"rows":4,"distinct":2})

        def save():
            write_csv(sheet, list(table[0]), [r.values() for r in table])
            return hashfile(sheet)

        for row, label in zip(table, ["继续", "下一步", "显示<<who>>"]):
            row.update(action="label", translation=label)
        table[-1].update(action="approve", translation="另一个选项")
        digest = save()
        cmd = ["review", "--expand-labels", sheet]
        dry = self.cli(*cmd, "--dry-run")
        self.assertNotIn("csv", dry["labels"])
        self.assertEqual(dry["validation"]["review_actions"], 4)
        result = self.cli(*cmd)
        self.assertEqual(result["labels"]["expanded"], 3)
        out = Path(result["labels"]["csv"])
        self.assertNotEqual(out, sheet)
        self.assertEqual(hashfile(sheet), digest)
        rows = list(decisions(out))
        for i in range(3):
            self.assertEqual(rows[i]["action"], "approve")
            self.assertEqual(rows[i]["translation"],
                             links[i].replace(table[i]["link_label"], table[i]["translation"]))
        self.assertEqual(rows[3:], table[3:])
        self.assertEqual(self.cli("validate", "--review", out)["validation"], result["validation"])
        self.assertEqual(self.cli("validate")["validation"]["review_actions"], 0)
        self.assertEqual(self.cli(*cmd)["labels"]["file_status"], "identical")
        out.write_bytes(b"existing work")
        self.assertEqual(self.cli(*cmd, code=3)["code"], "LABEL_EXISTS")
        self.assertEqual(out.read_bytes(), b"existing work")
        for value in ("", "other|North", "X]][[Y", "X\nY", "跳过"):
            table[2]["translation"] = value
            save()
            self.assertEqual(self.cli(*cmd, code=3)["code"], "LABEL_INVALID")
        table[2]["translation"] = "显示<<who>>"
        table[0]["link_label"] = "wrong"
        save()
        self.assertEqual(self.cli(*cmd, code=3)["code"], "LABEL_INVALID")
        table[0]["link_label"] = "Next"
        table[0]["original"] = links[0].replace("North", "South")
        save()
        self.assertEqual(self.cli(*cmd, code=3)["code"], "REVIEW_DRIFT")
        table[0]["original"] = links[0]
        table[-1]["translation"] = "改动 $internal"
        save()
        self.assertEqual(self.cli(*cmd, code=3)["code"], "TRANSLATION_INVALID")
        self.assertEqual(len(list(out.parent.glob("*-labels-*.csv"))), 1)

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
