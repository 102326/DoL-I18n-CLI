import unittest
from types import SimpleNamespace

from dol_i18n.sources import Unit
from dol_i18n.widget_migration import boundaries, witness


def host(first, text="Open", caller=""):
    return SimpleNamespace(widgets={"Panel"}, passages={
        "Panel": '<<widget "helper">>\n'+first+'\n<</widget>>\n<<widget "card">>\n'+text+'\n<</widget>>',
        "Page": caller})


def unit(h):
    body = h.passages["Panel"]
    return Unit("panel.twee", "passage", "Panel", ":: Panel [widget]", 1, body, body, "exact", widget=True)


def row(u):
    pos = u.source.index("Open")
    return dict(path=u.path, original="Open", host="exact", origin="primary",
                context=u.context, position=pos, pos=u.locate("Open", pos))


class LocalWidget(unittest.TestCase):
    def test_unchanged_definition_moves_utf16(self):
        a, b = host("Old"), host("📖 New label")
        l, r = unit(a), unit(b)
        old, new = row(l), row(r)
        scopes = boundaries(a,b)["Panel"]
        self.assertNotEqual(old["pos"], new["pos"])
        self.assertEqual(new["pos"], new["position"]+1)
        self.assertEqual(witness(scopes,l,r,old,new,"打开")["widget"], "card")
        for edit in (dict(pos=new["pos"]-1),dict(path="other.twee"),dict(context="stale")):
            self.assertIsNone(witness(scopes,l,r,old,dict(new,**edit),"打开"))
        for text in ("<<person3>>打开", "$name 打开", "打开<<set $x to 1>>"):
            self.assertIsNone(witness(scopes,l,r,old,new,text))

    def test_indirect_or_external_effects(self):
        cases = [
            (host("a","<<helper>> Open"),host("b","<<helper>> Open")),
            (host("a"),host("b <<card>>")),
            (host("a",caller="<<person1>><<card>>"),host("b",caller="<<person2>><<card>>")),
            (host("a","<<if $a>>\nOpen\n<</if>>"),host("b","<<if $b>>\nOpen\n<</if>>")),
            (host("a","<<include 'A'>> Open"),host("b","<<include 'A'>> Open")),
            (host("a"),host("b",caller='<<widget "card">>Open<</widget>>'))]
        for a,b in cases:
            self.assertNotIn("Panel", boundaries(a,b))
        a,b=host("a"),host("b")
        b.widgets.clear()
        self.assertNotIn("Panel", boundaries(a,b))

    def test_same_words_twice(self):
        a,b = host("a","Open Open"),host("b","Open Open")
        l,r = unit(a),unit(b)
        self.assertIsNone(witness(boundaries(a,b)["Panel"],l,r,row(l),row(r),"打开"))

    def test_caller_changes_through_intermediate(self):
        a = host("<<card>>", caller="<<person1>><<helper>>")
        b = host("<<card>>", caller="<<person2>><<helper>>")
        for h, tail in [(a, "old"), (b, "new")]:
            h.passages["Panel"] += '\n<<widget "unrelated">>\n'+tail+'\n<</widget>>'
        self.assertNotIn("Panel", boundaries(a,b))

    def test_bind_to_ledger_and_keep_review_decisions(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dol_i18n.common import STORY
        from dol_i18n.sources import inventory
        from dol_i18n.widget_migration import additions

        a, b = host("Old"), host("📖 New label")
        old = dict(row(unit(a)), id="o", kind="passage", name="Panel")
        new = dict(row(unit(b)), id="n", kind="passage", name="Panel", refs=["r"],
                   old_id="o", state="context_changed", issues=["context_changed"],
                   candidates=["打开"], decision="review")
        raw = dict(pN="Panel", pos=old["pos"], f="Open", t="打开", fileName="panel.twee")
        ref = dict(id="r", new_id="n", old_id="o", filename="panel.twee", source="mod",
                   format="typeB", pos=old["pos"], translation="打开", raw=raw, group=STORY, index=0)
        ledger = dict(id="r", status="unresolved", destination="n")
        entries = {("passage","Panel",old["pos"],"Open"): ("打开",STORY,0)}
        with TemporaryDirectory() as tmp:
            cfg = SimpleNamespace(old=Path(tmp)/"a", new=Path(tmp)/"b")
            state = {"sources": {}, "inputs": {}}
            for side, h in (("old",a),("new",b)):
                root = getattr(cfg, side)
                root.mkdir()
                (root/"panel.twee").write_bytes((":: Panel [widget]\n"+h.passages["Panel"]).encode())
                state["sources"][side] = {"prefix": ""}
                state["inputs"][side] = inventory(root)

            def run(item, rec=ledger):
                return additions(cfg, state, dict(rows=[item], refs=[ref]), [rec], [old], a,b,entries,{})

            value, proof = next(iter(run(new).values()))
            self.assertEqual((value["pos"],proof["old_pos"]), (new["pos"],old["pos"]))
            self.assertEqual(raw["pos"],old["pos"])
            self.assertFalse(run(new,dict(ledger,status="retired")))
            for edit in (dict(decision="skipped"), dict(issues=["context_changed","macro"]),
                         dict(old_id="other"),dict(refs=["r","r"]),dict(candidates=["另一个"])):
                self.assertFalse(run(dict(new,**edit)))
