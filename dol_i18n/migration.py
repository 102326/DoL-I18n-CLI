"""Offline, whole-target TypeB proposals. Does not issue review decisions."""
import json
from collections import Counter, defaultdict

from .common import dumps
from .macros import MACRO
from .pack import target, compile_payload
from .validation import PassageChecks


def ensure(ok, reason):
    if not ok:
        raise ValueError(reason)


def locate(payload, host, *, legacy):
    result = {}
    cache = {}
    for group, values in payload["typeB"].items():
        for index, item in enumerate(values):
            key = target(item, group)
            if key not in cache:
                body, duplicate = host.lookup(*key)
                ensure(body and not duplicate, ("ambiguous target", key))
                cache[key] = body.encode("utf-16-le")
            source = item["f"].encode("utf-16-le")
            offsets = [item["pos"] + d for d in ((0, -1, 1, -2, 2) if legacy else (0,))]
            hits = [p for p in offsets if p >= 0 and cache[key].startswith(source, 2*p)]
            ensure(source and len(hits) == 1, ("ambiguous position", group, index))
            address = (*key, hits[0], item["f"])
            ensure(address not in result, ("duplicate", group, index))
            result[address] = (item["t"], group, index)
    return result


def render(body, entries):
    raw = body.encode("utf-16-le")
    cursor, parts = 0, []
    for pos, original, replacement in sorted(entries):
        expected = original.encode("utf-16-le")
        ensure(pos*2 >= cursor and raw.startswith(expected, pos*2), "overlap or offset")
        parts.extend((raw[cursor:pos*2], replacement.encode("utf-16-le")))
        cursor = pos*2 + len(expected)
    return b"".join(parts + [raw[cursor:]]).decode("utf-16-le")


def groups(table):
    data = defaultdict(list)
    for (kind, name, pos, original), (translation, *_) in table.items():
        data[kind, name].append((pos, original, translation))
    return data


def risks(kind, original, value, errors):
    # Flags describe differences, never certify safety or justify execution.
    flags = set(errors)
    if kind == "js":
        flags.add("js")
        return sorted(flags)
    def calls(s):
        return [m[1].strip().split()[0] for m in MACRO.finditer(s) if m[1].strip()]
    a, b = calls(original), calls(value)
    for label, names in (("write_tokens", {"set", "unset", "run", "script"}),
                         ("branch_tokens", {"if", "elseif", "for", "switch", "case", "goto", "include"})):
        def operations(text):
            return [m[1] for m in MACRO.finditer(text) if m[1].strip().split()[:1]
                    and m[1].strip().split()[0] in names]
        if operations(original) != operations(value):
            flags.add(label)
    if a != b:
        flags.add("call_sequence")
        for names, label in (
            ({"He", "His", "Him", "Hers", "Hes", "He_Short", "person", "persons", "personname",
              "personsimple", "personssimple", *("person"+str(i) for i in range(1, 7))}, "actor"),
            ({"if", "elseif", "else", "/if", "for", "/for", "switch", "case", "default",
              "set", "unset", "run", "script", "include", "goto", "widget"}, "control")):
            if [v for v in a if v in names] != [v for v in b if v in names]:
                flags.add(label)
    if any(value.count(l)-value.count(r) != original.count(l)-original.count(r)
           for l, r in (("<<", ">>"), ("[[", "]]"))):
        flags.add("balance")
    return sorted(flags)


def linked(r, ref, ledger, entry):
    if (not ref.get("old_id") or ref.get("reason") or ref["source"] != "mod"
            or ref["format"] != "typeB" or ledger["status"] != "unresolved"
            or entry != (ref["translation"], ref["group"], ref["index"])):
        return False
    if r["state"] == "ambiguous":
        return not ref.get("new_id") and not ledger["destination"]
    return (r["id"] == ref.get("new_id") == ledger["destination"]
            and r["old_id"] == ref["old_id"] and len(r["refs"]) == 1)


def propose(rows, records, units, ledger, base, before, after, old, strict):
    pending = {r["id"]:r for r in ledger if r["status"] == "unresolved"}
    refs = {r["id"]:r for r in records if r["id"] in pending}
    checks = PassageChecks.from_units(units)
    by_target = {}
    candidates = {}
    for r in rows:
        if r["decision"] != "review" or not r["refs"]:
            continue
        u = r["kind"], r["name"]
        k = (*u, r["pos"], r["original"])
        if k in strict or k not in old:
            continue
        matches = [uid for uid in r["refs"] if uid in refs and linked(r, refs[uid], pending[uid], old[k])]
        if len(matches) != 1:
            continue
        uid, = matches
        ref = refs[uid]
        if u not in by_target:
            by_target[u] = before.lookup(*u)[0] == after.lookup(*u)[0]
        if not by_target[u] or r["host"] not in ("exact", "trimmed"):
            continue
        t = ref["translation"]
        ensure(k not in candidates, "duplicate destination")
        errors = checks.check(r, t)
        candidates[k] = dict(id=r["id"], ref=uid, kind=u[0], name=u[1], pos=k[2], path=r["path"],
                             line=r["line"], issues=r["issues"], strict=errors, flags=risks(u[0], k[3], t, errors))
    migrated = strict | {k:old[k] for k in candidates}
    prior, merged = groups(old), groups(migrated)
    parity = {}
    for u, entries in merged.items():
        body = after.lookup(*u)[0]
        text = render(body, entries)
        if by_target.get(u):
            parity[u] = text == render(body, prior[u])
    for k, row in candidates.items():
        row["same_output"] = parity[k[:2]]
    # Build the whole-target alternative in memory. No installable unapproved
    # archive, no mutation of review rows, no suppression of replay errors.
    chosen = {k for k in candidates if parity[k[:2]]}
    ensure(len({r["ref"] for r in candidates.values()}) == len(candidates), "duplicate old row")
    def alternative():
        for r in rows:
            k = r["kind"], r["name"], r["pos"], r["original"]
            yield dict(r, translation=old[k][0]) if k in chosen else r
    shadow = compile_payload(base, alternative(), records)
    raw = dumps(shadow)
    actual = locate(json.loads(raw), after, legacy=False)
    ensure(actual.keys() == strict.keys() | chosen and
           all(v[0] == migrated[k][0] for k, v in actual.items()), "shadow dictionary drift")
    return shadow, candidates, chosen
