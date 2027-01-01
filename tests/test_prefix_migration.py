import unittest
from types import SimpleNamespace

from dol_i18n.prefix_migration import renames, stable_prefix
from dol_i18n.widget_migration import witness
from dol_i18n.sources import Unit


def bound(text):
    u = Unit("desk.twee", "passage", "Desk", ":: Desk", 1, text, text, "exact", untagged=True)
    i = text.index("Open")
    row = dict(path=u.path, original="Open", host="exact", origin="primary",
               position=i, pos=u.locate("Open",i), context=u.context)
    return u, row


def proof(a,b,aliases=None):
    scope = stable_prefix(a,b,aliases or {})
    if scope:
        l,x = bound(a)
        r,y = bound(b)
        return witness(scope,l,r,x,y,"打开")


def host(name, text):
    return SimpleNamespace(widgets={"Helpers"}, passages={"Helpers": f'<<widget "{name}">>{text}<</widget>>'})


class PrefixChecks(unittest.TestCase):
    def test_unchanged_prefix(self):
        start = "📚\n<<if $ok>>\nOpen\n<</if>>\n"
        rec = proof(start+"A",start+"B")
        self.assertEqual(rec["offset"],start.index("Open"))
        self.assertEqual(rec["old_pos"],rec["offset"]+1)
        self.assertEqual(rec["prefix_end"],len(start))
        self.assertFalse(proof(start+"A",start+"Open"))
        self.assertFalse(proof(start+"A",start.replace("$ok","$other")+"B"))
        self.assertFalse(proof(start+"A",start.replace("📚","📗")+"B"))
        self.assertFalse(proof("Open\n"+"a"*130+"A\nX","Open\n"+"a"*130+"B\nX"))

    def test_changes_after_same_neighbors(self):
        start="Open\nUnchanged\n"
        for tail in ("<<set $a to 1>>", "<<person3>>", "$name", "[[A|Desk]]", "<<He>>", "<<run setup.x()>>"):
            self.assertFalse(proof(start+"A",start+tail))
        for wrapper in ("<<for true>>","<<timed 1s>>","<<include 'Actor'>>","<<link 'More'>>",
                        "<<link\t'More'>>", "<<link 'A'>><<link 'B'>><</link>>"):
            self.assertFalse(proof(wrapper+start+"A",wrapper+start+"B"))

    def test_alias_identity_and_bare_calls(self):
        old,new = host("deskoptions","yes"),host("deskOptions","yes")
        aliases=renames(old,new)
        self.assertEqual(aliases,{"deskoptions":"deskOptions"})
        start="Open\nNext\n"
        self.assertTrue(proof(start+"<<deskoptions>>",start+"<<deskOptions>>",aliases))
        self.assertFalse(proof(start+"<<deskoptions 1>>",start+"<<deskOptions 1>>",aliases))
        self.assertFalse(renames(old,host("deskOptions","no")))
        self.assertFalse(renames(host("He","yes"),host("he","yes")))
        new.passages["Dup"]=new.passages["Helpers"]
        self.assertFalse(renames(old,new))

class FirstDisplayChecks(unittest.TestCase):
    def check_display(self, a, b, text="打开", original="Open now"):
        from dol_i18n.prefix_migration import display_scope
        scope = display_scope(a, b)
        if not scope:
            return None
        l, x = bound(a)
        r, y = bound(b)
        x["original"] = y["original"] = original
        return witness(scope, l, r, x, y, text)

    def test_only_subsequent_actions_change(self):
        start = "📚\n<<if $ok>>\nOpen now\n<</if>>\n"
        a, b = start+"[[A|Desk]]", start+"[[B|Door]]"
        rec = self.check_display(a, b)
        self.assertIn("display_sha256", rec)
        self.assertEqual(rec["old_pos"], start.index("Open")+1)
        self.assertIsNone(stable_prefix(a, b, {}))
        for change in ("<<person1>>", "<<set $x to 1>>", "<<if $other>>"):
            self.assertIsNone(self.check_display(a, b.replace("📚", change)))
        self.assertIsNone(self.check_display(a, b, "打开<<run foo()>>"))

    def test_not_an_independent_display(self):
        for head, tail in (("<<link 'A'>>", "<</link>>"), ("<<custom>>", "<</custom>>"),
                           ("<<timed 1s>>", "<</timed>>"), ("<<for true>>", "<</for>>"),
                           ("<<set $v to '", "'>>"), ("[[Desk|", "]]"), ("<span title='", "'>"),
                           ("Lead", "<<run foo()>>"), ("Lead", "<<include 'Actor'>>"), ("", "Next")):
            start = head+"\nOpen now\n"+tail+"\n"
            self.assertFalse(self.check_display(start+"A", start+"B"), head)
        part = "Hello\nOpen now\nEnd\n"
        self.assertFalse(self.check_display(part+"A", part+"B", original="Open"))
        word = "Hello\nOpen.\nEnd\n"
        self.assertFalse(self.check_display(word+"A", word+"B", original="Open."))
        for line in ("Open now <<He>>", "Open now <<print $size>>",
                     "Open now <<generateRandomTeacher 2>>", "Open now <<= $photo>>"):
            start = "Hello\n"+line+"\nEnd\n"
            self.assertFalse(self.check_display(start+"A", start+"B", line.replace("Open", "打开"), line))
