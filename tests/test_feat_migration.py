from types import SimpleNamespace
import unittest

from dol_i18n.actor_migration import PINS
from dol_i18n.common import OUTPUT
from dol_i18n.feat_migration import fields, recover


def host(key="Key", difficulty=1, prefix="", copies=1):
    block = ('\t"'+key+'": {\n\t\ttitle: "Key",\n\t\tdesc: "Find a key.",\n'
             '\t\thint: "Look around.",\n\t\tdifficulty: '+str(difficulty)+',\n\t},\n')
    body = prefix+"setup.feats = {\n"+block*copies+"};"
    return SimpleNamespace(lookup=lambda *_: (body, []))


class AchievementTests(unittest.TestCase):
    def setUp(self):
        self.old, self.refs, self.rows, self.ledger = {}, [], [], []
        self.after = host(prefix="/*🌱*/\n")
        source = fields(host().lookup()[0])
        dest = fields(self.after.lookup()[0])
        for i, ((pos, f), (point, _)) in enumerate(zip(source, dest)):
            name = "feats.js"
            t = f.split(":")[0]+': "中文",'
            self.old["js", name, pos, f] = t, OUTPUT, i
            self.refs.append(dict(id=i, source="mod", group=OUTPUT, name=name, filename=name,
                                  pos=pos, original=f, translation=t, index=i,
                                  raw=dict(js=True, fileName=name, f=f, t=t, pos=pos)))
            self.ledger.append(dict(id=i, status="unresolved"))
            self.rows.append(dict(id=str(i), kind="js", name=name, path="04-Variables/feats.js",
                                  pos=point, original=f, origin="primary", decision="review",
                                  issues=["context_changed"], host="exact", refs=[i], candidates=[t]))

    def migrate(self, before=None, hints=True, pins=PINS, occupied=()):
        return recover(pins, before or host(), self.after, self.old, dict(rows=self.rows, refs=self.refs),
                       self.ledger, occupied, hints=hints)

    def test_group_and_offset(self):
        pair = self.migrate(hints=False)
        self.assertEqual(len(pair), 2)
        self.assertEqual(len(self.migrate()), 3)
        for k, (item, proof) in pair.items():
            self.assertEqual(item["pos"], k[2])
            self.assertEqual(k[2]-proof["old_pos"], 7)
            self.assertFalse(self.migrate(occupied={k}))
        self.ledger[2]["status"] = "resolved"
        self.assertEqual(self.migrate(), pair)

    def test_reject_changes(self):
        for old in (host(key="Other"), host(difficulty=2), host(copies=2)):
            self.assertFalse(self.migrate(old))
        self.assertFalse(self.migrate(pins=()))
        self.rows[0]["refs"].append(0)
        self.assertFalse(self.migrate())

    def test_no_new_logic_or_key(self):
        for t in ('name: "中文",', 'title: "中文"+other,', 'title: "中文", extra: "x",',
                  'title: "<<set $x>>中文",', 'title: "?name中文",', 'title: "中文"'):
            self.refs[0]["translation"] = self.refs[0]["raw"]["t"] = t
            self.rows[0]["candidates"] = [t]
            k = next(iter(self.old))
            self.old[k] = t, OUTPUT, 0
            self.assertFalse(self.migrate(), t)
