"""A review pattern can describe risk. It must not become matching evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from dol_i18n.common import Problem, hashfile
from dol_i18n.demo import fixture
from dol_i18n.pipeline import execute
from tools.review_patterns import inventory, report, signature


class ReviewPatterns(unittest.TestCase):
    def test_report_reads_a_verified_run_without_changing_it(self):
        with TemporaryDirectory() as temp:
            cfg = fixture(Path(temp))
            opts = SimpleNamespace(no_cache=False, dry_run=False)
            result, _ = execute(cfg, opts, lambda *args, **kwargs: None)
            folder = Path(result["folder"])
            before = {p.name: hashfile(p) for p in folder.iterdir() if p.is_file()}
            stats = report(folder)
            self.assertEqual(stats["run"], result["run"])
            self.assertEqual(stats["unresolved"], 6)
            self.assertGreaterEqual(stats["unlinked"], 2)
            self.assertEqual(sum(g["count"] for g in stats["patterns"]), 6)
            self.assertEqual(sum(g["multi"] for g in stats["patterns"]), stats["multiple"])
            self.assertEqual(before, {p.name: hashfile(p) for p in folder.iterdir() if p.is_file()})
            (folder/"rows.jsonl").write_bytes(b"")
            with self.assertRaises(Problem) as invalid:
                report(folder)
            self.assertEqual(invalid.exception.code, "BAD_CACHE")

    def test_ledger_is_the_denominator_even_when_a_reference_has_many_links(self):
        refs = [dict(id=k, original="Check <<his>> watch.", translation="看表。", kind="passage")
                for k in ("r1", "r2", "r3")]
        ledger = [dict(id=k, status="unresolved") for k in ("r1", "r2")]
        ledger.append(dict(id="r3", status="retained"))
        rows = [dict(refs=["r1", "r1", "r3"], issues=["macro", "delimiter"]),
                dict(refs=["r1"], issues=["macro", "ambiguous"])]
        first, second = inventory(refs, rows, ledger)
        self.assertEqual(first[1:], ("drop/his", {"ambiguous", "macro", "delimiter"}, 2))
        self.assertEqual(second[1:], ("drop/his", set(), 0))
        plain = dict(original="Clock", translation="时钟", kind="passage")
        self.assertEqual(signature(plain, set()), "row/unlinked")
        self.assertEqual(signature(plain, set(), linked=True), "row/no_issue")
        self.assertEqual(ledger[0]["status"], "unresolved")
        with self.assertRaises(Problem):
            list(inventory(refs[:1], rows, ledger))

    def test_identical_head_counts_can_hide_argument_and_order_changes(self):
        for a, b, expected in [
            ("<<his>> coat", "外套", "drop/his"),
            ("<<His>> coat", "外套", "drop/His"),
            ('<<his "Sam">> coat', "外套", "drop/his/args"),
            ("<<his>> coat, <<his>> hat", "<<his>>外套和帽子", "drop/his/partial"),
            ("<<his>><<person1>>", "<<person2>>", "several/different-count"),
            ("<<person1>><<He>>", "<<He>><<person1>>", "several/order"),
            ('<<set _text_output to "her">>', '<<set _text_output to "她">>', "literal/_text_output"),
            ('<<set _text_output to "her">>', '<<set $name to "她">>', "set/variable"),
            ("<<print $value", "<<print $name", "macro/incomplete"),
        ]:
            with self.subTest(a=a, b=b):
                ref = dict(kind="passage", original=a, translation=b)
                self.assertEqual(signature(ref, {"macro"}), expected)

    def test_field_read_requires_the_same_object_path(self):
        r = dict(kind="passage", original="$worn.top.name", translation="$worn.top.cn_name_cap")
        self.assertEqual(signature(r, {"variable"}), "variable/name-to-cn_name_cap")
        self.assertEqual(signature(dict(r, translation="$worn.other.cn_name_cap"), {"variable"}),
                         "variable/other")
        self.assertEqual(signature(dict(r, kind="js"), {"context_changed"}), "js/context")
        write = dict(kind="js", original='name_cap: "Coat",',
                     translation='name_cap: "Coat",cn_name_cap: "外套",')
        self.assertEqual(signature(write, {"script_structure"}), "js/add-cn_name_cap")
