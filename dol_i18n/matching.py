"""Align occurrences, never a global English-to-translation map."""
from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import PurePosixPath

from . import branches, descriptions, lower_names, pronouns
from .common import dumps, sha, require, utf16
from .sources import codepoint
from .validation import PassageChecks


def identity(row):
    return row["path"], row["kind"], row["name"], row["original"]


def scope(row):
    return row["path"], row["kind"], row["name"]


def eligible_text(value):
    return any(c.isalpha() for c in value)


def add_audit_rows(corpus):
    """High confidence gaps go to review. A match to a line is not an attribute-level proof."""
    missing = {(a["path"], a["line"]) for a in corpus.audit if a["state"] == "missing"}
    for u in corpus.units:
        for row in u.rows:
            row["origin"] = "primary"
        offset = 0
        for i, raw in enumerate(u.source.splitlines(keepends=True), u.first):
            en = raw.strip()
            if (u.path, i) in missing and en:
                pos = offset + len(raw) - len(raw.lstrip())
                uid = sha(dumps([u.path, u.kind, u.name, i, pos, en, u.context]))[:24]
                u.rows.append(dict(id=uid, path=u.path, kind=u.kind, name=u.name, line=i,
                                   key="", original=en, position=pos, pos=u.locate(en, pos),
                                   context=u.context, host=u.host, body_hash=u.body_hash, origin="audit"))
            offset += len(raw)
        u.rows.sort(key=lambda x: x["position"])


class Index:
    def __init__(self, corpus):
        self.corpus = corpus
        self.by_path = defaultdict(list)
        self.by_target = defaultdict(list)
        self.by_key = defaultdict(list)
        self.by_unit = defaultdict(list)
        self.by_id = {}
        for row in corpus.rows():
            self.add(row)

    def add(self, row):
        require(row["id"] not in self.by_id, "OCCURRENCE_ID", "出现重复定位 ID", 3)
        self.by_id[row["id"]] = row
        self.by_path[row["path"], row["original"]].append(row)
        self.by_target[row["kind"], row["name"], row["original"]].append(row)
        self.by_unit[scope(row)].append(row)
        if row["key"]:
            self.by_key[row["path"], row["key"]].append(row)

    def lookup(self, ref):
        """Return candidate IDs and a reason if their provenance is insufficient."""
        en, path, pn = ref["original"], ref["path"], ref["name"]
        if not en or ref["kind"] not in ("passage", "js", "css"):
            return [], "unsupported_reference"
        if path:
            values = self.by_path.get((path, en), ())
            if pn:
                values = [v for v in self.by_target.get((ref["kind"], pn, en), ()) if v["path"] == path]
            if ref["pos"] is not None and pn:
                exact = [v for v in values if v["position"] == ref["pos"]]
                if len(exact) == 1:
                    return exact, ""
                return values, "snapshot_position"
            keys = self.by_key.get((path, ref["key"]), ())
            if len(keys) == 1 and keys[0] in values:
                # Repeated anonymous CSV strings can have exchanged historical keys.
                return keys, "" if len(values) == 1 else "needs_snapshot"
            return values, "unverified_key"
        key = ref["kind"], pn
        values = self.by_target.get((*key, en), ())
        if len(self.corpus.targets.get(key, ())) != 1:
            return values, "missing_or_ambiguous_target"
        unit = self.corpus.targets[key][0]
        if ref["filename"] and ref["filename"] != PurePosixPath(unit.path).name:
            return values, "filename_mismatch"
        offset = ref.get("old_host_pos", ref["pos"])
        exact = [v for v in values if v["pos"] == offset and v["pos"] >= 0]
        if len(exact) == 1:
            return exact, ""
        # Legacy code point offsets are useful hints, not trusted TypeB positions.
        legacy = [v for v in values if v["position"] == ref["pos"]]
        return legacy or values, "offset_mismatch"


def _other_hit(unit, text, declared, expected):
    """Exclude a second match in the legacy lookup window. Never choose a nearby hit."""
    for delta in (0, -1, -2, 1, 2):
        if declared + delta != expected:
            other = codepoint(unit.extra, declared + delta)
            if other >= 0 and unit.body.startswith(text, other):
                return True
    return False


