"""The visible zero pronoun is an explicit review choice, never an auto fix."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from dol_i18n import drafts, elision, labels, pronouns
from dol_i18n.assist import _quality
from dol_i18n.common import Problem, sha, utf16, write_csv
from dol_i18n.pack import compile_payload, replay
from dol_i18n.review import decisions, finalize, template
from dol_i18n.validation import PassageChecks


class Elision(unittest.TestCase):
    def setUp(self):
        self.src = "<<He>> puts <<his>> hat on as <<he>> leaves."
        self.draft = "⟦1⟧出门时⟦2省⟧戴上了⟦3省⟧帽子。"
        self.value = labels._restore(self.src, self.draft, elide=True)
        self.assertIsNotNone(self.value)
        self.host = dict(kind="passage", name=pronouns.WIDGETS, body="fixture",
                         widget=True, path=pronouns.WIDGET_PATH, host="trimmed")
        pin = patch.object(pronouns, "WIDGET_SHA256", sha(self.host["body"]))
        pin.start()
        self.addCleanup(pin.stop)
        self.where()

    def where(self, prefix="📖\n", suffix="\n", widget=False):
        self.unit = dict(kind="passage", path="here.twee", name="Here", host="exact",
                         body=prefix + self.src + suffix, widget=widget)
        self.row = dict(id="a", kind="passage", path="here.twee", name="Here", origin="primary",
                        host="exact", line=2, pos=utf16(prefix), original=self.src, issues=["macro"],
                        decision="review", candidates=[], previous="", translation="", refs=[])
        self.units = [self.host, self.unit]
        self.pkg = compile_payload({"typeB": {}}, [dict(self.row, translation=self.value)], [])

    def test_only_a_suggestion_until_explicit_expansion(self):
        meta = dict(reference_text="出门时戴上了帽子。", draft_slots="He,his,he", draft_checks="intro")
        checks = PassageChecks.from_units(self.units)
        drafts._apply(self.row, meta, self.draft, checks)
        self.assertEqual((meta["suggested_action"], meta["draft_wording"]), ("elide", "same"))
        self.assertEqual(meta["draft_elisions"], "⟦2省⟧ his | ⟦3省⟧ he")
        self.assertEqual(meta["draft_owners"], "出门时⟦2省⟧戴上了")
        self.assertEqual(meta["draft_checks"], "intro")
        self.assertTrue(checks.check(self.row, self.value))
        self.assertFalse(checks.explicit(self.row, self.value))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            sheet = folder / "reply.csv"
            fields = next(template("r", [self.row], (), ()))
            fields.update(meta, protected_text=labels.protected(self.src))
            data = dict(rows=[self.row], units=self.units, refs=[])
            def save(action="", text=""):
                fields.update(action=action, translation=text)
                write_csv(sheet, fields.keys(), [fields.values()])
            save()
            self.assertEqual(finalize("r", [self.row], [], sheet, units=self.units)[1]["selected"], 0)
            save("slots", self.draft)
            with self.assertRaisesRegex(Problem, "elide"):
                labels.expand(folder, "r", deepcopy(data), sheet, True)
            save("elide", self.draft)
            info, stats = labels.expand(folder, "r", data, sheet, False)
            self.assertEqual((info["slots"], info["elided_slots"], stats["selected"]), (1, 2, 1))
            row, = decisions(Path(info["csv"]))
            self.assertEqual((row["action"], row["translation"]), ("approve", self.value))
            self.assertEqual(next(decisions(sheet))["action"], "elide")
        target, = replay(self.pkg, self.units).values()
        self.assertEqual(target["after"], sha(self.unit["body"].replace(self.src, self.value)))
        self.assertEqual(next(iter(replay(self.pkg).values()))["context_deferred"], 1)

    def test_no_hiding_introductions_objects_switches_or_values(self):
        for token in ("He", "him", "person", "Him", "person1", "personselect 0", 'his "A"', "He 1",
                      "print _actor", "set $person to 1", "his ", "he $n"):
            src = f"First <<{token}>> then <<his>> hat."
            with self.subTest(token=token):
                self.assertIsNone(labels._restore(src, "⟦1省⟧还有⟦2⟧的帽子。", elide=True))
        for bad in ("⟦1⟧⟦3省⟧⟦2⟧甲", "⟦1⟧⟦2省⟧⟦2省⟧⟦3⟧甲", "⟦1⟧⟦2省⟧甲",
                    "⟦1⟧⟦2⟧⟦3⟧甲", "⟦1⟧⟦2省⟧⟦3⟧他", self.draft + "<<his>>",
                    self.draft + "⟦0省⟧", self.draft + "$name", self.draft + "[[next]]"):
            with self.subTest(bad=bad):
                self.assertIsNone(labels._restore(self.src, bad, elide=True))
        for src, draft in (("<<he>> nods at <<his>> hat.", "⟦1省⟧看了看⟦2省⟧帽子。"),
                           ("<<He>> sees $name and <<his>> hat.", "⟦1⟧看见⟦2⟧和⟦3省⟧帽子。")):
            self.assertIsNone(labels._restore(src, draft, elide=True))

    def test_mixed_hint_is_recomputed_from_remaining_slots(self):
        src = '<<He>> checks <span class="red"><<his>> hat</span> with <<his>> hand.'
        self.src = src
        self.where()
        for omit, flag in (("⟦5省⟧", ""), ("⟦5⟧", "n_mix")):
            meta = dict(reference_text="看着帽子。", draft_slots="He,span,his,/span,his")
            text = "⟦1⟧看着⟦2⟧⟦3省⟧帽子⟦4⟧，⟦X⟧伸手去拿。".replace("⟦X⟧", omit)
            drafts._apply(self.row, meta, text, PassageChecks.from_units(self.units))
            self.assertEqual(meta.get("draft_status"), "suggested")
            self.assertEqual(meta.get("draft_checks", ""), flag)
            self.assertIsNone(labels._restore(src, text.replace("⟦2⟧", "⟦2省⟧"), elide=True))

    def test_rejects_rewritten_code_or_missing_diagnostic_even_without_host(self):
        for value in (self.value.replace("<<his>>", "<<His>>"), self.value.replace("他", "她"),
                      self.value.replace(">>_text_output", ">>"), self.value.replace("!", "", 1),
                      self.value + "<<run go()>>", self.value + "⟦3⟧",
                      self.value.replace("<<he>>", '<<he "A">>')):
            with self.subTest(value=value):
                self.assertTrue(PassageChecks.from_units(self.units).explicit(self.row, value))
                bad = compile_payload({"typeB": {}}, [dict(self.row, translation=value)], [])
                for units in (self.units, None):
                    with self.assertRaises(Problem):
                        replay(bad, units)

    def test_qa_distinguishes_template_echo_from_real_dynamic_and_mixed_slots(self):
        _, src, cn = pronouns.SHARED[25492]
        enabled = dict(self.row, id="w", decision="approved", name=pronouns.WIDGETS,
                       pos=25492, original=src, translation=cn)
        explicit = dict(self.row, decision="approved", translation=self.value)
        other = dict(explicit, id="b", original="<<He>> takes <<his>> coat.",
                     translation="<<He>>穿上<<his>>的外套。")
        read = dict(explicit, id="c", original="Output: _text_output", translation="结果为 _text_output")
        same = dict(explicit, id="d", decision="auto", translation="<<He>>戴好<<his>>的帽子后<<he>>出门。")
        chosen = [explicit, other, read]
        def audit(*extra):
            return _quality(None, "r", [*extra, *chosen], chosen, "", True, {})
        stats = audit()
        self.assertEqual((stats["elided_rows"], stats["elided_slots"]), (1, 2))
        self.assertEqual(stats["flags"], {"dynamic": 1})
        self.assertEqual(audit(enabled, same)["flags"], {"dynamic": 1, "variants": 1, "n_mix": 1})
        explicit["translation"] = self.value.replace("!", "", 1)
        self.assertEqual(audit()["flags"], {"dynamic": 2})
        self.assertNotIn("elided_rows", audit())

    def blocked(self, units):
        self.assertTrue(PassageChecks.from_units(units).explicit(self.row, self.value))
        with self.assertRaises(Problem):
            replay(self.pkg, units)

    def test_needs_whole_line_unique_host_and_visible_parent(self):
        for units in ([self.unit], [*self.units, self.unit], [dict(self.host, body="other"), self.unit],
                      [self.host, dict(self.unit, host="missing")], [dict(self.host, widget=False), self.unit],
                      [*self.units, dict(kind="passage", name="Extra", body='<<widget "silently">>')]):
            self.blocked(units)
        for name in ("he", "his", "His", "person", "if", "silently"):
            self.blocked([*self.units, dict(name="more", kind="js", body=f'Macro.add("{name}", {{}});')])
        for left, right in (("prefix ", ""), ("", " suffix"), ("<<link 'A'>>\n", "\n<</link>>"),
                            ("<<widget 'A'>>\n", "\n<</widget>>"), ("<script>\n", "\n</script>"),
                            ("<<silently>>\n", "\n<</silently>>"), ("<!--\n", "\n-->"),
                            ("<<unknown>>\n", "\n<</unknown>>"), ("<<set $a to `\n", "\n`>>")):
            with self.subTest(left=left):
                self.where(left, right)
                self.blocked(self.units)

    def test_event_payload_requires_the_reviewed_script(self):
        self.where('<<widget "show">>\n<<if $ok>>\n<<addinlineevent "A">>\n',
                   '\n<</addinlineevent>>\n<</if>>\n<</widget>>', widget=True)
        script = dict(kind="js", name="eventpool.js", path="03-JavaScript/eventpool.js",
                      body='Macro.add("addinlineevent", {});', host="trimmed")
        with patch.object(elision, "_EVENT_SHA", sha(script["body"])):
            self.blocked(self.units)
            self.blocked([*self.units, dict(script, body=script["body"] + " ")])
            self.blocked([*self.units, script, dict(script, name="more")])
            replay(self.pkg, [*self.units, script])
            self.assertFalse(PassageChecks.from_units([*self.units, script]).explicit(self.row, self.value))
            self.where('<<widget "show">><</widget>>\n<<addinlineevent "A">>\n',
                       '\n<</addinlineevent>>', widget=True)
            self.blocked([*self.units, script])

    def test_missing_close_cannot_turn_a_hidden_line_into_narration(self):
        for opening in ('silently', 'widget "show"', 'replace "#out"', 'capture $item',
                        'addinlineevent "A"', 'nobr', 'script', 'timed 1s'):
            with self.subTest(opening=opening):
                self.where(f"<<{opening}>>\n", widget=opening.startswith("widget"))
                self.blocked(self.units)
        self.where('<<widget "show">><</widget>>\n', widget=True)
        self.blocked(self.units)
        self.where('<<silently>><<set $x to 1>><</silently>>\n<<if $x>>\n', '\n<</if>>')
        replay(self.pkg, self.units)
