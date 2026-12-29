"""No game files. Use a small, explicitly pinned widget for positive cases."""
import unittest
from unittest.mock import patch

from dol_i18n.common import OUTPUT, STORY, Problem, sha, utf16
from dol_i18n.dictionary import from_mod
from dol_i18n.matching import compare
from dol_i18n.pack import replay
from dol_i18n.review import finalize
from dol_i18n.sources import Corpus, Unit
from dol_i18n.validation import check


WIDGET = ('<<widget "his">><<silently>>\n'
          '<<if $pronoun is "m">>\n<<set _text_output to "his">>\n'
          '<<else>>\n<<set _text_output to "her">>\n<</if>>\n'
          '<</silently>>_text_output<</widget>>')
OLD, NEW = "<<He>> checks <<his>> watch.", "<<He>>看了看手表。"


def entry(text=OLD, translation=NEW, prefix="", name="Desk"):
    return dict(f=text, t=translation, pos=utf16(prefix), pN=name)


def payload(item):
    return {"typeB": {STORY: [item], OUTPUT: []}}


def passage(name, body, host="exact"):
    return dict(kind="passage", name=name, body=body, host=host)


class PersonLabels(unittest.TestCase):
    labels = (
        ('($npcadult is 1 ? "man" : "boy")', '($npcadult is 1 ? "男人" : "男孩")'),
        ('($npcadult is 1 ? "woman" : "girl")', '($npcadult is 1 ? "女人" : "女孩")'),
        ('"person"', '"人"'),
    )

    def setUp(self):
        # Two occurrences at different UTF-16 offsets. No game assets.
        self.body = "📚\n"
        self.entries = []
        for name in ("personsimple", "person"):
            self.body += '<<widget "' + name + '">>\n'
            for a, b in self.labels:
                original = '<<set _text_output += ' + a + '>>'
                self.entries.append(dict(entry(original, original.replace(a, b), self.body, "Widgets Text"),
                                         fileName="text.twee"))
                self.body += original + "\n"
            self.body += "<</widget>>\n"
        self.anchor = dict(passage("Widgets Text", self.body), path="base-system/text.twee", widget=True)
        pin = patch("dol_i18n.pronouns.WIDGET_SHA256", sha(self.body))
        pin.start()
        self.addCleanup(pin.stop)

    def corpus(self, *, widget=True, override=False):
        c = Corpus("0.1")
        u = Unit(self.anchor["path"], "passage", "Widgets Text", ":: Widgets Text [widget]", 1,
                 self.body, self.body, "exact", widget=widget)
        for i, item in enumerate(self.entries):
            u.rows.append(dict(id=str(i), original=item["f"], path=u.path, name=u.name, kind=u.kind,
                               line=i+1, key="", position=item["pos"]-1, pos=item["pos"], host=u.host,
                               context=u.context, body_hash=u.body_hash))
        c.add(u)
        if override:
            js = 'Macro.delete("personsimple")'
            c.add(Unit("extra.js", "js", "extra.js", "", 1, js, js, "exact"))
        return c

    def test_inherit_each_pair_by_position_only(self):
        for case in ("ok", "one_missing", "name_missing", "untrusted", "old_tag", "new_tag",
                     "old_override", "new_override"):
            with self.subTest(case=case):
                items = [dict(v) for v in reversed(self.entries)]
                if case == "one_missing":
                    items.pop()
                if case == "name_missing":
                    del items[-1]["fileName"]
                refs = list(from_mod({"typeB": {STORY: items, OUTPUT: []}}))
                for i, ref in enumerate(refs):
                    ref["id"] = "ref-" + str(i)
                old = self.corpus(widget=case != "old_tag", override=case == "old_override")
                new = self.corpus(widget=case != "new_tag", override=case == "new_override")
                rows, _ = compare(old, new, refs, trusted_version=case != "untrusted")
                got = [r for r in rows if r["decision"] == "auto"]
                expected = self.entries if case == "ok" else []
                if case in ("one_missing", "name_missing"):
                    expected = [v for v in self.entries if v["f"] != self.entries[0]["f"]]
                self.assertEqual([(r["pos"], r["translation"]) for r in got],
                                 [(e["pos"], e["t"]) for e in expected])
                for row in got:
                    self.assertEqual(row["repeat_count"], 2)
                    self.assertIn("output", row["pronouns"])
                if case == "ok":
                    self.assertEqual(finalize("test", rows, refs, units=[self.anchor])[1]["history"],
                                     {"retained": 6})
                    with self.assertRaises(Problem):
                        finalize("test", rows, refs, units=[dict(self.anchor, widget=False)])

    def test_append_only_and_host_proof(self):
        data = {"typeB": {STORY: self.entries, OUTPUT: []}}
        detached, = replay(data).values()
        self.assertEqual(detached["context_deferred"], 6)
        after = self.body
        for item in self.entries:
            after = after.replace(item["f"], item["t"])
        target, = replay(data, [self.anchor]).values()
        self.assertEqual(target["after"], sha(after))
        for change in ({"host": "source"}, {"widget": False}, {"path": "alias/text.twee"},
                       {"body": self.body + "!"}):
            with self.subTest(change=change), self.assertRaises(Problem):
                replay(data, [dict(self.anchor, **change)])
        for name in ("person", "personsimple", "set", "print", "if"):
            with self.subTest(name=name), self.assertRaises(Problem):
                replay(data, [self.anchor, dict(kind="js", name="x.js", body='Macro.add("'+name+'", {})')])
        item = self.entries[0]
        with self.assertRaises(Problem):
            replay(payload(dict(item, t=item["t"].replace('"男人" : "男孩"', '"男孩" : "男人"'))))
        for old, new in ((" is 1", " is 0"), ("+=", "to"), ("男孩", "男人"), ("男人", "男孩"),
                         ("$npcadult", "$npc_named"), ("_text_output", "$description"),
                         ("男人", "男人<<run f()>>"), (">>", ">><<set $NPCList[$index].intro to 0>>")):
            with self.subTest(change=new), self.assertRaises(Problem):
                replay(payload(dict(item, t=item["t"].replace(old, new))))
        for expr in ("$role", "$description", "$NPCList[$index].type"):
            with self.subTest(expr=expr), self.assertRaises(Problem):
                replay(payload(dict(self.entries[2], f='<<set _text_output += '+expr+'>>')))


