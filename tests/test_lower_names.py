"""Neutral data. Pin the test bodies, never bypass the location checks."""
from copy import deepcopy
from pathlib import PurePosixPath
import unittest
from unittest.mock import patch

from dol_i18n.common import OUTPUT, STORY, Problem, sha, utf16
from dol_i18n.dictionary import from_mod
from dol_i18n.matching import account, compare
from dol_i18n.pack import compile_payload, replay
from dol_i18n.review import finalize
from dol_i18n.sources import Corpus, Unit
from dol_i18n.validation import check


TABLE = "base-clothing/clothing-lower.js"
NAME = 'name_cap: "Blue pants",'
LABEL = NAME+'cn_name_cap: "蓝裤子",'
LINE = 'Brush dust off your $worn.lower.name.'
OLD = '拍掉$worn.lower.cn_name_cap上的灰。'
SAFE = ('拍掉<<- (typeof $worn.lower.cn_name_cap === "string" && '
        '$worn.lower.cn_name_cap) || $worn.lower.name>>上的灰。')
PREFIX = '// 📦\nnew ClothesItem({\n  '
SCRIPT = PREFIX+NAME+'\n});'
BEFORE = '📚\n<<if $ready>>\n  '
AFTER = '\n<</if>>'
SCRIPTS = {TABLE: SCRIPT, "base-clothing/ClothesItem.js": "class ClothesItem {}",
           "base-clothing/init.js": "initLower();", "03-JavaScript/ingame.js": "trim();"}
PINS = {p: {sha(s)} for p, s in SCRIPTS.items()}


def inventory(*, before=BEFORE, after=AFTER, text=LINE, bodies=SCRIPTS, host="exact", tagged=False):
    c = Corpus("0.1")

    def add(path, name, body, literal, kind):
        u = Unit(path, kind, name, ":: "+name if kind == "passage" else "", 1, body, body, host)
        u.script_path = path if kind == "js" else ""
        u.untagged = kind == "passage" and not tagged
        c.add(u)
        if literal:
            start = body.index(literal)
            u.rows.append(dict(id=name, name=name, kind=kind, path=path, position=start,
                               pos=utf16(body[:start]), line=1+body[:start].count("\n"), original=literal,
                               key="", host=host, context=u.context, body_hash=u.body_hash))
    # Read before write in source order, just as in a real game.
    add("shop.twee", "Shop", before+text+after, text, "passage")
    for path, body in bodies.items():
        add(path, PurePosixPath(path).name, body, NAME if path == TABLE else "", "js")
    return c


def data(label=LABEL, translation=OLD, before=BEFORE, text=LINE):
    return {"typeB": {
        STORY: [dict(pN="Shop", f=text, t=translation, pos=utf16(before))],
        OUTPUT: [dict(fileName="clothing-lower.js", f=NAME, t=label, js=True, pos=utf16(PREFIX))],
    }}


def compare_inputs(package=None, old=None, new=None, source="mod", trusted=True):
    new = new or inventory()
    refs = list(from_mod(package or data(), source))
    for i, ref in enumerate(refs):
        ref["id"] = "r"+str(i)
    result, _ = compare(old or inventory(), new, refs, trusted_version=trusted)
    return result, refs, list(map(vars, new.units))