def _project_group(units, items):
    """Prove one source-to-host whitespace shift for the whole old ModI18N group."""
    if len(units) != 1:
        return
    unit = units[0]
    if unit.host != "trimmed" or abs(unit.shift) not in (1, 2):
        return
    filename = PurePosixPath(unit.path).name
    for ref in items:
        if ref["filename"] and ref["filename"] != filename:
            return
        text, pos = ref["original"], ref["pos"]
        # Whitespace adds one UTF-16 unit per character. Convert the projected
        # boundary before indexing Python strings; never round a surrogate split.
        start = codepoint(unit.extra, pos + unit.shift)
        if (start < 0 or start < unit.shift or not unit.body.startswith(text, start)
                or not unit.source.startswith(text, start - unit.shift)):
            return
        if _other_hit(unit, text, pos, pos + unit.shift):
            return
    # One constant shift preserves the checked order and non-overlap. Keep
    # both ref.pos and raw.pos untouched. Output always uses the new row's pos.
    for ref in items:
        ref["old_host_pos"] = ref["pos"] + unit.shift


def _augment(index, ref):
    """Expose manually authored mod spans that neither extractor found, if exactly addressable."""
    if ref["format"] != "typeB" or not ref["original"]:
        return
    key = ref["kind"], ref["name"]
    units = index.corpus.targets.get(key, ())
    if len(units) != 1:
        return
    u = units[0]
    if u.host in ("different", "missing"):
        return
    text, offset = ref["original"], ref.get("old_host_pos", ref["pos"])
    pos = codepoint(u.extra, offset)
    if pos < 0 or not u.body.startswith(text, pos):
        return
    position = pos - u.shift
    if position < 0 or not u.source.startswith(text, position):
        return
    if any(x["pos"] == offset and x["original"] == text
           for x in index.by_target.get((*key, text), ())):
        return
    line = u.first + u.source.count("\n", 0, position)
    uid = sha(dumps([u.path, *key, line, position, text, u.context]))[:24]
    row = dict(id=uid, path=u.path, kind=u.kind, name=u.name, line=line,
               key="", original=text, position=position, pos=offset,
               context=u.context, host=u.host, body_hash=u.body_hash, origin="package_only")
    u.rows.append(row)
    index.add(row)


def pair_rows(old, new):
    """Classify move/edit hints conservatively. Non-exact pairs never auto-fill."""
    left = defaultdict(list)
    right = defaultdict(list)
    for r in old.by_id.values():
        left[identity(r)].append(r)
    for r in new.by_id.values():
        right[identity(r)].append(r)
    matches = {}
    used = set()
    for key, group in right.items():
        prior = left.get(key, ())
        if len(group) == 1 and len(prior) == 1:
            matches[group[0]["id"]] = ("same", prior[0])
            used.add(prior[0]["id"])
        elif len(group) > 1 or len(prior) > 1:
            for row in group:
                matches[row["id"]] = ("ambiguous", None)
    # A unique same-named passage and text moving between files is only a hint.
    for row in new.by_id.values():
        if row["id"] in matches:
            continue
        k = row["kind"], row["name"], row["original"]
        candidates = old.by_target.get(k, ())
        if (len(candidates) == len(new.by_target[k]) == 1
                and candidates[0]["id"] not in used):
            matches[row["id"]] = ("moved", candidates[0])
            used.add(candidates[0]["id"])
    # Avoid a quadratic all-file fuzzy search. Compare only ordered gaps in a unit.
    for key, rows in new.by_unit.items():
        a = sorted((r for r in old.by_unit.get(key, ()) if r["id"] not in used),
                   key=lambda r: r["position"])
        b = sorted((r for r in rows if r["id"] not in matches), key=lambda r: r["position"])
        if not a or len(a) != len(b):
            continue
        for before, after in zip(a, b):
            if len(left[identity(before)]) != 1 or before["origin"] != after["origin"]:
                continue
            similar = SequenceMatcher(None, before["original"][:256],
                                      after["original"][:256]).ratio()
            if len(a) == 1 or similar >= .65:
                matches[after["id"]] = ("edited", before)
                used.add(before["id"])
    return matches, used


