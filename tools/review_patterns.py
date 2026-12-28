"""Read an existing CLI run. Group unresolved source IDs without approving any text."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dol_i18n.common import read_json, read_lines, require
from dol_i18n.macros import MACRO
from dol_i18n.pipeline import checked
from dol_i18n.validation import VARIABLE


_NAME = re.compile(r"(/?[a-zA-Z][\w-]*|=|-)(?=\s|$)", re.ASCII)
_LITERAL = re.compile(r'''set\s+([$_][a-zA-Z_]\w*)\s+(?:to|=)\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')''')


def head(token):
    match = _NAME.match(token)
    return match[1] if match else "?"


def removed(a, b):
    """One possible alignment, never evidence for choosing a repeated occurrence."""
    j, diff = 0, []
    for token in a:
        if j < len(b) and token == b[j]:
            j += 1
        else:
            diff.append(token)
    return diff if j == len(b) else []


def signature(ref, issues, *, linked=False):
    """Describe syntax only. The full issue set is recorded separately."""
    original, value, kind = ref["original"], ref["translation"], ref["kind"]
    if issues == {"context_changed"}:
        return kind+"/context"
    if kind == "js":
        if re.search(r"\bcn_name_cap\s*:", value) and "cn_name_cap" not in original:
            return "js/add-cn_name_cap"
        return "js/"+next((s for s in ("script_structure", "possible_nontext", "placeholder")
                           if s in issues), "other")
    if kind != "passage":
        return "unclassified"
    a, b = MACRO.findall(original), MACRO.findall(value)
    if any("<<" in rest or ">>" in rest for rest in (MACRO.sub("", original), MACRO.sub("", value))):
        return "macro/incomplete"
    if a == b:
        if "variable" in issues:
            src, dst = VARIABLE.findall(original), VARIABLE.findall(value)
            if (len(src) == len(dst) and src != dst
                    and all(x == y or (x.endswith(".name") and y == x[:-4]+"cn_name_cap")
                            for x, y in zip(src, dst))):
                return "variable/name-to-cn_name_cap"
            return "variable/other"
        if "macro" in issues:
            return "macro/context" if not a else "macro/outer"
        return "row/"+("+".join(sorted(issues)) or ("no_issue" if linked else "unlinked"))
    if len(a) != len(b):
        longer, shorter = (a, b) if len(a) > len(b) else (b, a)
        tokens = removed(longer, shorter)
        if not tokens:
            return "several/different-count"
        op = "drop/" if len(a) > len(b) else "add/"
        if len(tokens) == 1:
            name = head(tokens[0])
            if tokens[0] != name:
                return op+name+"/args"
            return op+name+("/partial" if name in shorter else "")
        if len(tokens) <= 3:
            return op+"+".join(map(head, tokens))
        return op+"many"
    # Trim equal calls, preserving order, case, arguments and repeated occurrences.
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    while min(len(a), len(b)) > i and a[-1] == b[-1]:
        a.pop()
        b.pop()
    left, right = a[i:], b[i:]
    if len(left) == len(right) == 1:
        x, y = left[0], right[0]
        if head(x) == head(y):
            a1, b1 = _LITERAL.fullmatch(x), _LITERAL.fullmatch(y)
            if a1 and b1 and a1[1] == b1[1]:
                key = a1[1]
                return "literal/"+("_text_output" if key == "_text_output" else key[0])
            if head(x) == "set" and VARIABLE.findall(x) != VARIABLE.findall(y):
                return "set/variable"
            if head(x) == "link" and "link_target" in issues:
                return "link/target"
            return "args/"+head(x)
        return "replace/"+head(x)+"/"+head(y)
    if list(map(head, left)) == list(map(head, right)):
        return "several/args"
    return "several/"+("order" if Counter(left) == Counter(right) else "equal-count")


def inventory(refs, rows, ledger):
    pending = {r["id"]: set() for r in ledger if r["status"] == "unresolved"}
    links = Counter()
    for row in rows:
        for key in set(row["refs"]) & pending.keys():
            pending[key].update(row["issues"])
            links[key] += 1
    for ref in refs:
        key = ref["id"]
        if key in pending:
            issues = pending.pop(key)
            yield ref, signature(ref, issues, linked=bool(links[key])), issues, links[key]
    require(not pending, "LEDGER_COUNT", "缺少旧记录", 3)


def report(folder):
    manifest = read_json(folder/"manifest.json")
    require(isinstance(manifest, dict) and isinstance(manifest.get("run"), str),
            "BAD_MANIFEST", "需要已有分析批次的清单", 3)
    run = manifest["run"]
    names = ("refs.jsonl", "rows.jsonl", "ledger.jsonl")
    summary = checked(folder, run, required=(*names, "summary.json"))
    patterns = defaultdict(Counter)
    samples = {}
    totals = Counter()
    multiple = Counter()
    edges = unlinked = 0
    for ref, key, issues, links in inventory(*(read_lines(folder/n) for n in names)):
        samples.setdefault(key, ref["id"])
        reason = "+".join(sorted(issues)) or ("no_issue" if links else "unlinked")
        patterns[key][reason] += 1
        totals[key] += 1
        edges += links
        unlinked += int(links == 0)
        multiple[key] += int(links > 1)
    count = sum(totals.values())
    require(count == summary["history"].get("unresolved", 0), "LEDGER_COUNT", "旧记录数不符", 3)
    return dict(run=run, unresolved=count, links=edges, unlinked=unlinked, multiple=sum(multiple.values()), patterns=[
        dict(pattern=k, count=totals[k], multi=multiple[k], example=samples[k], issues=dict(patterns[k]))
        for k in sorted(totals, key=lambda k: (-totals[k], k))])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python tools/review_patterns.py RUN_FOLDER")
    print(json.dumps(report(Path(sys.argv[1])), ensure_ascii=True, indent=2))