class Pronouns(unittest.TestCase):
    def test_direct_narration_keeps_all_other_calls_and_branch_conditions(self):
        start = '<<if $ready>>\n  '
        end = '\n<</if>>'
        with patch("dol_i18n.pronouns.WIDGET_SHA256", sha(WIDGET)):
            for old, new in [
                ("Check <<his>> watch.", "看表。"),
                ("<<He>> picks up <<his>> coat.", "<<He>>拿起外套。"),
                ("<<person1>><<He>> thinks to <<himself>>.", "<<person1>><<He>>想了想。"),
                ("<<He>> says <<he>> can do it <<himself>>.", "<<He>>说可以自己完成。"),
                ("<<He>> checks <<his>> bag and <<his>> coat.", "<<He>>检查了包和外套。"),
                ("<<He>> takes the book with <<him>>.", "<<He>>随身带着书。"),
                ("Looks like <<hes>> leaving.", "看来要走了。"),
            ]:
                with self.subTest(old=old):
                    d = payload(entry(old,new,start))
                    units = [passage("Widgets Text",WIDGET),passage("Desk",start+old+end)]
                    result, = replay(d, units).values()
                    self.assertEqual(result["after"],sha(start+new+end))

    def test_detached_is_never_a_project_approval(self):
        data = payload(entry())
        self.assertEqual(check(OLD, NEW), ["macro", "delimiter"])
        result, = replay(data).values()
        self.assertEqual(result["context_deferred"], 1)
        self.assertNotIn("after", result)
        with self.assertRaises(Problem):
            replay(data, [passage("Desk", OLD)])

    def test_detached_never_drops_state_or_arguments(self):
        for token in ("He", "His", "his1", "hisselect", "person1", "bhis", "he 0",
                      'his "NPC"', "him $id", "unknown", "set $count to 0", "his "):
            with self.subTest(token=token), self.assertRaises(Problem):
                replay(payload(entry("Check <<"+token+">> watch.", "看表。")))
        for old, new in [
            ('<<run f("<<his>>")>>', '<<run f("")>>'),
            ('<<print "<<his>> coat">>', '<<print "外套">>'),
            ('[[Look at <<his>> book|Book]]', '[[看书|Book]]'),
            ('<span title="<<his>> coat">', '<span title="外套">'),
            ('<<if $ok>>Check <<his>> watch.<</if>>', '<<if $ok>>看表。<</if>>'),
            ('<<He>> takes <<his>> bag.', '<<he>>拿起包。'),
            ('<<He>> takes <<his>> bag.', '拿起包。'),
            ('<<He>> sees <<him>> with <<his>> book.', '<<him>>拿书见到<<He>>。'),
            ('<<he>> sees <<his>> bag.', '<<he>>看到了她的包。'),
            ('<<person1>>See <<his>> book.', '<<person2>>看书。'),
            ('<<person1>>See <<his>> book. <<person2>>Look.', '<<person1>>看书。<<person2>>看。'),
            ('See <<his>> book. <<person1>>Look.', '看书。<<person1>>看。'),
            ('<<person1>>See <<his>> book.', '看书。<<person1>>'),
            ('<<his>> book and <<his>> watch', '书和<<his>>表'),
            ('The pen is <<hers>>.', '笔有主人了。'),
            ('Give <<him>> the book.', '把书递过去。'),
            ('<<person1>>Give <<him>> the book.', '<<person1>>把书递过去。'),
            ('That one is <<his>>.', '就是那个。'),
            ('?he reads <<his>> book.', '看书。'),
            ("Read ''<<his>> book''.", "看书。"),
            ('Read <<his>> book.', '看他的书。'),
            ('Read <<his>> book.', '看书。<<run more()>>'),
            ('Read <<his>> book.', '看书。?he'),
            ('Read <<his>> book.', '看书。$x'),
            ('Read <<his>> book.', '看书。<img src=x>'),
            ('Read <<his>> book.', '看书。[[看|跳转]]'),
            ('Read <<his>> book.', '看书。<<his "NPC">>'),
            ('Read <<his>> book.', 'Book.'),
            ('<<his>>', '书'),
            ('Read the book.', '看<<his>>书。'),
        ]:
            with self.subTest(old=old, new=new), self.assertRaises(Problem):
                replay(payload(entry(old,new)))

    def test_compiled_prose_and_scratch_readers(self):
        prefix = "📚\n"
        data = payload(entry(prefix=prefix))
        anchor = passage("Widgets Text", WIDGET)
        desk = passage("Desk", prefix+OLD)
        with patch("dol_i18n.pronouns.WIDGET_SHA256", sha(WIDGET)):
            result, = replay(data, [anchor, desk]).values()
            self.assertEqual(result["after"], sha(prefix+NEW))
            for units in [
                [anchor, anchor, desk],
                [passage("Widgets Text", WIDGET+"!"), desk],
                [passage("Widgets Text", WIDGET,"source"), desk],
                [anchor, passage("Desk", prefix+OLD, "source")],
                [anchor, desk, passage("More", '<<widget "his">>other<</widget>>')],
            ]:
                with self.subTest(units=units), self.assertRaises(Problem):
                    replay(data, units)
            for before, after in [
                ("", "\n<<print _text_output>>"), ("", "\n<<run f(T.text_output)>>"),
                ("", "\n<<capitalise>>"), ("<<silently>>\n", "\n<</silently>>"),
                ('<<widget "w">>\n', "\n<</widget>>"), ("<<script>>\n", "\n<</script>>"),
                ('<<set _s to `\n', '\n`>>'), ('<<link "Go">>\n','\n<</link>>'),
                ("/*\n", "\n*/"), ("<nowiki>\n", "\n</nowiki>"), ("[[\n", "\n|Book]]"),
                ("<span title=\"\n", '\n">'), ("prefix ", ""), ("", " rest"),
                ("<<unknown>>\n", "\n<</unknown>>"), ("<<html>>\n", "\n<</html>>"),
                ("<<if $ok>>\n<<custom>>\n", "\n<</custom>>\n<</if>>"),
                ('<<set _s to "\n', '\n">>'), ("<<print \n", "\n>>"),
                ('<<if $ok>>\n', '\n<</wrong>>'),
                ('<<if $ok>>\n', '\n<<else>>\n<<run act(State.temporary.text_output)>>\n<</if>>'),
            ]:
                with self.subTest(before=before, after=after), self.assertRaises(Problem):
                    replay(payload(entry(prefix=before)), [anchor, passage("Desk", before+OLD+after)])

    def test_only_reviewed_output_literals(self):
        original = '<<set _text_output to "his">>'
        target = '<<set _text_output to "他">>'
        item = entry(original,target,WIDGET[:WIDGET.index(original)],"Widgets Text")
        with patch("dol_i18n.pronouns.WIDGET_SHA256", sha(WIDGET)):
            result, = replay(payload(item), [passage("Widgets Text",WIDGET)]).values()
            self.assertEqual(result["after"],sha(WIDGET.replace(original,target)))
            with self.assertRaises(Problem):
                replay(payload(dict(item, pN="Desk", pos=0)),
                       [passage("Widgets Text",WIDGET),passage("Desk",original)])
            for replacement in ("her","她","","<<run fn()>>",'他" + key + "',"他$x"):
                with self.subTest(replacement=replacement), self.assertRaises(Problem):
                    replay(payload(dict(item,t=original.replace("his",replacement))),[passage("Widgets Text",WIDGET)])
            for lhs in ("$pronoun","$NPCList[$index].intro","_na"):
                with self.subTest(lhs=lhs), self.assertRaises(Problem):
                    replay(payload(entry(original.replace("_text_output",lhs),target.replace("_text_output",lhs))))
            conditional = '<<set _text_output to ($pronoun is "m" ? "他" : "她")>>'
            with self.assertRaises(Problem):
                replay(payload(dict(item,t=conditional)),[passage("Widgets Text",WIDGET)])

    def test_auto_inheritance_needs_both_hosts_and_trusted_typeb(self):
        def corpus(widget, host):
            c = Corpus("0.1")
            c.add(Unit("defs.twee","passage","Widgets Text",":: Widgets Text [widget]",1,
                       widget,widget,"exact"))
            u = Unit("desk.twee","passage","Desk",":: Desk",1,OLD,OLD,host)
            u.rows.append(dict(id="desk", original=OLD, path=u.path, name=u.name, kind=u.kind,
                               line=1, key="", position=0, pos=0, host=u.host,
                               context=u.context, body_hash=u.body_hash))
            c.add(u)
            return c
        with patch("dol_i18n.pronouns.WIDGET_SHA256", sha(WIDGET)):
            for label in ("ok","mod_version","dictionary","old_body","new_body","old_source","new_source"):
                with self.subTest(label=label):
                    old = corpus(WIDGET+("!" if label=="old_body" else ""),
                                 "source" if label=="old_source" else "exact")
                    new = corpus(WIDGET+("!" if label=="new_body" else ""),
                                 "source" if label=="new_source" else "exact")
                    refs = list(from_mod(payload(entry()),"dictionary" if label=="dictionary" else "mod"))
                    refs[0]["id"] = "ref-1"
                    rows, _ = compare(old, new, refs, trusted_version=label!="mod_version")
                    self.assertEqual(rows[0]["decision"], "auto" if label=="ok" else "review")
                    if label=="ok":
                        self.assertEqual(rows[0]["pronouns"], {"omitted":["his"]})
                        units = [passage("Widgets Text",WIDGET),passage("Desk",OLD)]
                        self.assertEqual(finalize("test",rows,refs,units=units)[1]["history"],{"retained":1})
                        with self.assertRaises(Problem):
                            finalize("test",rows,refs,units=units[1:])
