"""Data-only projection of the reviewed anonymous NPC description tables."""
from __future__ import annotations

from collections import Counter
import json
import re

from . import pronouns
from .common import dumps, sha


GENERATION = "Widgets NPC Generation"
PATH = "base-combat/npc-generation.twee"
GENERATION_SHA = "6c1e8ff0096046bdb041aaf2b78049ca6cbd9c9973056beb345c0a46e0dce8e8"
# The two sites share the same source and old lookup. Only person may change.
PREFIX = '<<set _text_output to $description + " ">>'
PERSON = 57315
MONK = 149790
OLD_LOOKUP_SHA = "76a1893d80e7e806b08dfe4d11b90805e65813d38fe9feb008142ff2408934bd"
LABELS = (57681, 57768, 57851)
# Ordered [UTF-16 position, source, old translation] triples. The dictionary
# itself stays with the user. Never execute or copy the old lookup function.
TABLES_SHA = "01dbaef865b0365767b98c11f05966d45cdd0ec07aad967fc891f69ae25a0d01"
MAP_SHA = "a47695c02e0b00550f3ac32ef3a2dc3da60c6cfded4b09621dadd073b9b68ee4"
_ANON = '<<set _text_output to ($npc_named === 0 && '
_MF = '($pronoun === "m" || $pronoun === "f")'
_ACTOR = (' && typeof $description === "string" && '
          '$NPCList[$index]?.type === "human" && $NPCList[$index].role === $role && '
          '$NPCList[$index].pronoun === $pronoun && $NPCList[$index].adult === $npcadult && '
          '$NPCList[$index].description === $description')
_START = _ANON + '$role === "normal" && ' + _MF + _ACTOR + ' && ({"__proto__":null,'
_END = '})[$description]) || ($description + " ")>>'
_OTHER = _START.replace('$pronoun === "f"', '$pronoun === "f" || $pronoun === "i" || '
                        '$pronoun === "n" || $pronoun === "t"')


def supported(units):
    """Require the generation source and compiled widget, not just its title."""
    found = [u for u in units if u["kind"] == "passage" and u["name"] == GENERATION]
    return (len(found) == 1 and found[0].get("widget") is True and found[0].get("path") == PATH
            and found[0].get("host") in pronouns.COMPILED and sha(found[0]["body"]) == GENERATION_SHA)


def project(tables):
    """Extract labels from four pinned literal assignments and emit no state writes."""
    if len(tables) != 4 or sha(dumps(sorted(tables))) != TABLES_SHA:
        return None
    mapping = {}
    for _, source, translated in tables:
        prefix = source + "\n\n\n\n<<set $_desc_CN to "
        if not (source.startswith("<<set $_desc to ") and source.endswith(">>")
                and translated.startswith(prefix) and translated.endswith(">>")):
            return None
        en = json.loads(source[len("<<set $_desc to "):-2])
        zh = json.loads(translated[len(prefix):-2])
        if len(en) != len(zh) or len(set(en)) != len(en):
            return None
        for key, value in zip(en, zh):
            if (not re.fullmatch("[a-z -]{1,18}", key) or not re.fullmatch("[\u3400-\u9fff]{1,8}", value)
                    or mapping.setdefault(key, value) != value):
                return None
    # Identical rendered names would mask differences the game uses to
    # distinguish actors. Preserve the original description for both keys.
    counts = Counter(mapping.values())
    labels = dumps({k: v for k, v in sorted(mapping.items()) if counts[v] == 1})
    if sha(labels) == MAP_SHA:
        return _START + labels[1:-1] + _END
    return None


def exact(pos, source, translated, *, other=False):
    """Validate the fixed expression and map independently of the input package."""
    start = _OTHER if other else _START
    return (pos == PERSON and source == PREFIX and translated.startswith(start)
            and translated.endswith(_END)
            and sha("{" + translated[len(start):-len(_END)] + "}") == MAP_SHA)


def extend(row):
    """Only the output of project() can supply this optional description table."""
    if (row.get("person_description") and row["decision"] == "auto"
            and exact(row["pos"], row["original"], row["translation"])):
        return _OTHER + row["translation"][len(_START):]


