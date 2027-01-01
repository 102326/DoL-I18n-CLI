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