def _repeat_matches(previous, group, links, used, unit, occupied, *, expected=("ambiguous",)):
    """Prove a bijection by compiled position before assigning any of the records."""
    if len(previous) != len(group) or len(group) < 2:
        return []
    by_pos = {r["pos"]: r for r in previous}
    if len(by_pos) != len(group):
        return []
    matches = []
    width = utf16(group[0]["original"])
    fields = ("path", "origin", "position", "host", "context", "body_hash")
    for row in group:
        if (tuple(row["issues"]) != expected or row["origin"] != "primary"
                or row["host"] not in ("exact", "trimmed") or len(row["refs"]) != len(group)):
            return []
        pos = row["pos"]
        prior = by_pos.pop(pos, None)
        if not prior or prior["id"] in used or any(prior[k] != row[k] for k in fields):
            return []
        sources = links.get(prior["id"], ())
        if len(sources) != 1:
            return []
        ref = sources[0]
        if (ref["source"] != "mod" or ref["format"] != "typeB" or ref["reason"]
                or ref.get("old_id") != prior["id"] or ref.get("new_id")
                or ref.get("old_host_pos", ref["pos"]) != pos
                or row["candidates"] != [ref["translation"]]):
            return []
        if row["kind"] == "passage" and (ref["raw"].get("js") or ref["raw"].get("css")):
            return []
        if (_other_hit(unit, row["original"], ref["pos"], pos)
                or any(start < pos + width and end > pos for start, end in occupied)):
            return []
        matches.append((row, prior, ref))
    return matches


def _assign_inner(slot, matches, fields, used):
    """Only the pinned undies occurrence may use this slot, never its siblings."""
    original = matches[0][0]["original"]
    if any(ref["translation"] != original.replace(".name", ".cn_name_cap")
           or ref["filename"] != "text.twee" for _, _, ref in matches):
        return
    # The table and the exact read in this widget were checked on both hosts
    # before any field was staged. Require the group to contain this position.
    pos = lower_names.INNER[slot][2]
    for row, prior, ref in matches:
        if row["pos"] == pos:
            for field in fields:
                field.update(translation=field["candidates"][0], decision="auto",
                             issues=[], lower_name="field:"+slot)
            row.update(state="same", issues=[], decision="auto", translation=lower_names.inner_fallback(slot),
                       refs=[ref["id"]], old_id=prior["id"], lower_name="fallback:"+slot)
            ref["new_id"] = row["id"]
            used.add(prior["id"])
            return


def _project_description(old, new, results, links, used, matches):
    """Use the four old arrays as evidence only. Do not select any of their writes."""
    if ({r["pos"] for r, _, _ in matches} != {descriptions.PERSON, descriptions.MONK}
            or any(s["filename"] != "text.twee" or sha(s["translation"]) != descriptions.OLD_LOOKUP_SHA
                   for _, _, s in matches)
            or not all(descriptions.supported(map(vars, index.corpus.units)) for index in (old, new))):
        return
    selected = ((r["pos"], r["original"], r["translation"]) for r in results
                if r["name"] == pronouns.WIDGETS and r["kind"] == "passage" and r["decision"] == "auto")
    if not descriptions.paired(selected):
        return
    tables, evidence = [], []
    for r in results:
        if (r["name"] != descriptions.GENERATION or r["kind"] != "passage"
                or not r["original"].startswith("<<set $_desc to ")):
            continue
        sources = links.get(r["old_id"], ())
        if (r["state"] != "same" or r["origin"] != "primary" or len(sources) != 1
                or r["issues"] != ["delimiter", "line_break", "macro", "variable"]):
            return
        prior = old.by_id[r["old_id"]]
        ref, = sources
        if (prior["origin"] != "primary" or prior["pos"] != r["pos"] or ref.get("new_id") != r["id"]
                or ref["source"] != "mod" or ref["format"] != "typeB" or ref["reason"]
                or ref["filename"] != "npc-generation.twee" or ref["raw"].get("js") or ref["raw"].get("css")
                or r["refs"] != [ref["id"]] or ref.get("old_host_pos", ref["pos"]) != r["pos"]):
            return
        tables.append((r["pos"], r["original"], ref["translation"]))
        evidence.append(ref["id"])
    value = descriptions.project(tables)
    if value:
        for row, prior, ref in matches:
            if row["pos"] == descriptions.PERSON:
                row.update(state="same", issues=[], decision="auto", translation=value,
                           refs=[ref["id"]], old_id=prior["id"], person_description=evidence)
                ref["new_id"] = row["id"]
                used.add(prior["id"])
                return