@patch("dol_i18n.lower_names.PINS", PINS)
class LowerNames(unittest.TestCase):
    def test_field_is_verbatim_but_fallback_is_an_adaptation(self):
        rows, refs, units = compare_inputs()
        reader, provider = rows
        self.assertEqual(provider["translation"], LABEL)
        self.assertEqual(reader["translation"], SAFE)
        self.assertEqual(reader["candidates"], [OLD])
        self.assertEqual([r["lower_name"] for r in rows], ["fallback", "field"])
        self.assertEqual([r["status"] for r in account(refs, rows)], ["replaced", "retained"])
        _, stats = finalize("x", rows, refs, units=units)
        self.assertEqual((stats["selected"], stats["review_actions"]), (2, 0))
        package = compile_payload(data(), rows, refs)
        results = {v["kind"]: v for v in replay(package, units).values()}
        self.assertEqual(results["passage"]["after"], sha(BEFORE+SAFE+AFTER))
        self.assertEqual(results["js"]["after"], sha(SCRIPT.replace(NAME, LABEL)))
        self.assertEqual(sum(r["context_deferred"] for r in replay(package).values()), 2)
        self.assertEqual(check(NAME, LABEL, "js"), ["script_structure"])
        self.assertEqual(check(LINE, OLD), ["variable"])

    def test_no_unproven_contract_or_misplaced_field(self):
        for opts in [dict(source="dictionary"), dict(trusted=False),
                     dict(old=inventory(host="source")), dict(new=inventory(host="source")),
                     dict(old=inventory(bodies={TABLE: SCRIPT})),
                     dict(new=inventory(bodies={**SCRIPTS, TABLE: SCRIPT+" "})),
                     dict(new=inventory(bodies={**SCRIPTS, "base-clothing/init.js": "newInit();"}))]:
            with self.subTest(keys=list(opts)):
                self.assertTrue(all(r["decision"] == "review" for r in compare_inputs(**opts)[0]))
        for change in ("path", "duplicate", "off_by_one"):
            new = inventory()
            package = data()
            if change == "path":
                new.units[1].script_path = "wrong/clothing-lower.js"
            elif change == "duplicate":
                new.add(deepcopy(new.units[-1]))
            else:
                package["typeB"][OUTPUT][0]["pos"] += 9
            with self.subTest(change=change):
                rows, _, _ = compare_inputs(package, new=new)
                self.assertTrue(all(r["decision"] == "review" for r in rows))

    def test_labels_must_be_inert_and_preserve_the_english_key(self):
        for bad in [LABEL.replace("Blue", "Other"), LABEL.replace("蓝裤子", ""),
                    NAME+'cn_name_cap: name(),', NAME+'cn_name_cap: "a" + code(),',
                    LABEL.replace("蓝裤子", "蓝色<<x>>"), LABEL.replace("蓝裤子", "蓝色\\n"),
                    LABEL.replace("蓝裤子", "蓝色$score"), LABEL+"flag: true,", LABEL+LABEL,
                    NAME+'cn_name_cap: "蓝色",measure: "条",']:
            with self.subTest(value=bad):
                rows, _, units = compare_inputs(data(label=bad))
                self.assertTrue(all(r["decision"] == "review" for r in rows))
                only = data(label=bad)
                only["typeB"][STORY] = []
                with self.assertRaises(Problem):
                    replay(only, units)
                with self.assertRaises(Problem):
                    replay(only)

    def test_repeated_name_still_needs_a_complete_position_bijection(self):
        repeated = SCRIPT+"\n"+SCRIPT
        pins = {**PINS, TABLE: {sha(repeated)}}

        def source():
            c = inventory(bodies={**SCRIPTS, TABLE: repeated})
            owner = c.units[1]
            first, = owner.rows
            owner.rows.append(dict(first, id="other", line=first["line"]+4,
                                   position=repeated.rindex(NAME), pos=utf16(SCRIPT+"\n"+PREFIX)))
            c.audit.append(dict(path=TABLE, line=first["line"], state="possible_nontext"))
            return c

        for other in (LABEL, LABEL.replace("蓝", "红"), None):
            package = data()
            fields = package["typeB"][OUTPUT]
            if other:
                fields.insert(0, dict(fields[0], pos=utf16(SCRIPT+"\n"+PREFIX), t=other))
            with self.subTest(second=other), patch("dol_i18n.lower_names.PINS", pins):
                rows, refs, units = compare_inputs(package, source(), source())
                if other == LABEL:
                    self.assertEqual([r["translation"] for r in rows], [SAFE, LABEL, LABEL])
                    self.assertEqual([r["repeat_count"] for r in rows[1:]], [2, 2])
                    self.assertEqual(len(replay(compile_payload(package, rows, refs), units)), 2)
                else:
                    self.assertTrue(all(r["decision"] == "review" for r in rows))
                    self.assertIn("translation_conflict" if other else "script_structure", rows[1]["issues"])
                    self.assertIn("possible_nontext", rows[1]["issues"])

    def test_review_and_project_replay_require_the_same_compiled_context(self):
        rows, refs, units = compare_inputs()
        package = compile_payload(data(), rows, refs)
        for i, substitutions in [(0, dict(untagged=False)), (1, dict(script_path="elsewhere")),
                                 (2, dict(body="other constructor")), (3, dict(host="different"))]:
            changed = deepcopy(units)
            changed[i].update(substitutions)
            with self.subTest(index=i):
                with self.assertRaises(Problem):
                    finalize("x", rows, refs, units=iter(changed))
                with self.assertRaises(Problem):
                    replay(package, iter(changed))
        for change in (dict(lower_name="field"), dict(translation=OLD), dict(pos=0)):
            altered = [dict(rows[0], **change), rows[1]]
            with self.subTest(change=change), self.assertRaises(Problem):
                finalize("x", altered, refs, units=iter(units))

    def test_only_complete_direct_narration_has_a_rewritable_read(self):
        for start, end in [('<<set _x to "\n', '\n">>'), ("<<link \"Go\">>\n", "\n<</link>>"),
                           ("<<widget \"x\">>\n", "\n<</widget>>"), ("/*\n", "\n*/"),
                           ("<span title=\"\n", "\n\">"), ("[[\n", "\n|Shop]]"),
                           ("<<script>>\n", "\n<</script>>"), ("prefix ", ""),
                           ("", "\n"+LINE), ("<<capture $x>>\n", "\n<</capture>>")]:
            def source():
                return inventory(before=start, after=end)
            with self.subTest(prefix=start, tail=end):
                rows, _, units = compare_inputs(data(before=start), source(), source())
                self.assertEqual(rows[0]["decision"], "review")
                with self.assertRaises(Problem):
                    replay(data(translation=SAFE, before=start), units)
        for invalid in (OLD+"<<run fn()>>", OLD.replace("lower", "upper"),
                        OLD.replace("cn_name_cap", "cn_name_cap.value"), OLD+"$other", OLD+"\n", "[["+OLD+"]]"):
            with self.subTest(translation=invalid):
                self.assertEqual(compare_inputs(data(translation=invalid))[0][0]["decision"], "review")
        for opts in (dict(old=inventory(tagged=True)), dict(new=inventory(tagged=True))):
            self.assertEqual(compare_inputs(**opts)[0][0]["decision"], "review")
        for text in (LINE.replace("name.", "name.value."), LINE.replace("name.", "name()."),
                     LINE+LINE, LINE+" $worn.upper.name."):
            with self.subTest(text=text):
                rows, _, _ = compare_inputs(data(text=text), inventory(text=text), inventory(text=text))
                self.assertEqual(rows[0]["decision"], "review")

    def test_removing_the_only_provider_or_changing_the_expression_fails(self):
        rows, refs, units = compare_inputs()
        package = data(translation=SAFE)
        package["typeB"][OUTPUT] = []
        with self.assertRaises(Problem):
            replay(package, units)
        with self.assertRaises(Problem):
            replay(package)
        for invalid in [OLD, SAFE.replace(" || ", " && "), SAFE.replace("<<-", "<<print"),
                        SAFE.replace("lower.name", "lower.name.toUpperCase()"), SAFE+"<<set $x to 1>>"]:
            with self.subTest(value=invalid), self.assertRaises(Problem):
                replay(data(translation=invalid), units)
        rows[1].update(translation="", decision="skipped")
        with self.assertRaises(Problem):
            finalize("x", rows, refs, units=units)
