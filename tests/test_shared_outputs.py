"""Explicit review of shared presentation points, using a tiny synthetic story."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dol_i18n import pronouns as p
from dol_i18n.assist import _call_sites, assist
from dol_i18n.common import Problem, hashfile, sha, utf16, write_lines
from dol_i18n.pack import compile_payload, replay
from dol_i18n.review import decisions, finalize


class OutputSites(unittest.TestCase):
    def test_intro_keeps_the_description_call_at_its_exact_position(self):
        tag, src, dst = p.SHARED[27718]
        self.assertEqual(tag, "He:intro")
        self.assertTrue(p.shared_edit(27718, src, dst, ["macro"]))
        self.assertTrue(dst.startswith("<<person>>"))
        self.assertFalse(p.shared_edit(27719, src, dst, ["macro"]))
        self.assertFalse(p.shared_edit(27718, src, dst.replace("<<person>>", ""), ["macro"]))
        self.assertFalse(p.shared_edit(27718, src, dst, ["macro", "variable"]))

    def test_call_sites_count_only_other_selected_rows_once_per_macro(self):
        def row(value, **change):
            return dict(dict(kind="passage", name="Scene", decision="auto", translation=value), **change)

        rows = [row("<<him>><<him>> <<His>>"), row("<<him 2>>", decision="approved"),
                row("<<Him>> <<himself>> <<his>>"), row("<<him>>", kind="js"),
                row("<<him>>", name=p.WIDGETS), row("<<him>>", decision="review")]
        offers = [dict(basis=word) for word in ("him:t", "him:n", "His:n", "He:intro")]
        self.assertEqual(_call_sites(rows, offers), {"him": 2, "His": 1, "He": 0})
        self.assertEqual(offers[0]["examples"], offers[1]["examples"])


class SharedOutputs(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)
        (self.path/"review").mkdir()
        text = '📚\n<<widget "him">>\n'
        self.rows, fixes = [], {}
        for n, word, output in ((0, "n", "对方"), (1, "t", "他们"), (2, "other", None)):
            src = '<<set _text_output to "them">>'
            text += '<<if $pronoun is "' + word + '">>\n'
            pos = utf16(text)
            self.rows.append(dict(id=str(n), kind="passage", path=p.WIDGET_PATH, name=p.WIDGETS,
                                  host="exact", line=n+1, origin="primary", original=src, pos=pos, key="",
                                  issues=["ambiguous","macro"], refs=[], candidates=[], previous="",
                                  translation="", decision="review"))
            if output:
                fixes[pos] = ("him:" + word, src, src.replace("them", output))
            text += src + "\n<</if>>\n"
        text += '<</widget>>'
        self.host = dict(name=p.WIDGETS, path=p.WIDGET_PATH, body=text, host="exact",
                         widget=True, kind="passage")
        self.args = SimpleNamespace(assist="pronouns", limit=10, dry_run=False, focus=[], review=None)
        s = patch.multiple(p, WIDGET_SHA256=sha(text), SHARED=fixes)
        s.start()
        self.addCleanup(s.stop)

    def propose(self, hosts, path=None):
        rows = deepcopy(self.rows)
        finalize("r", rows, [], path, units=hosts)
        self.args.review = path
        return assist(self.path, "r", dict(rows=rows, refs=[], units=hosts), self.args,
                      hashfile(path) if path else "")

    def test_suggestions_do_not_approve_and_only_fit_their_exact_sites(self):
        view = self.propose([self.host])
        records = list(decisions(Path(view["csv"])))
        self.assertEqual([r["basis"] for r in records], ["him:n", "him:t"])
        self.assertTrue(all(not (r["action"] or r["translation"]) for r in records))
        self.assertEqual(finalize("r", deepcopy(self.rows), [], Path(view["csv"]),
                                  units=[self.host])[1]["selected"], 0)
        path = self.path/"chosen.jsonl"
        good = records[0]["suggestion"]
        write_lines(path, [dict(run="r", id="0", action="approve", translation=good)])
        rows = deepcopy(self.rows)
        self.assertEqual(finalize("r", rows, [], path, units=[self.host])[1]["review_actions"], 1)
        rest = self.propose([self.host], path)
        self.assertEqual((rest["shown"], rest["carried"]), (1, 1))
        data = compile_payload({"typeB": {}}, rows, [])
        target, = replay(data, [self.host]).values()
        self.assertEqual(target["after"], sha(self.host["body"].replace("them", "对方", 1)))
        self.assertEqual(next(iter(replay(data).values()))["context_deferred"], 1)
        for i, value in [(2, good), (1, good), (0, good + "<<set $x to 0>>"),
                         (0, good.replace("_text_output", "$pronoun"))]:
            write_lines(path, [dict(run="r", id=str(i), action="approve", translation=value)])
            with self.assertRaises(Problem):
                finalize("r", deepcopy(self.rows), [], path, units=[self.host])
            altered = deepcopy(self.rows)
            altered[i]["translation"] = value
            for units in (None, [self.host]):
                with self.assertRaises(Problem):
                    replay(compile_payload({"typeB": {}}, altered, []), units)

    def test_source_override_and_activation_are_separate_from_assignment_shape(self):
        path = self.path/"chosen.jsonl"
        text = '<<set _text_output to "对方">>'
        write_lines(path, [dict(run="r", id="0", action="approve", translation=text)])
        rows = deepcopy(self.rows)
        rows[0]["translation"] = text
        for hosts in ([dict(self.host, body=self.host["body"]+" ")], [dict(self.host, widget=False)],
                      [dict(self.host, path="other.twee")], [self.host, self.host],
                      [self.host, dict(kind="js", name="a.js", body='Macro.delete("him")')]):
            self.assertEqual(self.propose(hosts)["shown"], 0)
            with self.assertRaises(Problem):
                finalize("r", deepcopy(self.rows), [], path, units=hosts)
            with self.assertRaises(Problem):
                replay(compile_payload({"typeB": {}}, rows, []), hosts)
