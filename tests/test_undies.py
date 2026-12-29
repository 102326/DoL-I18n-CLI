"""Two neutral boxes, each with the same property and a distinct translation."""
from contextlib import redirect_stdout
from copy import deepcopy
from html import escape
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from dol_i18n import lower_names
from dol_i18n.cli import main
from dol_i18n.common import OUTPUT, STORY, Problem, dumps, hashfile, sha, utf16, write_json, write_lines
from dol_i18n.pack import compile_payload, replay
from dol_i18n.pipeline import report_files
from dol_i18n.review import finalize
from dol_i18n.undies import SLOTS, baseline
from tools.bundle import build


TABLES = {s: "base-clothing/clothing-"+s+".js" for s in SLOTS}
ARGS = ["--under-lower", TABLES["under_lower"], "--genitals", TABLES["genitals"]]
PROP = 'name_cap: "Storage box",'
PREFIX = "// 📦\nconst data = {\n  "
CHECK = "<<outfitChecks>>"
READS = {s: "<<set _text_output to $worn."+s+".name>>" for s in SLOTS}
BODY = ('<<widget "other">>\n'+READS["under_lower"]+'\n<</widget>>\n'
        '📦\n<<widget "undies">>\n'+CHECK+'\n<<if $first>>\n'+READS["under_lower"]+
        '\n<<elseif $second>>\n'+READS["genitals"]+'\n<<else>>\n<<describe>>\n<</if>>\n'
        '<<print _text_output>>\n<</widget>>')
SCRIPTS = {path: "// neutral "+path for path in set(lower_names.PINS) | set(lower_names.HELPERS)}
SCRIPTS["base-clothing/clothing-lower.js"] = PREFIX+PROP+"\n};"
for slot, table in TABLES.items():
    SCRIPTS[table] = PREFIX+PROP+'\n  slot: "'+slot+'"\n};'
PINS = {path: {sha(SCRIPTS[path])} for path in lower_names.PINS}
HELPERS = {path: sha(SCRIPTS[path]) for path in lower_names.HELPERS}


def package():
    story, fields = [], []
    for slot, label in zip(SLOTS, ["蓝盒", "红盒"]):
        read = READS[slot]
        story.append(dict(f=read, t=read.replace(".name", ".cn_name_cap"),
                          pos=utf16(BODY[:BODY.rindex(read)]), pN="Widgets Text"))
        fields.append(dict(f=PROP, t=PROP+'cn_name_cap: "'+label+'",', pos=utf16(PREFIX),
                           js=True, fileName=PurePosixPath(TABLES[slot]).name))
    return {"typeB": {STORY: story, OUTPUT: fields}}


def write_mod(root, payload, version="1.0.0"):
    boot = dict(name="ModI18N", version="neutral", styleFileList=[], scriptFileList=[],
                imgFileList=[], tweeFileList=[], additionFile=["i18n.json"],
                dependenceInfo=[dict(modName="GameVersion", version="="+version)])
    with zipfile.ZipFile(root/"old.zip", "w") as z:
        z.writestr("boot.json", dumps(boot))
        z.writestr("i18n.json", dumps(payload))


def write_side(root, side, *, body=BODY, scripts=SCRIPTS, extra="", tags="widget"):
    folder = root/side
    game = folder/"game"
    page = ['<tw-storydata><tw-passagedata name="Widgets Text" tags="'+tags+'">',
            escape(body), '</tw-passagedata><script>']
    source = game/lower_names.WIDGET_PATH
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes((":: Widgets Text [widget]\n"+body).encode())
    (folder/"version").write_bytes(b"1.0.0" if side == "old" else b"2.0.0")
    for n, (path, text) in enumerate(sorted(scripts.items())):
        dest = game/path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode())
        page.append(f'/* twine-user-script #{n}: "game/{path}" */'+text)
    (game/"unselected.twee").write_bytes(b"\x80")
    page.extend([extra, "</script></tw-storydata>"])
    (root/(side+".html")).write_bytes("".join(page).encode())


