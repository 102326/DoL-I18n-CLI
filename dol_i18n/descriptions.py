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
_START = ('<<set _text_output to ($npc_named === 0 && $role === "normal" && '
          '($pronoun === "m" || $pronoun === "f") && typeof $description === "string" && '
          '$NPCList[$index]?.type === "human" && $NPCList[$index].role === $role && '
          '$NPCList[$index].pronoun === $pronoun && $NPCList[$index].adult === $npcadult && '
          '$NPCList[$index].description === $description && ({"__proto__":null,')
_END = '})[$description]) || ($description + " ")>>'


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


def exact(pos, source, translated):
    """Validate the fixed expression and map independently of the input package."""
    return (pos == PERSON and source == PREFIX and translated.startswith(_START)
            and translated.endswith(_END)
            and sha("{" + translated[len(_START):-len(_END)] + "}") == MAP_SHA)


def paired(entries):
    """A Chinese prefix requires the matching suffixes inside person itself."""
    at = {pos: (source, value) for pos, source, value in entries if pos in LABELS}
    return (len(at) == len(LABELS) == len(pronouns.PERSON_LABELS)
            and all(at[pos] == pair for pos, pair in zip(LABELS, pronouns.PERSON_LABELS.items())))


def allows(pos, source, translated, errors, entries, units, person_labels):
    """Detached ZIPs defer host checks but must still carry the exact suffixes."""
    return (errors == ["variable", "macro"] and exact(pos, source, translated) and paired(entries)
            and (units is None or (person_labels and supported(units))))
