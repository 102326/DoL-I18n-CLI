"""Synthetic actor descriptions. No game, old dictionary or browser required."""
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dol_i18n import descriptions as d, pronouns
from dol_i18n.assist import assist
from dol_i18n.common import OUTPUT, STORY, Problem, dumps, sha, utf16, write_lines
from dol_i18n.dictionary import from_mod
from dol_i18n.matching import compare
from dol_i18n.pack import compile_payload, replay
from dol_i18n.review import decisions, finalize
from dol_i18n.sources import Corpus, Unit


def table(en, zh):
    source = '<<set $_desc to ' + dumps(en) + '>>'
    return source, source + '\n\n\n\n<<set $_desc_CN to ' + dumps(zh) + '>>'


class Descriptions(unittest.TestCase):
    def setUp(self):
        self.tables = [table(["tall", "calm"], ["高个的", "沉静的"]),
                       table(["tall", "quiet"], ["高个的", "沉静的"]),
                       table(["blue", "tall"], ["蓝色的", "高个的"]),
                       table(["blue", "quiet"], ["蓝色的", "沉静的"])]
        self.labels = {"blue": "蓝色的", "tall": "高个的"}
        lines = list(pronouns.PERSON_LABELS.items())
        lookup = (d.PREFIX, '<<set _text_output to setup.other($description) || $description_CN>>')
        self.blocks = {
            pronouns.WIDGETS: [("person", [lookup, *lines]), ("monk", [lookup]), ("personsimple", lines)],
            d.GENERATION: [("generate", self.tables)],
        }
        self.entries = []
        self.hosts = []
        for name, blocks in self.blocks.items():
            path = d.PATH if name == d.GENERATION else pronouns.WIDGET_PATH
            text = "📌\n"
            for widget, group in blocks:
                text += '<<widget "' + widget + '">>\n'
                for en, zh in group:
                    self.entries.append(dict(f=en, t=zh, pN=name, fileName=Path(path).name, pos=utf16(text)))
                    text += en + "\n"
                text += "<</widget>>\n"
            self.hosts.append(dict(name=name, path=path, widget=True, body=text, kind="passage", host="exact"))
        self.witnesses = [(v["pos"], v["f"], v["t"]) for v in self.entries if v["pN"] == d.GENERATION]
        self.pin(pronouns, WIDGET_SHA256=sha(self.hosts[0]["body"]))
        self.pin(d, GENERATION_SHA=sha(self.hosts[1]["body"]), PERSON=self.entries[0]["pos"],
                 MONK=self.entries[4]["pos"], OLD_LOOKUP_SHA=sha(lookup[1]),
                 LABELS=tuple(e["pos"] for e in self.entries[1:4]),
                 TABLES_SHA=sha(dumps(self.witnesses)), MAP_SHA=sha(dumps(self.labels)))

    def pin(self, module, **values):
        p = patch.multiple(module, **values)
        p.start()
        self.addCleanup(p.stop)

    def corpus(self, tag=True):
        c = Corpus("0.1")
        for h in self.hosts:
            text, name = h["body"], h["name"]
            u = Unit(h["path"], "passage", name, ":: "+name+" [widget]", 1, text, text, "exact",
                     widget=tag or name != d.GENERATION)
            for n, e in enumerate(self.entries):
                if name == e["pN"]:
                    u.rows.append(dict(id=str(n), original=e["f"], name=name, path=h["path"], kind=u.kind,
                                       line=n+1, key="", position=e["pos"]-1, pos=e["pos"], host=u.host,
                                       context=u.context, body_hash=u.body_hash))
            c.add(u)
        return c

    def compare(self, case="ok"):
        items = deepcopy(self.entries)
        if case == "missing_table":
            items.pop()
        if case == "missing_sibling":
            del items[4]
        if case == "suffix":
            del items[1]
        if case == "moved":
            items[-1]["pos"] += 1
        if case == "stale":
            items[-1]["t"] = items[-1]["t"].replace("蓝色的", "别的")
        if case == "extra_write":
            items[-1]["t"] += "<<set $flag to 1>>"
        if case == "lookup":
            for item in [items[0], items[4]]:
                item["t"] += "<<run injected()>>"
        source = "dictionary" if case == "untrusted" else "mod"
        refs = list(from_mod({"typeB": {STORY: items[::-1], OUTPUT: []}}, source))
        for i, ref in enumerate(refs):
            ref["id"] = "ref-" + str(i)
        rows, _ = compare(self.corpus(case != "old_tag"), self.corpus(case != "new_tag"), refs)
        return rows, refs

    def test_only_person_changes_and_providers_remain_pending(self):
        rows, refs = self.compare()
        row, = [r for r in rows if r.get("person_description")]
        self.assertEqual(row["pos"], d.PERSON)
        self.assertEqual(len(row["person_description"]), 4)
        self.assertNotIn("description_CN", row["translation"])
        self.assertNotIn("setup.", row["translation"])
        self.assertNotIn("quiet", row["translation"])
        self.assertNotIn("calm", row["translation"])
        self.assertEqual(finalize("test", rows, refs, units=iter(self.hosts))[1]["history"],
                         {"retained": 6, "replaced": 1, "unresolved": 5})
        payload = compile_payload({"typeB": {}}, rows, refs)
        items = payload["typeB"][STORY]
        self.assertEqual(len(items), 7)
        self.assertNotIn(d.MONK, [e["pos"] for e in items])
        detached, = replay(payload).values()
        self.assertEqual(detached["context_deferred"], 7)
        expected = self.hosts[0]["body"].replace(d.PREFIX, row["translation"], 1)
        for en, zh in pronouns.PERSON_LABELS.items():
            expected = expected.replace(en, zh)
        result, = replay(payload, self.hosts).values()
        self.assertEqual(result["after"], sha(expected))

    def test_automatic_evidence_is_not_transferable(self):
        for case in ("missing_table", "missing_sibling", "suffix", "moved", "stale", "extra_write",
                     "lookup", "untrusted", "old_tag", "new_tag"):
            with self.subTest(case=case):
                rows, _ = self.compare(case)
                self.assertFalse(any(r["translation"] for r in rows if r["original"] == d.PREFIX))

    def test_extra_pronouns_require_an_explicit_review_of_an_existing_projection(self):
        rows, refs = self.compare()
        current, = [r for r in rows if r.get("person_description")]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out/"review").mkdir()
            args = SimpleNamespace(assist="pronouns", limit=None, dry_run=False, focus=[], review=None)
            view = assist(out, "v", dict(rows=rows, refs=refs, units=self.hosts), args, "")
            offer, = decisions(Path(view["csv"]))
            self.assertEqual(offer["source"], "auto")
            self.assertFalse(offer["action"] or offer["translation"])
            base = current["translation"]
            self.assertNotEqual(base, offer["suggestion"])
            self.assertEqual(offer["reference_text"], base)
            path = out/"choices.jsonl"
            for value in (offer["suggestion"].replace("高个的", "矮个的"),
                          offer["suggestion"].replace('"i"', '"z"'), base):
                write_lines(path, [dict(run="v", id=current["id"], action="approve", translation=value)])
                with self.assertRaises(Problem):
                    finalize("v", deepcopy(rows), refs, path, units=self.hosts)
            write_lines(path, [dict(run="v", id=current["id"], action="approve", translation=offer["suggestion"])])
            for units in (self.hosts[:1], self.hosts + [dict(kind="js", name="x.js", body='Macro.add("him", {})')]):
                with self.assertRaises(Problem):
                    finalize("v", deepcopy(rows), refs, path, units=units)
            _, stats = finalize("v", rows, refs, path, units=self.hosts)
            self.assertEqual(stats["review_actions"], 1)
            self.assertEqual(current["translation"], offer["suggestion"])
            payload = compile_payload({"typeB": {}}, rows, refs)
            replay(payload, self.hosts)
            replay(payload)
            current["translation"] = current["translation"].replace('"i"', '"z"')
            for units in (self.hosts, None):
                with self.assertRaises(Problem):
                    replay(compile_payload({"typeB": {}}, rows, refs), units)

    def title_example(self):
        ref = '<<set $unrelated to 1>><<set setup.NPCTitleList_cn_name to "baker,面包师|smith,铁匠">>'
        self.pin(d, _TITLES=("baker", "smith"), _TITLE_SOURCE=sha("donor"),
                 _TITLE_REFERENCE=sha(ref))
        return ref, d._role_text(dumps(self.labels)[1:-1], ref)

    def test_role_option_requires_bound_title_data_and_the_final_prefix(self):
        rows, refs = self.compare()
        ref, value = self.title_example()
        self.assertNotIn("unrelated", value)
        self.assertNotIn("setup.", value)
        prefix, = [r for r in rows if r.get("person_description")]
        host = self.hosts[0]
        pos = utf16(host["body"] + "\n")
        host["body"] += "\n" + d.ROLE
        self.pin(pronouns, WIDGET_SHA256=sha(host["body"]))
        self.pin(d, ROLE_POS=pos, _ROLE_OUTPUT=sha(value))
        target = dict(prefix, id="role", original=d.ROLE, pos=pos, decision="review",
                      person_description=None, translation="", refs=[], candidates=[])
        rows.extend([target, dict(target, id="table", original="donor", name="Widgets variablesStatic",
                                 pos=1405, path="04-Variables/variables-static.twee", state="same",
                                 old_id="old", origin="primary", refs=["source"])])
        refs.append(dict(refs[0], id="source", new_id="table", old_id="old", original="donor",
                         translation=ref, reason=""))
        self.assertEqual(d.role_option(rows, refs), value)
        for change in (dict(new_id="other"), dict(source="dictionary"), dict(translation=ref + " ")):
            self.assertIsNone(d.role_option(rows, refs[:-1] + [dict(refs[-1], **change)]))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"choices.jsonl"
            approval = dict(run="v", id="role", action="approve", translation=value)
            write_lines(path, [approval])
            final = deepcopy(rows)
            finalize("v", final, refs, path, units=self.hosts)
            with self.assertRaises(Problem):
                finalize("v", deepcopy(rows), refs[:-1], path, units=self.hosts)
            skip = dict(run="v", id=prefix["id"], action="skip", translation="")
            for actions in ([skip, approval], [approval, skip], [dict(approval, translation=value+" ")]):
                write_lines(path, actions)
                with self.assertRaises(Problem):
                    finalize("v", deepcopy(rows), refs, path, units=self.hosts)
            bundle = compile_payload({"typeB": {}}, final, refs)
            for units in (self.hosts, None):
                replay(bundle, units)
                broken = deepcopy(bundle)
                entries = broken["typeB"][STORY]
                entries[:] = [x for x in entries if x["pos"] != d.PERSON]
                with self.assertRaises(Problem):
                    replay(broken, units)

    def test_replay_and_review_reject_incomplete_or_tampered_pairs(self):
        rows, refs = self.compare()
        payload = compile_payload({"typeB": {}}, rows, refs)
        for hosts in (self.hosts[:1], self.hosts + self.hosts[1:],
                      [self.hosts[0], dict(self.hosts[1], body="changed")]):
            with self.assertRaises(Problem):
                replay(payload, hosts)
            with self.assertRaises(Problem):
                finalize("test", rows, refs, units=hosts)
        for case in ("sibling", "mapping", "guard", "suffix"):
            with self.subTest(case=case):
                altered = deepcopy(rows)
                prefix = next(r for r in altered if r.get("person_description"))
                if case == "sibling":
                    prefix["pos"] = d.MONK
                if case == "mapping":
                    prefix["translation"] = prefix["translation"].replace("高个的", "矮个的")
                if case == "guard":
                    prefix["translation"] = prefix["translation"].replace("=== 0", "=== 1")
                if case == "suffix":
                    next(r for r in altered if r["pos"] == d.LABELS[0])["translation"] = ""
                with self.assertRaises(Problem):
                    finalize("test", altered, refs, units=self.hosts)
                for units in (None, self.hosts):
                    with self.assertRaises(Problem):
                        replay(compile_payload({"typeB": {}}, altered, refs), units)

    @unittest.skipUnless(shutil.which("node"), "Node required for neutral expression simulation")
    def test_synthetic_expression_uses_only_the_current_actor(self):
        # Evaluate only the tool's template built from the synthetic inputs above.
        expression = d.project(self.witnesses)[len("<<set _text_output to "):-2]
        extra = d.extend(dict(decision="auto", person_description=["proof"], pos=d.PERSON,
                              original=d.PREFIX, translation=d.project(self.witnesses)))
        extra = extra[len("<<set _text_output to "):-2]
        _, role = self.title_example()
        role = role[len("<<set _text_output to "):-2]
        subprocess.run(["node", "-e", """
            const assert = require("node:assert/strict");
            const render = ($description, $role="normal", $npc_named=0, $pronoun="m",
                            $npcadult=1, $index=0, $NPCList=[{description:$description,
                                type:"human", role:$role, pronoun:$pronoun, adult:$npcadult}]) =>
                (""" + expression + """);
            assert.equal(render("tall"), "高个的");
            assert.equal(render("blue", "normal", 0, "f"), "蓝色的");
            for(const k of ["calm", "quiet", "unknown", "constructor", "__proto__", "toString", "", 1])
                assert.equal(render(k), k+" ");
            for(const args of [["tall","guide"], ["tall","normal",1], ["tall","normal",0,"n"]])
                assert.equal(render(...args), "tall ");
            const actors = [{description:"blue",type:"human",role:"normal",pronoun:"m",adult:1}];
            const before = JSON.stringify(actors);
            assert.equal(render("tall","normal",0,"m",1,0,actors), "tall ");
            assert.equal(render("blue","normal",0,"m",1,0,actors), "蓝色的");
            assert.equal(JSON.stringify(actors), before);
            const edited = ($description, $pronoun, $index=0, $npc_named=0, $role="normal",
                            $npcadult=1, $NPCList=[{description:$description,type:"human",role:$role,
                                                   pronoun:$pronoun,adult:$npcadult}]) => (""" + extra + """);
            for (const p of ["m", "f", "n", "t", "i"]) {
                assert.equal(edited("tall",p), "高个的");
                assert.equal(edited("tall",p,0,1), "tall ");
                assert.equal(edited("tall",p,0,0,"guide"), "tall ");
                assert.equal(edited("calm",p), "calm ");
                assert.equal(edited("tall",p,1), "tall ");
            }
            assert.equal(edited("tall","z"), "tall ");
            assert.equal(edited("blue","t",0,0,"normal",1,actors), "blue ");
            assert.equal(JSON.stringify(actors), before);
            const title = ($role, $description="tall", _text_output=$description+" ", $pronoun="f",
                           $npc_named=0, $npcadult=1, $index=0, $NPCList=[{description:$description,
                           adult:1,role:$role,pronoun:$pronoun,type:"human"}]) => (""" + role + """);
            assert.equal(title("baker"),"高个的面包师");
            assert.equal(title("smith","blue"),"蓝色的铁匠");
            assert.equal(title("smith","calm"),"calm smith");
            assert.equal(title("smith","tall","other "),"other smith");
            assert.equal(title("smith","tall","tall ","n"),"tall smith");
            assert.equal(title("smith","tall","tall ","f",1),"tall smith");
            for (const name of ["baker shop","guard","constructor","__proto__","toString"])
                assert.equal(title(name),"tall "+name);
        """], check=True)
