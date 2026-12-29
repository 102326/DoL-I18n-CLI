"""Neutral prepared pairs, observations and restarts. Never read a user's project."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from dol_i18n.cli import main
from dol_i18n.common import Problem, hashfile, read_json, write_json
from dol_i18n.demo import fixture
from dol_i18n.observe import observe


class PreparedPair(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"中性 project"
        self.cfg = fixture(self.root)
        self.config = self.root/"dol-i18n.json"
        self.ready = self.cli("prepare")
        self.normal, self.probe = (Path(a["path"]) for a in self.ready["build"]["artifacts"])
        self.pointer = self.cfg.output/"prepared.json"
        self.receipt = self.probe.parent/"build.json"

    def cli(self, *args, code=0):
        out = io.StringIO()
        with redirect_stdout(out):
            result = main(["--json", "-c", str(self.config), *map(str, args)])
        self.assertEqual(result, code, out.getvalue()[:600])
        reply = json.loads(out.getvalue())
        return reply["error" if code else "result"]

    def files(self):
        return {p.relative_to(self.cfg.output): hashfile(p)
                for p in self.cfg.output.rglob("*") if p.is_file()}

    def test_no_implicit_reanalysis_or_workspace_switch_when_inputs_drift(self):
        before = self.files()
        source = self.cfg.new/"game/a/menu.twee"
        source.write_bytes(source.read_bytes()+b"\n")
        with patch("dol_i18n.pipeline.extract", side_effect=AssertionError("unexpected extraction")):
            for extra in ([], ["--dry-run"], ["--no-cache"]):
                result = self.cli("verify", "--prepared", *extra, code=4)
                self.assertEqual(result["code"], "STALE_PREPARED")
        self.assertEqual(self.files(), before)

    def test_normal_archive_must_be_the_prepared_partner(self):
        self.normal.rename(self.normal.with_suffix(".displaced"))
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "PREPARED_RECEIPT")
        shutil.copyfile(self.probe, self.normal)
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "PREPARED_RECEIPT")
        # Explicit verification of just the diagnostic ZIP remains possible.
        self.assertEqual(self.cli("verify", "--package", self.probe)["package"]["receipt"], "trial")

    def test_pair_consistency_and_identity_go_beyond_the_manifest_checksum(self):
        receipt = read_json(self.receipt)
        pointer = read_json(self.pointer)
        for patch_fields in [dict(dictionary_sha256="f"*64), dict(probe=True),
                             dict(mod_version="old"), dict(entries=1), dict(game_dep="=9.0")]:
            changed = [dict(receipt["artifacts"][0], **patch_fields), receipt["artifacts"][1]]
            write_json(self.receipt, dict(receipt, artifacts=changed))
            write_json(self.pointer, dict(pointer, receipt_sha256=hashfile(self.receipt)))
            with self.subTest(change=patch_fields):
                self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "PREPARED_RECEIPT")

    def test_pair_replay_is_read_only_and_no_cache_is_explicit(self):
        pilot = Path(self.ready["pilot_file"])
        pilot.write_text("my edits", encoding="utf8")
        before = self.files()
        for extra in ([], ["--no-cache"], ["--dry-run"]):
            result = self.cli("verify", "--prepared", *extra)
            self.assertEqual(result["cached"], "--no-cache" not in extra)
            self.assertEqual(result["ordinary"]["sha256"], hashfile(self.normal))
            self.assertEqual(result["ordinary"]["dictionary_sha256"], result["package"]["dictionary_sha256"])
            self.assertEqual(result["package"]["replay"], "exact")
            self.assertNotIn("runtime", result)
            self.assertEqual(self.files(), before)

    def test_pair_uses_explicit_roles_and_checks_actual_zip_content(self):
        receipt = read_json(self.receipt)
        pointer = read_json(self.pointer)
        receipt["artifacts"].reverse()
        write_json(self.receipt, receipt)
        write_json(self.pointer, dict(pointer, receipt_sha256=hashfile(self.receipt)))
        self.assertEqual(self.cli("verify", "--prepared")["ordinary"]["sha256"], hashfile(self.normal))
        shutil.copyfile(self.probe, self.normal)
        receipt["artifacts"][1]["sha256"] = hashfile(self.normal)
        write_json(self.receipt, receipt)
        write_json(self.pointer, dict(pointer, receipt_sha256=hashfile(self.receipt)))
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "PREPARED_RECEIPT")

    def test_resealed_archive_cannot_hide_duplicate_members_or_a_changed_dictionary(self):
        receipt, pointer = read_json(self.receipt), read_json(self.pointer)
        with zipfile.ZipFile(self.normal) as package:
            files = {name: package.read(name) for name in package.namelist()}
        for issue, status in (("MOD_ROOT", 2), ("ZIP_DUPLICATE", 2), ("PREPARED_RECEIPT", 4)):
            with self.subTest(issue=issue):
                with zipfile.ZipFile(self.normal, "w") as package:
                    for name, raw in files.items():
                        if name == "i18n.json":
                            if issue == "MOD_ROOT":
                                continue
                            if issue == "PREPARED_RECEIPT":
                                raw += b" "
                        package.writestr(name, raw)
                    if issue == "ZIP_DUPLICATE":
                        with self.assertWarns(UserWarning):
                            package.writestr("i18n.json", files["i18n.json"])
                receipt["artifacts"][0]["sha256"] = hashfile(self.normal)
                write_json(self.receipt, receipt)
                write_json(self.pointer, dict(pointer, receipt_sha256=hashfile(self.receipt)))
                self.assertEqual(self.cli("verify", "--prepared", code=status)["code"], issue)

    def test_missing_manifest_requires_explicit_recalculation(self):
        (Path(self.ready["folder"])/"manifest.json").unlink()
        before = self.files()
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "PREPARED_ANALYSIS")
        self.assertFalse(self.cli("verify", "--prepared", "--no-cache")["cached"])
        self.assertEqual(self.files(), before)

    def test_custom_mod_version_drift_is_visible_even_with_identical_sources(self):
        write_json(self.config, dict(read_json(self.config), mod_version="v2.0.0-other"))
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "STALE_PREPARED")

    def reports(self):
        package = self.ready["build"]["artifacts"][1]
        targets = read_json(self.receipt.parent/"targets.json")
        evidence = [dict(target=k, **{x: v[x] for x in ("count", "signature", "before", "after")})
                    for k, v in targets.items()]
        paths = []
        for stamp, mode in ((10, "miss"), (20, "hit")):
            item = dict(schema="dol-i18n/probe-2", cache=mode, startedAt=stamp-5, capturedAt=stamp,
                        version=package["mod_version"], dictionary=package["dictionary_sha256"],
                        phase="replaced", game="2.0.0", gameSource="Version", runs=1,
                        groups=len(targets), calls=len(targets), targets=evidence,
                        order=[dict(name="ModI18N", version=package["mod_version"], comment="private")],
                        loader="1.2", source="Local", protocol="file:", errors=[], dependencies=True)
            path = self.root/f"dol-i18n-{item['dictionary'][:12]}-{stamp}-{mode}.json"
            write_json(path, item)
            paths.append(path)
        return paths

    def test_only_genuine_numbers_and_consistent_metadata_count_as_evidence(self):
        path, _ = self.reports()
        package = self.ready["build"]["artifacts"][1]
        obj = read_json(path)
        first = next(t for t in obj["targets"] if t["count"] == 1)
        obj.update(groups=1, calls=1, targets=[first])
        targets = {first["target"]: dict(first, name="demo", kind="passage")}
        write_json(path, obj)
        self.assertTrue(observe(path, package, targets)["passed"])
        for edit in (dict(runs=True), dict(groups=True), dict(calls=False), dict(calls=0),
                     dict(targets=[dict(first, count=True)]), dict(targets=[dict(first, count=1.0)]),
                     dict(startedAt=True), dict(startedAt=-1), dict(capturedAt=4),
                     dict(cache="cached"), dict(gameSource=""), dict(game=""),
                     dict(protocol=7), dict(source="  "), dict(loader=" ")):
            with self.subTest(key=next(iter(edit))):
                write_json(path, dict(obj, **edit))
                try:
                    self.assertFalse(observe(path, package, targets)["passed"])
                except Problem as error:
                    self.assertEqual(error.code, "PROBE_SCHEMA")

    def test_automatic_selection_binds_download_name_but_manual_pair_can_be_renamed(self):
        cold, hot = self.reports()
        for tag in ("21-hit", "20-miss"):
            bad = hot.with_name(hot.name.replace("20-hit", tag))
            hot.rename(bad)
            self.assertEqual(self.cli("verify", "--prepared", "--captures", self.root,
                                      code=4)["code"], "CAPTURE_NAME")
            self.assertTrue(self.cli("verify", "--prepared", "--pair", cold, bad)["runtime"]["passed"])
            bad.rename(hot)
        shutil.copyfile(cold, cold.with_name(cold.stem+" (1).json"))
        self.assertEqual(self.cli("verify", "--prepared", "--captures", self.root,
                                  code=4)["code"], "CAPTURE_COUNT")

    def test_joint_receipt_binds_both_inputs_and_separates_manual_outcomes(self):
        cold, hot = self.reports()
        args = ["verify", "--prepared", "--pair", cold, hot]
        before = self.files()
        self.assertNotIn("record", self.cli(*args, "--dry-run")["runtime"])
        self.assertEqual(self.files(), before)
        runtime = self.cli(*args)["runtime"]
        receipt = Path(runtime["record"])
        joint = read_json(receipt)
        self.assertEqual(joint["run"], self.ready["run"])
        self.assertEqual(joint["ordinary_sha256"], hashfile(self.normal))
        self.assertEqual(joint["probe_sha256"], hashfile(self.probe))
        self.assertEqual([x["sha256"] for x in joint["captures"]], [hashfile(cold), hashfile(hot)])
        self.assertEqual(joint["entries"], {"exact": 44})
        self.assertEqual(joint["cache"], ["miss", "hit"])
        self.assertTrue(joint["passed"] and joint["checked_cache"])
        for item in joint["captures"]:
            self.assertEqual(read_json(receipt.parent/item["record"])["observation"]["sha256"], item["sha256"])
        self.assertEqual(joint["manual"], {"interaction": "unverified", "rollback": "unverified"})
        for capture in runtime["observations"]:
            self.assertEqual(set(capture["selection"][0]), {"name", "version"})
        self.assertEqual(self.cli(*args)["runtime"]["record"], str(receipt))
        failure = self.cli("verify", "--prepared", "--pair", hot, cold, code=4)
        other = read_json(Path(failure["details"]["record"]))
        self.assertFalse(other["passed"])
        self.assertEqual(other["failure"], "CACHE_SEQUENCE")
        self.assertEqual(other["cache"], ["hit", "miss"])
        self.assertEqual(read_json(receipt), joint)

    def test_two_good_reports_can_fail_together_and_leave_a_reason(self):
        cold, hot = self.reports()
        write_json(hot, dict(read_json(hot), loader="2.0", source="IndexDB"))
        args = ["verify", "--prepared", "--pair", cold, hot]
        before = self.files()
        self.assertNotIn("record", self.cli(*args, "--dry-run", code=4)["details"])
        self.assertEqual(self.files(), before)
        failure = self.cli(*args, code=4)
        self.assertEqual(failure["code"], "MOD_ORDER_CHANGED")
        joint = read_json(Path(failure["details"]["record"]))
        self.assertEqual(joint["changed"], ["loader", "source"])
        self.assertTrue(all(x["passed"] for x in joint["captures"]))
        self.assertFalse(joint["passed"])
        separate = self.cli("verify", "--prepared", "--runtime", cold, "--runtime", hot)["runtime"]
        self.assertFalse(separate["same_environment"] or separate["checked_cache"])
        write_json(cold, dict(read_json(cold), dependencies=False))
        bad = self.cli(*args, code=4)
        self.assertEqual(bad["code"], "RUNTIME_MISMATCH")
        self.assertEqual(bad["details"]["errors"], ["dependency_failed"])
        failed = read_json(Path(bad["details"]["record"]))
        self.assertEqual([x["passed"] for x in failed["captures"]], [False, True])
        self.assertFalse(failed["checked_cache"])

    def test_incomplete_download_and_bad_sequence_do_not_turn_into_a_passing_pair(self):
        cold, hot = self.reports()
        before = self.files()
        args = ["verify", "--prepared", "--pair", cold, hot]
        content = read_json(hot)
        hot.write_bytes(b'{"schema":')
        self.assertEqual(self.cli(*args, code=2)["code"], "BAD_JSON")
        write_json(hot, {k: v for k, v in content.items() if k != "startedAt"})
        self.assertEqual(self.cli(*args, code=4)["code"], "PROBE_SCHEMA")
        self.assertEqual(self.files(), before)
        write_json(hot, dict(content, startedAt=9))
        failure = self.cli(*args, code=4)
        self.assertEqual(failure["code"], "CACHE_TIMING")
        self.assertEqual(read_json(Path(failure["details"]["record"]))["failure"], "CACHE_TIMING")
        write_json(hot, content)
        self.assertTrue(self.cli(*args)["runtime"]["passed"])
