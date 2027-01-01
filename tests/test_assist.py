"""Incremental assistance never authorises a decision or copies the old callback."""
import contextlib
import csv
import html
import io
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from dol_i18n.cli import main
from dol_i18n.common import STORY, hashfile, read_lines, write_csv, write_lines
from dol_i18n.demo import fixture
from dol_i18n.review import decisions


def link(label, target, step):
    return f"<<link [[{label}|{target}]]>><<set $phase to {step}>><</link>>"


class TranslationAssist(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = fixture(self.root)
        self.config = self.root / "pair.json"

    def cli(self, *args, code=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            rc = main(["--json", "-c", str(self.config), *map(str, args)])
        self.assertEqual(rc, code, stream.getvalue()[:650])
        return json.loads(stream.getvalue())["error" if rc else "result"]

    def append(self, ver, name, text):
        with (self.root / f"v{ver}/game/a/menu.twee").open("ab") as source:
            source.write(f":: {name}\n  {text}\n".encode())
        path = self.root / f"v{ver}.html"
        body = html.escape("  " + text + "\n")
        data = f'<tw-passagedata name="{name}">{body}</tw-passagedata>'
        path.write_bytes(path.read_bytes().replace(b"</tw-storydata>", data.encode()+b"</tw-storydata>"))

    def init(self, mod):
        self.cli("init", "--old", self.cfg.old, "--new", self.cfg.new,
                 "--old-host", self.root / "v1.html", "--new-host", self.root / "v2.html", "--mod", mod)
        folder = Path(self.cli("run")["folder"])
        return list(read_lines(folder/"review.jsonl"))

    def old_link(self, passage, original, bad, *others):
        examples = [(passage, original, bad), *others]
        for version in (1, 2):
            for title, text, _ in examples:
                self.append(version, title, text)
        mod = self.root / "unsafe.zip"
        with zipfile.ZipFile(self.cfg.mod) as z, zipfile.ZipFile(mod, "w") as out:
            for name in z.namelist():
                content = z.read(name)
                if name == "i18n.json":
                    payload = json.loads(content)
                    payload["typeB"][STORY].extend(dict(pN=title, f=text, t=value, pos=2, fileName="menu.twee")
                                                   for title, text, value in examples)
                    content = json.dumps(payload).encode()
                out.writestr(name, content)
        return self.init(mod)

    def test_context_index_never_approves_siblings(self):
        original = "The sky is clear."
        for version in (1, 2):
            self.append(version, "ContextReviewSky", original + "\n  The wind is quiet.\n  " +
                        ("Go east." if version == 1 else "Go west."))
        mod = self.root / "weather.zip"
        with zipfile.ZipFile(self.cfg.mod) as z, zipfile.ZipFile(mod, "w") as out:
            for name in z.namelist():
                content = z.read(name)
                if name == "i18n.json":
                    payload = json.loads(content)
                    for f, t, pos in [(original, "天晴。", 2), ("The wind is quiet.", "风平。", 5+len(original))]:
                        payload["typeB"][STORY].append(dict(pN="ContextReviewSky", f=f, t=t, pos=pos, fileName="menu.twee"))
                    content = json.dumps(payload).encode()
                out.writestr(name, content)
        items = [x for x in self.init(mod) if x["name"] == "ContextReviewSky" and x["candidates"]]
        self.assertEqual(len(items), 2)
        ids = [x["id"] for x in items]
        entry = dict(type="context", run=items[0]["run"], name="ContextReviewSky", old_start_cp=0, new_start_cp=0,
                     spans=[ids], window="=test", action="accept", translation="忽略")
        path = self.root/"order.jsonl"
        args = ("review", "--assist", "contexts", "--context-index", path)
        for bad in (dict(run="other"), dict(spans=[ids, ids]), dict(name="Other"), dict(spans=[["unknown"]])):
            write_lines(path, [dict(entry, **bad)])
            self.assertEqual(self.cli(*args, code=3)["code"], "CONTEXT_INDEX")
        write_lines(path, [entry])
        sheet = Path(self.cli(*args)["assist"]["csv"])
        batch = list(decisions(sheet))
        self.assertEqual([x["action"] for x in batch], ["", ""])
        self.assertEqual(batch[0]["change"], "'=test")
        path2 = self.root/"answers.jsonl"
        write_lines(path2, [dict(id=ids[0], run=entry["run"], action="accept")])
        resumed = self.cli(*args, "--review", path2)["assist"]
        self.assertEqual((resumed["eligible"], resumed["carried"]), (1, 1))
        rows = list(decisions(Path(resumed["csv"])))
        self.assertEqual([(r["id"], r["action"]) for r in rows], [(ids[1], ""), (ids[0], "accept")])
        self.assertEqual(self.cli("review", "--review", resumed["csv"])["validation"]["review_actions"], 1)

    def test_bad_callback_title_only_and_cumulative_review(self):
        original, bad = link("Return", "Hall", 1), link("返回", "Hall", 3)
        rows = self.old_link("Return", original, bad)
        previous = self.root / "earlier.jsonl"
        actions = {"Removed": "retire", "AddB": "skip", "AddA": "approve"}
        write_lines(previous, (dict(r, action=actions[r["name"]],
                                    translation="车位" if r["name"] == "AddA" else "")
                               for r in rows if r["name"] in actions))
        args = ["review", "--assist", "labels", "--focus", "a/menu.twee", "--review", previous]
        before = hashfile(previous)
        self.assertNotIn("csv", self.cli(*args, "--dry-run")["assist"])
        view = self.cli(*args)["assist"]
        self.assertEqual((view["carried"], view["shown"]), (3, 1))
        sheet = Path(view["csv"])
        items = list(decisions(sheet))
        self.assertEqual(len(items), 4)
        new = items[0]
        self.assertEqual((new["original"], new["queue"], new["suggested_action"]),
                         (original, "memory", "label"))
        self.assertEqual((new["action"], new["translation"], new["basis"], new["suggestion"]),
                         ("", "", "old_label", "返回"))
        self.assertIn("macro", new["candidate_errors"])
        self.assertTrue(new["source_id"].startswith("ref-"))
        self.assertEqual(self.cli("validate", "--review", sheet)["validation"]["review_actions"], 3)

        def save(action, value=""):
            new.update(action=action, translation=value)
            write_csv(sheet, list(new), (r.values() for r in items))

        save("accept")
        self.assertEqual(self.cli("validate", "--review", sheet, code=3)["code"], "TRANSLATION_INVALID")
        save("label", new["suggestion"])
        digest = hashfile(sheet)
        self.assertEqual(self.cli(*args)["assist"]["file_status"], "preserved")
        self.assertEqual(hashfile(sheet), digest)
        expanded = self.cli("review", "--expand-labels", sheet)
        self.assertEqual(expanded["validation"]["review_actions"], 4)
        out = Path(expanded["labels"]["csv"])
        self.assertEqual(next(decisions(out))["translation"], link("返回", "Hall", 1))
        after = self.cli("review", "--assist", "labels", "--review", out)["assist"]
        self.assertEqual((after["shown"], after["carried"]), (0, 4))
        self.assertNotIn("csv", after)
        self.assertEqual(hashfile(previous), before)

    def test_memory_conflict_near_and_display_boundaries(self):
        for name, text in [
            ("Same", "Save file"), ("Ambiguous", "Open"), ("Near", "Save file!"),
            ("Seed", link("Visit", "North", 2)), ("Visit", link("Visit", "South", 1)),
            ("Control", "<<set $count to 5>>"), ("Opaque", '<<run configure("hidden")>>'),
            ("Call", '<<run configure({'+ "\n  items: 0,\n})>>"),
            ("Speak", '<<button "Ask" "Target">><<set $state to "other">><</button>>'),
        ]:
            self.append(2, name, text)
        rows = self.init(self.cfg.mod)
        previous = self.root / "one.jsonl"
        seed = next(r for r in rows if r["name"] == "Seed")
        write_lines(previous, [dict(seed, action="approve", translation=link("拜访", "North", 2))])
        args = ["review", "--review", previous, "--focus", "changes", "--assist"]
        result = self.cli(*args)
        view = result["assist"]
        self.assertEqual(sum(view["queues"].values()) + view["outside_pending"],
                         result["validation"]["pending"])
        new = {r["name"]:r for r in decisions(Path(view["csv"])) if not r["action"]}
        self.assertEqual((new["Visit"]["suggested_action"], new["Visit"]["suggestion"]), ("label", "拜访"))
        self.assertEqual(new["Visit"]["source_id"], seed["id"])
        self.assertEqual(new["Same"]["suggestion"], "保存文件")
        self.assertEqual(new["Near"]["basis"], "near")
        self.assertIn("保存文件", new["Near"]["examples"])
        self.assertFalse(new["Near"]["suggested_action"])
        self.assertFalse(new["Ambiguous"]["suggestion"])
        self.assertIn("打开", new["Ambiguous"]["examples"])
        self.assertIn("营业中", new["Ambiguous"]["examples"])
        self.assertEqual(new["Speak"]["display_text"], "Ask")
        for k in ("Control", "Opaque", "Call"):
            self.assertNotIn(k, new)
        self.assertTrue(all(not r["translation"] for r in new.values()))
        limited = self.cli(*args, "--limit", "1")["assist"]
        self.assertEqual((limited["shown"], limited["carried"]), (1, 1))
        self.assertEqual(len(list(decisions(Path(limited["csv"])))), 2)
        self.assertEqual(self.cli("review", "--limit", 1, code=2)["code"], "ASSIST_INPUT")
        self.assertEqual(self.cli(*args, "--limit", 0, code=2)["code"], "ASSIST_INPUT")

    def test_caption_cannot_clear_a_second_translated_argument(self):
        old = link("Try", "Entry", 1) + '<<difficulty "Craft">>'
        zh = link("试试", "Entry", 1) + '<<difficulty "工艺">>'
        self.old_link("Try", old, zh)
        view = self.cli("review", "--assist", "labels")["assist"]
        row = next(decisions(Path(view["csv"])))
        self.assertEqual((row["queue"], row["basis"]), ("repair", "partial_label"))
        self.assertEqual(row["reference_text"], "试试")
        self.assertFalse(row["suggested_action"] or row["suggestion"])
        row.update(action="label", translation="试试")
        path = self.root / "partial.csv"
        write_csv(path, list(row), [row.values()])
        expanded = self.cli("review", "--expand-sheet", path)["labels"]
        updated = next(decisions(Path(expanded["csv"])))
        self.assertEqual(updated["translation"], old.replace("Try", "试试"))
        qa = self.cli("review", "--assist", "qa", "--review", expanded["csv"])["assist"]["qa"]
        self.assertEqual(qa["flags"], {"outside_label":1})

    def test_script_bodies_and_partial_markup_stay_out_of_translation_memory(self):
        for name, text in [
            ("ControlScript", '<<twinescript>>\n_model.size = $player.size ? "new" : "old";\n<</twinescript>>'),
            ("Calc", '<<compute "name">>\nsetup.locations[$place].name\n<</compute>>'),
            ("Hidden", '<<twinescript>>\n_result = "Hello $player";\n<</twinescript>>'),
            ("Js", '<<script>>\nif (T.changed) alert("Save file");\n<</script>>'),
            ("Markup", '<button\n @id="Dynamic.make(_entry)"\n type="button">Next</button>'),
            ("Units", '<<option "10px" 10>>'),
            ("After", '<<script>>\nlet example = 1;\n<</script>>\nSave file'),
        ]:
            self.append(2, name, text)
        self.init(self.cfg.mod)
        out = self.cli("review", "--focus", "a/menu.twee", "--assist")["assist"]
        table = list(decisions(Path(out["csv"])))
        self.assertEqual([(r["name"], r["original"]) for r in table], [("After", "Save file")])
        self.assertGreaterEqual(out["queues"]["script"], 3)
        self.assertGreaterEqual(out["queues"]["check"], 1)
        script = self.cli("review", "--assist", "script")["assist"]
        item = next(r for r in decisions(Path(script["csv"])) if r["name"] == "Hidden")
        item.update(action="slots", protected_text='⟦1⟧ = "Hello ⟦2⟧";', translation='⟦1⟧ = "你好 ⟦2⟧";')
        edited = self.root / "fake.csv"
        write_csv(edited, list(item), [item.values()])
        self.assertEqual(self.cli("review", "--expand-sheet", edited, code=3)["code"], "SLOTS_INVALID")

    def test_sample_without_hosts_never_promotes_old_suggestions(self):
        self.cli("sample", "--old", self.cfg.old, "--new", self.cfg.new,
                 "--file", "a/menu.twee", "--mod", self.cfg.mod)
        view = self.cli("review", "--assist")["assist"]
        self.assertNotIn("candidate", view["queues"])
        self.assertTrue(all(not r["suggested_action"] for r in decisions(Path(view["csv"]))))

    def test_protected_text_restores_original_tokens_and_refuses_slot_drift(self):
        text = 'The $box.name is <span class="blue">ready</span>.'
        self.append(2, "Box", text)
        self.append(2, "Callback", '<<link "Read">><<set $phase to 1>><</link>>')
        self.append(2, "Name", '<<He>> opens the door.')
        self.init(self.cfg.mod)
        sheet = Path(self.cli("review", "--assist", "--focus", "a/menu.twee")["assist"]["csv"])
        items = list(decisions(sheet))
        by_name = {r["name"]: r for r in items}
        row = by_name["Box"]
        self.assertEqual(row["protected_text"], "The ⟦1⟧ is ⟦2⟧ready⟦3⟧.")
        self.assertEqual(by_name["Name"]["protected_text"], "⟦1⟧ opens the door.")
        self.assertFalse(by_name["Callback"]["protected_text"])
        slots = self.cli("review", "--assist", "slots", "--focus", "a/menu.twee")["assist"]
        self.assertEqual({r["name"] for r in decisions(Path(slots["csv"]))}, {"Box", "Name"})

        def edit(value):
            row.update(action="slots", translation=value)
            write_csv(sheet, list(row), (r.values() for r in items))

        prior = row["protected_text"]
        for value in ["⟦1⟧已就绪。", "⟦1⟧⟦3⟧已就绪⟦2⟧。", "⟦1⟧⟦1⟧⟦2⟧已就绪⟦3⟧。",
                      "⟦1⟧已⟦2⟧就绪⟦3⟧。<<set $counter to 0>>", "⟦1⟧.id 已⟦2⟧就绪⟦3⟧。"]:
            edit(value)
            self.assertEqual(self.cli("review", "--expand-sheet", sheet, code=3)["code"], "SLOTS_INVALID")
        row["protected_text"] = "edited"
        edit("⟦1⟧已⟦2⟧就绪⟦3⟧。")
        self.assertEqual(self.cli("review", "--expand-sheet", sheet, code=3)["code"], "SLOTS_INVALID")
        row["protected_text"] = prior
        edit("⟦1⟧已⟦2⟧就绪⟦3⟧。")
        new = self.cli("review", "--expand-sheet", sheet)
        self.assertEqual(new["labels"]["slots"], 1)
        out = Path(new["labels"]["csv"])
        item = next(r for r in decisions(out) if r["name"] == "Box")
        self.assertEqual(item["translation"], '$box.name已<span class="blue">就绪</span>。')
        self.assertEqual(self.cli("validate", "--review", out)["validation"]["review_actions"], 1)

    def test_draft_batch_is_bound_to_current_positions_and_keeps_decisions(self):
        text = '<<He>> has a <span class="blue">$box.name</span>.'
        rows = self.old_link("Offer", text, '有一件物品。')
        previous = self.root / "kept.jsonl"
        write_lines(previous, (dict(r, action="skip") for r in rows if r["name"] == "AddB"))
        args = ["review", "--assist", "drafts", "--review", previous]
        self.assertNotIn("requests", self.cli(*args, "--dry-run")["assist"])
        view = self.cli(*args)["assist"]
        self.assertEqual((view["shown"], view["carried"]), (1, 1))
        request, = read_lines(Path(view["requests"]))
        self.assertEqual(set(request), {"key", "text", "slots", "reference"})
        self.assertEqual(request["text"], "⟦1⟧ has a ⟦2⟧⟦3⟧⟦4⟧.")
        self.assertEqual(request["slots"], ["He", "span", "variable", "/span"])
        self.assertEqual(request["reference"], "有一件物品。")
        answer = self.root / "answers.jsonl"
        suggestion = "⟦1⟧有一个⟦2⟧⟦3⟧⟦4⟧。"
        record = dict(key=request["key"], draft=suggestion)
        for rows in ([], [record, record], [dict(record, key="stale")], [dict(record, action="approve")]):
            write_lines(answer, rows)
            self.assertEqual(self.cli(*args, "--answers", answer, code=3)["code"], "DRAFT_INPUT")
        write_lines(answer, [record])
        self.assertEqual(self.cli("review", "--assist", "repair", "--answers", answer, code=2)["code"],
                         "ASSIST_INPUT")
        self.assertEqual(self.cli("review", "--assist", "drafts", "--answers", answer, code=3)["code"],
                         "DRAFT_INPUT")
        returned = self.cli(*args, "--answers", answer)["assist"]
        self.assertEqual(returned["drafts"], {"suggested": 1})
        self.assertEqual(returned["wording"], {"changed": 1})
        out = Path(returned["csv"])
        new, kept = decisions(out)
        self.assertEqual((new["action"], new["translation"], kept["action"]), ("", "", "skip"))
        self.assertEqual((new["suggested_action"], new["suggestion"]), ("slots", suggestion))
        self.assertEqual(new["draft_key"], record["key"])
        self.assertEqual(new["draft_checks"], "intro,value")
        self.assertEqual(new["draft_edits"], "「件物品」→「个」")
        self.assertEqual((new["draft_owners"], returned["owner_review"]), ("", 0))
        self.assertEqual(returned["draft_review"]["without_hints"], 0)
        self.assertEqual(self.cli("validate", "--review", out)["validation"]["review_actions"], 1)
        new.update(action="slots", translation=new["suggestion"])
        write_csv(out, list(new), (r.values() for r in (new, kept)))
        accepted = self.cli("review", "--expand-sheet", out)
        self.assertEqual(accepted["validation"]["review_actions"], 2)
        self.assertEqual(next(decisions(Path(accepted["labels"]["csv"])))["translation"],
                         '<<He>>有一个<span class="blue">$box.name</span>。')
        self.assertEqual(self.cli(*args, "--answers", answer)["assist"]["file_status"], "preserved")
        self.assertEqual(next(decisions(out))["action"], "slots")

    def test_preserving_words_still_requires_ownership_review(self):
        self.old_link("Pocket", "<<His>> gloves are in <<his>> pocket.", "手套在口袋里。")
        args = ["review", "--assist", "drafts"]
        request, = read_lines(Path(self.cli(*args)["assist"]["requests"]))
        answer = self.root / "returns.jsonl"
        write_lines(answer, [dict(key=request["key"], draft="⟦1⟧手套在⟦2⟧口袋里。")])
        batch = self.cli(*args, "--answers", answer)["assist"]
        row, = decisions(Path(batch["csv"]))
        self.assertEqual((row["draft_wording"], row["draft_edits"]), ("same", ""))
        self.assertEqual(row["draft_owners"], "⟦1⟧手套在 | 手套在⟦2⟧口袋里。")
        self.assertEqual(batch["owner_review"], 1)
        self.assertEqual((row["action"], row["translation"]), ("", ""))

    def test_untrusted_drafts_cannot_add_logic_or_claim_approval(self):
        self.old_link("Owner", "The $box.name belongs to <<him>>.", "物品有主人。")
        args = ["review", "--assist", "drafts"]
        view = self.cli(*args)["assist"]
        requests = Path(view["requests"])
        key = next(read_lines(requests))["key"]
        answer = self.root / "returns.jsonl"
        for bad in ("⟦1⟧的。", "⟦2⟧的⟦1⟧。", "⟦1⟧⟦2⟧⟦2⟧的。", "⟦1⟧是⟦2⟧的。<<set $n to 1>>",
                    "=⟦1⟧给⟦2⟧", "⟦1⟧.price给⟦2⟧", "⟦1⟧是⟦2⟧的。$_extra", "⟦1⟧ is ⟦2⟧.", "⟦1⟧\t给⟦2⟧", ""):
            write_lines(answer, [dict(key=key, draft=bad)])
            out = self.cli(*args, "--answers", answer)["assist"]
            self.assertEqual(out["drafts"], {"rejected" if bad else "deferred": 1})
            row, = decisions(Path(out["csv"]))
            self.assertFalse(any(row[c] for c in ("action", "translation", "suggestion", "suggested_action",
                                                  "draft_edits", "draft_owners")))
        requests.write_text("edited\n", encoding="utf-8")
        self.assertEqual(self.cli(*args, code=3)["code"], "DRAFT_EXISTS")

    def test_old_widget_is_not_part_of_the_repair_prompt(self):
        self.old_link("Meeting", "Ask <<him>> about the visitor.", "问问<<visitorName>>的事情。")
        args = ["review", "--assist", "drafts"]
        result = self.cli(*args)["assist"]
        row, = decisions(Path(result["csv"]))
        self.assertEqual(row["draft_checks"], "old_output")
        self.assertEqual(result["draft_review"]["flags"], {"old_output": 1})
        self.assertNotIn("visitorName", Path(result["requests"]).read_text(encoding="utf-8"))

    def test_mixed_draft_order_deferral_and_rejection_are_independent(self):
        self.old_link("GreetA", "<<He>> says hello.", "有人打招呼。",
                      ("GreetB", "They greet <<him>>.", "他们向 打招呼。"),
                      ("GreetC", "They greet <<him>>.", "他们问好。"))
        args = ["review", "--assist", "drafts"]
        all_rows = self.cli(*args)["assist"]
        self.assertEqual(all_rows["draft_review"]["without_hints"], 2)
        rows = list(decisions(Path(all_rows["csv"])))
        self.assertEqual(rows[-1]["name"], "GreetA")
        first = self.cli(*args, "--limit", 2)["assist"]
        self.assertEqual(first["shown"], 2)
        self.assertEqual(first["eligible"], 3)
        keys = {r["name"]: r["draft_key"] for r in rows}
        self.assertEqual(len(set(keys.values())), 3)
        answers = self.root / "returns.jsonl"
        write_lines(answers, (dict(key=keys[name], draft=text) for name, text in (
            ("GreetC", ""), ("GreetA", "省略了编号。"), ("GreetB", "他们向⟦1⟧打招呼。"))))
        self.assertEqual(self.cli(*args, "--limit", 2, "--answers", answers, code=3)["code"], "DRAFT_INPUT")
        out = self.cli(*args, "--answers", answers)["assist"]
        self.assertEqual(out["drafts"], {"suggested": 1, "deferred": 1, "rejected": 1})
        self.assertEqual(out["wording"], {"same": 1})
        self.assertEqual({r["name"]: r["draft_wording"] for r in decisions(Path(out["csv"]))},
                         {"GreetA":"", "GreetB":"same", "GreetC":""})
        self.assertEqual({r["name"]: r["suggestion"] for r in decisions(Path(out["csv"]))},
                         {"GreetA":"", "GreetB":"他们向⟦1⟧打招呼。", "GreetC":""})

    def test_postfill_quality_is_advisory_and_does_not_evaluate_code(self):
        pairs = {
            "Alt": ("Open", "开门"),
            "Output": ("Buy <<a _entry>>", "购买<<a _entry>>"),
            "HintText": ("Meet <<print _value.name>>", "遇见<<print _value.name>>"),
            "ForecastRow": ("Weather is <<print Weather.precipitation>>.", "今日天气为<<print Weather.precipitation>>。"),
            "English": ("Current mode", "当前 mode"),
            "Literal": ('<<= $flag ? "Yes" : "No">>', '<<= $flag ? "是" : "否">>'),
            "Route": (link("Read", "Hidden", 5), link("阅读", "Hidden", 5)),
        }
        for name, (text, _) in pairs.items():
            self.append(2, name, text)
        table = self.init(self.cfg.mod)
        old = self.root / "approved.jsonl"
        write_lines(old, (dict(item, action="approve", translation=pairs[item["name"]][1])
                          for item in table if item["name"] in pairs))
        result = self.cli("review", "--assist", "qa", "--review", old)
        qa = result["assist"]["qa"]
        self.assertEqual(qa["checked"], 7)
        flags = {r["name"]: r["flags"] for r in self.csv(qa["csv"])}
        self.assertEqual(flags, {"Output":"dynamic", "HintText":"dynamic", "ForecastRow":"dynamic",
                                 "Alt":"variants", "English":"latin"})
        self.assertEqual(self.cli("validate", "--review", qa["csv"], code=2)["code"], "REVIEW_FIELDS")
        self.assertEqual(result["validation"], self.cli("validate", "--review", old)["validation"])
        self.assertEqual(self.cli("review", "--assist", "qa", code=2)["code"], "ASSIST_INPUT")

    @staticmethod
    def csv(path):
        with open(path, encoding="utf-8-sig", newline="") as sheet:
            return list(csv.DictReader(sheet))
