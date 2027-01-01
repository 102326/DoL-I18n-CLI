"""Frozen V0.6 failures. Offline triage only, never a decision import."""
from collections import Counter, defaultdict
from pathlib import Path
from bisect import bisect_right
import re
import sys

from semantic import (PINS, V0, V1, compiled, community, ensure, hashfile, inspect_mod, lines,
                      locate, read_json, read_lines, trace, MACRO, dumps)
from semantic_review import RUN
from dol_i18n import omission_migration as omission
from dol_i18n.common import write_json
from dol_i18n.guard_migration import actor_trace, order_conflict
from dol_i18n.choice_migration import Index, changed_slots
from dol_i18n.link_migration import label
from dol_i18n.pipeline import checked
from dol_i18n.pronouns import _EN, _ZH, _GENDER
from dol_i18n.sources import astrals, codepoint
from dol_i18n.validation import PassageChecks, VARIABLE, FORMAT

PENDING = "a748522071d3668aa1cfbefcd4f1518a3c27e481ece94e5972b34cf7a74b2b32"
BASE = "4183f901ef9f8211953a906f081e24b3579810d89bb5e61950cf6042518607ff"
PRON = re.compile(r"<<(?:he|his|him|himself|hes|hers|He|His|Him|Hers|Hes)>>")
BREAK = re.compile(r"<br\s*/?>", re.I)
SELECT = re.compile(r"<<\s*(?:person[1-6]?|persons|personselect|npc|switchperson)\b[^<>]*>>")
CONTROL = re.compile(r"<<\s*/?(?:if|else|elseif|switch|case|default|for|capture|include|widget|"
                     r"silently|timed|repeat|script|replace|append|prepend|defer)\b")
LITERAL = re.compile(r"""'[^'\\\n]*'|"[^"\\\n]*" """, re.X)


def omission_only(a, b):
    """Allow deletions only. A lost occurrence between equal calls has no unique anchor."""
    i = 0
    for token in a:
        if i < len(b) and token == b[i]:
            i += 1
        elif not PRON.fullmatch(token):
            return False
    return i == len(b) < len(a)


def plain(f, t):
    return (_EN.fullmatch(f) and _ZH.fullmatch(t) and re.search("[A-Za-z]", f)
            and re.search("[\u3400-\u9fff]", t) and not re.search(r"""''|""|//""", f+t))


def category(f, t, kind, errors):
    if kind != "passage":
        return "script"
    a, b = trace(f), trace(t)
    if errors == ["html"] and BREAK.search(t) and plain(f, BREAK.sub("", t)):
        return "extra_break"
    if errors == ["html"] and BREAK.sub("", t) != t and a == trace(BREAK.sub("", t)):
        return "break_mixed"
    if SELECT.findall(f) != SELECT.findall(t):
        return "selector"
    if omission_only(a, b):
        if (set(errors) <= {"macro", "delimiter"} and all(PRON.fullmatch(x) for x in a)
                and plain(PRON.sub("", f), PRON.sub("", t)) and not _GENDER.search(t)):
            return "pron_only"
        return "pron_mixed"
    if a != b and Counter(a) == Counter(b):
        return "reorder"
    if label(f, t):
        return "fixed_label"
    if a == b:
        return "opaque"
    delta = list((Counter(a)-Counter(b)).elements()) + list((Counter(b)-Counter(a)).elements())
    if any(CONTROL.match(x) for x in delta):
        return "control"
    if any(re.match(r"<<\s*(set|unset|run)\b", x) for x in delta):
        def mask(s):
            return LITERAL.sub(lambda m: m[0][0]*2, s)
        if (a and len(a) == len(b) and all(x == y or (x.startswith("<<set ") and mask(x) == mask(y))
                                            for x, y in zip(a, b))
                and VARIABLE.findall(f) == VARIABLE.findall(t) and FORMAT.findall(f) == FORMAT.findall(t)):
            return "set_literals"
        return "write"
    if any(k in errors for k in ("variable", "worn_order")):
        return "cn_field" if "cn_name" in t else "variable"
    if "link_target" in errors:
        return "link"
    if actor_trace(f) != actor_trace(t):
        return "actor"
    return "other"


def suggestion(f, t, group, record, body, at):
    if record["category"] != "old_repair" or record["bucket"] != "visible" or at < 0:
        return
    if not body.startswith(f, at) or body[body.rfind("\n", 0, at)+1:at].strip() or (
            body[at+len(f):].split("\n", 1)[0].strip()):
        return
    if group == "extra_break":
        # Do not concatenate numbers, identifiers or words across a removed break.
        if BREAK.search(t) and all(re.search(r"[。！？；，：…]", t[m.start()-1:m.start()])
                                   for m in BREAK.finditer(t)):
            return BREAK.sub("", t)
    if group == "pron_mixed" or group == "pron_only":
        planned = omission.apply(f, t, body, at)
        if planned and trace(omission.normalized(planned[1])) == trace(f):
            return planned[1]


