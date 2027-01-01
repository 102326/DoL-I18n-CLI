import sys
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from semantic_actor_module import FIELDS, desk, expand, write_csv
from dol_i18n.actor_module import ActorChecks, scoped_run
from dol_i18n.common import Problem


class ModuleTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id=str(i), name="X", pair="1", original="Test", actor_draft="测试",
                          candidates=["测试"], pos=i*10, kind="passage", decision="review",
                          translation="") for i in range(2)]

    def test_bound_groups(self):
        run = scoped_run("original")
        with TemporaryDirectory() as tmp:
            edit = Path(tmp)/"groups.csv"
            (group, _), = desk(run, self.rows)
            write_csv(edit, FIELDS, [group])
            self.assertEqual(expand(run, self.rows, edit), [])
            group[-1] = "approve_group"
            write_csv(edit, FIELDS, [group])
            self.assertEqual([x["id"] for x in expand(run, self.rows, edit)], ["0", "1"])
            for rows in (self.rows[:1], self.rows+[dict(self.rows[0], id="2")],
                         [self.rows[0], dict(self.rows[1], pos=20)]):
                with self.assertRaises(ValueError):
                    expand(run, rows, edit)
            with self.assertRaises(ValueError):
                expand(scoped_run("other"), self.rows, edit)
            for bad in ([group, group], [group[:-1]+["reference"]], [group[:-2]+["changed", "approve_group"]]):
                write_csv(edit, FIELDS, bad)
                with self.assertRaises(ValueError):
                    expand(run, self.rows, edit)

    def test_cannot_opt_in_by_declaring_draft(self):
        with self.assertRaises(Problem):
            ActorChecks.bound(self.rows, [])
        with self.assertRaises(ValueError):
            list(desk("batch", [self.rows[0], dict(self.rows[1], actor_draft="other")]))
