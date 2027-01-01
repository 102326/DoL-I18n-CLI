from types import SimpleNamespace
import unittest

from dol_i18n.actor_migration import PINS
from dol_i18n.common import OUTPUT
from dol_i18n.food_names import NAME, fields, recover


def host(*, legacy=False, key="rose", price=5, count=1, plural="red roses"):
    ordinal = "\t\t\tindex: 0,\n" if legacy else ""
    item = (f'\t\t{key}: {{\n'+ordinal+'\t\t\tname: "red rose",\n\t\t\tcategory: "flower",\n'
            f'\t\t\tsingular: "red rose",\n\t\t\tplural: "{plural}",\n'
            f'\t\t\tshop: {{\n\t\t\t\tsell_price: {price},\n\t\t\t}},\n\t\t}},')
    text = ("/*🌱*/\n" if not legacy else "")+"\tsetup.foodstuff = {\n"+"\n".join([item]*count)+"\n\t};"
    return SimpleNamespace(lookup=lambda *_: (text, []))


class FoodTests(unittest.TestCase):
    def setUp(self):
        self.old, self.refs, self.rows, self.ledger = {}, [], [], []
        self.before = host(legacy=True)
        source = fields(self.before.lookup()[0], legacy=True)
        dest = fields(host().lookup()[0], legacy=False)
        for i, ((pos, f), (point, _)) in enumerate(zip(source, dest)):
            t = f.split(":")[0]+': "玫瑰",'
            self.old["js", NAME, pos, f] = t, OUTPUT, i
            self.refs.append(dict(id=i, source="mod", group=OUTPUT, name=NAME, filename=NAME,
                                  pos=pos, original=f, translation=t, index=i,
                                  raw=dict(js=True, fileName=NAME, f=f, t=t, pos=pos)))
            self.rows.append(dict(id=str(i), kind="js", name=NAME, path="04-Variables/foodstuff.js",
                                  pos=point, original=f, origin="primary", decision="review",
                                  issues=["context_changed"], host="trimmed", refs=[i], candidates=[t]))
            self.ledger.append(dict(id=i, status="unresolved"))

    def migrate(self, after=None, occupied=(), pins=PINS):
        return recover(pins, self.before, after or host(), self.old,
                       dict(rows=self.rows, refs=self.refs), self.ledger, occupied)

    def test_both_or_neither(self):
        result = self.migrate()
        self.assertEqual(len(result), 2)
        for k, (item, proof) in result.items():
            self.assertEqual(item["pos"], k[2])
            self.assertNotEqual(k[2], proof["old_pos"])
            self.assertFalse(self.migrate(occupied={k}))
        self.rows[0]["issues"].append("possible_nontext")
        self.assertFalse(self.migrate())

    def test_case_sensitive_search(self):
        bad = fields(host(plural="Red roses").lookup()[0], legacy=False)
        self.assertEqual([x[1] for x in bad.values()], ["singular"])
        self.assertEqual(len(fields(host(plural="red_roses").lookup()[0], legacy=False)), 2)

    def test_owner_and_conditions(self):
        for after in (host(price=4), host(key="lily"), host(legacy=True), host(count=2)):
            self.assertFalse(self.migrate(after))
        self.assertFalse(self.migrate(pins=()))
        self.ledger[1]["status"] = "resolved"
        self.assertFalse(self.migrate())

    def test_no_renaming_or_injection(self):
        for t in ('plural: "红玫瑰",', 'singular: "玫瑰",', 'plural: "玫瑰", name: "x",'):
            self.refs[1]["translation"] = self.refs[1]["raw"]["t"] = t
            self.rows[1]["candidates"] = [t]
            self.old[list(self.old)[1]] = t, OUTPUT, 1
            self.assertFalse(self.migrate())
        for i, k in enumerate(self.old):
            t = k[3].split(":")[0]+': "玫瑰<<set $x>>",'
            self.old[k] = t, OUTPUT, i
            self.refs[i]["translation"] = self.refs[i]["raw"]["t"] = t
            self.rows[i]["candidates"] = [t]
        self.assertFalse(self.migrate())