def _resolve_repeats(old, new, results, links, used, inner, person_labels):
    prefix = []
    repeats = defaultdict(list)
    occupied = defaultdict(list)
    for row in results:
        if row["state"] == "ambiguous":
            repeats[identity(row)].append(row)
        elif row["decision"] == "auto" and row["origin"] != "primary":
            # Primary lines are disjoint. Independently supplied spans may
            # overlap them even if the old Mod's own entries never overlap.
            span = row["pos"], row["pos"] + utf16(row["original"])
            occupied[row["kind"], row["name"]].append(span)
    unverified = {w["name"] for corpus in (old.corpus, new.corpus) for w in corpus.warnings
                  if w["code"] == "HOST_SCRIPT_BASENAME"}
    for (_, kind, name, text), group in repeats.items():
        target = kind, name
        units = old.corpus.targets.get(target, ())
        if len(units) != 1 or (kind == "js" and name in unverified):
            continue
        previous = old.by_target.get((kind, name, text), ())
        if person_labels and target == ("passage", pronouns.WIDGETS) and text == descriptions.PREFIX:
            prefix = _repeat_matches(previous, group, links, used, units[0], occupied.get(target, ()),
                                     expected=("ambiguous", "macro", "variable"))
            continue
        # Prove the whole group, then adapt *only* the reviewed occurrence.
        # Its siblings have the same source and translation but other callers.
        slot = lower_names.ASSIGNMENTS.get(text) if target == ("passage", pronouns.WIDGETS) else None
        if slot in inner:
            if len(group) != units[0].body.count(text):
                continue
            matches = _repeat_matches(previous, group, links, used, units[0], occupied.get(target, ()),
                                      expected=("ambiguous", "macro", "possible_nontext", "variable"))
            if matches:
                _assign_inner(slot, matches, inner[slot], used)
            continue
        matches = _repeat_matches(previous, group, links, used, units[0], occupied.get(target, ()))
        for row, prior, ref in matches:
            row.update(state="same", issues=[], decision="auto", translation=ref["translation"],
                       refs=[ref["id"]], old_id=prior["id"], repeat_count=len(group))
            ref["new_id"] = row["id"]
            used.add(prior["id"])
    # Prefix admissibility depends on the suffix pairs, regardless of extraction order.
    if prefix:
        _project_description(old, new, results, links, used, prefix)


def _lower_candidates(old, new, results, refs):
    """Stage only the reviewed field and its display reads, independent of extraction order."""
    if not any("cn_name_cap" in r["translation"] and lower_names.field_role(r["name"]) for r in refs):
        return [], [], {}
    contexts = [lower_names.Context(map(vars, index.corpus.units)) for index in (old, new)]
    if not all(c.fields for c in contexts):
        return [], [], {}
    fields, reads, inner = [], [], defaultdict(list)
    qualified = {PurePosixPath(r["name"].replace("\\", "/")).name for r in refs
                 if r["kind"] == "js" and ("/" in r["name"] or "\\" in r["name"])}
    sources = {r["id"]: r for r in refs}
    for row in results:
        if (row["origin"] != "primary" or len(row["candidates"]) != 1
                or row["state"] not in ("same", "ambiguous")):
            continue
        value, = row["candidates"]
        name, original, pos = row["name"], row["original"], row["pos"]
        issues = row["issues"]
        script = row["kind"] == "js"
        if script and (role := lower_names.field_role(name)):
            # The label-only nontext heuristic does not apply to a pinned name_cap
            # property whose entire original value stays in the output.
            allowed = {"script_structure", "possible_nontext", "ambiguous"}
            if ("script_structure" not in issues or set(issues)-allowed
                    or not lower_names.addition(original, value)):
                continue
        elif row["kind"] == "passage" and issues == ["variable"]:
            value = lower_names.guarded(original, value)
            if not value:
                continue
            role = "fallback"
        else:
            continue
        links = [sources[i] for i in row["refs"]]
        if any(r["format"] != "typeB" or r["source"] != "mod" or r["reason"]
               or r["raw"].get("css") or bool(r["raw"].get("js")) != script
               for r in links):
            continue
        if not all(c.allows(role, name, pos, original) for c in contexts):
            continue
        if row["state"] == "ambiguous":
            # Leave the full occurrence/position proof to _resolve_repeats.
            if role == "field":
                fields.append((row, issues))
                row["issues"] = ["ambiguous"]
            continue
        prior = old.by_id[row["old_id"]]
        if (len(links) != 1 or prior["origin"] != "primary" or prior["pos"] != pos
                or links[0].get("new_id") != row["id"]
                or links[0].get("old_host_pos", links[0]["pos"]) != pos):
            continue
        if role == "field":
            fields.append((row, issues))
            row.update(translation=value, decision="auto", issues=[])
        elif script and name not in qualified:
            inner[role.split(":", 1)[1]].append(row)
        elif not script:
            reads.append((row, value))
    return fields, reads, inner