def run(out):
    pair = Path("work/next138")
    cfg = read_json(pair/"pair.json")
    root = pair/cfg["output"]/"runs"/RUN[:20]
    checked(root, RUN, ["rows.jsonl", "units.jsonl"])
    folder = Path("work/census-b")
    ref = pair/"ModI18N-0.5.13.8-chs-auto-nightly.mod.zip"
    package = Path(read_json(Path("work/m2c/final.json"))["result"]["incremental"]["package"])
    for p, h in [(pair/cfg["old_host"], PINS[V0]), (pair/cfg["new_host"], PINS[V1]),
                 (pair/cfg["mod"], PINS["old"]), (folder/"pending.jsonl", PENDING),
                 (ref, PINS["reference"]), (package, BASE)]:
        ensure(hashfile(p) == h, p.name)
    pending = {r["id"]: r for r in read_lines(folder/"pending.jsonl") if r["errors"]}
    ensure(len(pending) == 36026, "population")
    checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
    notes, counts, indices = [], defaultdict(Counter), {}
    choices, pairs = {}, {}
    for r in read_lines(root/"rows.jsonl"):
        item = pending.pop(r["id"], None)
        if item is None:
            continue
        f = r["original"]
        t, = r["candidates"]
        errors = checks.explicit(r, t)
        ensure(errors == item["errors"], "strict replay")
        group = category(f, t, r["kind"], errors)
        body = checks.bodies.get(r["name"], "") if r["kind"] == "passage" else ""
        if r["name"] not in indices and body:
            indices[r["name"]] = astrals(body)
        at = codepoint(indices[r["name"]], r["pos"]) if body else -1
        flags = []
        if body and at >= 0 and body.startswith(f, at):
            ctx = checks.indices[r["name"]][0]
            i = bisect_right(ctx.starts, at)-1
            if i >= 0 and ctx.starts[i] < at and at+len(f) < ctx.ends[i]:
                flags.append("inside_macro")
            if order_conflict(f, t):
                flags.append("order_conflict")
            if re.search(r"<<person[1-6]>>", f+t):
                flags.append("indexed_actor")
            if group in ("other", "opaque") and any(k in body for k in ("either", "[random(", ".pluck()")):
                if r["name"] not in choices:
                    choices[r["name"]] = Index(body, r["name"])
                anchor = choices[r["name"]].anchor(r["pos"], f)
                if anchor and changed_slots(*anchor, f, t):
                    group = "choice_slots"
            if group == "opaque" and "inside_macro" in flags:
                group = "macro_fragment"
        if group == "other" and any(re.search(r"<<(?:b(?:his|he|him)|nnpc_\w+)\b", x) for x in (f, t)):
            group = "other_person_hint"
        draft = None if "inside_macro" in flags else suggestion(f, t, group, item, body, at)
        pair_id = pairs.setdefault((group, f, t), len(pairs)+1)
        note = dict(id=r["id"], risk=group, pair=pair_id, flags=flags, category=item["category"], errors=errors)
        if draft:
            note.update(draft=draft, remaining=checks.explicit(r, draft))
        notes.append((note, (r["kind"], r["name"], r["pos"], f), t))
    ensure(not pending, "missing rows")
    # Freeze all classifications and drafts before looking at either comparison package.
    game = compiled(pair/cfg["new_host"])
    reference = community(ref, game)[0]
    prior = locate(inspect_mod(package)[1], game, legacy=False)
    seen = set()
    for note, key, t in notes:
        status = "absent" if key not in reference else "same" if reference[key] == t else "different"
        note["reference"] = status
        group = note["risk"]
        for column in ("all", status, note["category"]):
            counts[column][group] += 1
        if note["pair"] not in seen:
            seen.add(note["pair"])
            counts["pairs"][group] += 1
        for flag in note["flags"]:
            counts[flag][group] += 1
            if status == "same":
                counts[flag+"_same"][group] += 1
        if key in prior:
            counts["prior_raw" if prior[key][0] == t else "prior_changed"][group] += 1
        if "draft" in note:
            counts["draft"][group] += 1
            counts["blocked" if note["remaining"] else "passed"][group] += 1
            if status == "same":
                counts["draft_same"][group] += 1
            if key in prior and note["draft"] == prior[key][0]:
                counts["prior_draft"][group] += 1
    ensure([sum(counts[k].values()) for k in ("same", "different", "absent")] == [35556, 440, 30],
           "reference drift")
    out.mkdir(parents=True, exist_ok=False)
    lines(out/"risk.jsonl", (x[0] for x in notes))
    write_json(out/"summary.json", dict(run=RUN, pending=PENDING, risk=hashfile(out/"risk.jsonl"),
                                       shared=checks.shared, counts=dict(counts)))
    print(dumps(dict(counts)))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
