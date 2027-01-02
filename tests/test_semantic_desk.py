import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_desk import context, replay, sha, dumps
from dol_i18n.common import Problem, utf16


class TrialDesk(unittest.TestCase):
    def test_arms_and_opaque(self):
        code = "<<set $count to 2>>"
        prefix = "🍎\n<<if $ready>>\n<<else>>\n"
        row = dict(pos=utf16(prefix), original=code)
        self.assertEqual(context(prefix+code+"\n<</if>>", row)[1],
                         [["<<if $ready>>", "<<else>>"]])
        self.assertIsNone(context(prefix+code, row)[1])
        case = '<<case "here">>'
        prefix = "<<switch $place>>\n"
        self.assertEqual(context(prefix+case+"\n<</switch>>", dict(pos=len(prefix), original=case))[1],
                         [["<<switch $place>>", case]])

    def test_undo_and_guards(self):
        cards = [dict(key=k, parts=[dict(guards=g)]) for k, g in zip("abc", [[], [], None])]
        def check(*steps):
            return replay(cards, dict(batch=sha(dumps(cards)),
                                      events=[dict(action=a, keys=list(k)) for a, k in steps]))
        yes = "NON_TRANSLATABLE"
        self.assertEqual(check((yes,"ab"), ("DEFER","c"), ("","a"), ("undo","")),
                         dict(a=yes, b=yes, c="DEFER"))
        for event in [(yes,"ac"), (yes,"aa"), (yes,"x"), ("undo",""), ("approve","b")]:
            with self.assertRaises(Problem):
                check(event)
        with self.assertRaises(Problem):
            replay(cards, dict(batch="stale", events=[]))