@patch("dol_i18n.lower_names.PINS", PINS)
@patch("dol_i18n.lower_names.HELPERS", HELPERS)
@patch("dol_i18n.pronouns.WIDGET_SHA256", sha(BODY))
class Undies(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"中性 目录"
        self.root.mkdir()
        for side in ("old", "new"):
            write_side(self.root, side)
        write_mod(self.root, package())
        self.project = dict(old="old", new="new", old_host="old.html", new_host="new.html",
                            mod="old.zip", dictionary="unused", output="output")
        self.config = self.root/"pair.json"
        write_json(self.config, self.project)

    def cli(self, *args, code=0):
        result = io.StringIO()
        with redirect_stdout(result):
            status = main(["inspect-undies", "-c", str(self.config), "--json", *args])
        self.assertEqual(status, code, result.getvalue()[:500])
        info = json.loads(result.getvalue())
        return info["error" if code else "result"]

    @unittest.skipUnless(shutil.which("node"), "Node required for neutral slot simulation")
    def test_preserve_branch_checks_repair_random_state_and_temporary_output(self):
        result = subprocess.check_output(["node", str(Path(__file__).with_name("undies.cjs"))])
        self.assertEqual(json.loads(result), {"cases": 168})

    def test_both_hosts_by_position_and_no_output_or_real_text(self):
        def files():
            return {p: hashfile(p) for p in self.root.rglob("*") if p.is_file()}
        before = files()
        hints = self.cli()
        self.assertEqual(hints["mode"], "table_hints")
        self.assertEqual(len(hints["tables"]), 2)
        with patch("dol_i18n.sources.path_entries", side_effect=AssertionError("full scan")):
            result = self.cli(*ARGS)
        self.assertEqual(files(), before)
        self.assertEqual(result["mode"], "static_only")
        self.assertFalse(result["automatic"])
        self.assertEqual(len(result["paths"]), 9)
        self.assertEqual(result["versions"], {"old": "1.0.0", "new": "2.0.0"})
        for slot, entry in result["slots"].items():
            self.assertEqual(entry["table"], TABLES[slot])
            self.assertEqual([entry[k] for k in ("fields", "append_only", "aligned")], [1, 1, 1])
            self.assertEqual(entry["blockers"], ["provider_provenance_unverified", "runtime_unverified"])
            self.assertEqual(entry["assignments"][0]["shape"], "same_slot")
            pos = utf16(BODY[:BODY.rindex(READS[slot])])
            self.assertEqual(entry["reads"], {"old": [pos], "new": [pos]})
        for private in ("Storage box", "红盒", "_text_output", str(self.root)):
            self.assertNotIn(private, dumps(result))

    def paired_inputs(self):
        # Like the real widget, each read also occurs in an unrelated widget.
        body = BODY.replace(READS["under_lower"], READS["genitals"]+"\n"+READS["under_lower"], 1)
        payload = package()
        pins = {}
        stories = payload["typeB"][STORY]
        for slot, row in zip(SLOTS, list(stories)):
            path = TABLES[slot]
            pos = utf16(body[:body.rindex(row["f"])])
            pins[slot] = PurePosixPath(path).name, sha(SCRIPTS[path]), pos
            row.update(fileName="text.twee", pos=pos)
            stories.append(dict(row, pos=utf16(body[:body.index(row["f"])])))
        for side in ("old", "new"):
            write_side(self.root, side, body=body)
        write_mod(self.root, payload)
        for target, value in [("lower_names.INNER", pins), ("pronouns.WIDGET_SHA256", sha(body))]:
            mock = patch("dol_i18n."+target, value)
            mock.start()
            self.addCleanup(mock.stop)
        return body, payload

    def test_inner_names_only_pair_the_two_reviewed_assignments(self):
        body, payload = self.paired_inputs()
        self.assertEqual([v["matched_fields"] for v in self.cli(*ARGS)["slots"].values()], [1, 1])
        paths = list(set(SCRIPTS) | {lower_names.WIDGET_PATH})
        write_json(self.config, dict(self.project, dictionary="", sample={s: paths for s in ("old", "new")}))
        with redirect_stdout(io.StringIO()) as output:
            status = main(["run", "-c", str(self.config), "--json"])
        self.assertEqual(status, 0, output.getvalue()[:500])
        run = json.loads(output.getvalue())["result"]
        folder = Path(run["folder"])
        def records(name):
            return [json.loads(line) for line in (folder/(name+".jsonl")).read_text(encoding="utf8").splitlines()]
        rows, refs, units = map(records, ["rows", "refs", "units"])
        self.assertEqual(run["summary"]["history"], {"retained": 2, "replaced": 2, "unresolved": 2})
        self.assertEqual(baseline(folder)["flagged"], 0)
        finalize(run["run"], rows, refs, units=units)
        result = compile_payload(payload, rows, refs)
        reads = result["typeB"][STORY]
        self.assertEqual(len(reads), 2)
        for r in reads:
            slot = lower_names.ASSIGNMENTS[r["f"]]
            self.assertEqual(r["pos"], utf16(body[:body.rindex(r["f"])]))
            self.assertEqual(r["t"], lower_names.inner_fallback(slot))
        self.assertEqual(len(replay(result, units)), 3)
        self.assertEqual(len(replay(result)), 3)
        for change in ("sibling", "other", "expression", "missing_field", "missing_read"):
            with self.subTest(change=change):
                bad = deepcopy(result)
                item = bad["typeB"][STORY][0]
                if change == "sibling":
                    item["pos"] = utf16(body[:body.index(item["f"])])
                elif change == "other":
                    item["t"] = reads[1]["t"]
                elif change == "expression":
                    item["t"] = item["t"].replace("1,64", "1,65")
                elif change == "missing_field":
                    bad["typeB"][OUTPUT].pop()
                else:
                    bad["typeB"][STORY].pop()
                for context in (units, None):
                    with self.assertRaises(Problem) as error:
                        replay(bad, context)
                    self.assertEqual(error.exception.code, "LOWER_PROVIDER" if change == "missing_field"
                                     else "UNSAFE_TEXT")

    def test_inner_claim_needs_proof_per_slot_in_both_builds(self):
        body, payload = self.paired_inputs()
        for change in ("missing", "cross", "executable", "english", "partial", "qualified", "old", "new"):
            with self.subTest(change=change):
                test = deepcopy(payload)
                fields, reads = (test["typeB"][k] for k in (OUTPUT, STORY))
                for side in ("old", "new"):
                    scripts = SCRIPTS.copy()
                    if change == side:
                        scripts[TABLES["under_lower"]] += "\n// changed"
                    write_side(self.root, side, body=body, scripts=scripts)
                if change == "missing":
                    fields.pop(0)
                if change == "cross":
                    reads[0]["t"] = reads[1]["t"]
                if change == "executable":
                    fields[0]["t"] = fields[0]["t"].replace("蓝盒", "<<run 0>>")
                if change == "english":
                    fields[0]["t"] = fields[0]["t"].replace("Storage box", "Other")
                if change == "partial":
                    reads.pop(2)
                if change == "qualified":
                    fields.append(dict(fields[0], fileName=TABLES["under_lower"]))
                write_mod(self.root, test)
                slots = self.cli(*ARGS)["slots"]
                self.assertEqual((slots["under_lower"]["matched_fields"], slots["genitals"]["matched_fields"]), (0, 1))

    def test_zipapp_has_the_read_only_command_without_any_test_pins(self):
        exe = build(self.root/"offline.pyz")
        resp = subprocess.check_output([sys.executable, "-B", str(exe), "--json", "inspect-undies",
                                        "-c", str(self.config), *ARGS], cwd=self.root)
        report = json.loads(resp)["result"]
        self.assertFalse(report["widgets"]["old"]["outer_supported"])
        self.assertIn("outer_context_unverified", report["slots"]["genitals"]["blockers"])
        self.assertFalse((self.root/"output").exists())

    def test_explicit_paths_cannot_cross_slots_or_expand_existing_sample(self):
        for path in (TABLES["genitals"], "base-clothing/clothing-lower.js", "../clothing-x.js",
                     "base-clothing//clothing-a.js", "./base-clothing/clothing-a.js", TABLES["under_lower"]+"/"):
            self.assertEqual(self.cli("--under-lower", path, code=2)["code"], "SLOT_TABLE")
        shared = "base-clothing/clothing-demo.js"
        self.assertEqual(self.cli("--under-lower", shared, "--genitals", shared, code=2)["code"],
                         "DUPLICATE_PATH")
        write_json(self.config, dict(self.project, sample={s: [lower_names.WIDGET_PATH] for s in ("old", "new")}))
        self.assertEqual(self.cli(*ARGS, code=2)["code"], "SAMPLE_SCOPE")
        self.assertEqual(self.cli()["tables"], [])

    def test_unselected_and_missing_providers_are_per_slot(self):
        result = self.cli(*ARGS[:2])
        self.assertEqual(result["slots"]["under_lower"]["aligned"], 1)
        self.assertIsNone(result["slots"]["genitals"]["table"])
        self.assertIn("no_aligned_field", result["slots"]["genitals"]["blockers"])
        for i, slot in enumerate(SLOTS):
            payload = package()
            payload["typeB"][OUTPUT].pop(i)
            write_mod(self.root, payload)
            result = self.cli(*ARGS)["slots"]
            self.assertIn("no_aligned_field", result[slot]["blockers"])
            self.assertEqual(result[SLOTS[1-i]]["aligned"], 1)

    def test_duplicate_positions_missing_widget_and_shifted_calls(self):
        for group in (STORY, OUTPUT):
            payload = package()
            records = payload["typeB"][group]
            records.append(deepcopy(records[0]))
            write_mod(self.root, payload)
            entry = self.cli(*ARGS)["slots"]["under_lower"]
            if group == STORY:
                self.assertIn("assignment_unverified", entry["blockers"])
            else:
                self.assertEqual(entry["aligned"], 0)
                self.assertIn("old_overlap", entry["table_issues"])
        write_mod(self.root, package())
        write_side(self.root, "old", tags="")
        self.assertIn("outer_context_unverified", self.cli(*ARGS)["slots"]["under_lower"]["blockers"])
        write_side(self.root, "old")
        write_side(self.root, "new", body=BODY.replace(CHECK, "").replace("<<else>>", CHECK+"<<else>>"))
        for entry in self.cli(*ARGS)["slots"].values():
            self.assertIn("prior_check_unverified", entry["blockers"])
            self.assertIn("read_missing_repeated_or_moved", entry["blockers"])

    def test_conflicting_assignment_and_direct_print_are_diagnostics_only(self):
        for value, shape in [
            ("<<set _text_output to $worn.genitals.cn_name_cap>>", "cross_slot"),
            ("<<- $worn.under_lower.cn_name_cap>>", "other_change"),
            ("<<set _other to $worn.under_lower.cn_name_cap>>", "other_change"),
        ]:
            payload = package()
            payload["typeB"][STORY][0]["t"] = value
            write_mod(self.root, payload)
            result = self.cli(*ARGS)["slots"]
            self.assertEqual(result["under_lower"]["assignments"][0]["shape"], shape)
            self.assertIn("assignment_unverified", result["under_lower"]["blockers"])
            self.assertNotIn("assignment_unverified", result["genitals"]["blockers"])

    def test_compiled_collision_on_either_side_blocks_only_its_table(self):
        for side in ("old", "new"):
            write_side(self.root, side, extra='/* twine-user-script #91: "alt/clothing-genitals.js" */x')
            report = self.cli(*ARGS)["slots"]
            self.assertEqual(report["genitals"]["aligned"], 0)
            self.assertEqual(report["under_lower"]["aligned"], 1)
            write_side(self.root, side)

    def test_conditional_checks_are_never_proved_by_an_earlier_position(self):
        for start in ["<<if $flag>>"+CHECK+"<</if>>", '<<link "Check">>'+CHECK+"<</link>>",
                      "<<switch $n>><<case 1>>"+CHECK+"<</switch>>", CHECK+CHECK,
                      "<<timed 1s>>"+CHECK+"<</timed>>", "<<if $flag>>"+CHECK+"<<else>>"]:
            with self.subTest(check=start):
                body = BODY.replace(CHECK, start)
                if start.endswith("<<else>>"):
                    body = body.replace("<<print _text_output>>", "<</if>><<print _text_output>>")
                write_side(self.root, "new", body=body)
                report = self.cli(*ARGS)
                self.assertTrue(report["widgets"]["new"]["outfit_checks"])
                for entry in report["slots"].values():
                    self.assertIn("prior_check_unverified", entry["blockers"])

    def test_overlapping_spans_and_additional_unsupported_reads(self):
        payload = package()
        ref = payload["typeB"][STORY][0]
        prefix = "<<if $first>>\n"
        payload["typeB"][STORY].append(dict(ref, f=prefix+ref["f"], t=prefix+ref["t"],
                                              pos=ref["pos"]-utf16(prefix)))
        write_mod(self.root, payload)
        result = self.cli(*ARGS)["slots"]["under_lower"]
        self.assertEqual({a["shape"] for a in result["assignments"]}, {"other_span", "same_slot"})
        self.assertIn("assignment_unverified", result["blockers"])
        write_mod(self.root, package())
        for read in ["<<print $worn.under_lower.name>>", "<<set _text_output=$worn.under_lower.name>>",
                     READS["under_lower"]]:
            write_side(self.root, "new", body=BODY.replace("<<describe>>", read))
            info = self.cli(*ARGS)
            self.assertEqual(info["widgets"]["new"]["uses"]["under_lower"], 2)
            self.assertIn("read_missing_repeated_or_moved", info["slots"]["under_lower"]["blockers"])

    def test_same_address_in_a_changed_table_does_not_prove_an_item(self):
        path = TABLES["under_lower"]
        changed = SCRIPTS[path].replace("under_lower", "different_box")
        write_side(self.root, "new", scripts={**SCRIPTS, path: changed})
        result = self.cli(*ARGS)["slots"]
        self.assertIn("table_changed", result["under_lower"]["table_issues"])
        self.assertEqual(result["under_lower"]["aligned"], 0)
        self.assertEqual(result["genitals"]["aligned"], 1)

    def test_repeated_property_needs_all_positions_and_one_label(self):
        path = TABLES["genitals"]
        repeated = SCRIPTS[path]+"\n"+SCRIPTS[path]
        for side in ("old", "new"):
            write_side(self.root, side, scripts={**SCRIPTS, path: repeated})
        for duplicate, expected in [("missing", 0), ("different", 0), ("same", 2)]:
            payload = package()
            fields = payload["typeB"][OUTPUT]
            if duplicate != "missing":
                second = dict(fields[-1], pos=utf16(repeated[:repeated.rindex(PROP)]))
                if duplicate == "different":
                    second["t"] = second["t"].replace("红盒", "其他")
                fields.insert(0, second)
            write_mod(self.root, payload)
            result = self.cli(*ARGS)["slots"]["genitals"]
            with self.subTest(duplicate=duplicate):
                self.assertEqual(result["aligned"], expected)
                self.assertEqual("repeat_unverified" in result["table_issues"], not expected)

    def test_qualified_mod_addresses_never_merge_by_basename(self):
        payload = package()
        record = payload["typeB"][OUTPUT][1]
        for directory in ("base-clothing/", "other\\"):
            payload["typeB"][OUTPUT].append(dict(record, fileName=directory+record["fileName"]))
        write_mod(self.root, payload)
        hints = self.cli()
        self.assertEqual(hints["non_basename_entries"], 2)
        self.assertEqual(sum(t["entries"] for t in hints["tables"]), 2)
        result = self.cli(*ARGS)["slots"]["genitals"]
        self.assertIn("non_basename_target", result["table_issues"])
        self.assertEqual((result["fields"], result["aligned"]), (1, 0))

    def test_missing_host_or_wrong_game_dependency_never_proves_a_field(self):
        write_mod(self.root, package(), version="0.0.0")
        result = self.cli(*ARGS)
        self.assertFalse(result["dependency_matches"])
        for entry in result["slots"].values():
            self.assertIn("mod_version_unverified", entry["table_issues"])
            self.assertEqual(entry["aligned"], 0)
        write_mod(self.root, package())
        for key in ("old_host", "new_host"):
            write_json(self.config, {k: v for k, v in self.project.items() if k != key})
            for entry in self.cli(*ARGS)["slots"].values():
                self.assertIn("outer_context_unverified", entry["blockers"])
                self.assertEqual(entry["aligned"], 0)

    def test_old_decisions_can_be_screened_without_sources_or_rewriting_a_run(self):
        folder = self.root/"legacy"
        text = "Check $worn.lower.name. <<undies>>"
        name = "clothing-demo.js"
        desc = 'description: "Old label",'
        script = PREFIX+PROP+"\n  "+desc+"\n};"
        rows = [
            dict(kind="passage", name="Desk", pos=0, id="read", original=text,
                 translation="<<undies>>检查$worn.lower.name。", decision="auto"),
            dict(kind="passage", name="Detail", pos=utf16("📦 $worn."), id="partial",
                 original="under_lower", translation="genitals", decision="auto"),
            dict(kind="js", name=name, pos=utf16(PREFIX), id="key", original=PROP,
                 translation='name_cap: "改名",', decision="auto"),
            dict(kind="js", name=name, pos=utf16(PREFIX+PROP+"\n  "), id="label", original=desc,
                 translation='description: "标签",', decision="auto"),
            dict(kind="js", name=name, pos=-1, id="pending", decision="review"),
        ]
        units = [dict(name="Desk", kind="passage", body=text, host="exact"),
                 dict(name="Detail", kind="passage", body="📦 $worn.under_lower.name.", host="exact"),
                 dict(name=name, kind="js", body=script, host="exact")]
        state = dict(rules="scope.1")
        write_lines(folder/"rows.jsonl", rows)
        write_lines(folder/"units.jsonl", units)
        write_json(folder/"summary.json", dict(targets=5, decisions=dict(auto=4, review=1)))
        write_json(folder/"manifest.json", dict(run=sha(dumps(state)), state=state, files=report_files(folder)))
        before = report_files(folder)
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(main(["--json", "inspect-undies", "--baseline", str(folder)]), 0)
        report = json.loads(result.getvalue())["result"]
        self.assertEqual(report["by_reason"], {"clothing_key": ["key"], "worn_order": ["read"],
                                               "worn_fragment": ["partial"]})
        self.assertEqual((report["previous_auto"], report["inspected"], report["flagged"]), (4, 4, 3))
        self.assertEqual(report_files(folder), before)
        self.assertEqual(self.cli("--baseline", str(folder), code=2)["code"], "BASELINE_OPTIONS")
        (folder/"units.jsonl").write_bytes(b"")
        with self.assertRaises(Problem) as error:
            baseline(folder)
        self.assertEqual(error.exception.code, "BAD_CACHE")

    def test_plain_text_output_and_standalone_mod_hint(self):
        for args, expected in [
            (["--mod", str(self.root/"old.zip")], "clothing-under_lower.js"),
            (["-c", str(self.config), *ARGS], "两个内层槽位都保留待审"),
        ]:
            with self.subTest(args=args), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["inspect-undies", *args]), 0)
                self.assertIn(expected, output.getvalue())
                self.assertNotIn("Storage box", output.getvalue())
        self.assertFalse((self.root/"output").exists())
