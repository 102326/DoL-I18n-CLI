"""Trial for a single omitted pronoun after an explicit, unchanged actor."""
import re

from .elision import hidden_call
from .macros import MACRO
from .pronouns import _EN, _ZH, _GENDER

# Digest of the actual translated Widgets Text, including the actor migration.
TEXT_SHA = "637384b56707fef2787b12b6182131f15837922722236a77c13e3cd5942a8b97"
HIDDEN = {m: hidden_call(m, noun) for m, noun in (("he", "其中一个"), ("his", "其中一个的"))}
_READS = {"He", "he", "Hes", "hes", "person", "his", "him", "himself", "His", "hers", "He_Short"}
_HEAD = {"He", "he", "Hes", "hes", "person"}


def plan(f, t):
    """Return the omitted second call only if no actor or intervening code can move."""
    src, dst = MACRO.findall(f), MACRO.findall(t)
    if (len(src) < 2 or src[0] not in _HEAD or src[1] not in HIDDEN or src.count(src[1]) != 1
            or not set(src) <= _READS or dst != src[:1]+src[2:]):
        return
    first = "<<"+src[0]+">>"
    if not f.startswith(first) or not t.startswith(first):
        return
    x, y = MACRO.sub("", f), MACRO.sub("", t)
    if (not _EN.fullmatch(x) or not _ZH.fullmatch(y) or not re.search("[\u3400-\u9fff]", y)
            or _GENDER.search(y) or re.search(r"""\?[a-zA-Z]|''|"{2}""", x+"\n"+y)):
        return
    lead, tail = f[len(first):].split("<<"+src[1]+">>")
    if (not re.search("[a-zA-Z]", lead) or not re.match(r"[ \t]+[A-Za-z]", tail)
            or re.search(r"""\b(?:you\w*|I|we|they|she|her|their|my|our|him)\b|[.?!;"“”]""", lead, re.I)):
        return
    # A new subject before a reflexive or an unresolved competing owner stays in review.
    if re.search("你|我|对方|人们|对手|众人|那人|某人|别人|朋友", y.partition("自己")[0]):
        return
    return src[1]


def apply(f, t, block, at):
    name = plan(f, t)
    if not name or block[block.rfind("\n", 0, at)+1:at].strip() or block[at+len(f):].split("\n", 1)[0].strip():
        return
    # No intervening executable text. Reinsert at the same call ordinal.
    i = MACRO.match(t).end()
    return name, t[:i]+HIDDEN[name]+t[i:]


def normalized(body):
    for name, wrapper in HIDDEN.items():
        body = body.replace(wrapper, "<<"+name+">>")
    return body
