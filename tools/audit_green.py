"""Reproduce the M2C offline sample only. No model calls, imports or approval."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import random
import re
import sys

from audit_gaps import astrals, codepoint, compiled, ensure, hashfile, inspect_mod, locate, read_json, read_lines
from dol_i18n.labels import TEXT_TAG, protected
from dol_i18n.pipeline import checked
from dol_i18n.validation import PassageChecks

QUOTA = dict(exact_pos=130, moved=170, punctuation=15, tag=112, other=28, none=64, multiple=4, unsafe_ref=10)
SCOPE = re.compile(r'<<\s*(?:script|timed|done|capture|defer|replace|append|prepend|addinlineevent|silently|'
                   r'for|repeat|button|event|linkreplace|linkappend|linkprepend|type|do|textbox|listbox|run)\b'
                   r'|<(?:script|style|textarea|code|pre)\b|~~~', re.I)
PLAIN = re.compile(r"""[A-Za-z0-9 ,.!?;:…“”‘’"'()–—-]+""")


def key(s):
    return tuple(re.findall(r"[a-z0-9]+", s.lower()))


def literal(s):
    return (PLAIN.fullmatch(TEXT_TAG.sub("", s)) and not re.search(r"''|\?[A-Za-z]", s)
            and (not TEXT_TAG.search(s) or protected(s)))


def screen(row, info, host, checks):
    n, f = row["name"], row["original"]
    if row["kind"] != "passage":
        return "script"
    if n not in host.untagged or n in host.widgets:
        return "widget_tagged"
    if info["kind"] not in ("outside", "other_macro") or not literal(f):
        return "execution"
    if (row["host"] not in ("exact", "trimmed") or row["origin"] != "primary"
            or set(row["issues"]) & {"possible_nontext", "target_collision", "unsupported_target", "host_mismatch"}):
        return "binding"
    if len(re.findall("[a-zA-Z]+", TEXT_TAG.sub("", f))) < 4 or len(f) > 320:
        return "short_long"
    if info["route"] in ("actor", "code") or re.search(r'<<|>>|\?\w|\b(?:setup|config|function)\b', f, re.I):
        return "logic"
    stack = []
    for tag in TEXT_TAG.findall(f):
        name = re.match(r'</?(\w+)', tag)[1].lower()
        if name == "br":
            continue
        if tag.startswith("</"):
            if not stack or stack.pop() != name:
                return "tag"
        else:
            stack.append(name)
    if stack:
        return "tag"
    body = host.passages[n]
    i = codepoint(astrals(body), row["pos"])
    if (not body.startswith(f, i) or body[body.rfind("\n", 0, i)+1:i].strip()
            or body[i+len(f):].split("\n", 1)[0].strip()):
        return "fragment"
    if SCOPE.search(body):
        return "scope"
    head = body[:i]
    for start, end in [("<<", ">>"), ("[[", "]]"), ("<!--", "-->"), ("/*", "*/"), ("/%", "%/")]:
        if head.rfind(start) > head.rfind(end):
            return "opaque"
    if len(re.findall(r'<<\s*link\b', head)) != head.count("<</link>>"):
        return "callback"
    if set(checks.check(row, f)) - {"untranslated"}:
        return "errors"
    return "green"


def lookup(row, local, global_):
    f = row["original"]
    hits = local[row["name"], key(f)]
    exact = [(i, t) for i, text, t in hits if text == f]
    for route, options in (("exact_pos", {t for i, t in exact if i == row["pos"]}),
                           ("moved", {t for i, t in exact}),
                           ("punctuation", {t for _, _, t in hits}), ("other", global_[key(f)])):
        if not options:
            continue
        if len(options) != 1:
            return "multiple", ""
        t, = options
        if (TEXT_TAG.findall(f) != TEXT_TAG.findall(t) or not re.search("[一-鿿]", t)
                or re.search(r'[<>{}\[\]$\\_@]|//|⟦|⟧', TEXT_TAG.sub("", t))):
            return "unsafe_ref", ""
        return route, t
    return "none", ""


def audit(pair, receipt, gaps, out):
    result = read_json(receipt)["result"]
    root = Path(result["folder"])
    checked(root, result["run"], required=("rows.jsonl", "units.jsonl"))
    ensure(result["run"] == read_json(gaps/"summary.json")["run"], "M2A run")
    state = read_json(root/"manifest.json")["state"]
    config = read_json(pair)
    paths = {k: pair.parent/config[k] for k in ("old_host", "new_host", "mod")}
    for k, path in paths.items():
        ensure(hashfile(path) == state["inputs"][k], k)
    a, b = compiled(paths["old_host"]), compiled(paths["new_host"])
    local, global_ = defaultdict(list), defaultdict(set)
    for (kind, name, pos, f), (t, *_) in locate(inspect_mod(paths["mod"])[1], a, legacy=True).items():
        if kind == "passage" and literal(f):
            local[name, key(f)].append((pos, f, t))
            global_[key(f)].add(t)
    index = {x["id"]: x for x in read_lines(gaps/"indexed.jsonl")}
    checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
    groups, stats = defaultdict(list), Counter()
    for row in read_lines(root/"rows.jsonl"):
        uid = row["id"]
        if uid not in index:
            continue
        reason = screen(row, index.pop(uid), b, checks)
        stats[reason] += 1
        if reason == "green":
            f = row["original"]
            route, t = lookup(row, local, global_)
            group = "tag" if TEXT_TAG.search(f) else route
            groups[group].append(dict(id=uid, s=protected(f) or f, old=protected(t) or t,
                                      route=route, f=f, category=group))
    ensure(not index and sum(stats.values()) == 79458, "M2A population")
    sample = []
    for group, items in sorted(groups.items()):
        sample.extend(random.Random("M2C-2027-"+group).sample(items, min(len(items), QUOTA[group])))
    random.Random(1234).shuffle(sample)
    ensure(500 <= len(sample) <= 1000, "sample size")
    with out.open("x", encoding="utf8") as stream:
        for item in sample:
            print(json.dumps(item, ensure_ascii=False), file=stream)
    print(stats, {k: len(v) for k, v in groups.items()}, len(sample), hashfile(out))


if __name__ == "__main__":
    audit(*map(Path, sys.argv[1:]))
