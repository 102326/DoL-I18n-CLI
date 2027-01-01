import unittest
from dol_i18n.widget_index import definitions
from dol_i18n.widget_display import display


class WidgetIndexTests(unittest.TestCase):
    def test_comments_and_offsets(self):
        stub = '<<widget "card">>obsolete<</widget>>'
        live = '<<widget "card">>\n/* example ----> */\nOpen\n<</widget>>'
        for a, b in (("<!--", "-->"), ("/*", "*/"), ("/%", "%/")):
            s = a + "📚\n" + stub + "\n" + b + "\n" + live
            blocks, opaque = definitions(s)
            i = s.index(live)
            self.assertEqual(blocks["card"][:3], (i, len(s), live))
            self.assertEqual(display(live, live.index("Open"), "Open", "打开", opaque, i), "line")

    def test_fail_closed(self):
        a, b = '<<widget "box">>', '<</widget>>'
        for s in (a+a+b+b, b+a, a, a+b+a+b, a+"/*"+b, a+b+"outside",
                  a+"<!--"+b, a+"<<endwidget>>", a+'<<print "oops>>'+b):
            self.assertEqual(definitions(s), ({}, []))

    def test_opaque_markup(self):
        for body in ('<!--\nOpen\n-->', '/*\nOpen\n*/', '/%\nOpen\n%/',
                     '<<set _items to [\nOpen\n]>>', '<<script>>\nOpen\n<</script>>'):
            s = '<<widget "box">>\n'+body+'\n<</widget>>'
            blocks, opaque = definitions(s)
            self.assertIn("box", blocks)
            self.assertFalse(display(s, s.index("Open"), "Open", "打开", opaque, 0))
        s = '''<<widget "box">><<set _x to '<</widget>>'>><</widget>>'''
        self.assertEqual(definitions(s)[0]["box"][2], s)

    def test_template_is_not_literal(self):
        s = '<<widget "box">>\nYou ?stroke\n<</widget>>'
        self.assertFalse(display(s, s.index("You"), "You ?stroke", "你?stroke", definitions(s)[1], 0))

    def test_terminal_only(self):
        f = '<<set _text_output to "Open">>'
        t = f.replace("Open", "打开")
        def proof(extra="", value=t):
            s = '<<widget "label">>\n'+f+'\n'+extra+'<<print _text_output>>\n<</widget>>'
            return display(s, s.index(f), f, value, definitions(s)[1], 0)
        self.assertEqual(proof(), "terminal_output")
        self.assertFalse(proof('<<if _text_output is "Open">>yes<</if>>'))
        self.assertFalse(proof("<<print _text_output>>"))
        self.assertFalse(proof(value=t.replace("_text_output", "$state")))
        self.assertFalse(proof(value=t.replace("打开", "<<person3>>打开")))

    def test_link_scope_migration(self):
        from types import SimpleNamespace
        from dol_i18n.widget_display import PINS, STORY, recover
        from dol_i18n.sources import astrals, offset16

        f, t = "A clear morning.", "晴朗的早晨。"
        link = '<<link [[Go|Park]]>><<person2>><</link>>'
        line = '\n' + f + '\n'
        body = '<<if $sun>><<person1>>' + line + '<</if>>' + link

        def run(old, new=None, text=t):
            def host(prefix, middle):
                s = prefix + '<<widget "sample">>\n' + middle + '\n<</widget>>'
                return SimpleNamespace(widgets={"P"}, passages={"P": s}), offset16(astrals(s), s.index(f))
            left, p = host('<!--📚-->\n', old)
            right, q = host('', old if new is None else new)
            row = dict(kind="passage", name="P", pos=q, original=f, decision="review", origin="primary",
                       host="exact", refs=["x"], state="context_changed", candidates=[text], id="y",
                       issues=["context_changed"], path="test.twee")
            ref = dict(name="P", source="mod", group=STORY, id="x", original=f, translation=text,
                       pos=p, index=0, filename="test.twee", raw={})
            return recover(PINS, left, right, {("passage", "P", p, f): (text, STORY, 0)},
                           dict(rows=[row], refs=[ref]), [dict(id="x", status="unresolved")], set())

        for s in (body, link + line + '<<person1>>'):
            item, = run(s).values()
            self.assertEqual(item[1]["mode"], "outside_link")
            self.assertNotEqual(item[1]["old_pos"], item[1]["pos"])
        for changed in (body.replace("$sun", "$rain"), body.replace("person1", "person2"),
                        body.replace("Park", "Home"), body.replace("person2", "person3")):
            self.assertFalse(run(body, changed))
        for s in (link.replace("<<person2>>", line), body.replace("<</link>>", ""),
                  body.replace(link, '<<link [[Go]]>>'+link+'<</link>>'),
                  body + line, link + line, body + '<<timed 1s>><</timed>>',
                  '<<capture _x>>' + body + '<</capture>>', body + '<<addinlineevent>>',
                  '<<if true>>' + line + link, body + '<<run f()>>',
                  body + '<<linkreplace "Go">><</linkreplace>>', body + '<<defer>>'):
            with self.subTest(s=s):
                self.assertFalse(run(s))
        self.assertFalse(run(body, text="晴天<<person2>>"))
