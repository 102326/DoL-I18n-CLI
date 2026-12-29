"""End-to-end tests on private temporary neutral inputs."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

from dol_i18n.common import OUTPUT, STORY, hashfile, read_json, read_lines, write_json, write_lines
from dol_i18n.demo import fixture
from dol_i18n.dictionary import inspect_mod
from dol_i18n.pack import PROBE

ROOT = Path(__file__).resolve().parents[1]


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/"中文 blank"
        self.root.mkdir()

    def cli(self, *args, code=0, entry=ROOT):
        p = subprocess.run([sys.executable, "-B", str(entry), "--json", *map(str,args)], cwd=self.root,
                           capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(p.returncode, code, p.stdout[:500]+p.stderr[:800])
        reply = json.loads(p.stdout)
        self.assertEqual(reply["ok"], code==0)
        self.assertEqual(reply["schema"], "dol-i18n/1")
        return reply["result" if code==0 else "error"]

    def test_demo_build_verify(self):
        res = self.cli("demo")
        self.assertEqual(res["exact"],50)
        self.assertEqual(res["summary"]["changes"],dict(same=44,added=2,moved=2,edited=2))
        self.assertEqual(res["build"]["stats"]["history"],dict(retained=46, replaced=2, retired=2))
        package, diag = res["build"]["artifacts"]
        self.assertFalse(package["probe"])
        self.assertTrue(diag["probe"])
        self.assertEqual(package["dictionary_sha256"],diag["dictionary_sha256"])
        self.assertEqual(package["game_dep"],"=2.0.0")
        with zipfile.ZipFile(package["path"]) as z:
            self.assertNotIn(PROBE,z.namelist())
            words = {r["pN"]:r["t"] for r in json.loads(z.read("i18n.json"))["typeB"][STORY]}
            self.assertEqual((words["ShopStatus"],words["FileAction"]),("营业中","打开"))
        p = self.cli("verify","--package",package["path"],"-c",res["config"])
        self.assertEqual(p["package"]["entries"],50)
        another = self.cli("build","--review",res["approved"],"-c",res["config"])
        self.assertEqual(another["build"]["artifacts"][0]["sha256"], package["sha256"])
        self.assertEqual(self.cli("verify","--standalone","--package",package["path"])["replay"],"structure_only")

    def test_review_focus_is_a_view_of_the_same_run(self):
        cfg = fixture(self.root)
        self.cli("review", "--focus", "b/menu.twee:7-3", code=2)
        self.cli("review", "--focus", "../b/menu.twee", code=2)
        scope = ("review", "--focus", r"b\menu.twee", "--focus", "b/menu.twee:1-60")
        preview = self.cli(*scope, "--dry-run")
        self.assertFalse(cfg.output.exists())
        self.assertNotIn("csv", preview["focus"])
        res = self.cli(*scope)
        view = res["focus"]
        self.assertEqual(res["run"], preview["run"])
        self.assertEqual(view["decisions"], dict(auto=16, review=6))
        self.assertEqual(view["hints"], dict(text=6))
        self.assertEqual(view["outside_pending"], 0)
        self.assertEqual(view["file_status"], "created")
        sheet = Path(view["csv"])
        with sheet.open(encoding="utf-8-sig", newline="") as f:
            form = list(csv.DictReader(f))
        self.assertEqual(len(form), 6)
        self.assertEqual(len(set(item["id"] for item in form)), 6)
        self.assertTrue(all(item["run"] == res["run"] and item["path"] == "b/menu.twee"
                            and not item["action"] and not item["translation"] for item in form))
        self.assertFalse(any(item["id"].startswith("ref-") for item in form))
        row = next(item for item in form if item["name"] == "AddA")
        line = row["line"]
        one = ("review", "--focus", f"b/menu.twee:{line}")
        sub = self.cli(*one)["focus"]
        self.assertEqual((sub["decisions"], sub["outside_pending"]), (dict(review=1), 5))
        self.assertNotEqual(sub["csv"], str(sheet))
        row.update(action="approve", translation="单车停放处")
        with sheet.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(row))
            writer.writeheader()
            writer.writerows(form)
        changed = hashfile(sheet)
        again = self.cli("review", "--focus", "b/menu.twee")
        self.assertEqual(again["focus"]["file_status"], "preserved")
        self.assertEqual(hashfile(sheet), changed)
        self.assertEqual(again["validation"]["review_actions"], 0)
        after = self.cli(*one, "--review", sheet)
        self.assertEqual(after["focus"]["decisions"], dict(approved=1))
        self.assertEqual(after["validation"]["pending"], 5)
        self.assertNotIn("csv", after["focus"])
        self.assertEqual(self.cli("prepare", "--review", sheet)["build"]["stats"]["selected"], 45)
        self.assertEqual(self.cli(*scope, "--focus", "b/menu.twee:999", code=2)["code"], "FOCUS_EMPTY")
        self.assertNotIn("csv", self.cli("review", "--focus", "a/menu.twee")["focus"])

    def test_focus_hints_do_not_authorize_or_hide_code(self):
        from dol_i18n.focus import focus, selector
        from dol_i18n.review import decisions

        snippets = [
            ('<<set _mode to $index>>', [], "logic"),
            ('<<set _caption to "Visible title">>', ["候选"], "mixed"),
            ('<<set _route to "menu">>', [], "check"),
            ('<<run showDialog("Warning")>>', [], "check"),
            ('<<case "ok">>Confirm', [], "mixed"),
            ('<<button "Show">>', [], "mixed"),
            ('=SUM(2,3)', [], "check"),
        ]
        rows = [dict(id=str(i), path="menu.twee", name="Menu", line=i+1, decision="review",
                     kind="js" if text.startswith("=") else "passage", original=text, previous="",
                     candidates=choices, issues=["macro"] if choices else ["untranslated"])
                for i, (text, choices, _) in enumerate(snippets)]
        (self.root/"review").mkdir()
        view = focus(self.root, "a"*64, rows, [selector("menu.twee")], export=True)
        sheet = list(decisions(Path(view["csv"])))
        self.assertEqual([r["hint"] for r in sheet], [hint for _, _, hint in snippets])
        self.assertEqual(sheet[-1]["original"], "'=SUM(2,3)")
        self.assertTrue(all(not r["action"] and not r["translation"] for r in sheet))
        self.assertTrue(all(r["decision"] == "review" for r in rows))

    def test_strict_and_trial(self):
        cfg=fixture(self.root)
        source=hashfile(cfg.mod)
        self.assertEqual(self.cli("doctor")["refs"],50)
        err=self.cli("build",code=3)
        self.assertEqual(err["code"],"REVIEW_REQUIRED")
        self.assertFalse((cfg.output/"packages").exists())
        test=self.cli("run","--build","--trial","--probe")
        self.assertEqual(test["build"]["stats"]["selected"],44)
        self.assertEqual(test["build"]["stats"]["unexplained"],6)
        self.assertEqual(hashfile(cfg.mod),source)
        self.assertEqual(len(list(read_lines(Path(test["build"]["directory"])/"omitted.jsonl"))),6)
        self.assertEqual(self.cli("validate")["validation"]["pending"],6)

    def test_resume_does_not_clobber_user_and_rejects_stale(self):
        cfg=fixture(self.root)
        first=self.cli("compare")
        form=Path(first["review_file"])
        form.write_bytes(form.read_bytes()+b"\r\n")
        digest=hashfile(form)
        self.assertTrue(self.cli("audit","--resume")["cached"])
        self.assertFalse(self.cli("extract","--no-cache")["cached"])
        self.assertEqual(hashfile(form),digest)
        source=cfg.new/"game/a/menu.twee"
        source.write_bytes(source.read_bytes()+b"\n")
        self.assertEqual(self.cli("validate","--review",form,code=3)["code"],"STALE_REVIEW")
        self.assertNotEqual(self.cli("run")["run"],first["run"])

    def test_dry_run_and_bad_cache(self):
        cfg=fixture(self.root)
        res=self.cli("build","--dry-run","--trial")
        self.assertFalse(res["persisted"])
        self.assertFalse(cfg.output.exists())
        res=self.cli("run")
        (Path(res["folder"])/"rows.jsonl").write_bytes(b"{}\n")
        self.assertEqual(self.cli("run",code=3)["code"],"BAD_CACHE")
        self.assertFalse(self.cli("run","--no-cache")["cached"])
        self.assertTrue(self.cli("run")["cached"])

    def test_no_old_data(self):
        cfg=fixture(self.root)
        project=self.root/"new.json"
        self.cli("init","-c",project,"--new",cfg.new,"--mod",cfg.mod)
        self.assertEqual(self.cli("init","-c",project,code=2)["code"],"EXISTS")
        res=self.cli("run","-c",project)
        self.assertEqual(res["summary"]["decisions"],{"review":50})
        self.assertIn("NO_OLD_SOURCE",res["summary"]["warnings"])
        self.assertEqual(self.cli("build","--trial","-c",project,code=3)["code"],"EMPTY_OUTPUT")

    def test_manual_csv_approval(self):
        fixture(self.root)
        review=Path(self.cli("compare")["review_file"])
        with review.open(encoding="utf-8-sig",newline="") as f:
            data=list(csv.reader(f))
        for row in data[1:]:
            if row[1].startswith("ref-"):
                row[2]="retire"
            else:
                row[2],row[3]="approve","测试"
        with review.open("w",encoding="utf-8-sig",newline="") as f:
            csv.writer(f).writerows(data)
        self.assertEqual(self.cli("build","--review",review)["build"]["stats"]["selected"],50)
        data[1][7]="wrong"
        with review.open("w",encoding="utf-8-sig",newline="") as f:
            csv.writer(f).writerows(data)
        self.assertEqual(self.cli("validate","--review",review,code=3)["code"],"REVIEW_DRIFT")

    def test_bad_review_and_changed_shell(self):
        res=self.cli("demo")
        approved=Path(res["approved"])
        entries=list(read_lines(approved))
        write_lines(approved,entries+entries[:1])
        self.assertEqual(self.cli("validate","-c",res["config"],"--review",approved,code=3)["code"],
                         "DUPLICATE_REVIEW")
        write_lines(approved,[dict(entries[0],action="approve",translation="bad $extra")])
        self.assertEqual(self.cli("validate","-c",res["config"],"--review",approved,code=3)["code"],
                         "TRANSLATION_INVALID")
        package=res["build"]["artifacts"][0]["path"]
        with zipfile.ZipFile(package,"a") as z:
            z.writestr("extra.js","not allowed")
        self.assertEqual(self.cli("verify","-c",res["config"],"--package",package,code=4)["code"],"SHELL_MEMBERS")

    def test_version_fence(self):
        cfg=fixture(self.root)
        self.assertEqual(self.cli("doctor","--new-version","1.0.0",code=2)["code"],"VERSION_MISMATCH")
        (cfg.old/"version").write_bytes(b"0.9.9")
        self.assertEqual(self.cli("compare")["summary"]["decisions"],{"review":50})

    def test_agent_errors(self):
        self.assertEqual(self.cli("run","--new","not-here",code=2)["code"],"MISSING_INPUT")
        self.assertEqual(self.cli("verify",code=2)["code"],"ARGUMENT")
        self.assertEqual(self.cli("run","--probe",code=2)["code"],"BUILD_FLAG")

    @unittest.skipUnless(shutil.which("node"),"Node required for JS probe")
    def test_live_probe_contract(self):
        res=self.cli("demo")
        probe=Path(res["build"]["artifacts"][1]["path"])
        with zipfile.ZipFile(probe) as z:
            script=z.read(PROBE).decode()
        boot,payload=inspect_mod(probe)
        units=list(read_lines(Path(res["folder"])/"units.jsonl"))
        for mode in ("cold","hot","skip","drift","stale","throw","unsupported","duplicate","swapped","version-gate",
                     "bad-dependency","no-checker"):
            with self.subTest(mode=mode):
                request=dict(probe=script,dictionary=payload,units=units,version=boot["version"],
                             game="9.1.0" if mode == "version-gate" else "2.0.0",mode=mode)
                data=subprocess.check_output(["node",str(ROOT/"tests/probe.cjs")],
                                             input=json.dumps(request).encode())
                self.assertNotIn("Open",data.decode())
                target=self.root/"browser.json"
                target.write_bytes(data)
                success=mode in ("cold","hot")
                out=self.cli("verify","-c",res["config"],"--package",probe,"--runtime",target,
                             code=0 if success else 4)
                if success:
                    self.assertEqual(out["runtime"]["entries"],{"exact":50})
                    self.assertEqual(out["runtime"]["cache"],"hit" if mode=="hot" else "miss")
                else:
                    self.assertEqual(out["code"],"RUNTIME_MISMATCH")
                    if mode == "bad-dependency":
                        self.assertEqual(out["details"]["entries"], {"exact": 50})
                        self.assertIn("dependency_failed", out["details"]["errors"])
                    if mode == "no-checker":
                        self.assertIn("dependency_unverified", out["details"]["errors"])
                    if mode == "version-gate":
                        self.assertIn("game_version", out["details"]["errors"])
                        self.assertEqual(out["details"]["game"], "9.1.0")
                        self.assertEqual(out["details"]["expected_game"], "=2.0.0")
                        self.assertNotIn("version", out["details"]["errors"])


    def test_accept_one_candidate_and_skip(self):
        fixture(self.root)
        res=self.cli("run")
        path=Path(res["pilot_file"])
        with path.open(encoding="utf-8-sig",newline="") as stream:
            items=list(csv.DictReader(stream))
        self.assertEqual(len(items),6)
        self.assertIn("before_context",items[0])
        one=next(r for r in items if r["name"]=="MoveA")
        one["action"]="accept"
        other=next(r for r in items if r["name"]=="MoveB")
        other["action"]="skip"
        self.assertEqual(one["translation"],"")
        write_lines(path.with_suffix(".jsonl"),[one,other])
        out=self.cli("build","--trial","--review",path.with_suffix(".jsonl"))
        self.assertEqual(out["build"]["stats"]["selected"],45)
        self.assertEqual(out["build"]["stats"]["history"]["retired"],1)
        one=dict(next(r for r in items if r["name"]=="AddA"),action="accept")
        write_lines(path.with_suffix(".jsonl"),[one])
        self.assertEqual(self.cli("validate","--review",path.with_suffix(".jsonl"),code=3)["code"],
                         "CANDIDATE_COUNT")

    def test_receipt_catches_missing_word(self):
        result=self.cli("demo")
        out=Path(result["build"]["artifacts"][0]["path"])
        self.assertEqual(self.cli("verify","--package",out,"-c",result["config"])["package"]["receipt"],"merged")
        with zipfile.ZipFile(out) as z:
            data={name:z.read(name) for name in z.namelist()}
        payload=json.loads(data["i18n.json"])
        payload["typeB"][STORY].pop()
        data["i18n.json"]=json.dumps(payload).encode()
        with zipfile.ZipFile(out,"w") as z:
            for name,body in data.items():
                z.writestr(name,body)
        self.assertEqual(self.cli("verify","--package",out,"-c",result["config"],code=4)["code"],
                         "BUILD_HASH")

    def test_filter_broken_secondary_dictionary(self):
        cfg=fixture(self.root)
        source=self.root/"dol-i18n.json"
        write_json(source,dict(read_json(source),dictionary="missing"))
        self.assertEqual(self.cli("doctor",code=2)["code"],"MISSING_INPUT")
        self.assertEqual(self.cli("compare","--no-dictionary")["summary"]["decisions"]["auto"],44)
        self.assertEqual(self.cli("audit","--sources-only")["summary"]["reference_count"],0)

    def test_interrupted_write_restores_analysis(self):
        fixture(self.root)
        res=self.cli("run")
        folder=Path(res["folder"])
        (folder/"manifest.json").unlink()
        (folder/"rows.jsonl").write_bytes(b"partial")
        self.assertFalse(self.cli("run","--resume")["cached"])
        self.assertEqual(len(list(read_lines(folder/"rows.jsonl"))),50)


    def test_empty_review_is_not_an_approval(self):
        fixture(self.root)
        sample = self.cli("run")["pilot_file"]
        stats = self.cli("validate","--review",sample)["validation"]
        self.assertEqual(stats["review_actions"],0)
        self.assertEqual(self.cli("build","--review",sample,"--trial",code=3)["code"],
                         "NO_REVIEW_ACTION")

    def test_prepare_project_and_verify_pinned_trial(self):
        src = fixture(self.root / "素材")
        cfg = self.root / "项目" / "pair.json"
        args = ("prepare", "-c", cfg, "--old", src.old, "--new", src.new, "--mod", src.mod)
        self.assertFalse(self.cli(*args, "--dry-run")["persisted"])
        self.assertFalse(cfg.exists())
        first = self.cli(*args)
        check = first["prepared"]
        self.assertEqual(check["profile"], "trial")
        self.assertEqual(first["build"]["stats"]["selected"], 44)
        self.assertTrue(cfg.exists())
        before = cfg.read_bytes()
        self.assertEqual(self.cli("doctor", "-c", cfg)["refs"], 50)
        self.assertTrue(self.cli(*args)["cached"])
        self.assertEqual(self.cli("prepare", "-c", cfg, "--old", src.new, code=2)["code"],
                         "CONFIG_CONFLICT")
        self.assertEqual(cfg.read_bytes(), before)
        self.assertTrue(Path(check["checklist"]).is_file())
        with Path(check["spot_check"]).open(encoding="utf-8-sig",newline="") as f:
            picks = list(csv.DictReader(f))
        self.assertEqual({x["translation"] for x in picks if x["original"] == "Open"},
                         {"打开", "营业中"})
        self.assertLessEqual(len(picks), 12)
        observed = self.cli("verify", "-c", cfg, "--prepared")
        self.assertTrue(observed["package"]["probe"])
        self.assertEqual(observed["package"]["receipt"], "trial")
        path = Path(observed["package"]["path"])
        (path.parent/"build.json").unlink()
        self.assertEqual(self.cli("verify", "-c", cfg, "--prepared", code=4)["code"],
                         "PREPARED_RECEIPT")
        self.cli("prepare", "-c", cfg)
        (src.new / "game/a/menu.twee").write_text(":: Different\\nChanged\\n", encoding="utf-8")
        self.assertEqual(self.cli("verify", "-c", cfg, "--prepared", code=4)["code"],
                         "STALE_PREPARED")

    def test_prepare_pilot_recovery_and_failure(self):
        cfg = fixture(self.root)
        res = self.cli("prepare")
        pilot = Path(res["pilot_file"])
        self.assertEqual(self.cli("prepare", "--pilot", code=3)["code"], "NO_REVIEW_ACTION")
        self.assertEqual(self.cli("verify", "--prepared", code=4)["code"], "NO_PREPARED")
        with pilot.open(encoding="utf-8-sig", newline="") as f:
            items = list(csv.DictReader(f))
        next(row for row in items if row["name"] == "MoveA")["action"] = "accept"
        with pilot.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(items[0]))
            writer.writeheader()
            writer.writerows(items)
        next_run = self.cli("prepare", "--pilot")
        self.assertEqual(next_run["build"]["stats"]["selected"],45)
        self.assertEqual(self.cli("verify", "--prepared")["package"]["entries"],45)
        self.assertEqual(self.cli("verify", "--prepared", "--standalone", code=2)["code"],
                         "RUNTIME_PROJECT")
        self.assertEqual(self.cli("verify", "--prepared", "--pair", "a", "b", "--runtime", "c",
                                  code=2)["code"], "ARGUMENT")
        self.assertEqual(self.cli("prepare", "--pilot", "--review", pilot,code=2)["code"], "ARGUMENT")
        self.assertEqual(self.cli("prepare", "--pilot", "--dry-run")["build"]["stats"]["selected"],45)

    def test_prepare_blocked_leaves_review_without_empty_archive(self):
        src = fixture(self.root / "src")
        (src.old / "version").write_bytes(b"0.4.0")
        err = self.cli("prepare", "--old", src.old, "--new", src.new, "--mod",src.mod,code=3)
        self.assertEqual(err["code"], "EMPTY_OUTPUT")
        self.assertTrue(Path(err["details"]["pilot_file"]).exists())
        self.assertTrue((self.root/"dol-i18n.json").exists())
        self.assertFalse((self.root/".dol-i18n"/"packages").exists())
        self.assertEqual(self.cli("verify", "--prepared",code=4)["code"], "NO_PREPARED")
        self.assertEqual(self.cli("prepare","--pilot",code=3)["code"],"NO_REVIEW_ACTION")

    def test_prepare_first_typo_leaves_no_config(self):
        src = fixture(self.root / "src")
        err = self.cli("prepare","--old","missing", "--new",src.new,"--mod",src.mod,code=2)
        self.assertEqual(err["code"],"MISSING_INPUT")
        self.assertFalse((self.root/"dol-i18n.json").exists())
        err = self.cli("prepare","--old",src.new, "--new",src.new,"--mod",src.mod,code=2)
        self.assertEqual(err["code"],"SAME_SOURCE")
        self.assertFalse((self.root/"dol-i18n.json").exists())

    @unittest.skipUnless(shutil.which("node"), "Node required for JS probe")
    def test_sample_rehearsal_with_isolated_captures(self):
        cfg = fixture(self.root / "inputs")
        config = self.root/"sample"/"pair.json"
        prepared = self.cli("prepare", "-c", config, "--old", cfg.old, "--new", cfg.new,
                            "--old-host", cfg.old.parent/"v1.html", "--new-host", cfg.new.parent/"v2.html",
                            "--mod", cfg.mod, "--file", "a/menu.twee")
        probe = Path(prepared["build"]["artifacts"][1]["path"])
        boot, payload = inspect_mod(probe)
        self.assertIn("-sample-", boot["version"])
        self.assertEqual(len(payload["typeB"][STORY]), 28)
        with zipfile.ZipFile(probe) as z:
            script = z.read(PROBE).decode()
        captures = self.root / "download"
        for mode in ("cold", "hot"):
            request = dict(probe=script, dictionary=payload, mode=mode, version=boot["version"],
                           units=list(read_lines(Path(prepared["folder"])/"units.jsonl")), game="2.0.0")
            capture = json.loads(subprocess.check_output(["node", str(ROOT/"tests/probe.cjs")],
                                                         input=json.dumps(request).encode()))
            filename = f"dol-i18n-{capture['dictionary'][:12]}-{capture['capturedAt']}-{capture['cache']}.json"
            write_json(captures/filename, capture)
        args = ["verify", "-c", config, "--prepared", "--captures", captures]
        checked = self.cli(*args)
        self.assertEqual(checked["runtime"]["entries"], {"exact": 28})
        self.assertEqual(checked["runtime"]["cache"], ["miss", "hit"])
        outside = cfg.new / "game/b/menu.twee"
        outside.write_bytes(b"\x80")
        self.assertEqual(self.cli(*args)["run"], prepared["run"])
        selected = cfg.new / "game/a/menu.twee"
        selected.write_bytes(selected.read_bytes()+b"\n")
        self.assertEqual(self.cli(*args, code=4)["code"], "STALE_PREPARED")

    @unittest.skipUnless(shutil.which("node"), "Node required for JS probe")
    def test_game_version_evidence_at_export(self):
        fixture(self.root)
        result = self.cli("prepare")
        probe = Path(result["build"]["artifacts"][1]["path"])
        boot, payload = inspect_mod(probe)
        with zipfile.ZipFile(probe) as z:
            script = z.read(PROBE).decode()
        request = dict(probe=script, dictionary=payload, version=boot["version"],
                       units=list(read_lines(Path(result["folder"])/"units.jsonl")))

        def capture(mode, **versions):
            data = subprocess.check_output(["node", str(ROOT/"tests/probe.cjs")],
                                           input=json.dumps(dict(request, mode=mode, **versions)).encode())
            path = self.root / (mode + ".json")
            path.write_bytes(data)
            return path

        cold = capture("cold", startConfig="v2.0.0")
        hot = capture("hot", startConfig="2.0.0")
        args = ["verify", "--prepared", "--pair", cold, hot]
        pair = self.cli(*args)["runtime"]
        self.assertEqual([o["game_source"] for o in pair["observations"]], ["StartConfig.version"]*2)
        self.assertEqual(pair["observations"][0]["game"], "2.0.0")
        capture("hot")
        self.assertEqual(self.cli(*args, code=4)["code"], "GAME_UNOBSERVED")
        capture("hot", game="2.0.0")
        self.assertEqual(self.cli(*args, code=4)["code"], "MOD_ORDER_CHANGED")

        for passage, config, error in [
            ("2.0.0", "2.0.0", None),
            ("2.0.0", "2.0.0-beta", "game_version_conflict"),
            ("2.0.0", "2.0.0 extra text", "game_version_invalid"),
            ("", "2.0.0.1", "game_version"),
            ("", "2.0.0-preview", "game_version"),
        ]:
            with self.subTest(passage=passage, config=config):
                path = capture("cold", game=passage, startConfig=config)
                result = self.cli("verify", "--prepared", "--runtime", path, code=4 if error else 0)
                if error:
                    details = result["details"]
                    self.assertIn(error, details["probe_errors"] + details["errors"])
                else:
                    self.assertEqual(result["runtime"]["game_source"], "Version+StartConfig.version")

    @unittest.skipUnless(shutil.which("node"), "Node required for JS probe")
    def test_prepared_observations_require_order_and_matching_package(self):
        fixture(self.root)
        result = self.cli("prepare")
        probe = Path(result["build"]["artifacts"][1]["path"])
        boot, payload = inspect_mod(probe)
        with zipfile.ZipFile(probe) as z:
            script = z.read(PROBE).decode()
        files = []
        for mode in ("cold", "hot"):
            request = dict(probe=script, dictionary=payload, mode=mode, version=boot["version"],
                           units=list(read_lines(Path(result["folder"])/"units.jsonl")), game="2.0.0")
            output = subprocess.check_output(["node", str(ROOT/"tests/probe.cjs")],
                                             input=json.dumps(request).encode())
            path = self.root / (mode + ".json")
            path.write_bytes(output)
            files.append(path)
        paired = self.cli("verify", "--prepared", "--pair", *files)
        self.assertEqual(paired["runtime"]["entries"], {"exact": 44})
        self.assertEqual(paired["runtime"]["cache"], ["miss", "hit"])
        self.assertEqual(paired["runtime"]["observations"][0]["loader"], "2.101.1")
        self.assertEqual(paired["runtime"]["observations"][0]["source"], "Local")
        captures = self.root / "downloads"
        captures.mkdir()
        (captures / "unrelated.json").write_bytes(b"not valid JSON")
        (captures / "dol-i18n-aaaaaaaaaaaa-123-miss.json").write_bytes(b"unrelated")
        (captures / "subfolder").mkdir()
        for file in files:
            value = read_json(file)
            prefix = "dol-i18n-" + value["dictionary"][:12]
            filename = f"{prefix}-{value['capturedAt']}-{value['cache']}.json"
            write_json(captures / filename, value)
            write_json(captures / "subfolder" / filename, value)
        inferred = self.cli("verify", "--prepared", "--captures", captures)
        self.assertEqual(inferred["runtime"]["cache"], ["miss", "hit"])
        extra = captures / (prefix + "-9999999999999-hit.json")
        write_json(extra, value)
        self.assertEqual(self.cli("verify", "--prepared", "--captures", captures, code=4)["code"],
                         "CAPTURE_COUNT")
        extra.unlink()
        (captures / filename).unlink()
        self.assertEqual(self.cli("verify", "--prepared", "--captures", captures, code=4)["code"],
                         "CAPTURE_COUNT")
        captured = read_json(files[1])
        for changed in (dict(loader="2.101.2"), dict(source="IndexDB")):
            write_json(files[1], dict(captured, **changed))
            self.assertEqual(self.cli("verify", "--prepared", "--pair", *files,
                                      code=4)["code"], "MOD_ORDER_CHANGED")
        write_json(files[1], captured)
        self.assertEqual(self.cli("verify", "--prepared", "--pair", *reversed(files),
                                  code=4)["code"], "CACHE_SEQUENCE")
        self.assertEqual(self.cli("verify", "--prepared", "--pair", files[0], files[0],
                                  code=4)["code"], "CACHE_SEQUENCE")
        hot = read_json(files[1])
        hot["dictionary"] = "0"*64
        write_json(files[1], hot)
        failure = self.cli("verify", "--prepared", "--pair", *files, code=4)
        self.assertIn("dictionary_tag", failure["details"]["errors"])

    def test_no_probe_does_not_leave_partially_prepared_package(self):
        cfg = fixture(self.root)
        with zipfile.ZipFile(cfg.mod) as z:
            members = {k: z.read(k) for k in z.namelist()}
        boot = json.loads(members["boot.json"])
        del boot["scriptFileList_earlyload"]
        members["boot.json"] = json.dumps(boot)
        with zipfile.ZipFile(cfg.mod, "w") as z:
            for name, contents in members.items():
                z.writestr(name, contents)
        self.assertEqual(self.cli("prepare",code=3)["code"], "NO_EARLYLOAD")
        self.assertFalse((cfg.output/"packages").exists())
        self.assertEqual(self.cli("build","--trial")["build"]["stats"]["selected"], 44)

    def test_review_candidates_and_retirements_cannot_be_detached(self):
        fixture(self.root)
        result = self.cli("run")
        reviews = list(read_lines(Path(result["folder"]) / "review.jsonl"))
        decision = next(r for r in reviews if r["name"] == "MoveA")
        old = [r for r in reviews if r["id"].startswith("ref-")]
        self.assertEqual(len(old), 2)
        examples = (dict(decision, action="accept", candidates="另一组候选"),
                    dict(old[0], action="retire", id=old[1]["id"]))
        path = self.root / "decision.jsonl"
        for example in examples:
            write_lines(path, [example])
            self.assertEqual(self.cli("validate", "--review", path, code=3)["code"],
                             "REVIEW_DRIFT")
        write_lines(path, [dict(run=result["run"], id=old[0]["id"], action="retire")])
        self.assertEqual(self.cli("validate", "--review", path)["validation"]["review_actions"], 1)
