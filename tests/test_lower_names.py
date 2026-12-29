"""Neutral data. Pin the test bodies, never bypass the location checks."""
from copy import deepcopy
from html import escape
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from dol_i18n.common import OUTPUT, STORY, Problem, dumps, sha, utf16, write_json, write_lines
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


def refused(test, request, row, rows, refs, units, *, standalone=True):
    """A rejected candidate must also fail manual approval and direct ZIP replay."""
    test.assertEqual(row["decision"], "review")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "review.jsonl"
        for action, value in [("accept", ""), ("approve", row["candidates"][0])]:
            write_lines(path, [dict(run="x", id=row["id"], action=action, translation=value)])
            with test.assertRaises(Problem) as error:
                finalize("x", deepcopy(rows), refs, path, units=iter(units))
            test.assertEqual(error.exception.code, "TRANSLATION_INVALID")
    for context in (units, None) if standalone else (units,):
        with test.assertRaises(Problem) as error:
            replay(request, context)
        test.assertEqual(error.exception.code, "UNSAFE_TEXT")


@patch("dol_i18n.lower_names.PINS", PINS)
class LowerNames(unittest.TestCase):
    def test_clothing_keys_cannot_be_replaced_as_ordinary_js_labels(self):
        for label in ('name_cap: "Other",', 'name_cap: "蓝裤子",'):
            request = data(label=label)
            request["typeB"][STORY] = []
            rows, refs, units = compare_inputs(request)
            with self.subTest(label=label):
                refused(self, request, rows[1], rows, refs, units)
                self.assertIn("clothing_key", rows[1]["issues"])

    def test_key_protection_uses_the_script_even_for_substrings(self):
        for key in ("name", "name_cap"):
            prefix = '// 📦\nconst box = { '+key+':\n  '
            value = '"Blue pants"'
            script = prefix+value+' };'
            def source():
                c = inventory()
                path = "base-clothing/clothing-sample.js"
                u = Unit(path, "js", "clothing-sample.js", "", 1, script, script, "exact")
                u.script_path = path
                c.add(u)
                return c
            request = {"typeB": {STORY: [], OUTPUT: [dict(fileName="clothing-sample.js",
                       f=value, t='"改名"', js=True, pos=utf16(prefix))]}}
            rows, refs, units = compare_inputs(request, source(), source())
            with self.subTest(key=key):
                refused(self, request, rows[-1], rows, refs, units, standalone=False)
                self.assertIn("clothing_key", rows[-1]["issues"])

    def test_key_protection_is_scoped_and_ignores_commented_providers(self):
        from dol_i18n.lower_names import field_positions
        from dol_i18n.validation import check_script
        prefix = "/*\n"+NAME+"\n*/\nconst sample = \x60\n"+NAME+"\n\x60;\n"+PREFIX
        self.assertEqual(field_positions(prefix+NAME), {utf16(prefix): NAME})
        for text, value in [
            ('"name_cap": "Blue",', '"other": "Blue",'),
            ("name: /* key */ 'Blue',", "name: /* key */ 'Red',"),
            ('name_cap: "Blue", desc: "Box"', 'name_cap: "Red", desc: "盒子"'),
        ]:
            with self.subTest(text=text):
                self.assertEqual(check_script("clothing-demo.js", 0, text, value), ["clothing_key"])
                self.assertEqual(check_script("colours.js", 0, text, value), [])
        self.assertEqual(check_script("clothing-demo.js", 0, NAME+'desc: "Box"', NAME+'desc: "盒子"'), [])
        for prefix in ("const choice = flag ? obj.name : ", "const choice = flag ? name_cap : "):
            self.assertEqual(check_script("clothing-demo.js", 0, prefix+'"Blue"', prefix+'"蓝色"'), [])

    def test_key_protection_tracks_nested_expressions_to_the_property_boundary(self):
        from dol_i18n.validation import check_script
        for item in ('name: ("Blue")', 'name: "Old " + "Blue"', 'name_cap: choose(0, "Blue")',
                     'name: ["Old", "Blue"][1]', 'name: condition ? "Old" : "Blue"'):
            text = "{ "+item+', description: "Box" }'
            with self.subTest(text=text):
                self.assertEqual(check_script("clothing-box.js", 0, text, text.replace("Blue", "Red")),
                                 ["clothing_key"])
                self.assertEqual(check_script("clothing-box.js", 0, text, text.replace("Box", "盒子")), [])
        self.assertEqual(check_script("clothing-box.js", 0, '"label": "Box"', '"name_cap": "Box"'),
                         ["clothing_key"])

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


