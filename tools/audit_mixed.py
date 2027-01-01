"""Read-only mixed prose audit. The reference scores positions after selection."""
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import re
import sys

from audit_slots import (MacroContext, astrals, checked, codepoint, community, compiled,
                         dumps, ensure, hashfile, inspect_mod, linked, locate, read_json, subject)
from dol_i18n.common import read_lines
from dol_i18n.link_migration import active_macros
from dol_i18n.macros import MACRO
from dol_i18n.migration import groups, render
from dol_i18n.pronouns import _PRESERVED
from dol_i18n.validation import EMBEDDED, check_span
from dol_i18n.widget_display import inventory

BARE = re.compile(r"<<([a-zA-Z]\w*)>>")
HAZARD = re.compile(r"\?[a-zA-Z_]|''|//|@@|\x60|[<>\[\]{}$\\]|(?<!\w)_\w|&[#A-Za-z]\w*;")
ACTOR = re.compile(r"person(?:[1-6]|select)\b|set\s+[$_]?(?:currentNPC|npc|person)\b", re.I)


def tokens(x):
    return tuple(m[0] for m in EMBEDDED.finditer(x))


def classify(f, t):
    if tokens(f) == tokens(t):
        return "same"
    a, b = MACRO.findall(f), MACRO.findall(t)
    if a == b:
        return "other_marker"
    if Counter(a) == Counter(b):
        return "order"
    if [x for x in a if x not in _PRESERVED] == [x for x in b if x not in _PRESERVED]:
        return "person_delta"
    return "other_delta"


def single_drop(f, v):
    before, after = tokens(f), tokens(v)
    if len(before) != len(after)+1:
        return
    # Removing either of two adjacent identical tokens is not a unique alignment.
    hits = [x for i, x in enumerate(before) if before[:i]+before[i+1:] == after]
    if len(hits) == 1 and BARE.fullmatch(hits[0]):
        return hits[0][2:-2]


def actors(text):
    return [c for c in MACRO.findall(text) if c in _PRESERVED]


def simple(f, v):
    """All embedded tokens stay exact. Only unparameterised calls and prose."""
    calls = MACRO.findall(f)
    if not calls or not all(BARE.fullmatch(x) for x in tokens(f)):
        return False
    x, y = MACRO.sub(" ", f), MACRO.sub(" ", v)
    return bool(re.search("[a-zA-Z]", x) and re.search("[\u3400-\u9fff]", y)
                and not HAZARD.search(x) and not HAZARD.search(y))


def scope(body, widget, index, s, end):
    if not widget:
        return 0, body
    if index:
        for i, j, block, _ in index[0].values():
            if i <= s and end <= j:
                return i, block


def selectors(body, pos):
    """Lexical warning signals only. Keep the preceding arms, not just else."""
    chain, actor = [], None
    for m in active_macros(body[:pos]):
        code = m[1].strip()
        name = code.split()[:1]
        if name in (["if"], ["switch"], ["for"]):
            chain.append([code])
        elif name in (["else"], ["elseif"], ["case"], ["default"]):
            if not chain:
                return None
            chain[-1].append(code)
        elif name in (["/if"], ["/switch"], ["/for"]):
            if not chain or chain.pop()[0].split()[0] != code[1:]:
                return None
        if ACTOR.match(code):
            actor = code
    return chain, actor


class Unit:
    def __init__(self, host, n, index):
        self.body = host.passages[n]
        self.extra = astrals(self.body)
        self.macros = MacroContext(self.body, n)
        self.live = {m.start() for m in active_macros(self.body)}
        self.widget = n in host.widgets
        self.index = index.get(n)
        self.tagged = not self.widget and n not in host.untagged

    def kind(self, pos, f):
        s = codepoint(self.extra, pos)
        return subject(self.macros, bisect_right(self.macros.ends, s),
                       bisect_right(self.macros.starts, s+len(f)-1))

    def at(self, pos, f):
        s = codepoint(self.extra, pos)
        e = s+len(f)
        if self.tagged or not self.body.startswith(f, s):
            return
        if not all(s+m.start() in self.live for m in MACRO.finditer(f)):
            return
        match = scope(self.body, self.widget, self.index, s, e)
        if match:
            start, block = match
            return block, s-start


