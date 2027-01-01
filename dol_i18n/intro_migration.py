"""Offline, unapproved repair of lost bare <<He>> calls in the order trial."""
import re
from functools import lru_cache

from dol_i18n.macros import MACRO
from dol_i18n.validation import EMBEDDED

HE = "<<He>>"
LOW = "<<he>>"
SOFT = {HE, LOW, "<<his>>", "<<him>>", "<<himself>>", "<<hes>>"}
# Check introduction *before* the widget clears it. A name can equal a pronoun.
HIDDEN = ('<<capture _dolI18nIntro>><<set _dolI18nIntro to $NPCList[$index].intro>>'
          '<<silently>><<He>><</silently>>'
          '<<if _dolI18nIntro is 1 or !["他","她","它","他们","其中一个"].includes(_text_output)>>'
          '_text_output<</if>><</capture>>')
END = re.compile(r"""[.!?。！？…]+["'”’」』\s]*""")


def split(text):
    hard, gaps, start = [], [], 0
    for m in EMBEDDED.finditer(text):
        if m[0] in SOFT:
            continue
        if m[0] == chr(96) or "<<" in m[0][2:] or m[0].startswith(("[[", "<<script", "<<link", "<<silently")):
            raise ValueError("embedded")
        hard.append(m[0])
        gaps.append(text[start:m.start()])
        start = m.end()
    gaps.append(text[start:])
    return hard, gaps


def align(src, dst):
    """Prefer preserved tokens. Never delete an existing He or cross a hard boundary."""
    a, b = [list(MACRO.finditer(s)) for s in (src, dst)]

    @lru_cache(None)
    def path(i, j):
        if i == len(a) and j == len(b):
            return 0, ()
        choices = []

        def add(cost, op, di, dj):
            rest, moves = path(i+di, j+dj)
            choices.append((cost+rest, ((op, i, j),)+moves))

        if i < len(a) and j < len(b):
            if a[i][0] == b[j][0]:
                add(0, "match", 1, 1)
            elif a[i][0] == HE and b[j][0] == LOW:
                add(1, "case", 1, 1)
        if i < len(a):
            add(2, "insert" if a[i][0] == HE else "skip", 1, 0)
        if j < len(b) and b[j][0] != HE:
            add(2, "keep", 0, 1)
        return min(choices, default=(float("inf"), ()), key=lambda v: v[0])

    cost, moves = path(0, 0)
    if cost == float("inf"):
        raise ValueError("moved")
    edits, actions = [], []
    for op, i, j in moves:
        if op == "case":
            edits.append((b[j].start(), b[j].end(), HE))
            actions.append(op)
        elif op == "insert":
            # This locates the display, not the identity. An uncertain sentence
            # break always stays review-only even if runtime state agrees.
            left = b[j-1].end() if j else 0
            right = b[j].start() if j < len(b) else len(dst)
            before = src[a[i-1].end() if i else 0:a[i].start()]
            nth = len(END.findall(before))
            marks = list(END.finditer(dst, left, right))
            if not before.strip():
                at, category = left, "edge"
            elif nth and nth <= len(marks):
                at, category = marks[nth-1].end(), "sentence"
            else:
                at, category = right, "uncertain"
            actions.append(category)
            edits.append((at, at, HIDDEN))
    for start, end, value in sorted(edits, reverse=True):
        dst = dst[:start] + value + dst[end:]
    return dst, actions


INTRO = '<<if $NPCList[$index].intro is 1>>'


def variants(original, text):
    """Bind only within a plain gap. Return runtime slices for the isolated audit."""
    if any(s in original + text for s in ("_text_output", "_dolI18nIntro", "\n", "<script", "<nowiki")):
        return None, ["unsafe"], []
    try:
        hard, source = split(original)
        other, chinese = split(text)
    except ValueError as exc:
        return None, [str(exc)], []
    if hard != other:
        return None, ["anchors"], []
    parts, checks, actions = [], [], []
    for i, (a, b) in enumerate(zip(source, chinese)):
        if a.count(HE) < b.count(HE):
            return None, ["moved"], []
        if a.count(HE) > b.count(HE):
            fresh, changes = align(a, b)
            actions.extend(changes)
            plain = fresh.replace(HIDDEN, HE)
            if split(plain)[0] or plain.count(HE) != a.count(HE):
                raise ValueError("repair drift")
            # Never guess where to display a first name in merged Chinese prose.
            # Only an earlier, visible He in this same straight-line gap
            # guarantees the introduction has already run.
            if HIDDEN in fresh and HE not in fresh.split(HIDDEN, 1)[0]:
                fresh = INTRO + a + "<<else>>" + fresh + "<</if>>"
            checks.append(("".join(parts), fresh, a, b, changes))
            parts.append(fresh)
        else:
            parts.append(b)
        if i < len(hard):
            parts.append(hard[i])
    return "".join(parts), actions, checks
