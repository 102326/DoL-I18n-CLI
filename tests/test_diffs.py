import json
import unittest

from dol_i18n.diffs import groups


def _blk(path, kind, name, header, source):
    return {"path": path, "kind": kind, "name": name, "header": header, "source": source}


def _row(path, kind, name, rid, line, state, decision="review", issues=()):
    return {"path": path, "kind": kind, "name": name, "id": rid, "line": line,
            "state": state, "decision": decision, "issues": list(issues)}


class TestDiffs(unittest.TestCase):
    def test_group_filter_counts_header_and_json(self):
        before = [
            _blk("p/a.twee", "passage", "Intro", ":: Intro [t]", "hello\nold"),
            _blk("p/a.twee", "passage", "AutoOnly", ":: AutoOnly", "keep"),
        ]
        after = [
            _blk("p/a.twee", "passage", "Intro", ":: Intro [t]", "hello\nnew"),
            _blk("p/a.twee", "passage", "AutoOnly", ":: AutoOnly", "keep"),
        ]
        rows = [
            _row("p/a.twee", "passage", "Intro", "r2", 8, "ambiguous", "review", ["multi"]),
            _row("p/a.twee", "passage", "Intro", "r1", 2, "edited", "review", ["fmt"]),
            _row("p/a.twee", "passage", "Intro", "r0", 1, "same", "auto"),
            _row("p/a.twee", "passage", "AutoOnly", "r9", 1, "same", "auto"),
        ]
        res = groups(before, after, rows)
        self.assertEqual(len(res), 1)
        g = res[0]
        self.assertEqual((g["path"], g["kind"], g["name"], g["ids"], g["flags"]),
                         ("p/a.twee", "passage", "Intro", ["r1", "r2"], []))
        self.assertEqual((g["counts"], g["issues"]), ({"ambiguous": 1, "edited": 1}, ["fmt", "multi"]))
        self.assertIn(":: Intro [t]", g["diff"])
        self.assertIn("-old\n+new", g["diff"])
        self.assertTrue(json.dumps(res))

    def test_same_name_cross_dir_not_paired_and_no_fake_old(self):
        before = [_blk("dir1/s.twee", "passage", "Hub", ":: Hub", "secret_old")]
        after = [_blk("dir2/s.twee", "passage", "Hub", ":: Hub", "fresh_new")]
        g = groups(before, after, [_row("dir2/s.twee", "passage", "Hub", "m1", 3, "moved")])[0]
        self.assertEqual(g["flags"], ["missing_before"])
        self.assertTrue("--- /dev/null" in g["diff"] and "+fresh_new" in g["diff"] and "secret_old" not in g["diff"])

    def test_duplicate_missing_and_no_text_diff(self):
        before = [
            _blk("a.js", "js", "m", "// m", "v1"),
            _blk("a.js", "js", "m", "// m", "v2"),
            _blk("b.js", "js", "n", "// n", "same"),
            _blk("c.js", "js", "gone", "// g", "x"),
        ]
        after = [_blk("a.js", "js", "m", "// m", "v3"), _blk("b.js", "js", "n", "// n", "same")]
        rows = [
            _row("a.js", "js", "m", "1", 1, "edited"),
            _row("b.js", "js", "n", "2", 1, "context_changed"),
            _row("c.js", "js", "gone", "3", 1, "added"),
        ]
        res = {g["path"]: g for g in groups(before, after, rows)}
        self.assertEqual((res["a.js"]["flags"], res["c.js"]["flags"]), (["duplicate_before"], ["missing_after"]))
        self.assertTrue("v1" not in res["a.js"]["diff"] and "# [no_text_diff]" in res["b.js"]["diff"])

    def test_large_js_performance_truncation_and_determinism(self):
        base = [f"const x{i} = {i};" for i in range(4000)]
        edited = base[:2000] + ["const x2000 = 9999;"] + base[2001:]
        huge_new = [f"const y{i} = {'z' * 300};" for i in range(1200)]
        before = [
            _blk("js/big.js", "js", "big", "// big", "\n".join(base)),
            _blk("js/huge.js", "js", "huge", "// huge", "\n".join(base[:1200])),
        ]
        after = [
            _blk("js/big.js", "js", "big", "// big", "\n".join(edited)),
            _blk("js/huge.js", "js", "huge", "// huge", "\n".join(huge_new)),
        ]
        rows = [
            _row("js/huge.js", "js", "huge", "h1", 5, "edited"),
            _row("js/big.js", "js", "big", "b1", 2001, "edited"),
        ]
        r1 = groups(before, after, rows)
        self.assertEqual(r1, groups(list(reversed(before)), list(reversed(after)), list(reversed(rows))))
        self.assertIn("@@ -1999,7 +1999,7 @@", r1[0]["diff"])
        self.assertTrue(r1[1]["truncated"] and "large_diff" in r1[1]["flags"] and "[line truncated]" in r1[1]["diff"])
        self.assertLessEqual(len(r1[1]["diff"].splitlines()), 125)

if __name__ == "__main__":
    unittest.main()