WIDGETS = '<<widget "he">>reader<</widget>>'
HELPERS = {"03-JavaScript/base.js": "outfit();", "03-JavaScript/base-clothing.js": "clothing();",
           "03-JavaScript/sextoys.js": "checkSize();"}
MIXED = "<<He>> folds $worn.lower.name near <<his>> bag. <<He>> waits."
CHINESE = "<<He>>把$worn.lower.cn_name_cap叠放在<<his>>包边。<<He>>等着。"


def mixed(text=MIXED, *, widget=True, body=WIDGETS, helpers=HELPERS, **opts):
    c = inventory(text=text, bodies={**SCRIPTS, **helpers}, **opts)
    u = Unit("base-system/text.twee", "passage", "Widgets Text", ":: Widgets Text [widget]",
             1, body, body, "exact")
    u.widget = widget
    c.add(u)
    return c


@patch("dol_i18n.lower_names.PINS", PINS)
@patch("dol_i18n.pronouns.WIDGET_SHA256", sha(WIDGETS))
@patch("dol_i18n.lower_names.HELPERS", {path: sha(s) for path, s in HELPERS.items()})
class MixedLowerNames(unittest.TestCase):
    def test_retest_list_reuses_original_decisions_and_counts_calls_separately(self):
        from dol_i18n.pipeline import report_files
        from dol_i18n.undies import baseline

        def collect(folder, rows, units, counts):
            state = dict(rules="previous")
            write_lines(folder/"rows.jsonl", rows)
            write_lines(folder/"units.jsonl", units)
            counts_by_decision = dict(auto=sum(r["decision"] == "auto" for r in rows))
            write_json(folder/"summary.json", dict(targets=len(rows), decisions=counts_by_decision,
                                                   lower_mixed=counts))
            write_json(folder/"manifest.json", dict(run=sha(dumps(state)), state=state, files=report_files(folder)))
            return baseline(folder)

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            text = "<<undies>>"+LINE+"<<undies>><<he>><<He>>"
            old = "<<undies>>"+OLD+"<<undies>><<he>><<He>>"
            rows, _, units = compare_inputs(data(text=text, translation=old), mixed(text), mixed(text))
            self.assertEqual(rows[0]["decision"], "auto")
            counts = dict(rows=1, calls=4, by_macro=[dict(name=k, count=n)
                          for k, n in [("He", 1), ("he", 1), ("undies", 2)]])
            report = collect(folder, rows, units, counts)
            mixed_rows = report["mixed"]
            self.assertEqual((mixed_rows["rows"], mixed_rows["calls"], mixed_rows["undies_rows"],
                              mixed_rows["undies_calls"]), (1, 4, 1, 2))
            case, = mixed_rows["cases"]
            self.assertEqual(case["calls"], ["undies", "undies", "he", "He"])
            self.assertEqual(case["before_read"], 1)
            self.assertEqual(mixed_rows["undies_without_other_macros"], 0)
            self.assertEqual(case["pos"], utf16(BEFORE))
            self.assertEqual(case["id"], rows[0]["id"])
            self.assertFalse(case["flagged"])
            self.assertNotIn("Brush", dumps(report))
            self.assertNotIn("拍掉", dumps(report))
            self.assertNotIn("shop.twee", dumps(report))
            # Removing an outer provider must keep the old denominator and mark the case.
            missing = collect(folder, rows[:1], units, counts)
            self.assertTrue(missing["mixed"]["cases"][0]["flagged"])
            self.assertEqual(missing["mixed"]["undies_rows"], 1)
            for bad in (dict(counts, calls=2), dict(counts, rows=3), dict(counts, by_macro=[])):
                with self.assertRaisesRegex(Problem, "混排"):
                    collect(folder, rows, units, bad)
            rows[0]["lower_calls"] = ["he", "He", "undies", "undies"]
            with self.assertRaisesRegex(Problem, "混排"):
                collect(folder, rows, units, counts)
            text = "<<undies>>"+LINE+"<<undies>>"
            request = data(text=text, translation="<<undies>>"+OLD+"<<undies>>")
            single, _, units = compare_inputs(request, mixed(text), mixed(text))
            single.append(dict(single[0], id="waiting", decision="review"))
            counts = dict(rows=1, calls=2, by_macro=[dict(name="undies", count=2)])
            report = collect(folder, single, units, counts)
            self.assertEqual(report["mixed"]["undies_without_other_macros"], 1)
            self.assertEqual(report["mixed"]["undies_calls"], 2)
            self.assertEqual(report["mixed"]["rows"], 1)

    def test_package_only_fragment_cannot_switch_an_inline_slot_or_property(self):
        text = "Check $worn.under_lower.name."
        for part, replacement in [("under_lower", "genitals"), ("name", "cn_name_cap"),
                                  ("under_lower.name", "lower.name"), ("name.", "cn_name_cap。")]:
            pos = utf16(BEFORE+text[:text.index(part)])
            entry = dict(pN="Shop", f=part, t=replacement, pos=pos)
            request = data(text=text)
            request["typeB"][STORY] = [entry]
            with self.subTest(part=part):
                rows, refs, units = compare_inputs(request, mixed(text), mixed(text))
                row, = [r for r in rows if r["original"] == part]
                refused(self, request, row, rows, refs, units, standalone=False)
                self.assertIn("worn_fragment", row["issues"])
        request["typeB"][STORY] = [dict(pN="Shop", f="Check", t="检查", pos=utf16(BEFORE))]
        rows, refs, units = compare_inputs(request, mixed(text), mixed(text))
        self.assertEqual(next(r for r in rows if r["original"] == "Check")["decision"], "auto")
        self.assertEqual(len(replay(compile_payload(request, rows, refs), units)), 2)

    def test_literal_js_overrides_only_disable_the_affected_call(self):
        for script, disabled in [('Macro.add("undies", custom);', True), ("Macro.delete('outfitChecks')", True),
                                 ('// Macro.add("undies", custom);', False),
                                 ("const str = 'Macro.add(\"undies\", custom)';", False),
                                 ('Macro.add("other", custom);', False)]:
            for call in ("", "<<he>>", "<<undies>>"):
                text, old = LINE+call, OLD+call
                package = data(text=text, translation=old)
                changed = mixed(text)
                changed.add(Unit("extra.js", "js", "extra.js", "", 1, script, script, "exact"))
                blocked = disabled and call == "<<undies>>"
                with self.subTest(call=call, script=script):
                    for before, after in [(changed, mixed(text)), (mixed(text), changed)]:
                        rows, _, _ = compare_inputs(package, before, after)
                        self.assertEqual(rows[0]["decision"], "review" if blocked else "auto")
                        self.assertEqual(rows[1]["lower_name"], "field")
                    if blocked:
                        rows, refs, _ = compare_inputs(package, mixed(text), mixed(text))
                        with self.assertRaises(Problem):
                            replay(compile_payload(package, rows, refs), map(vars, changed.units))
                        with self.assertRaises(Problem):
                            finalize("x", rows, refs, units=map(vars, changed.units))

    def test_neither_inner_provider_nor_assignment_borrows_the_outer_proof(self):
        text, old = LINE+" <<undies>>", OLD+" <<undies>>"
        for slot, other in [("under_lower", "genitals"), ("genitals", "under_lower")]:
            read = f"<<set _text_output to $worn.{slot}.name>>"
            prefix = '<<widget "undies">>\n<<outfitChecks>>\n'
            body = prefix+read+"\n<<print _text_output>>\n<</widget>>"
            local = f"$worn.{slot}.cn_name_cap"
            guard = f'(typeof {local} === "string" && {local}) || $worn.{slot}.name'
            def source():
                c = mixed(text, body=body)
                for name in (slot, other):
                    file = f"clothing-{name}.js"
                    path = "base-clothing/"+file
                    u = Unit(path, "js", file, "", 1, SCRIPT, SCRIPT, "exact")
                    u.script_path = path
                    c.add(u)
                return c
            for value in [f"<<set _text_output to {local}>>",
                          f"<<set _text_output to $worn.{other}.cn_name_cap>>",
                          f"<<set _text_output to {guard}>>", f"<<- {guard}>>",
                          f"<<set _other to {local}>>"]:
                request = data(text=text, translation=old)
                inner = dict(pN="Widgets Text", f=read, t=value, pos=utf16(prefix))
                request["typeB"][STORY].append(inner)
                for name in (other, slot):
                    request["typeB"][OUTPUT].append(dict(request["typeB"][OUTPUT][0],
                                                         fileName=f"clothing-{name}.js"))
                with self.subTest(slot=slot, value=value), patch("dol_i18n.pronouns.WIDGET_SHA256", sha(body)):
                    rows, refs, units = compare_inputs(request, source(), source())
                    self.assertEqual([r["lower_name"] for r in rows if r["decision"] == "auto"],
                                     ["fallback", "field"])
                    self.assertEqual(finalize("x", rows, refs, units=units)[1]["pending"], 3)
                    payload = compile_payload(request, rows, refs)
                    self.assertEqual(len(replay(payload, units)), 2)
                    for row in (r for r in rows if r["decision"] == "review"):
                        ref, = [r for r in refs if r["id"] in row["refs"]]
                        injected = deepcopy(payload)
                        injected["typeB"][ref["group"]].append(ref["raw"])
                        refused(self, injected, row, rows, refs, units)
                        forged = [dict(r, decision="auto", lower_name="field" if r["kind"] == "js" else "fallback",
                                       translation=r["candidates"][0]) if r is row else r for r in rows]
                        with self.assertRaises(Problem) as error:
                            finalize("x", forged, refs, units=units)
                        self.assertEqual(error.exception.code, "TRANSLATION_INVALID")

    def test_unchanged_variable_counts_do_not_allow_reordered_reads(self):
        a, b = "$worn.under_lower.name", "$worn.genitals.name"
        for text, value in [
            (LINE+" <<undies>>", "<<undies>>拍掉$worn.lower.name上的灰。"),
            (f"Check {a} and {b}.", f"检查{b}和{a}。"),
            (f"<<undies>>Read {a}.<<undies>>", f"<<undies>><<undies>>读{a}。"),
            (f"Read {b}. <<test 1>>", f"<<test 1>>读{b}。"),
        ]:
            request = data(text=text, translation=value)
            with self.subTest(text=text):
                rows, refs, units = compare_inputs(request, mixed(text), mixed(text))
                refused(self, request, rows[0], rows, refs, units)
                self.assertIn("worn_order", rows[0]["issues"])
                self.assertEqual(rows[1]["lower_name"], "field")
        self.assertEqual(check(f"Read {a} <<undies>> {b}.", f"读{a}<<undies>>{b}。"), [])
        self.assertEqual(check("Check $x and $y.", "检查$y和$x。"), [])

    def test_outer_call_does_not_authorize_an_inner_slot_or_its_assignment(self):
        # Tiny synthetic widgets. Only the outer garment has a proven provider.
        text, old = LINE+" <<undies>>", OLD+" <<undies>>"
        prefix = '<<widget "undies">>\n'
        for slot in ("under_lower", "genitals"):
            read = f"<<set _text_output to $worn.{slot}.name>>"
            proposed = read.replace(".name>>", ".cn_name_cap>>")
            body = prefix+read+"\n<</widget>>"
            entry = dict(pN="Widgets Text", f=read, t=proposed, pos=utf16(prefix))
            package = data(text=text, translation=old)
            package["typeB"][STORY].append(entry)

            def source():
                c = mixed(text, body=body)
                u = c.units[-1]
                u.rows.append(dict(id="inner", name=u.name, kind=u.kind, path=u.path, line=2,
                                   position=len(prefix), pos=utf16(prefix), original=read, key="",
                                   host=u.host, context=u.context, body_hash=u.body_hash))
                return c

            with self.subTest(slot=slot), patch("dol_i18n.pronouns.WIDGET_SHA256", sha(body)):
                rows, refs, units = compare_inputs(package, source(), source())
                outer, provider, inner = rows
                self.assertEqual((outer["translation"], provider["translation"]), (SAFE+" <<undies>>", LABEL))
                self.assertEqual(inner["decision"], "review")
                self.assertIn("variable", inner["issues"])
                _, stats = finalize("x", rows, refs, units=units)
                self.assertEqual(stats["history"], {"retained": 1, "replaced": 1, "unresolved": 1})
                payload = compile_payload(package, rows, refs)
                self.assertEqual(len(replay(payload, units)), 2)
                payload["typeB"][STORY].append(entry)
                with self.assertRaises(Problem) as failure:
                    replay(payload, units)
                self.assertEqual(failure.exception.code, "UNSAFE_TEXT")

    def test_both_source_and_compiled_widget_tags_must_match(self):
        from dol_i18n.pipeline import _unit_row
        from dol_i18n.sources import extract, inventory as files
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "base-system" / "text.twee"
            src.parent.mkdir()
            host = root / "page.html"
            for header, tags, expected in [(" [widget]", 'tags="widget"', True),
                                           ("", 'tags="widget"', False), (" [widget]", "", False),
                                           (" [widget]", 'tags="widget" tags=""', False)]:
                src.write_text(":: Widgets Text"+header+"\n"+WIDGETS, encoding="utf8")
                host.write_text(f'<tw-storydata><tw-passagedata name="Widgets Text" {tags}>'
                                f'{escape(WIDGETS)}</tw-passagedata></tw-storydata>', encoding="utf8")
                unit, = extract(root, {"version": "0.1", "prefix": ""}, files(root), host).units
                self.assertEqual(unit.widget, expected)
                self.assertEqual(_unit_row(unit).get("widget", False), expected)

    def test_guarded_print_keeps_every_call_on_its_side_of_the_read(self):
        from dol_i18n.lower_names import FALLBACK, LOCAL
        for text, old, calls in [
            (MIXED, CHINESE, ["He", "his", "He"]),
            (LINE+"<<he>><<him>>", OLD+"<<he>><<him>>", ["he", "him"]),
            ("<<undies>>"+LINE+"<<person>>", "<<undies>>"+OLD+"<<person>>", ["undies", "person"]),
            ("<<nervously>>"+LINE+"<<bottom>>", "<<nervously>>"+OLD+"<<bottom>>", ["nervously", "bottom"]),
        ]:
            with self.subTest(calls=calls):
                rows, refs, units = compare_inputs(data(text=text, translation=old), mixed(text), mixed(text))
                self.assertEqual(rows[0]["translation"], old.replace(LOCAL, FALLBACK))
                self.assertEqual(rows[0]["lower_calls"], calls)
                self.assertEqual(rows[0]["candidates"], [old])
                _, stats = finalize("x", rows, refs, units=iter(units))
                self.assertEqual(stats["history"], {"retained": 1, "replaced": 1})
                package = compile_payload(data(), rows, refs)
                self.assertEqual(len(replay(package, units)), 2)
                self.assertEqual(sum(x["context_deferred"] for x in replay(package).values()), 2)

    def test_reject_moved_read_moved_macro_dropped_call_and_extra_arguments(self):
        from dol_i18n.lower_names import FALLBACK, LOCAL
        for value in [CHINESE.replace("<<his>>", ""), CHINESE.replace("<<He>>", "<<he>>"),
                      CHINESE.replace("<<his>>", "<<his 1>>"), CHINESE+"<<He>>",
                      "<<He>><<his>>"+OLD+"<<He>>", "<<his>>"+OLD+"<<He>><<He>>",
                      CHINESE.replace(LOCAL, LOCAL+".field"), CHINESE+"<<set $value to 1>>"]:
            with self.subTest(value=value):
                rows, _, units = compare_inputs(data(text=MIXED, translation=value), mixed(), mixed())
                self.assertEqual(rows[0]["decision"], "review")
                bad = data(text=MIXED, translation=value.replace(LOCAL, FALLBACK))
                for context in (units, None):
                    with self.assertRaises(Problem):
                        replay(bad, context)

    def test_state_writes_unknowns_and_delayed_text_stay_in_review(self):
        for call in ["person1", "generate1", "lowerstrip", "flaunting", "steed_text", "incggpenisinsecurity",
                     "Penisremarkquote", "unknown", "he 1", "He 'Pat'", "his "]:
            macro = "<<"+call+">>"
            en, zh = macro+LINE, macro+OLD
            with self.subTest(call=call):
                rows, _, _ = compare_inputs(data(text=en, translation=zh), mixed(en), mixed(en))
                self.assertEqual(rows[0]["decision"], "review")
        start = "<<addinlineevent>>\n"
        def snippet():
            return mixed(before=start, after="\n<</addinlineevent>>")
        rows, _, _ = compare_inputs(data(text=MIXED, translation=CHINESE, before=start), snippet(), snippet())
        self.assertEqual(rows[0]["decision"], "review")

    def test_dependency_identity_and_extra_definitions_on_both_sides(self):
        choices = [mixed(widget=False), mixed(body=WIDGETS+" "), mixed(), mixed(), mixed()]
        choices[2].add(deepcopy(choices[2].units[-1]))
        choices[3].add(Unit("other.twee", "passage", "Other", ":: Other", 1,
                            "", '<<widget "he">>other<</widget>>', "exact"))
        choices[4].units[-1].path = "other.twee"
        request = data(text=MIXED, translation=CHINESE)
        rows, refs, units = compare_inputs(request, mixed(), mixed())
        package = compile_payload(request, rows, refs)
        for index, bad in enumerate(choices):
            with self.subTest(index=index):
                for a, b in ((bad, mixed()), (mixed(), bad)):
                    ret, _, _ = compare_inputs(request, a, b)
                    self.assertEqual([item["decision"] for item in ret], ["review", "auto"])
                with self.assertRaises(Problem):
                    replay(package, map(vars, bad.units))
                with self.assertRaises(Problem):
                    finalize("x", rows, refs, units=map(vars, bad.units))

    def test_only_the_needed_script_pins_are_required(self):
        for name, missing in [("he",set()), ("undies",{"base.js","base-clothing.js"}),
                              ("genitals",{"base-clothing.js"}), ("penis",{"sextoys.js"}),
                              ("pussy",set()), ("bottom",set())]:
            en, zh = LINE+"<<"+name+">>", OLD+"<<"+name+">>"
            request = data(text=en, translation=zh)
            for path in HELPERS:
                changed = mixed(en, helpers={**HELPERS, path: "changed()"})
                expected = "review" if PurePosixPath(path).name in missing else "auto"
                with self.subTest(name=name, path=path):
                    for a, b in ((changed, mixed(en)), (mixed(en), changed)):
                        ret, _, _ = compare_inputs(request, a, b)
                        self.assertEqual(ret[0]["decision"], expected)
