"""Review-only elision. Preserve the call and its scratch write, hide a known rendering."""
from __future__ import annotations

import re

from . import pronouns
from .audit import macro_overrides
from .common import sha

# No actor name, argument, expression or displayed string comes from the reply.
# In particular an unrecognised/undefined pronoun still prints the game's error.
def hidden_call(name, other):
    return (f'<<silently>><<{name}>><</silently>>'
            f'<<if !["他","她","它","他们","{other}"].includes(_text_output)>>_text_output<</if>>')


OUTPUT = {
    f"<<{name}>>": hidden_call(name, other)
    for name, other in (("he", "其中一个"), ("his", "对方"), ("His", "对方"))
}
_CALLS = {expanded: token for token, expanded in OUTPUT.items()}
_PART = re.compile("(" + "|".join(map(re.escape, _CALLS)) +
                   r'|<<(?:he|He|his|His|person)>>|<span class="[a-z]+">|</span>)')
# The compiled event pool queues payload text, then wikifies the chosen payload.
# No other deferred consumer is accepted on the strength of its name.
_EVENT_SHA = "8e431fdbc815ead15dcc604e3e75d13b0c5116a4dbbc2da242723ceac8908b85"


def contexts(units):
    """Only after reviewed_units, person_host and shared_host have all passed."""
    parents = {}
    seen = set()
    events = []
    for u in units:
        name = u["name"]
        if u["kind"] == "js":
            if name == "eventpool.js" or not {"addinlineevent", "runeventpool"}.isdisjoint(
                    macro_overrides(u["body"])):
                events.append(u)
        elif u["kind"] == "passage":
            if "<<widget" in u["body"] and re.search(
                    r"""<<widget\s+["']?(?:silently|if|addinlineevent|runeventpool)\b""", u["body"]):
                return {}
            if name in seen:
                parents.pop(name, None)
            elif u.get("host") in pronouns.COMPILED and name != pronouns.WIDGETS:
                parents[name] = ("widget",) if u.get("widget") else ()
            seen.add(name)
    if (len(events) == 1 and events[0]["name"] == "eventpool.js"
            and events[0].get("path") == "03-JavaScript/eventpool.js"
            and events[0].get("host") in pronouns.COMPILED and sha(events[0]["body"]) == _EVENT_SHA):
        for name, extra in parents.items():
            if extra:
                parents[name] = extra + ("addinlineevent",)
    return parents


def positions(original, value):
    """Prove the complete template, not just balanced delimiters or a macro count."""
    if "<<silently>>" not in value:
        return ()
    old, new = _PART.split(original), _PART.split(value)
    before, after = old[1::2], new[1::2]
    hidden = tuple(i for i, t in enumerate(after, 1) if t in _CALLS)
    if (not hidden or [_CALLS.get(t, t) for t in after] != before
            or not any(t.startswith("<<") and t not in _CALLS for t in after)):
        return ()
    source, text = "".join(old[::2]), "".join(new[::2])
    if (not pronouns._EN.fullmatch(source) or not re.search("[A-Za-z]", source)
            or not pronouns._ZH.fullmatch(text) or not re.search("[\u3400-\u9fff]", text)
            or pronouns._GENDER.search(text) or re.search(r"""\?[A-Za-z]|''|"{2}""", source + "\n" + text)):
        return ()
    depth = 0
    for token in before:
        if token == "</span>":
            depth -= 1
        elif token.startswith("<span "):
            depth += 1
        if depth not in (0, 1):
            return ()
    return () if depth else hidden
