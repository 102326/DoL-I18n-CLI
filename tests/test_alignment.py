import json
import random
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

from dol_i18n.common import (STORY, OUTPUT, Problem, members, parse, utf16,
                            write_csv, write_json)
from dol_i18n.config import Project
from dol_i18n.dictionary import from_mod
from dol_i18n.matching import compare, account
from dol_i18n.pack import compile_payload, replay
from dol_i18n.pipeline import analyze, snapshot
from dol_i18n.sources import (astrals, codepoint, detect_version, extract,
                               inventory, offset16)
from dol_i18n.validation import check


def references(rows, output=()):
    data = list(from_mod({"typeB":{STORY:rows, OUTPUT:list(output)}}))
    for i, item in enumerate(data):
        item["id"] = "ref-"+str(i+1)
    return data


class Alignment(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.old=self.root/"old"
        self.new=self.root/"new"
        for p in (self.old,self.new):
            (p/"game").mkdir(parents=True)
            (p/"version").write_bytes(b"0.1.0")

    def source(self, first, second=None, name="ui.twee"):
        for folder, text in ((self.old,first),(self.new,first if second is None else second)):
            path=folder/"game"/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(text.encode())

    def corpus(self,path,host=None):
        files=inventory(path)
        return extract(path,detect_version(path,"",files),files,host)

    def project(self, **options):
        cfg=Project(old=self.old,new=self.new,output=self.root/"out",**options)
        return analyze(cfg,snapshot(cfg)[1],lambda *a,**kw:None)

    def test_independent_shuffles_with_historical_keys(self):
        self.source(":: File\nOpen\n:: Store\nOpen\n:: Q\nSave\n",
                    ":: Q\nSave\n:: File\nOpen\n:: Store\nOpen\n","path/ui.twee")
        context=self.root/"snap.json"
        csv=self.root/"utf8/path/ui.csv"
        en=["Open","Open","Save"]
        zh=["打开","营业中","保存"]
        rows=[[f"key{i}",word,zh[i]] for i,word in enumerate(en)]
        meta=[dict(key=f"key{i}",filepath="path\\ui.twee",passage=name,pos=0,original=en[i])
              for i,name in enumerate(["File","Store","Q"])]
        rng=random.Random(1228)
        for _ in range(40):
            rng.shuffle(rows)
            rng.shuffle(meta)
            write_csv(csv,["key","original","translation"],rows)
            write_json(context,meta)
            data,summary=self.project(dictionary=self.root/"utf8",snapshot=context)
            self.assertEqual(summary["decisions"],{"auto":3})
            self.assertEqual({r["name"]:r["translation"] for r in data["rows"]},
                             {"File":"打开","Store":"营业中","Q":"保存"})
        meta[0]["original"]="Changed"
        write_json(context,meta)
        with self.assertRaisesRegex(Problem,"原文不一致"):
            self.project(dictionary=self.root/"utf8",snapshot=context)

    def test_anonymous_duplicate_needs_context(self):
        self.source(":: File\nOpen\n:: Store\nOpen\n")
        path=self.root/"ui.csv"
        path.write_text("2_1_0|,Open,打开\n4_1_0|,Open,营业中\n",encoding="utf-8-sig")
        data,summary=self.project(dictionary=path)
        self.assertEqual(summary["decisions"],{"review":2})
        self.assertTrue(all("needs_snapshot" in r["issues"] for r in data["rows"]))
        path.write_bytes(b"key,Open,A\nkey,Open,B")
        with self.assertRaisesRegex(Problem,"重复键"):
            self.project(dictionary=path)

    def test_branch_change_and_ambiguity(self):
        a=':: Desk\n<<if $kind is "file">>\nOpen\n<</if>>\n'
        self.source(a,a.replace("file","shop"))
        pos=a.split("\n",1)[1].index("Open")
        refs=references([dict(f="Open",t="打开",pN="Desk",pos=pos)])
        rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
        item=next(r for r in rows if r["original"]=="Open")
        self.assertEqual(item["translation"],"")
        self.assertIn("context_changed",item["issues"])
        self.source(":: Desk\nOpen\nOpen\n")
        refs=references([dict(f="Open",t=t,pN="Desk",pos=p) for t,p in [("打开",0),("营业中",5)]])
        rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
        self.assertTrue(all(r["state"]=="ambiguous" and not r["translation"] for r in rows))

    def test_host_and_position(self):
        self.source("\ufeff:: Desk [widget] {\"position\":\"1,2\"}\r\n  📦📦📦📦📦\r\nOpen\r\n")
        host=self.root/"compiled.html"
        host.write_bytes('<tw-storydata><tw-passagedata name="Desk">📦📦📦📦📦\r\nOpen</tw-passagedata></tw-storydata>'.encode())
        src=self.corpus(self.old,host)
        row=next(r for r in src.rows() if r["original"]=="Open")
        self.assertEqual((row["position"],row["pos"],row["host"]),(8,11,"trimmed"))
        self.assertEqual(src.units[0].name,"Desk")
        host.write_text('<tw-passagedata name="Desk">Other &amp; new</tw-passagedata>',encoding="utf-8")
        wrong=self.corpus(self.old,host)
        self.assertTrue(all(r["pos"]<0 for r in wrong.rows()))
        body="a😀📦\r\nOpen\t"
        for i in range(len(body)+1):
            p=offset16(astrals(body),i)
            self.assertEqual(p,utf16(body[:i]))
            self.assertEqual(codepoint(astrals(body),p),i)
        self.assertEqual(codepoint(astrals(body),2),-1)

    def test_audit_independent(self):
        self.source(':: Desk\n<input placeholder="Name">\n<button title="Help"></button>\n'
                    '<<set $count = 42>>\n<!-- hidden -->\nOK\n<a title="X">X</a>\n')
        data,summary=self.project()
        missed={signal for a in data["audit"] if a["state"]=="missing" for signal in a["signals"]}
        self.assertTrue({"attr:title","attr:placeholder"}<=missed)
        self.assertEqual(summary["audit"]["possible_nontext"],1)
        self.assertEqual(sum(r["line"]==7 for r in data["rows"]),1)
        self.assertTrue(all(not r["translation"] for r in data["rows"]))

    def test_two_basename_js_vs_two_passages(self):
        self.source(":: A\nOpen\n",name="a/menu.twee")
        self.source(":: B\nOpen\n",name="b/menu.twee")
        for d in ("a","b"):
            self.source('node.textContent = "Open";',name=d+"/panel.js")
        refs=references([dict(pN=pn, f="Open",t=zh,pos=0,fileName="menu.twee") for pn,zh in
                         [("A","打开"),("B","营业中")]],
                        [dict(js=True,fileName="panel.js",pos=0,f='node.textContent = "Open";',
                              t='node.textContent = "打开";')])
        rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
        self.assertEqual(Counter(r["decision"] for r in rows),{"auto":2,"review":2})
        self.assertTrue(all("target_collision" in r["issues"] for r in rows if r["kind"]=="js"))
        self.assertEqual(Counter(r["status"] for r in account(refs,rows)),{"retained":2,"unresolved":1})

    def test_source_archive_and_unsafe_names(self):
        src=self.root/"v1.zip"
        with zipfile.ZipFile(src,"w") as z:
            z.writestr("export/version",b"v1.0.0")
            z.writestr("export/game/ui.tw",":: Desk\nOpen\n")
            z.writestr("export/tools/skip.js","ignored")
        c=self.corpus(src)
        self.assertEqual(c.version,"1.0.0")
        self.assertEqual([r["path"] for r in c.rows()],["ui.tw"])
        for names in [["../file"],["/boot.json"],["BOOT.json","boot.json"],["C:/folder/data"]]:
            with zipfile.ZipFile(src,"w") as z:
                for name in names:
                    z.writestr(name,"test")
            with zipfile.ZipFile(src) as z, self.assertRaises(Problem):
                members(z)
        with self.assertRaises(Problem):
            parse('{"key":1,"key":2}')

    def test_exact_replay_blocks_overlap_drift(self):
        p={"typeB":{STORY:[dict(f="Open",t="打开",pos=0,pN="Desk")], OUTPUT:[]}}
        unit=dict(kind="passage",name="Desk",body="Open",host="source")
        self.assertEqual(len(replay(p,[unit])),1)
        with self.assertRaises(Problem):
            replay(p,[dict(unit,body=" Open")])
        p["typeB"][STORY].append(p["typeB"][STORY][0])
        with self.assertRaises(Problem):
            replay(p,[unit])

    def test_structure_checks(self):
        for one,two,reason in [
            ("Hello $name","你好 $wrong","variable"),
            ("Total %d","共 %s","placeholder"),
            ("View {0}","查看","placeholder"),
            ('<<if $x>>OK','<<if $x > 1>>好',"macro"),
            ('<<link "Open" "File">>','<<link "开" "Shop">>',"macro"),
            ("[[Open->File]]","[[打开->Shop]]","link_target"),
            ('<a href="x">Go</a>','<a href="y">去</a>',"html"),
            ("<b>Save</b>","<b>保存","html"),
            ("Open\\n","打开","placeholder")]:
            self.assertIn(reason,check(one,two),(one,two))
        self.assertIn("script_structure",check('a="Open"','b="打开"',"js"))
        self.assertFalse(check('Hello $name %s','你好 $name %s'))
        self.assertFalse(check('[[Open->File]]','[[打开->File]]'))
        self.assertFalse(check('<span title="File">Open</span>','<span title="文件">打开</span>'))


    def test_complete_legacy_group_must_match(self):
        self.source(":: Desktop\nOpen\nSave\n")
        for position in (0,9):
            refs=references([dict(f="Open", t="打开", pos=0,pN="Desktop"),
                             dict(f="Save", t="保存", pos=position,pN="Desktop")])
            rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
            self.assertTrue(all("old_target_mismatch" in r["issues"] and
                                not r["translation"] for r in rows))

    def test_typeb_trimmed_group_projects_utf16_and_keeps_original_positions(self):
        self.source(":: Desk\n\n\nOpen\n📦\nSave\n")
        host = self.root/"host.html"
        host.write_text('<tw-passagedata name="Desk">Open\n📦\nSave</tw-passagedata>', encoding="utf-8")
        refs = references([dict(pN="Desk", f="Save", t="保存", pos=10),
                           dict(pN="Desk", f="Open", t="打开", pos=2)])
        rows, _ = compare(self.corpus(self.old, host), self.corpus(self.new, host), refs)
        self.assertEqual([r["pos"] for r in refs], [10, 2])
        self.assertEqual([r["raw"]["pos"] for r in refs], [10, 2])
        self.assertEqual([r.get("old_host_pos") for r in refs], [8, 0])
        self.assertEqual([r["status"] for r in account(refs, rows)], ["retained"]*2)
        payload = compile_payload({"typeB": {}}, rows, refs)
        self.assertEqual([r["pos"] for r in payload["typeB"][STORY]], [0, 8])
        replay(payload, [dict(kind="passage", name="Desk", body="Open\n📦\nSave", host="trimmed")])

    def test_typeb_projection_requires_versioned_mod_not_standalone_dictionary(self):
        self.source(":: Desk\n\nOpen\n")
        host = self.root / "host.html"
        host.write_text('<tw-passagedata name="Desk">Open</tw-passagedata>', encoding="utf-8")
        payload = {"typeB": {STORY: [dict(pN="Desk", f="Open", t="打开", pos=1)], OUTPUT: []}}
        standalone = self.root / "dictionary.json"
        write_json(standalone, payload)
        _, stats = self.project(old_host=host, new_host=host, dictionary=standalone)
        self.assertEqual(stats["decisions"], {"review": 1})
        self.assertFalse(stats["typeb_projected"])
        mod = self.root / "old.zip"
        for game, expected in [("=0.1.1", {}), ("^0.1.0", {}), ("=0.1.0", {"retained": 1})]:
            with self.subTest(game=game):
                boot = dict(name="ModI18N", version="demo", additionFile=["i18n.json"],
                            styleFileList=[], scriptFileList=[], tweeFileList=[], imgFileList=[],
                            dependenceInfo=[dict(modName="GameVersion", version=game)])
                with zipfile.ZipFile(mod, "w") as z:
                    z.writestr("boot.json", json.dumps(boot))
                    z.writestr("i18n.json", json.dumps(payload))
                _, stats = self.project(old_host=host, new_host=host, mod=mod)
                self.assertEqual(stats["typeb_projected"], expected)
                self.assertEqual(stats["decisions"], {"auto" if expected else "review": 1})

    def test_typeb_trimmed_group_rejects_guessing(self):
        self.source(":: Desk\n\nOpen\nSave\n")
        host = self.root/"host.html"
        host.write_text('<tw-passagedata name="Desk">Open\nSave</tw-passagedata>', encoding="utf-8")
        for positions, trusted, file in [((1, 5), True, "ui.twee"), ((1, 7), True, "ui.twee"),
                                         ((1, 6), False, "ui.twee"), ((1, 6), True, "other.twee")]:
            with self.subTest(positions=positions, trusted=trusted, file=file):
                refs = references([dict(pN="Desk", f="Open", t="打开", pos=positions[0], fileName=file),
                                   dict(pN="Desk", f="Save", t="保存", pos=positions[1], fileName=file)])
                rows, _ = compare(self.corpus(self.old, host), self.corpus(self.new, host),
                                  refs, trusted_version=trusted)
                self.assertFalse(any("old_host_pos" in r for r in refs))
                self.assertTrue(all("old_target_mismatch" in r["issues"] for r in rows))
        # A translation in a changed passage needs review despite a provable old position.
        self.source(":: Desk\n\nOpen\nSave\n", ":: Desk\n\nOpen\nClose\n")
        new_host = self.root/"new.html"
        new_host.write_text('<tw-passagedata name="Desk">Open\nClose</tw-passagedata>', encoding="utf-8")
        refs = references([dict(pN="Desk", f="Open", t="打开", pos=1)])
        rows, _ = compare(self.corpus(self.old, host), self.corpus(self.new, new_host), refs)
        self.assertIn("context_changed", next(r for r in rows if r["original"] == "Open")["issues"])
        self.assertFalse(any(r["translation"] for r in rows))

    def test_typeb_nearby_duplicate_and_overlapping_spans_are_not_repaired(self):
        self.source(":: Desk\n\nA A\n")
        host = self.root/"host.html"
        host.write_text('<tw-passagedata name="Desk">A A</tw-passagedata>', encoding="utf-8")
        for entries in [[("A", 1)], [("A A", 1), (" A", 2)]]:
            refs = references([dict(pN="Desk", f=en, t="测试", pos=pos) for en, pos in entries])
            rows, _ = compare(self.corpus(self.old, host), self.corpus(self.new, host), refs)
            self.assertFalse(any("old_host_pos" in r for r in refs))
            self.assertFalse(any(r["translation"] for r in rows))

    def test_typeb_js_adjustment_preserves_code_checks_and_manual_spans(self):
        label = 'node.textContent = "Open";'
        self.source(label, name="status.js")
        self.source(":: File\n\n<span>Open</span>\n")
        host = self.root/"host.html"
        host.write_text('<tw-storydata><script>/* twine-user-script #1: "game/status.js" */\n' +
                        label + '</script><tw-passagedata name="File">&lt;span&gt;Open&lt;/span&gt;'
                        '</tw-passagedata></tw-storydata>', encoding="utf-8")
        for translated, allowed in [(label.replace("Open", "打开"), True), ('node.hidden = "打开";', False)]:
            refs = references([dict(pN="File", f="Open", t="打开", pos=7)],
                              [dict(js=True, fileName="status.js", f=label, t=translated, pos=0)])
            rows, _ = compare(self.corpus(self.old, host), self.corpus(self.new, host), refs)
            self.assertEqual([r.get("old_host_pos") for r in refs], [6, 1])
            self.assertEqual(next(r for r in rows if r["origin"]=="package_only")["translation"], "打开")
            script = next(r for r in rows if r["kind"]=="js")
            self.assertEqual(bool(script["translation"]), allowed)
            if not allowed:
                self.assertIn("script_structure", script["issues"])

    def test_archive_specific_utf8_and_legacy_folders(self):
        self.source(":: File\nOpen\n")
        archive=self.root/"translations.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("utf8/ui.csv","2_1_0|,Open,打开".encode("utf-8-sig"))
            z.writestr("utf8/移除文件/old/ui.csv","2_1_0|,Open,旧版")
            z.writestr("utf16/ui.csv","2_1_0|,Open,冲突".encode("utf-16"))
        data,summary=self.project(dictionary=archive)
        self.assertEqual(summary["reference_count"],1)
        self.assertEqual(data["rows"][0]["translation"],"打开")

    def test_javascript_comments_regex_and_code(self):
        self.source('const label = /title="Help"/;\n// display: "False text"\nnode.textContent="Save";\n',
                    name="ui.js")
        rows=self.corpus(self.old)
        self.assertEqual([r["line"] for r in rows.rows()],[3])
        self.assertFalse(any(r["state"]=="missing" for r in rows.audit))
        self.assertIn("script_structure",check('const title=/a="Help"/;','const title=/a="帮助"/;',"js"))
        self.assertIn("macro",check('<<link $label "File">>','<<link $label "Shop">>'))

    def test_nontext_never_counted_as_reuse(self):
        self.source(":: Store\n<<set $x = 42>>\n")
        refs=references([dict(pN="Store", f="<<set $x = 42>>",t="<<set $x = 7>>",pos=0)])
        rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
        self.assertIn("possible_nontext",rows[0]["issues"])
        self.assertEqual(rows[0]["translation"],"")

    def test_manual_item_not_in_primary_extraction(self):
        self.source(":: File\n<span>Open</span>\n")
        refs=references([dict(pN="File",f="Open",t="打开",pos=6)])
        rows,_=compare(self.corpus(self.old),self.corpus(self.new),refs)
        item=next(r for r in rows if r["origin"]=="package_only")
        self.assertEqual(item["translation"],"打开")
        self.assertEqual(account(refs,rows)[0]["status"],"retained")

    def test_pair_of_cold_and_hot(self):
        from dol_i18n.observe import series
        one=dict(cache="miss",selection=[{"name":"ModI18N"}],game="1.0",entries={"exact":1},started_at=1,captured_at=2)
        two=dict(one,cache="hit",started_at=3,captured_at=4)
        self.assertTrue(series([one,two],True)["passed"])
        with self.assertRaises(Problem):
            series([one,dict(two,started_at=1)],True)
        with self.assertRaises(Problem):
            series([two,two],True)
        with self.assertRaisesRegex(Problem, "没有读到游戏版本"):
            series([dict(one,game=""),dict(two,game="")],True)
        with self.assertRaises(Problem):
            series([one,dict(two,game="2.0")],True)

    def test_compiled_js_positions_and_host_only_collisions(self):
        label = 'node.textContent = "Open";'
        js = "// 📦\n" + label + "\n"
        self.source(js, name="widgets/status.js")
        self.source(":: Menu\nShow\n")
        host = self.root / "story.html"
        marker = '/* twine-user-script #1: "game\\widgets\\status.js" */'
        def write_host(text):
            # Decoy outside of the story must not merge with the script collection.
            page = ('<script>/* twine-user-script #3: "status.js" */ignored</script>'
                    '<tw-storydata hidden><script type="text/twine-javascript">' + text +
                    '</script><tw-passagedata name="Menu">Show</tw-passagedata></tw-storydata>')
            host.write_bytes(page.encode())
        raw = "\n" + js + "\n"
        write_host(marker + raw + '/* twine-user-script #2: "extra.js" */\n')
        corpus = self.corpus(self.new, host)
        row = next(r for r in corpus.rows() if r["kind"] == "js")
        self.assertEqual(row["pos"], utf16(raw[:raw.index(label)]))
        self.assertEqual(row["host"], "trimmed")
        self.assertTrue(any(w["code"] == "HOST_ONLY_JS" for w in corpus.warnings))
        refs = references([], [dict(js=True, fileName="status.js", pos=row["pos"],
                                    f=label, t='node.textContent = "打开";')])
        rows, _ = compare(self.corpus(self.old,host), corpus, refs)
        self.assertEqual(next(r for r in rows if r["kind"]=="js")["decision"], "auto")
        for content, code in (
            (marker + raw + '/* twine-user-script #2: "b/status.js" */' + raw, "HOST_SCRIPT_COLLISION"),
            (marker + raw.replace("Open", "Other"), "HOST_DIFFERENT"),
            ("", "HOST_MISSING")
        ):
            write_host(content)
            corpus = self.corpus(self.new, host)
            self.assertTrue(any(w["code"] == code for w in corpus.warnings))
            self.assertTrue(all(r["pos"] < 0 for r in corpus.rows() if r["kind"] == "js"))
