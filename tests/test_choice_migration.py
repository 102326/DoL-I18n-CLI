import unittest
from types import SimpleNamespace

from dol_i18n.actor_migration import PINS
from dol_i18n.choice_migration import Index, changed_slots, choice, recover
from dol_i18n.common import STORY


class ChoiceTests(unittest.TestCase):
    def test_only_direct_choices(self):
        for source in ('<<set $next to either("A","B")>>', '<<print $key + either("A","B")>>',
                       '<<print ["A","B"][random(0,2)]>>', '<<print ["A","B"][random(1,1)]>>',
                       '<<print either("A",_key)>>', '<<print either("A")>>'):
            self.assertIsNone(choice(source))
        for suffix, mode in [('[random(0, 1)]', 'random'), ('.pluck()', 'pluck')]:
            x = '<<print ["A","B"]'+suffix+'>>'
            self.assertEqual(changed_slots(x, 0, x, x.replace('A', '甲')), (mode, 2, [0]))

    def test_keep_quotes_order_and_expression(self):
        x = '<<= either("A", "B")>>'
        y = '<<= either("甲", "乙")>>'
        self.assertEqual(changed_slots(x, 0, x, y), ('either', 2, [0, 1]))
        for invalid in (y.replace('甲', '?who甲'), y.replace('甲', '<<He>>甲'),
                        y.replace('乙', '$id乙'), y.replace('"甲"', "'甲'"),
                        y.replace(', "乙"', ''), y.replace('= ', 'print '),
                        y.replace('乙', 'A'), y.replace('乙', '乙", "丙')):
            self.assertIsNone(changed_slots(x, 0, x, invalid))
        self.assertIsNone(changed_slots(x, x.index('A'), 'A', '甲", "乙'))

    def test_skip_comments_quoted_calls_and_duplicates(self):
        x = '<<print either("A","B")>>'
        for body in ('/*'+x+'*/', '<!--'+x+'-->', "<<print '"+x+"'>>", x+x):
            self.assertIsNone(Index(body, 'A').anchor(body.index(x), x))

    def test_bind_row_to_full_call_after_utf16_shift(self):
        f, t = '"A",', '"甲",'
        source = '<<print either(\n"A",\n"B"\n)>>'
        pos = source.index(f)
        key = 'passage', 'A', pos+2, f
        row = dict(id='q', kind='passage', name='A', pos=pos+2, original=f, refs=['r'],
                   decision='review', origin='primary', host='exact', candidates=[t], path='test')
        ref = dict(group=STORY, source='mod', id='r', original=f, translation=t, raw=dict(f=f, t=t),
                   pos=pos, name='A', filename='test', index=0)

        def run(text, occupied=(), pins=PINS):
            return recover(pins, SimpleNamespace(passages={'A': source}),
                           SimpleNamespace(passages={'A': '🌿'+text}),
                           {('passage', 'A', pos, f): (t, STORY, 0)}, dict(rows=[row], refs=[ref]),
                           [dict(id='r', status='unresolved')], occupied)
        self.assertEqual(run(source)[key][1]['slots'], [0])
        self.assertFalse(run(source.replace('B', 'C')))
        self.assertFalse(run(source, [key]))
        self.assertFalse(run(source, pins=()))
