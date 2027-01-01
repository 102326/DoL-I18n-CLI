"""Local batch bookkeeping; no model or network required."""
import json
import sqlite3
import unittest

from tools.local_drafts import inspect, load, run


def selection():
    return load(b"\n".join(json.dumps(dict(key=f"d-{i:024x}", text="Hello ⟦1⟧",
                                         reference="你好", slots=["he"])).encode() for i in range(4)))


class LocalDraftTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.rows = selection()

    def test_restart_only_missing_or_invalid(self):
        calls = []

        def ask(batch):
            calls.append(list(batch))
            if len(calls) == 1:
                return '{"3":"", "2":"丢编号", "0":"你好⟦1⟧"}'
            return json.dumps({k: "你好⟦1⟧" for k in batch})

        self.assertFalse(run(self.rows, self.db, "first", 4, ask, 1))
        with self.assertRaises(ValueError):
            run(self.rows, self.db, "different", 4, ask)
        self.assertTrue(run(self.rows, self.db, "first", 4, ask))
        self.assertTrue(run(self.rows, self.db, "first", 4, ask))
        self.assertEqual(calls, [list("0123"), ["1"], ["2"]])
        self.assertEqual(self.db.execute("SELECT count(*) FROM done WHERE draft=''").fetchone(), (1,))

    def test_lost_connection_keeps_last_commit(self):
        def fail(batch):
            if "2" in batch:
                raise TimeoutError()
            return '{"1":"你好⟦1⟧","0":"再见⟦1⟧"}'

        with self.assertRaises(TimeoutError):
            run(self.rows, self.db, "x", 2, fail)
        calls = []
        self.assertTrue(run(self.rows, self.db, "x", 2,
                            lambda b: calls.append(list(b)) or "broken"))
        self.assertEqual(calls, [["2", "3"], ["2"], ["3"]])
        self.assertEqual(dict(self.db.execute("SELECT key,draft FROM done"))[next(iter(self.rows))],
                         "再见⟦1⟧")

    def test_bad_envelope_rejected_as_a_whole(self):
        batch = {"0": next(iter(self.rows.values()))}
        for reply in ['{"0":"好⟦1⟧","0":""}', '{"0":"好⟦1⟧","1":""}', '[]', 'oops']:
            self.assertEqual(inspect(batch, reply), ({}, {"0": "structure"}))
        for bad in ["⟦1⟧好⟦1⟧", "好⟦2⟧", "⟦1省⟧好", "<<set $x>>好⟦1⟧", "⟦1⟧abc"]:
            self.assertFalse(inspect(batch, json.dumps({"0": bad}))[0])

    def test_bound_and_no_foreign_input(self):
        self.assertTrue(run(self.rows, self.db, "x", 4, lambda _: "{}"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM attempts").fetchone(), (7,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM done WHERE draft=''").fetchone(), (4,))
        item = next(iter(self.rows.values()))
        for data in [[item, item], [dict(item, action="approve")], [dict(item, slots=[])]]:
            with self.assertRaises(ValueError):
                load("\n".join(map(json.dumps, data)).encode())