def compare(before, after, refs, trusted_version=True, has_old=True):
    for corpus in (before, after):
        add_audit_rows(corpus)
    old, new = Index(before), Index(after)
    dirty = set()
    # A single failing old TypeB substitution can roll back the whole passage.
    # Block auto-fill of overlapping or malformed old groups before counting reuse.
    by_group = defaultdict(list)
    for ref in refs:
        if ref["format"] == "typeB":
            by_group[ref["source"], ref["group"], ref["kind"], ref["name"]].append(ref)
    for (source, _, kind, name), items in by_group.items():
        end = 0
        for r in sorted(items, key=lambda x:x["pos"]):
            if r["pos"] < end or not r["original"]:
                dirty.add((kind, name))
                r["overlap"] = True
            end = max(end, r["pos"]+utf16(r["original"]))
        if (source == "mod" and trusted_version and kind in ("passage", "js")
                and (kind, name) not in dirty):
            _project_group(before.targets.get((kind, name), ()), items)
    for ref in refs:
        _augment(old, ref)
        _augment(new, ref)
    pairs, used = pair_rows(old, new)
    links = defaultdict(list)
    candidates = defaultdict(list)
    for ref in refs:
        if (not ref["translation"].strip() or ref["translation"].strip() == ref["original"].strip()):
            ref["reason"] = "untranslated"
            continue
        matches, reason = old.lookup(ref)
        if ref["source"] == "mod" and not trusted_version:
            reason = "mod_version_unverified"
        if ref.get("overlap"):
            reason = "old_overlap"
        if len(matches) != 1:
            reason = reason or "ambiguous_reference"
        if ref["format"] == "typeB" and reason:
            dirty.add((ref["kind"], ref["name"]))
        if matches:
            for m in matches:
                links[m["id"]].append(ref)
            if len(matches) == 1:
                ref["old_id"] = matches[0]["id"]
        else:
            # No trusted old evidence. Never turn a match against new data into an auto-fill.
            for candidate in new.lookup(ref)[0]:
                candidates[candidate["id"]].append(ref)
        ref["reason"] = reason or ""
    nontext = {(a["path"], a["line"]) for a in after.audit if a["state"] == "possible_nontext"}
    reviewed = trusted_version and has_old and all(
        pronouns.reviewed((u.name, u.body, u.host) for u in corpus.units if u.kind == "passage")
        for corpus in (before, after))
    checks = PassageChecks.from_units(map(vars, after.units))
    old_person = reviewed and pronouns.person_host(map(vars, before.units))
    results = []
    independent = {}
    scopes = {}
    for row in new.by_id.values():
        uid = row["id"]
        state, prior = pairs.get(uid, ("added", None))
        issues = []
        target = row["kind"], row["name"]
        if len(after.targets[target]) != 1:
            issues.append("target_collision")
        if row["pos"] < 0:
            issues.append("host_mismatch")
        if target in dirty:
            issues.append("old_target_mismatch")
        if row["origin"] == "audit":
            issues.append("audit_only")
        if (row["path"], row["line"]) in nontext or not eligible_text(row["original"]):
            issues.append("possible_nontext")
        if row["kind"] not in ("passage","js"):
            issues.append("unsupported_target")
        available = list(candidates[uid])
        if prior:
            if len(before.targets[(prior["kind"], prior["name"])]) != 1:
                issues.append("old_target_collision")
            if prior["pos"] < 0:
                issues.append("old_host_mismatch")
            if prior["context"] != row["context"] or prior["body_hash"] != row["body_hash"]:
                issues.append("context_changed")
            available.extend(links[prior["id"]])
        elif state == "ambiguous":
            for prev in old.by_target.get((*target, row["original"]), ()):
                available.extend(links[prev["id"]])
        if state != "same":
            issues.append(state)
        if not has_old:
            issues.append("no_old_source")
        if not available:
            issues.append("untranslated")
        variants = sorted({v["translation"] for v in available})
        if len(variants) > 1:
            issues.append("translation_conflict")
        for ref in available:
            if ref["reason"]:
                issues.append(ref["reason"])
            if prior and ref.get("old_id") == prior["id"]:
                ref["new_id"] = uid
        proof = None
        if len(variants) == 1:
            # Repeated candidates still have to prove the full position bijection below.
            eligible = (reviewed and row["kind"] == "passage" and row["origin"] == "primary"
                        and (state == "ambiguous" or (state == "same" and prior["origin"] == "primary"
                                                      and prior["host"] in pronouns.COMPILED))
                        and all(v["source"] == "mod" and v["format"] == "typeB" and not v["reason"]
                                and not (v["raw"].get("js") or v["raw"].get("css")) for v in available))
            if eligible and row["original"] in pronouns.PERSON_LABELS:
                # One record in isolation cannot prove the two occurrences.
                # _resolve_repeats still has to bind both by compiled position.
                eligible = (old_person and state == "ambiguous" and len(available) == 2
                            and all(v["filename"] == "text.twee" for v in available))
            errors, proof = checks.inspect(row, variants[0], allow_pronouns=eligible)
            issues.extend(errors)
        branch = widget = None
        if (state == "same" and issues == ["context_changed"] and trusted_version and has_old
                and row["kind"] == "passage" and row["origin"] == prior["origin"] == "primary"
                and not proof and len(available) == 1):
            ref = available[0]
            if (ref["source"] == "mod" and ref["format"] == "typeB" and ref.get("new_id") == uid
                    and not (ref["raw"].get("js") or ref["raw"].get("css"))):
                left, right = before.targets[target][0], after.targets[target][0]
                if target not in independent:
                    independent[target] = branches.siblings(left, right)
                branch = branches.witness(independent[target], left, right, prior, row, variants[0])
                if branch:
                    issues.remove("context_changed")
                    state = "independent_branch"
                elif left.widget and right.widget and ref.get("old_host_pos", ref["pos"]) == row["pos"]:
                    if target not in scopes:
                        scopes[target] = branches.widget_scopes(left, right)
                    widget = branches.widget_witness(scopes[target], left, right, prior, row, variants[0])
                    if widget:
                        issues.remove("context_changed")
                        state = "unchanged_widget"
        if state == "same" and "context_changed" in issues:
            state = "context_changed"
        result = dict(row, state=state, issues=sorted(set(issues)),
                      refs=[v["id"] for v in available], candidates=variants,
                      previous=prior["original"] if prior and state == "edited" else "",
                      old_id=prior["id"] if prior else "",
                      translation=variants[0] if variants and not issues else "",
                      decision="review" if issues else "auto")
        if proof:
            result["pronouns"] = proof
        if widget:
            result["widget_proof"] = widget
        if branch:
            result["branch_proof"] = branch
        results.append(result)
    if trusted_version and has_old:
        fields, reads, inner = _lower_candidates(old, new, results, refs)
        _resolve_repeats(old, new, results, links, used, inner, old_person and checks.person_labels)
        for row, issues in fields:
            if row["decision"] == "auto":
                row["lower_name"] = "field"
            else:
                row["issues"] = issues
        if any(r.get("lower_name") for r, _ in fields):
            for row, value in reads:
                row.update(translation=value, decision="auto", issues=[], lower_name="fallback")
                calls = lower_names.calls(row["original"])
                if calls:
                    row["lower_calls"] = calls
    require(len(results) == len(new.by_id), "ROW_LOST", "目标行对账失败", 3)
    return results, [r for r in old.by_id.values() if r["id"] not in used]


def account(refs, rows, retired=()):
    """Each source record must appear once, including conflicting dictionaries."""
    by_id = {r["id"]: r for r in rows}
    ledger = []
    for r in refs:
        dest = by_id.get(r.get("new_id"))
        if r.get("reason") == "untranslated":
            status = "untranslated"
        elif r["id"] in retired or (dest and dest["decision"] == "skipped"):
            status = "retired"
        elif dest and dest["translation"]:
            status = "retained" if dest["translation"] == r["translation"] else "replaced"
        else:
            status = "unresolved"
        ledger.append(dict(id=r["id"], source=r["source"], group=r["group"],
                           index=r["index"], status=status, reason=r.get("reason", ""),
                           destination=r.get("new_id", "")))
    require(len(ledger) == len(refs) == len({r["id"] for r in ledger}),
            "LEDGER_COUNT", "旧词条核对不平", 3)
    return ledger
