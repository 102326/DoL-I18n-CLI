from types import SimpleNamespace
import unittest

from dol_i18n.actor_migration import PINS
from dol_i18n.clothing_description import fields, recover
from dol_i18n.common import OUTPUT

NAME = "clothing-feet.js"
F = 'description: "A pair of shoes.",'
T = 'description: "一双鞋。",'


def host(items=("red", "blue"), prefix="", cost=1):
    body = prefix+"\tconst clothing = [\n"
    for i, var in enumerate(items):
        body += ('\t\tnew ClothesItem({\n'
                 f'\t\t\tindex: {i},\n\t\t\tslot: "feet",\n\t\t\tname: "shoes",\n'
                 f'\t\t\tvariable: "{var}",\n\t\t\tcost: {cost},\n\t\t\t{F}\n\t\t}}),\n')
    body += "\t];\n\tsetup.clothes.feet = clothing;"
    return SimpleNamespace(lookup=lambda _, n: (body if n == NAME else "", []))


class ClothingTests(unittest.TestCase):
    def setUp(self):
        self.old, self.refs, self.rows, self.ledger = {}, [], [], []
        self.after = host(prefix="/*🌱*/\n")
        source = fields(host().lookup("js", NAME)[0], "feet")
        for i, (pos, f) in enumerate(source):
            self.old["js", NAME, pos, f] = T, OUTPUT, i
            self.refs.append(dict(id=i, source="mod", group=OUTPUT, name=NAME, filename=NAME,
                                  pos=pos, original=f, translation=T, index=i,
                                  raw=dict(js=True, fileName=NAME, f=f, t=T, pos=pos)))
            self.ledger.append(dict(id=i, status="unresolved"))
            self.rows.append(dict(id=str(i), kind="js", name=NAME, path="base-clothing/"+NAME,
                                  pos=pos+7, original=f, origin="primary", decision="review",
                                  issues=["ambiguous"], host="exact", refs=[1, 0], candidates=[T]))

    def run_case(self, after=None, occupied=(), pins=PINS):
        return recover(pins, host(), after or self.after, self.old,
                       dict(refs=self.refs, rows=self.rows), self.ledger, occupied)

    def test_distinct_owners_share_one_description(self):
        actual = self.run_case()
        self.assertEqual(len(actual), 2)
        for i, (k, (item, proof)) in enumerate(actual.items()):
            self.assertEqual(item["pos"], k[2])
            self.assertEqual(item["t"], T)
            self.assertEqual(proof["ref"], i)
            self.assertEqual(proof["old_pos"]+7, k[2])
            self.assertNotIn(k, self.run_case(occupied={k}))
        self.rows[0]["refs"] = [1]
        self.assertEqual(len(self.run_case()), 1)

    def test_reject_identity_and_scope_changes(self):
        self.assertFalse(self.run_case(pins=()))
        for h in [host(("red", "red")), host(("blue", "red")), host(cost=2)]:
            self.assertFalse(self.run_case(h))
        self.ledger[0]["status"] = "resolved"
        self.rows[1]["candidates"].append("other")
        self.assertFalse(self.run_case())

    def test_not_a_key_or_executable(self):
        for t in ['name: "鞋",', 'description: "<<set $x>>鞋",', 'description: "鞋" + x,',
                  'description: "鞋[[link]]",', 'description: "鞋", variable: "x",']:
            self.refs[0]["translation"] = self.refs[0]["raw"]["t"] = t
            self.rows[0]["candidates"] = [t]
            self.old[next(iter(self.old))] = t, OUTPUT, 0
            self.assertEqual(len(self.run_case()), 1, t)