# A separate, optional read in person (not personsimple or He). Only use
# literal job titles seen in generateRole with a unique Chinese label.
ROLE = '<<set _text_output += $role>>'
ROLE_POS = 57621
_TITLES = ("captain", "cultist", "initiate", "inmate", "islander",
           "nurse", "pirate", "scientist", "thug")
_TITLE_SOURCE = "b952e2fc245c62c75c4465a6a79c2afba3e33d06e4b14b4cb6ffa64238069460"
_TITLE_REFERENCE = "ae1ef0f0aed476776ed1c03afe2bb1188739cc688e11aea9071bc206265abcff"
_ROLE_OUTPUT = "5e69cfce1d906ffc3472d9415fa45a38fc34f50f2d9c74b4867919d1debc0ac8"


def _role_text(description, reference):
    if sha(reference) != _TITLE_REFERENCE:
        return None
    # Never insert the translator's script, lookup function or setup writes.
    table = reference.partition('<<set setup.NPCTitleList_cn_name to "')[2].removesuffix('">>')
    titles = dict(item.split(",") for item in table.split("|"))
    counts = Counter(titles.values())
    if any(counts[titles[k]] != 1 or not re.fullmatch(r"[\u3400-\u9fff]{1,8}", titles[k]) for k in _TITLES):
        return None
    guard = _ANON + 'typeof $role === "string" && ' + _MF + _ACTOR + ' && _text_output === $description + " "'
    desc = '({"__proto__":null,' + description + '})[$description]'
    title = '({"__proto__":null,' + dumps({k: titles[k] for k in _TITLES})[1:] + ')[$role]'
    return (guard + ' && ' + title + ' && ' + desc + ') ? ' + desc + ' + ' + title
            + ' : _text_output + $role>>')


def role_option(rows, refs):
    """Reconstruct from this run's bound old provider and selected prefix."""
    prefix = [r for r in rows if r.get("person_description") and r["translation"]]
    donors = [r for r in rows if r["kind"] == "passage" and r["name"] == "Widgets variablesStatic"
              and r["path"] == "04-Variables/variables-static.twee" and r["pos"] == 1405
              and r.get("state") == "same" and r["origin"] == "primary" and r.get("old_id")
              and r["host"] in pronouns.COMPILED and sha(r["original"]) == _TITLE_SOURCE]
    if len(prefix) != 1 or len(donors) != 1 or len(donors[0]["refs"]) != 1:
        return None
    row, donor = prefix[0], donors[0]
    proof = [s for s in refs if s["id"] == donor["refs"][0] and s["source"] == "mod"
             and s.get("format") == "typeB" and not s["reason"] and s["original"] == donor["original"]
             and s.get("old_id") == donor["old_id"] and s.get("new_id") == donor["id"]]
    if len(proof) == 1:
        for other, start in ((False, _START), (True, _OTHER)):
            if exact(row["pos"], row["original"], row["translation"], other=other):
                return _role_text(row["translation"][len(start):-len(_END)], proof[0]["translation"])


def role_exact(pos, original, translated, errors):
    return (pos == ROLE_POS and original == ROLE and errors == ["variable", "macro"]
            and sha(translated) == _ROLE_OUTPUT)


def role_site(row):
    return (row["kind"] == "passage" and row["name"] == pronouns.WIDGETS
            and row["path"] == pronouns.WIDGET_PATH and row["pos"] == ROLE_POS
            and row["original"] == ROLE)


def has_prefix(entries):
    # replay() also checks the prefix's generation host and companion suffixes.
    return any(exact(e["pos"], e["f"], e["t"], other=other)
               for e in entries if e["pos"] == PERSON for other in (False, True))


def paired(entries):
    """A Chinese prefix requires the matching suffixes inside person itself."""
    at = {pos: (source, value) for pos, source, value in entries if pos in LABELS}
    return (len(at) == len(LABELS) == len(pronouns.PERSON_LABELS)
            and all(at[pos] == pair for pos, pair in zip(LABELS, pronouns.PERSON_LABELS.items())))


def allows(pos, source, translated, errors, entries, units, person_labels, *, other=False):
    """Detached ZIPs defer host checks but must still carry the exact suffixes."""
    return (errors == ["variable", "macro"] and exact(pos, source, translated, other=other) and paired(entries)
            and (units is None or (person_labels and supported(units))))
