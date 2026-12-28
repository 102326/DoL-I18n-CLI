"""All files created here are neutral. Off-scope decoys must never enter analysis."""
import contextlib
import html
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from dol_i18n.cli import main
from dol_i18n.common import OUTPUT, STORY, hashfile, read_json, read_lines, write_json, write_lines
from dol_i18n.demo import fixture
from dol_i18n.dictionary import inspect_mod


class Sampling(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "中性 sample"
        self.cfg = fixture(self.root)
        self.config = self.root / "scoped" / "pair.json"
        self.input = ["--old", self.cfg.old, "--new", self.cfg.new, "--mod", self.cfg.mod]
        self.files = ["--file", "a/menu.twee"]
        self.hosts = []
        for version, folder in [("old", self.cfg.old), ("new", self.cfg.new)]:
            host = folder / "host.html"
            blocks = (folder / "game/a/menu.twee").read_text(encoding="utf-8").split(":: ")[1:]
            parts = []
            for block in blocks:
                name, body = block.split("\n", 1)
                parts.append(f'<tw-passagedata name="{name}">{html.escape(body)}</tw-passagedata>')
            host.write_text("<tw-storydata>" + "".join(parts) +
                            '<tw-passagedata name="Outside">Not sampled</tw-passagedata>'
                            "</tw-storydata>", encoding="utf-8")
            self.hosts.extend(["--" + version + "-host", host])

    def cli(self, *args, code=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            status = main(["--json", "-c", str(self.config), *map(str, args)])
        self.assertEqual(status, code, stream.getvalue()[:900])
        data = json.loads(stream.getvalue())
        return data["error" if code else "result"]

    def test_does_not_scan_unselected_and_saves_scope(self):
        decoy = self.cfg.new / "game/b/menu.twee"
        decoy.write_bytes(b"\x80")
        with patch("dol_i18n.sources.path_entries", side_effect=AssertionError("walked input")):
            res = self.cli("sample", *self.input, *self.files)
            decoy.write_bytes(b"\x81")
            self.assertTrue(self.cli("run")["cached"])
        self.assertEqual(read_json(self.config)["sample"]["old"], ["a/menu.twee"])
        summary = res["summary"]
        self.assertEqual(summary["primary"], {"old": 30, "new": 28})
        self.assertEqual(summary["sample"]["excluded_refs"], 20)
        self.assertEqual(summary["reference_count"], 30)
        self.assertFalse(list(read_lines(Path(res["folder"])/"retired.jsonl")))
        self.assertEqual(len(list(read_lines(Path(res["folder"])/"unpaired.jsonl"))), 2)
        self.assertFalse(any(r["id"].startswith("ref-") for r in read_lines(
            Path(res["folder"])/"review.jsonl")))
        unmapped = next(r for r in read_lines(Path(res["folder"])/"refs.jsonl")
                        if r.get("sample_unmapped"))
        retire = self.root/"retire.jsonl"
        write_lines(retire, [dict(id=unmapped["id"], run=res["run"], action="retire")])
        self.assertEqual(self.cli("validate", "--review", retire, code=3)["code"], "SAMPLE_RETIRE")
        self.assertEqual(summary["decisions"], {"review": 28})
        self.assertEqual(summary["review_reasons"]["sample_target_unverified"], 28)
        self.assertEqual(self.cli("doctor")["refs"], 30)
        self.assertNotIn("Old sign", (Path(res["folder"]) / "refs.jsonl").read_text("utf-8"))
        self.assertEqual(self.cli("build", code=3)["code"], "SAMPLE_TRIAL_ONLY")
        self.assertEqual(self.cli("prepare", code=3)["code"], "SAMPLE_HOST_REQUIRED")

    def test_approved_subset_always_trial_and_preserves_base(self):
        digest = hashfile(self.cfg.mod)
        res = self.cli("prepare", *self.input, *self.files, *self.hosts)
        self.assertEqual(res["summary"]["decisions"], {"auto": 28})
        self.assertNotIn("HOST_ONLY", res["summary"]["warnings"])
        self.assertEqual(res["build"]["stats"]["selected"], 28)
        self.assertEqual(self.cli("verify", "--prepared")["package"]["entries"], 28)
        package = res["build"]["artifacts"][0]["path"]
        _, payload = inspect_mod(package)
        words = {r["pN"]:r["t"] for r in payload["typeB"][STORY]}
        self.assertEqual((words["ShopStatus"], words["FileAction"]), ("营业中", "打开"))
        self.assertNotIn("Desk", words)
        self.assertEqual(hashfile(self.cfg.mod), digest)
        self.assertEqual(self.cli("run", "--build", code=3)["code"], "SAMPLE_TRIAL_ONLY")
        self.assertEqual(self.cli("doctor")["sources"]["old"]["files"], 1)

    def test_invalid_scope_never_falls_back_to_full(self):
        for flags in ([], ["--old-file", "a/menu.twee"], ["--file","../a/menu.twee"],
                      ["--file","*.twee"], ["--file","not-found.twee"],
                      self.files + ["--file","A/menu.twee"]):
            with self.subTest(flags=flags):
                self.cli("sample", *self.input, *flags, code=2)
                self.assertFalse(self.config.exists())
        self.cli("sample", *self.input, *self.files, "--dry-run")
        self.assertFalse(self.config.exists())
        self.assertFalse((self.config.parent/".dol-i18n").exists())
        self.cli("sample", *self.input, *self.files)
        for invalid in (None, {}, {"old": [], "new": ["a/menu.twee"]}, True):
            write_json(self.config, dict(read_json(self.config), sample=invalid))
            self.assertEqual(self.cli("run", code=2)["code"], "SAMPLE_SCOPE")

    def test_zip_reads_only_selected_members_and_version(self):
        sources = []
        for v, folder in [("old", self.cfg.old), ("new", self.cfg.new)]:
            archive = folder / "code.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.write(folder / "version", "export/version")
                z.write(folder / "game/a/menu.twee", "export/game/a/menu.twee")
                z.writestr("export/game/decoy.twee", b"\x80")
            sources.extend(["--"+v, archive])
        read = zipfile.ZipFile.read
        def check(z, name, *a, **kw):
            self.assertNotIn("decoy", str(name))
            return read(z, name, *a, **kw)
        with patch.object(zipfile.ZipFile, "read", check):
            res = self.cli("sample", *sources, *self.files)
        self.assertEqual(res["sources"]["old"]["version"], "1.0.0")
        self.assertEqual(res["summary"]["targets"], 28)

    def test_sample_identity_and_overrides(self):
        first = self.cli("sample", *self.input, *self.files)
        self.assertEqual(self.cli("sample", "--file", "b/menu.twee", code=2)["code"], "CONFIG_CONFLICT")
        self.assertEqual(self.cli("sample")["run"], first["run"])
        cfg = read_json(self.config)
        cfg["sample"]["new"] = ["b/menu.twee"]
        write_json(self.config, cfg)
        second = self.cli("run")
        self.assertNotEqual(first["run"], second["run"])
        self.assertEqual(self.cli("validate", "--review", first["review_file"], code=3)["code"],
                         "STALE_REVIEW")

    def test_capture_move_and_unknown_old_host(self):
        res = self.cli("sample", *self.input, "--old-file", "a/menu.twee",
                       "--new-file", "b/menu.twee")
        self.assertEqual(res["summary"]["changes"]["moved"], 2)
        self.config = self.root/"another" / "config.json"
        res = self.cli("sample", *self.input, *self.files, *self.hosts[2:])
        self.assertEqual(res["summary"]["decisions"], {"review": 28})
        self.assertEqual(res["summary"]["review_reasons"]["sample_old_unverified"], 28)
        row = next(read_lines(Path(res["folder"]) / "review.jsonl"))
        write_lines(Path(res["pilot_file"]).with_suffix(".jsonl"), [dict(row, action="accept")])
        output = self.cli("prepare", "--review", Path(res["pilot_file"]).with_suffix(".jsonl"))
        self.assertEqual(output["build"]["stats"]["selected"], 1)

    def test_dictionary_tree_zip_and_snapshot_skip_outside(self):
        tree = self.root / "csv"
        tree.mkdir()
        (tree/"a").mkdir()
        (tree/"b").mkdir()
        (tree/"a/menu.csv").write_bytes("k,Open,打开\n".encode())
        (tree/"b/menu.csv").write_bytes(b"\x80")
        snap = self.root / "snapshot"
        write_json(snap/"a/menu.json", [
            dict(key="k", filepath="a/menu.twee", passage="FileAction", original="Open", pos=2)])
        (snap/"wrong.json").write_bytes(b"{")
        archive = self.root / "export.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for side in ("a", "b"):
                z.write(tree/side/"menu.csv", f"utf8/{side}/menu.csv")
        with patch("dol_i18n.sources.path_entries", side_effect=AssertionError("walked input")):
            for i, source in enumerate((tree, archive)):
                self.config = self.root / str(i) / "project.json"
                res = self.cli("sample", *self.input, *self.files, *self.hosts,
                               "--dictionary", source, "--snapshot", snap)
                self.assertEqual(res["summary"]["legacy_sources"]["dictionary"], {"retained": 1})
                self.assertEqual(res["summary"]["decisions"], {"auto": 28})

    def test_one_visible_basename_is_not_global_proof(self):
        script = 'node.textContent = "Open";'
        for folder in (self.cfg.old, self.cfg.new):
            for side in ("a", "b"):
                (folder/"game"/side/"menu.js").write_text(script, encoding="utf-8")
        opts = self.input + ["--file", "a/menu.js"]
        res = self.cli("sample", *opts)
        self.assertIn("sample_target_unverified", res["summary"]["review_reasons"])
        host = self.hosts[-1]
        with host.open("a", encoding="utf-8") as f:
            f.write('<tw-storydata><script>/* twine-user-script #1: "a/menu.js" */' +
                    script + '/* twine-user-script #2: "b/menu.js" */' +
                    script + '</script></tw-storydata>')
        self.config = self.root / "collision" / "pair.json"
        res = self.cli("sample", *opts, *self.hosts[2:])
        self.assertEqual(res["summary"]["warnings"]["HOST_SCRIPT_COLLISION"], 1)
        item = next(read_lines(Path(res["folder"]) / "review.jsonl"))
        form = self.root/"manual.jsonl"
        write_lines(form, [dict(item, action="approve", translation=script.replace("Open", "打开"))])
        self.assertEqual(self.cli("prepare", "--review", form, code=3)["code"], "TARGET_UNSAFE")

    def test_no_unselected_target_leak_from_host_or_unmapped_mod(self):
        for folder in (self.cfg.old, self.cfg.new):
            (folder/"game/a/desk.twee").write_text(":: Sheet\nNew item\n", encoding="utf-8")
        res = self.cli("sample", *self.input, "--file", "a/desk.twee", *self.hosts)
        self.assertEqual(res["summary"]["sample"]["excluded_refs"], 50)
        self.assertEqual(res["summary"]["reference_count"], 0)
        self.assertEqual(res["summary"]["history"], {})
        for name in ("ledger", "refs"):
            self.assertFalse(list(read_lines(Path(res["folder"]) / (name+".jsonl"))))
        text = (Path(res["folder"]) / "review.csv").read_text("utf-8-sig")
        self.assertNotIn("营业中", text)
        self.assertNotIn("ref-", text)

    def test_sample_symlink_rejected(self):
        link = self.cfg.new / "game/a/linked.twee"
        try:
            link.symlink_to(self.cfg.old / "game/a/menu.twee")
        except OSError:
            self.skipTest("Symlink creation unavailable")
        res = self.cli("sample", *self.input, "--old-file", "a/menu.twee",
                       "--new-file", "a/linked.twee", code=2)
        self.assertEqual(res["code"], "LINK_INPUT")

    def test_wrong_typeb_filename_is_not_an_acceptable_candidate(self):
        file = self.root/"foreign.json"
        write_json(file, {"typeB": {
            STORY: [dict(pN="ShopStatus", fileName=name, f="Open", t="wrong", pos=2)
                    for name in ("other.twee", "b/menu.twee")],
            OUTPUT: []}})
        res = self.cli("sample", *self.input, *self.files, *self.hosts, "--dictionary", file)
        self.assertEqual(res["summary"]["sample"]["excluded_refs"], 22)
        row = next(r for r in read_lines(Path(res["folder"])/"rows.jsonl") if r["name"]=="ShopStatus")
        self.assertEqual(row["candidates"], ["营业中"])
        self.assertNotIn("wrong", (Path(res["folder"])/"refs.jsonl").read_text("utf-8"))

    def test_zip_does_not_guess_an_unmarked_subdirectory(self):
        archive = self.root/"folder.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("nested/menu.twee", ":: Desk\nHi\n")
        error = self.cli("sample", "--old", self.cfg.old, "--new", archive,
                         "--old-file", "a/menu.twee", "--new-file", "menu.twee", code=2)
        self.assertEqual(error["code"], "SAMPLE_ROOT")

    def test_field_notes_are_not_clobbered_on_resume(self):
        result = self.cli("prepare", *self.input, *self.files, *self.hosts)
        path = Path(result["prepared"]["notes"])
        self.assertIn(result["build"]["dictionary_sha256"], path.read_text("utf-8-sig"))
        path.write_bytes(b"My observations")
        again = self.cli("prepare")
        self.assertTrue(again["cached"])
        self.assertEqual(path, Path(again["prepared"]["notes"]))
        self.assertEqual(path.read_bytes(), b"My observations")

    def test_selected_js_checks_compiler_marker_path_even_when_text_matches(self):
        script = 'node.textContent = "Open";'
        for folder in (self.cfg.old, self.cfg.new):
            (folder/"game/a/menu.js").write_text(script, encoding="utf-8")
        file = self.root/"labels.json"
        write_json(file, {"typeB": {STORY: [], OUTPUT: [dict(
            js=True, fileName="menu.js", f=script, t=script.replace("Open", "打开"), pos=0)]}})
        options = self.input + ["--file", "a/menu.js", "--dictionary", file] + self.hosts
        for marker, reason in (("b/menu.js", "host_mismatch"),
                               ("menu.js", "sample_script_path_unverified"),
                               (r"game\\a\\menu.js", ""),
                               (r"game\\b\\menu.js", "host_mismatch"),
                               ("game/a/menu.js", "")):
            with self.subTest(marker=marker):
                for host in self.hosts[1::2]:
                    host.write_text('<tw-storydata><script>/* twine-user-script #1: "' +
                                    marker + '" */' + script +
                                    '</script><tw-passagedata name="X">X</tw-passagedata>'
                                    '</tw-storydata>', encoding="utf-8")
                res = self.cli("sample", *options)
                if reason:
                    self.assertIn(reason, res["summary"]["review_reasons"])
                    self.assertEqual(res["summary"]["decisions"], {"review": 1})
                else:
                    self.assertEqual(res["summary"]["decisions"], {"auto": 1})
