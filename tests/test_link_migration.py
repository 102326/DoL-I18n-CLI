import unittest
from types import SimpleNamespace

from dol_i18n.actor_migration import PINS
from dol_i18n.common import STORY
from dol_i18n.link_migration import calls, label, recover


class LinkMigrationTests(unittest.TestCase):
    def test_only_label_changes(self):
        src = '<<link [[Mirror|Mirror]]>><<preMirror>><</link>>'
        dst = '<<link [[镜子|Mirror]]>><<preMirror>><</link>>'
        self.assertEqual(label(src, dst)[2], 'Mirror')
        for invalid in (dst.replace('Mirror]]', '镜子]]'), dst.replace('preMirror', 'other'),
                        dst.replace('镜子', '?name镜子'), dst.replace('镜子', '镜子][$id=1]')):
            self.assertIsNone(label(src, invalid))
        for text in ('[[Home]]', '[[Go|$where]]', '[[Go|Home][$id=1]]', '[[true|Home]]'):
            f = '<<link '+text+'>><</link>>'
            self.assertIsNone(label(f, f.replace('Go', '走').replace('true', '真')))

    def test_live_only(self):
        tag = '<<link [[Go|Home]]>><</link>>'
        for shell in ('<!-- {} -->', '/* {} */', '/% {} %/', '<<script>>{}<</script>>',
                      '<<print "{}">>', '"""{}"""', '<<link "a">>{}<</link>>'):
            self.assertFalse(calls(shell.format(tag)))
        self.assertFalse(calls(tag[:-9]))
        self.assertEqual(calls(tag), {0: len(tag)})

    def test_split_callback_and_shift(self):
        f = '<<link [[Go|Home]]>>'
        t = f.replace('Go', '走')
        tail = '<<set $x to 1>><</link>>'
        def host(body):
            return SimpleNamespace(passages={'A': body, 'Home': 'ok'})
        key = 'passage', 'A', 2, f
        row = dict(kind='passage', name='A', original=f, pos=2, decision='review', origin='primary',
                   host='exact', refs=['r'], candidates=[t], path='test', id='q')
        ref = dict(group=STORY, source='mod', id='r', original=f, translation=t, raw=dict(f=f,t=t),
                   pos=0, name='A', filename='test', index=0)
        def run(body, occupied=(), pins=PINS):
            return recover(pins, host(f+tail), host('🌿'+body), {('passage','A',0,f):(t,STORY,0)},
                           dict(rows=[row], refs=[ref]), [dict(id='r',status='unresolved')], occupied)
        self.assertEqual(run(f+tail)[key][0]['pos'], 2)
        self.assertFalse(run(f+tail, [key]))
        self.assertFalse(run(f+tail, pins=()))
        self.assertFalse(run(f+tail.replace('1', '2')))
        self.assertFalse(run((f+tail)*2))
