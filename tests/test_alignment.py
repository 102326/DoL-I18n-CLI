import json
import random
import tempfile
import unittest
import zipfile
from collections import Counter
from html import escape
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

    def _desk_host(self, body, file="desk.html"):
        path = self.root/file
        path.write_bytes(('<tw-passagedata name="Desk">'+escape(body)+'</tw-passagedata>').encode())
        return path

    def _branch(self, left, right, text="Check the register.", translated="查看登记簿。",
                *, header=":: Desk", tags="", trusted=True, source="mod", old_host=True,
                new_host=True, pos_delta=0):
        self.source(header+"\n"+left+"\n", header+"\n"+right+"\n")

        def host(label, body):
            path = self.root/(label+".html")
            html = ('<tw-storydata><tw-passagedata name="Desk" tags="'+tags+'">'+escape(body)+
                    '</tw-passagedata></tw-storydata>')
            path.write_bytes(html.encode())
            return path

        before = self.corpus(self.old, host("before", left) if old_host else None)
        after = self.corpus(self.new, host("after", right) if new_host else None)
        item = dict(f=text, t=translated, pN="Desk", pos=utf16(left[:left.index(text)])+pos_delta, extra=7)
        refs = references([item])
        refs[0]["source"] = source
        rows, _ = compare(before, after, refs, trusted_version=trusted)
        row = next((r for r in rows if r["original"] == text), None)
        return row, rows, refs

    def test_local_widget_inheritance(self):
        left = ('<<widget "menu">>\n<<if $open>>\nCheck the register.\n<</if>>\n<</widget>>\n'
                '<<widget "other">>\nOld caption.\n<</widget>>')
        right = left.replace("Old caption.", "New caption.")

        def run(a=left, b=right, **options):
            return self._branch(a, b, header=":: Desk [widget]", tags="widget", **options)[0]

        row = run()
        self.assertEqual(row["decision"], "auto")
        self.assertEqual(row["widget_proof"]["widget"], "menu")
        self.assertEqual(row["widget_proof"]["changed"], ["other"])
        for edit in (right.replace("$open", "$closed"), right.replace("<<if", "<<person2>>\n<<if"),
                     right.replace("<</if>>", "<</if>>\n<<set $open to false>>"),
                     right.replace("other", "menu"), right.replace("New caption.", "<<menu>>"),
                     right.replace("New caption.", "Check the register.")):
            with self.subTest(edit=edit):
                self.assertNotEqual(run(b=edit)["decision"], "auto")
        for token in ("<<other>>", "<<timed 1s>>", '<<include "Test">>', "<!--"):
            with self.subTest(token=token):
                self.assertNotEqual(run(left.replace("<<if", token+"\n<<if"),
                                        right.replace("<<if", token+"\n<<if"))["decision"], "auto")
        for name, value in (("dynamic", "<<run eval(_text)>>"), ("nested", '<<widget "third">>'),
                            ("delayed", "<<defer>>"), ("bad_close", "<</widget>>")):
            with self.subTest(name=name):
                self.assertNotEqual(run(b=right.replace("New caption.", value))["decision"], "auto")
        for suffix in ('<<link [[Next|Road]]>><</link>>', '<<print _item.name or _item.id>>'):
            other = left.replace("Old caption.", suffix)
            self.assertEqual(run(other, other.replace("Road", "Trail") if "Road" in suffix
                                 else right)["decision"], "auto")
        for change in ("<<set $open to false>>", "<<person2>>", "<<print changeActor()>>"):
            with self.subTest(change=change):
                self.assertNotEqual(run(b=right.replace("New caption.", change))["decision"], "auto")
        def with_helper(body):
            return body.replace("<<if", "<<helper>>\n<<if") + (
                '\n<<widget "helper">>\n<<other>>\n<</widget>>')
        self.assertNotEqual(run(with_helper(left), with_helper(right))["decision"], "auto")
        self.assertNotEqual(self._branch(left, right, header=":: Desk [widget]")[0]["decision"], "auto")
        self.assertNotEqual(run(translated="查看 $register")["decision"], "auto")
        for option in (dict(old_host=False), dict(new_host=False), dict(trusted=False)):
            self.assertNotEqual(run(**option)["decision"], "auto")

    def test_exclusive_branch_relocates_by_utf16_and_round_trips(self):
        left = ('📚\n<<if $open>>\nQuiet morning.\n<<elseif $staff>>\n<<if $ready>>\n'
                'Welcome.\nCheck the register.\nGoodbye.\n<</if>>\n<<else>>\nWait.\n<</if>>')
        right = left.replace("Quiet morning.", "A very quiet morning.")
        row, rows, refs = self._branch(left, right)
        self.assertEqual((row["decision"], row["translation"]), ("auto", "查看登记簿。"))
        self.assertEqual(row["branch_proof"], dict(block=3, arm=5, changed_arm=3, edit=4))
        self.assertEqual(account(refs, rows)[0]["status"], "retained")
        data = compile_payload({"typeB":{}}, rows, refs)
        item, = data["typeB"][STORY]
        self.assertEqual((item["pos"],item["extra"]),(utf16(right[:right.index(item["f"])]),7))
        result, = replay(data,[dict(name="Desk",kind="passage",host="trimmed",body=right)]).values()
        from dol_i18n.common import sha
        self.assertEqual(result["after"], sha(right.replace(item["f"],item["t"])))

    def test_branch_equal_neighbours_do_not_prove_actor_condition_or_data_flow(self):
        left = ('<<if $open>>\nQuiet morning.\n<<else>>\n<<person1>>\n'
                '<<set _count to 1>>\nWelcome.\nCheck the register.\nGoodbye.\n<</if>>')
        positive = left.replace("Quiet morning.", "Busy morning.")
        self.assertEqual(self._branch(left, positive)[0]["decision"], "auto")
        for before, after in [
            ("$open", "$staff"), ("person1", "person2"), ("1>>\nWelcome", "2>>\nWelcome"),
            ("_count", "_limit"), ("person1", 'person1 "Sam"'), ("Quiet morning.", "<<his>> morning."),
            ("Quiet morning.", "<<set $open to false>>"), ("Quiet morning.", "[[Morning|Lobby]]"),
            ("Quiet morning.", "?his morning."), ("Quiet morning.", "Morning.\nQuiet."),
        ]:
            with self.subTest(before=before, after=after):
                r = self._branch(left,left.replace(before,after))[0]
                self.assertIn("context_changed",r["issues"])
                self.assertNotIn("branch_proof",r)
        for options in [dict(header=":: Desk [widget]"), dict(tags="widget"), dict(trusted=False),
                        dict(source="dictionary"), dict(old_host=False), dict(new_host=False),
                        dict(pos_delta=4), dict(translated="<<set $flag to 1>>登记簿。")]:
            with self.subTest(options=options):
                self.assertEqual(self._branch(left, positive, **options)[0]["decision"], "review")

    def test_branch_proof_rejects_false_boundaries_and_repeated_targets(self):
        left = '<<if $open>>\nQuiet morning.\n<<else>>\nWelcome.\nCheck the register.\nGoodbye.\n<</if>>'
        for case in [
            left.replace("<<else>>",""), left.replace("<</if>>",""),
            left.replace("<<else>>","<<else>>\n<<else>>"),
            left.replace("<<else>>",'<</if>>\n<<if $other>>'),
            left.replace("<<else>>",'<<print "<<else>>">>'),
            left.replace("Quiet morning.", "Quiet morning.\n<<if($active)>>"),
            left.replace("<<else>>", "<<endif>>\n<<else>>"),
            left.replace("<<else>>", "  <<else>> suffix"),
            left.replace("Quiet morning.", "Check the register.\nQuiet morning."),
            '<<widget "example">>\n'+left+'\n<</widget>>',
            '<script>\n'+left+'\n</script>', '/*\n'+left+'\n*/',
            '<<link "Go">>\n'+left+'\n<</link>>', '<<for $i to 0; $i lt 2; $i++>>\n'+left+'\n<</for>>',
            '<<unknown>>\n'+left+'\n<</unknown>>', '[[\n'+left+'\n|Other]]',
            '<<unknown>>\n'+left+'\n<<endunknown>>',
            '<span title="\n'+left+'\n">', '<<set _s to `\n'+left+'\n`>>',
        ]:
            with self.subTest(case=case):
                row, rows, refs = self._branch(case,case.replace("Quiet morning.", "Busy morning."))
                self.assertEqual(account(refs, rows)[0]["status"], "unresolved")
                if row:  # A comment may be omitted by the extractor altogether.
                    self.assertEqual(row["decision"], "review")
                    self.assertNotIn("branch_proof", row)

    def test_branch_cannot_be_combined_with_another_edit_or_changed_call(self):
        line = "<<He>> checks the register."
        left = '<<if $open>>\nQuiet morning.\n<<else>>\nWelcome.\n'+line+'\nGoodbye.\n<</if>>'
        right = left.replace("Quiet morning.", "Busy morning.")
        target = "<<He>>查看登记簿。"
        self.assertEqual(self._branch(left, right, line, target)[0]["decision"], "auto")
        for after, translated in [
            (right.replace("Welcome.", "Welcome back."), target),
            (left.replace("Welcome.", "Welcome back."), target),
            (right, "查看登记簿。"), (right, "<<He>>查看登记簿。//"),
            (right, "<<He>>查看 ?his 登记簿。"), (right, '<<He "Sam">>查看登记簿。'),
            (right, "登记簿前，<<He>>正在查阅。"),
        ]:
            with self.subTest(after=after, translated=translated):
                self.assertEqual(self._branch(left, after, line, translated)[0]["decision"], "review")

    def test_exact_repeat_joins_records_by_utf16_and_round_trips(self):
        from dol_i18n.review import template
        text = "Open\n📚\nOpen\nOpen"
        source = ":: Desk\n\n"+text+"\n"
        self.source(source, ":: Other\nDifferent\n"+source)
        host = self._desk_host(text)
        # Each record has different metadata. A successful import must preserve
        # the original associations even when the list and line numbers move.
        items = [dict(pN="Desk", f="Open", t="打开", pos=n+1, hint=str(n))
                 for n in (13, 0, 8)]
        mod = self.root/"old.zip"
        boot = dict(name="ModI18N", version="demo", additionFile=["i18n.json"],
                    styleFileList=[], scriptFileList=[], tweeFileList=[], imgFileList=[],
                    dependenceInfo=[dict(modName="GameVersion", version="=0.1.0")])
        with zipfile.ZipFile(mod, "w") as z:
            z.writestr("boot.json", json.dumps(boot))
            z.writestr("i18n.json", json.dumps({"typeB": {STORY:items, OUTPUT:[]}}))
        data, stats = self.project(old_host=host, new_host=host, mod=mod)
        group = [r for r in data["rows"] if r["name"]=="Desk" and r["original"]=="Open"]
        self.assertEqual([r["translation"] for r in group], ["打开"]*3)
        self.assertEqual(stats["exact_repeats"], {"groups":1, "entries":3})
        self.assertEqual(stats["typeb_projected"], {"retained":3})
        self.assertEqual(stats["history"], {"retained":3})
        self.assertFalse([r for r in data["retired"] if r["original"]=="Open"])
        self.assertFalse([r for r in template("test", data["rows"], data["refs"], data["ledger"])
                          if r["id"].startswith("ref-") or r["original"]=="Open"])
        for row in group:
            ref, = [r for r in data["refs"] if r["new_id"]==row["id"]]
            self.assertEqual((ref["old_id"], ref["old_host_pos"], ref["raw"]["pos"]),
                             (row["old_id"], row["pos"], row["pos"]+1))
            self.assertEqual((row["repeat_count"], row["refs"], row["issues"]), (3, [ref["id"]], []))
        output = compile_payload({"typeB":{}}, data["rows"], data["refs"])
        self.assertEqual([(e["pos"], e["hint"]) for e in output["typeB"][STORY]],
                         [(0,"0"), (8,"8"), (13,"13")])
        self.assertEqual(next(iter(replay(output, data["units"]).values()))["count"], 3)

    def test_exact_repeat_fails_as_a_group(self):
        text = "Open\nOpen"
        host = self._desk_host(text)
        a = dict(pN="Desk", pos=0, f="Open", t="打开")
        b = dict(a, pos=5)
        self.source(":: Desk\n"+text)
        for kind, items in [
            ("missing", [a]), ("different meaning", [a, dict(b,t="营业中")]),
            ("blank", [a, dict(b,t="")]), ("duplicate", [a,a,b]),
            ("drift", [a,dict(b,pos=4)]), ("wrong file", [a,dict(b,fileName="other.twee")]),
            ("bad tag", [a,dict(b,js=True)]), ("target conflict", [a,b,dict(a,f="pen",pos=1)]),
        ]:
            with self.subTest(kind=kind):
                refs = references(items)
                rows, _ = compare(self.corpus(self.old,host),self.corpus(self.new,host),refs)
                self.assertTrue(all(r["decision"]=="review" for r in rows if r["original"]=="Open"))
                self.assertFalse(any(r.get("new_id") for r in refs if r["original"]=="Open"))
        for left, right, trusted, src in [(None,host,True,"mod"), (host,None,True,"mod"),
                                          (host,host,False,"mod"), (host,host,True,"dictionary")]:
            with self.subTest(left=left,right=right,trusted=trusted,source=src):
                refs = references([a,b])
                for item in refs:
                    item["source"] = src
                rows, _ = compare(self.corpus(self.old,left), self.corpus(self.new,right), refs,
                                  trusted_version=trusted)
                self.assertTrue(all("ambiguous" in r["issues"] for r in rows))
        for suffix, label in [("\nOpen","count"), ("\nNew","context"), ("","header")]:
            with self.subTest(change=label):
                second = (":: Desk [changed]\n" if label=="header" else ":: Desk\n")+text+suffix
                self.source(":: Desk\n"+text,second)
                other = self._desk_host(text+suffix, "next.html")
                rows, _ = compare(self.corpus(self.old,host), self.corpus(self.new,other), references([a,b]))
                self.assertTrue(all("ambiguous" in r["issues"] for r in rows if r["original"]=="Open"))

    def test_exact_repeat_is_scoped_and_rejects_an_adjacent_hit(self):
        self.source(":: Desk\nOpen\nOpen\n:: Shop\nOpen\nOpen\n:: Tiny\nA\nA")
        host = self.root/"compiled.html"
        host.write_bytes(b'<tw-passagedata name="Desk">Open\nOpen</tw-passagedata>'
                         b'<tw-passagedata name="Shop">Open\nOpen</tw-passagedata>'
                         b'<tw-passagedata name="Tiny">A\nA</tw-passagedata>')
        refs = references([dict(pN=name, f=text, t=translation, pos=pos)
                           for name, text, translation in (("Desk","Open","打开"), ("Shop","Open","营业中"),
                                                           ("Tiny","A","甲"))
                           for pos in (0,len(text)+1)])
        rows, _ = compare(self.corpus(self.old,host), self.corpus(self.new,host), refs)
        self.assertEqual(Counter((r["name"],r["decision"],r["translation"]) for r in rows),
                         {("Desk","auto","打开"):2, ("Shop","auto","营业中"):2, ("Tiny","review",""):2})
        self.assertTrue(all(r["issues"]==["ambiguous"] for r in rows if r["name"]=="Tiny"))

    def test_exact_repeat_checks_each_consumer_before_committing(self):
        # One identical physical line is a display value, the other is a program key.
        text = '<<print either(\n"Open",\n"Close")>>\n<<run select(\n"Open",\n"Close")>>'
        self.source(":: Desk\n"+text)
        host = self._desk_host(text)
        refs = references([dict(pN="Desk", f='"Open",', t='"打开",', pos=n)
                           for n in (text.index('"Open"'),text.rindex('"Open"'))])
        rows, _ = compare(self.corpus(self.old,host),self.corpus(self.new,host), refs)
        choices = [r for r in rows if r["original"]=='"Open",']
        self.assertEqual([r["origin"] for r in choices], ["primary","primary"])
        self.assertEqual(["macro" in r["issues"] for r in choices], [False,True])
        self.assertTrue(all(r["decision"]=="review" for r in choices))
        self.assertFalse(any(r.get("new_id") for r in refs))

    def test_exact_repeat_blocks_overlapping_independent_spans(self):
        self.source(":: Desk\nOpen\nOpen")
        host = self._desk_host("Open\nOpen")
        refs = references([dict(pN="Desk", f="Open", t="打开", pos=n) for n in (0,5)] +
                          [dict(pN="Desk", f="pen", t="笔", pos=6)])
        refs[-1]["source"] = "dictionary"
        rows, _ = compare(self.corpus(self.old,host), self.corpus(self.new,host), refs)
        self.assertEqual([r["original"] for r in rows if r["decision"]=="auto"], ["pen"])
        self.assertFalse(any(r.get("new_id") for r in refs[:2]))

    def test_exact_repeat_js_requires_unique_compiled_target(self):
        statement = 'node.textContent = "Save";'
        script = statement+"\n"+statement
        self.source(script, name="a/panel.js")
        host = self.root/"js.html"
        block = '/* twine-user-script #1: "a/panel.js" */'+script
        for collision in (False, True):
            with self.subTest(collision=collision):
                content = block + (block.replace("a/panel", "b/panel") if collision else "")
                host.write_bytes(('<tw-storydata><script>'+content+'</script>'
                                  '<tw-passagedata name="P">Test</tw-passagedata></tw-storydata>').encode())
                refs = references([], [dict(js=True,fileName="panel.js",pos=n,f=statement,
                                             t='node.textContent = "保存";') for n in (len(statement)+1,0)])
                rows, _ = compare(self.corpus(self.old,host),self.corpus(self.new,host),refs)
                self.assertEqual([r["decision"] for r in rows], ["review" if collision else "auto"]*2)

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

    def test_menu_title_reaches_auto_but_selection_key_does_not(self):
        label = '<<startOptionsComplexityButton "Basic" "default">>'
        tab = '<<subsectionSettingsTabButton "Music" "music">>'
        self.source(":: Desk\n"+label+"\n"+tab+"\n")
        refs = references([dict(f=label, t=label.replace("Basic", "基础"), pos=0, pN="Desk"),
                           dict(f=tab, t=tab.replace("music", "音乐"), pos=len(label)+1, pN="Desk")])
        rows, _ = compare(self.corpus(self.old), self.corpus(self.new), refs)
        self.assertEqual([(r["decision"], r["issues"]) for r in rows],
                         [("auto", []), ("review", ["macro"])])

    def test_macro_display_slots(self):
        for original, translated in [
            ('<<settingsTabButton "View" "view">>', '<<settingsTabButton "显示" "view">>'),
            ('<<insufficientStat "skill" "to enter" "blue">>', '<<insufficientStat "skill" "进入" "blue">>'),
            ('<<numberStepper "Width" $size "width">>', '<<numberStepper "宽度" $size "width">>'),
            ('<<option "Light" "day" selected>>', '<<option "浅色" "day" selected>>'),
            ('<<print either("Yes", "No")>>', '<<print either("是", "否")>>'),
            ('<<print either(`Yes`, `No`, )>>', '<<print either(`是`, `否`, )>>'),
            ('<<print ["Yes", "No"][random(0,1)]>>', '<<print ["是", "否"][random(0,1)]>>'),
            ('<<= ($mode is "day" ? "Light" : "Dark")>>', '<<= ($mode is "day" ? "浅色" : "深色")>>'),
            ('<<= ready("key") ? "Go" : _n > 0 ? "Wait" : "End">>',
             '<<= ready("key") ? "走" : _n > 0 ? "等" : "完">>'),
            ('<<print "Time: " + $hour + " h">>', '<<print "时间: " + $hour + " 时">>'),
            ('<<link `_open ? "Hide" : "Show"`>>', '<<link `_open ? "隐藏" : "显示"`>>'),
            ("<<- _n gt 1 ? 'Boxes' : 'Box'>>", "<<- _n gt 1 ? '箱子' : '箱子'>>"),
            ('<<link [[Read <<icon>> here|Book][$read = true]]>>',
             '<<link [[在这里阅读 <<icon>>|Book][$read = true]]>>'),
            ('<<button "Open <<icon>>" "Desk">>', '<<button "打开 <<icon>>" "Desk">>'),
            ('<<print "A >> B">>', '<<print "甲 >> 乙">>'),
        ]:
            with self.subTest(original=original):
                self.assertEqual(check(original, translated), [])

    def test_macro_execution_arguments_stay_locked(self):
        for original, changed in [
            ('<<option "red">>', '<<option "红">>'),
            ('<<option "red" selected>>', '<<option "红" selected>>'),
            ('<<option "red" "selected">>', '<<option "红" "selected">>'),
            ('<<option "Red" "red">>', '<<option "红" "红">>'),
            ('<<insufficientStat "skill" "go">>', '<<insufficientStat "技能" "前进">>'),
            ('<<skill_difficulty $n "Dance" 1 4>>', '<<skill_difficulty $n "舞蹈" 1 4>>'),
            ('<<pluralise $n "box">>', '<<pluralise $n "箱">>'),
            ('<<set _text_output to "day">>', '<<set _text_output to "白天">>'),
            ('<<set setup.tips.general to [get("key")]>>', '<<set setup.tips.general to [get("键")]>>'),
            ('<<set setup.tips.general to ["Go"]>>', '<<set setup.tips.other to ["走"]>>'),
            ('<<run select("key")>>', '<<run select("键")>>'),
            ('<<other "Mode">>', '<<other "模式">>'),
            ('<<He>>', '<<he>>'),
            ('<<print ready("key") ? "Go" : "No">>', '<<print ready("键") ? "走" : "否">>'),
            ('<<print save($x ? "key" : "id")>>', '<<print save($x ? "键" : "编号")>>'),
            ('<<print "word" + $value is "result">>', '<<print "词" + $value is "结果">>'),
            ('<<link `_kind is "key" ? "Go" : "No"`>>', '<<link `_kind is "键" ? "走" : "否"`>>'),
            ('<<if $x is "key">>Go<</if>>', '<<if $x is "键">>走<</if>>'),
            ('<<print "key" is $mode ? "OK" : "No">>', '<<print "键" is $mode ? "好" : "否">>'),
            ('<<print choose("key")>>', '<<print choose("键")>>'),
            ('<<= $kind to $mode ? "day" : "night">>', '<<= $kind to $mode ? "昼" : "夜">>'),
            ('<<print ["A","B"][random(0,1)]>>', '<<print ["甲","乙"][random(1,1)]>>'),
            ('<<print either(`A`,`B`)>>', '<<print either(`甲`,`${x()}`)>>'),
            ('<<print `${a()}`>>', '<<print `${b()}`>>'),
            ('<<= either("A", $map["B"])>>', '<<= either("甲", $map["乙"])>>'),
            ('<<= $mode = $light ? "day" : "night">>', '<<= $mode = $light ? "昼" : "夜">>'),
            ('<<link `getLabel("red")` "Book">>', '<<link `getLabel("红")` "Book">>'),
            ('<<link [[Go <<icon>>|Book]]>>', '<<link [[去 <<icon>>|Shop]]>>'),
            ('<<link [[Go <<icon>>|Book]]>>', '<<link [[去 <<run f()>>|Book]]>>'),
            ('<<link [[setup.name()|Book]]>>', '<<link [[setup.save()|Book]]>>'),
            ('<<link [[Read|Book]]>>', '<<link [[reset()|Book]]>>'),
            ('<<link [[`A`|Book]]>>', '<<link [[`B`|Book]]>>'),
            ('<<link [[Go|Book][$read = true]]>>', '<<link [[去|Book][$read = false]]>>'),
            ('<<link "Open" "Book">>', '<<link "<img src=x>" "Book">>'),
            ('<<link "Go>>" "Book">>', '<<link "去>>" "Shop">>'),
            ('<<button "Press', '<<button "点击'),
            ('<<print either("$a","$b")>>', '<<print either("$b","$a")>>'),
        ]:
            with self.subTest(original=original):
                self.assertIn("macro", check(original, changed))

    def test_macro_context_across_lines_and_partial_typeb_records(self):
        from dol_i18n.review import finalize
        body = ('📚\n<<print either(\n"Left",\n"Right")>>\n'
                '<<set $state to {\nkey: "mode",\nvalue: "auto"\n}>>\n'
                '<<run change(\n"mode")>>\n<<link "Desk" "File">>')
        self.source(":: Desk\n"+body+"\n")
        unit = dict(kind="passage", name="Desk", body=body, host="exact")
        pairs = [('"Left",', '"左",'), ('"Right")>>', '"右")>>'),
                 ('key: "mode",', 'key: "模式",'), ('value: "auto"', 'value: "auto", enabled: true'),
                 ('"mode")>>', '"模式")>>'), ("File", "文件")]
        records = [dict(f=f, t=t, pos=utf16(body[:body.index(f)]), pN="Desk") for f, t in pairs]
        refs = references(records)
        rows, _ = compare(self.corpus(self.old), self.corpus(self.new), refs)
        by_text = {row["original"]:row for row in rows}
        for i, (f,t) in enumerate(pairs):
            with self.subTest(f=f):
                row = by_text[f]
                payload = {"typeB":{STORY:[records[i]], OUTPUT:[]}}
                if i < 2:
                    self.assertEqual(row["decision"], "auto")
                    replay(payload, [unit])
                    continue
                self.assertIn("macro", row["issues"])
                path = self.root/"review.jsonl"
                path.write_text(json.dumps(dict(run="r", id=row["id"], action="accept"))+"\n",
                                encoding="utf8")
                with self.assertRaises(Problem) as err:
                    finalize("r", rows, refs, path, units=[unit])
                self.assertEqual(err.exception.code, "TRANSLATION_INVALID")
                with self.assertRaises(Problem) as err:
                    replay(payload, [unit])
                self.assertEqual(err.exception.code, "UNSAFE_TEXT")

    def test_macro_matrix_is_not_a_wiki_link(self):
        from dol_i18n.validation import PassageChecks
        for fragment in ('[["start"],\n["mode"]]', '[[1, 2].random(), $x],\n["mode"]'):
            body = '<<set _rules to '+fragment+'>>'
            record = dict(name="Desk", kind="passage", pos=body.index("mode"), original="mode")
            checks = PassageChecks([("Desk", body)])
            self.assertIn("macro", checks.check(record, "模式"))

    def test_macro_widget_local_output_requires_a_display_consumer(self):
        item = '<<set _text_output to "Open">>'
        for consumer, allowed in [
            ('<<print _text_output>>', True),
            ('<<print _text_output>><<if _text_output is "Open">><</if>>', False),
            ('<<print _text_output>><<run use(T.text_output)>>', False),
            ('<<goto _text_output>>', False),
            ('<<print _text_output>><<custom>>', False),
            ('', False),
        ]:
            with self.subTest(consumer=consumer):
                prefix = '<<widget "message">>\n'
                body = prefix + item + "\n" + consumer + "\n<</widget>>"
                self.source(":: Desk [widget]\n"+body+"\n")
                record = dict(f=item, t=item.replace("Open", "打开"), pos=len(prefix), pN="Desk")
                rows, _ = compare(self.corpus(self.old), self.corpus(self.new), references([record]))
                row = next(r for r in rows if r["original"] == item)
                self.assertEqual(row["decision"], "auto" if allowed else "review")
                if allowed:
                    replay({"typeB":{STORY:[record], OUTPUT:[]}},
                           [dict(kind="passage", name="Desk", body=body, host="exact")])

    def test_macro_slider_return_is_not_a_setter(self):
        source = ('<<numberslider "$brightness" $brightness 0 100 10 {\n'
                  'onInputChange: v => {\nreturn "key";\n},\n'
                  'value: v => {\nif (v === 0) {\nreturn "Dark";\n}\n'
                  'return `Brightness: ${v}%`;\n}\n}>>')
        self.assertFalse(check(source, source.replace('Dark', '暗').replace('Brightness', '亮度')))
        for old, new in [('key', '键'), ('${v}', '${v+1}'), ('value:', 'setter:'), ('Dark', '暗"; f(); "'),
                         ('return "Dark";', 'return id("暗");')]:
            self.assertIn("macro", check(source, source.replace(old, new)))
        nested = source.replace('return "Dark";', 'run(() => {\nreturn "Dark";\n});')
        self.assertIn("macro", check(nested, nested.replace('Dark', '暗')))

    def test_standalone_macro_shapes_defer_only_context_to_project(self):
        def payload(f, t):
            return {"typeB":{STORY:[dict(f=f, t=t, pos=0, pN="Desk")], OUTPUT:[]}}
        for line in ['<<numberStepper "Open" $n {', '<<numberStepper "<<icon>> Open" $n "id" {',
                     '<<print either("Open",', '<<set _text_output to "Open">>']:
            data = payload(line, line.replace("Open", "打开"))
            self.assertEqual(next(iter(replay(data).values()))["context_deferred"], 1)
            with self.assertRaises(Problem):
                replay(data, [dict(kind="passage", name="Desk", body=line, host="exact")])
        for line in ['<<run save("Open")>>', '<<set $mode to "Open">>', '<<button "Open',
                     '<<print choose("Open",', '<<numberStepper "Title" "Open" {',
                     '<<numberStepper "<<icon Open>> Title" $n "id" {']:
            with self.assertRaises(Problem):
                replay(payload(line, line.replace("Open", "打开")))

    def test_slider_conditional_outputs_keep_the_comparison_and_callbacks(self):
        display = 'return v > 50\n? `${v}% light`\n: `${100 - v}% dark`'
        source = ('<<numberslider "$size" $size 0 100 1 {\nvalue: v => {\n'
                  'if (v === 50) {\nreturn "Even"\n}\n'+display+'\n}\n}>>')
        labels = source.replace("light", "浅色").replace("dark", "深色").replace("Even", "均匀")
        self.assertFalse(check(source, labels))
        for old, new in [('v > 50', 'v > 60'), ('100 - v', 'v'), ('"均匀"', '"均匀" + key')]:
            self.assertIn(old, labels)
            self.assertIn("macro", check(source, labels.replace(old, new)))
        for name in ["onInputChange", "onMouseUp"]:
            self.assertIn("macro", check(source.replace("value:", name+":"),
                                         labels.replace("value:", name+":")))
        for expr in ['return keyOf("light");', 'return "light"\n+ key;',
                     'return v > 50 ? "light" : "dark"\n+ suffix;']:
            body = source.replace(display, expr)
            self.assertIn("macro", check(body, body.replace("light", "浅色")))

    def test_display_temporary_keeps_condition_and_consumers(self):
        from dol_i18n.validation import PassageChecks
        item = '<<set _text_output to ($mode is "day" ? "Light" : "Dark")>>'
        head = '<<widget "message">>\n'
        good = item.replace("Light", "浅色")
        for consumer in ["<<print _text_output>>", "<<print _text_output>><<run act(_text_output)>>"]:
            checks = PassageChecks([("Desk", head+item+"\n"+consumer+"\n<</widget>>")])
            row = dict(name="Desk", kind="passage", pos=len(head), original=item)
            self.assertEqual(checks.check(row, good), [] if "run" not in consumer else ["macro"])
            self.assertIn("macro", checks.check(row, good.replace("day", "昼")))
        self.assertIn("macro", check(item, good))

    def test_social_state_description_is_not_a_threshold_or_colour(self):
        from dol_i18n.validation import PassageChecks
        head = '<<set _teacherRepConfig = { currentValue: $value, preText: "Mood ", states: ['
        row = '{ requiredValue: 10, color: "red", description: "High", postText: " today" },'
        for wrap in ["%s", "{ requiredValue: 5, secondaryStates: [\n%s\n] },"]:
            body = head+"\n"+(wrap % row)+"\n]}>>"
            for name in ["Social", "Other"]:
                checks = PassageChecks([(name, body)])
                for orig, old, new in [(head, "Mood", "心情"), (row, "High", "高"), (row, "today", "今天"),
                                       (row, "red", "红"), (row, "10", "20"), (head, "preText", "label")]:
                    line = dict(kind="passage", name=name, pos=body.index(orig), original=orig)
                    allowed = name == "Social" and old in ("Mood", "High", "today")
                    self.assertEqual(checks.check(line, orig.replace(old, new)),
                                     [] if allowed else ["macro"], (name, old))
            for bad in [body.replace("teacherRep", "other"), body.replace("states:", "actions:"),
                        body.replace("10,", 'get("key"),'), body.replace("color:", "index:")]:
                checks = PassageChecks([("Social", bad)])
                line = dict(kind="passage", name="Social", pos=bad.index("High"), original="High")
                self.assertIn("macro", checks.check(line, "高"))
        dynamic = head.replace('"Mood "', '`${$mode ? "day" : "night"}`')+"\n"+row+"\n]}>>"
        checks = PassageChecks([("Social", dynamic)])
        for original, translated, expected in [('day', '白天', ['macro']), ('High', '高', [])]:
            line = dict(name="Social", kind="passage", pos=dynamic.index(original), original=original)
            self.assertEqual(checks.check(line, translated), expected)
        payload = {"typeB":{STORY:[dict(f=head, t=head.replace("Mood", "心情"), pos=0, pN="Social")],
                            OUTPUT:[]}}
        self.assertEqual(next(iter(replay(payload).values()))["context_deferred"], 1)
        with self.assertRaises(Problem):
            replay(payload, [dict(kind="passage", name="Social", body=head+"\nrun()]}>>", host="exact")])

    def test_macro_record_fields_are_scoped_to_their_consumers(self):
        from dol_i18n.validation import PassageChecks
        tips = '<<set setup.tips.general to ["Go", "Stop"]>>'
        for name in ("Widgets Tips", "Other"):
            checks = PassageChecks([(name, tips)])
            row = dict(name=name, kind="passage", pos=0, original=tips)
            self.assertEqual(checks.check(row, tips.replace("Go", "走")), [] if name=="Widgets Tips" else ["macro"])
            self.assertIn("macro", checks.check(row, tips.replace("general", "keys")))
            self.assertIn("macro", checks.check(row, tips.replace('"Go"', 'cmd("go")')))
        for name, key, field, allowed in [
            ("Traits", "_traitLists", "title", True),
            ("Traits", "_traitLists", "colour", False),
            ("Traits", "_other", "title", False),
            ("Other", "_traitLists", "title", False),
            ("MuseumAntiques", "_museumAntiqueText", "journal", True),
            ("MuseumAntiques", "_museumAntiqueText", "name", False),
            ("Widgets variablesStatic", "setup.hopelessCycleChallenges", "desc1", True),
            ("Widgets variablesStatic", "setup.hopelessCycleChallenges", "key", False),
        ]:
            with self.subTest(name=name, field=field):
                line = field+': "Entry",'
                container = '{\n"key": {\n'+line+'\n}\n}' if key=="_museumAntiqueText" else '[\n{\n'+line+'\n}\n]'
                body = "<<set "+key+" to "+container+">>"
                checks = PassageChecks([(name, body)])
                row = dict(name=name, kind="passage", pos=body.index(line), original=line)
                self.assertEqual(checks.check(row, line.replace("Entry", "条目")), [] if allowed else ["macro"])
                self.assertIn("macro", checks.check(row, line+' other: "字",'))
                self.assertIn("macro", checks.check(row, 'other: "字",'))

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