def measure(a, b, old, now, root, ledger):
    # No access to the new community package during proposal generation.
    prior = defaultdict(set)
    for (k, n, _, f), (v, *_) in old.items():
        if k == "passage":
            prior[n, f].add(v)
    proposals = {}
    for row in read_lines(root/"rows.jsonl"):
        k = row["kind"], row["name"], row["pos"], row["original"]
        options = prior.get((k[1], k[3]))
        if k[0] == "passage" and "<<" in k[3] and options and len(options) == 1 and k not in now:
            proposals[k] = next(iter(options))
    matches = linked(proposals, root, ledger, old)
    x, y = inventory(a)[1], inventory(b)[1]
    prev = None
    results = {}
    existing = groups(now)
    for key, pos in sorted(matches.items()):
        _, n, point, f = key
        v = proposals[key]
        if n != prev:
            left, right = Unit(a, n, x), Unit(b, n, y)
            prev = n
        if right.kind(point, f) != "other_macro":
            continue
        flags = {"linked"}
        cat = classify(f, v)
        if cat == "order":
            flags.add("permuted")
            if actors(f) != actors(v):
                flags.add("actor_order")
        if cat == "person_delta":
            if f.count("<<He>>") > v.count("<<He>>"):
                flags.add("fewer_He")
            drop = single_drop(f, v)
            if drop in ("his", "he", "He"):
                flags.add("drop_"+drop)
        if cat in ("same", "other_marker", "order"):
            flags.add("bag")
        if cat in ("same", "other_marker"):
            flags.add("ordered")
        if cat == "same":
            flags.add("same")
            i = codepoint(right.extra, point)
            if not check_span(right.macros, i, f, v)[0]:
                flags.add("guard")
                if simple(f, v):
                    flags.add("bare")
                    if all(name in _PRESERVED for name in MACRO.findall(f)):
                        flags.add("pronouns")
        if "guard" in flags:
            l, r = left.at(pos, f), right.at(point, f)
            if l and r:
                flags.add("live")
                if l == r:
                    flags.add("unit")
                    if "bare" in flags:
                        flags.add("bare_unit")
                else:
                    u, j = l
                    w, h = r
                    if u[:j] == w[:h]:
                        flags.add("prefix")
                    else:
                        p, q = selectors(u, j), selectors(w, h)
                        if p and q:
                            if p[0] != q[0]:
                                flags.add("branch_change")
                            if p[1] != q[1]:
                                flags.add("actor_change")
                            if p == q:
                                flags.add("selectors_only")
                if "unit" in flags or "prefix" in flags:
                    flags.add("stable")
                    if "bare" in flags:
                        flags.add("bare_stable")
                    if "pronouns" in flags:
                        flags.add("pronoun_stable")
                        block, at = r
                        end = at+len(f)
                        if (not block[block.rfind("\n", 0, at)+1:at].strip()
                                and not block[end:].split("\n", 1)[0].strip()
                                and not re.search(r"<<(?:link|button|capture|include|script|timed|repeat|"
                                                  r"replace|append|prepend|defer|for|run)\b|\[\[|<script", block)):
                            flags.add("direct")
                if flags.intersection({"branch_change", "actor_change"}):
                    flags.add("context_warning")
        results[key] = (v, flags)
    # Re-splice each affected target; check for overlap and token boundary changes.
    for tier in ("guard", "stable", "bare_stable", "pronoun_stable", "direct"):
        by_name = defaultdict(list)
        for k, (v, flags) in results.items():
            if tier in flags:
                by_name[k[1]].append(k)
        for n, keys in by_name.items():
            body = b.passages[n]
            entries = existing["passage", n]
            after = entries+[(k[2], k[3], results[k][0]) for k in keys]
            if tokens(render(body, entries)) == tokens(render(body, after)):
                for k in keys:
                    results[k][1].add(tier+"_replay")
    return results, prior


def score(b, now, reference, results, prior):
    total, shapes, bands = Counter(), Counter(), defaultdict(Counter)
    prev = None
    for k in sorted(reference.keys()-now.keys()):
        kind, n, pos, f = k
        if kind != "passage":
            total[kind] += 1
            continue
        if n != prev:
            u = Unit(b, n, {})
            prev = n
        cat = u.kind(pos, f)
        total[cat] += 1
        if cat != "other_macro":
            continue
        options = prior.get((n, f), set())
        shapes[classify(f, next(iter(options))) if len(options) == 1 else
               "multiple" if options else "absent"] += 1
    for k, (v, flags) in results.items():
        for flag in flags:
            c = bands[flag]
            c["proposed"] += 1
            c["reference"] += int(k in reference)
            c["equal"] += int(reference.get(k) == v)
            if k in reference and reference[k] != v:
                c["marker_diff"] += int(tokens(reference[k]) != tokens(v))
            if int(sha256(k[1].encode()).hexdigest(), 16) % 5 == 0:
                c["split"] += int(k in reference)
                c["split_equal"] += int(reference.get(k) == v)
    ensure(sum(total.values()) == len(reference.keys()-now.keys()), "gap partition")
    ensure(sum(shapes.values()) == total["other_macro"], "mixed partition")
    return dict(total=total, shapes=shapes, bands=dict(bands))


if __name__ == "__main__":
    pair, receipt, ref = map(Path, sys.argv[1:])
    cfg, result = read_json(pair), read_json(receipt)["result"]
    root = Path(result["folder"])
    state = read_json(root/"manifest.json")["state"]
    checked(root, result["run"], ["refs.jsonl", "rows.jsonl"])
    paths = {k: pair.parent/cfg[k] for k in ("old_host", "new_host", "mod")}
    for k, path in paths.items():
        ensure(hashfile(path) == state["inputs"][k], k)
    package = Path(result["incremental"]["package"])
    ensure(hashfile(package) == result["incremental"]["sha256"], "package changed")
    a, b = (compiled(paths[k]) for k in ("old_host", "new_host"))
    old = locate(inspect_mod(paths["mod"])[1], a, legacy=True)
    now = locate(inspect_mod(package)[1], b, legacy=False)
    rows, stock = measure(a, b, old, now, root, Path(result["build"]["directory"])/"ledger.jsonl")
    community_rows, excluded = community(ref, b)
    print(dumps(dict(package=hashfile(package), reference=hashfile(ref), excluded=excluded)))
    print(dumps(score(b, now, community_rows, rows, stock)))
