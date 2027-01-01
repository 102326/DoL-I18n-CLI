"""Local migration evidence for unchanged widgets. Never approves review rows."""
from collections import Counter, defaultdict
from pathlib import PurePosixPath
import re

from .branches import _widgets, _UNCERTAIN
from .common import sha
from .migration import ensure, linked
from .prefix_migration import display_scope, display_witness, prefix_witness, renames, stable_prefix
from .sources import Unit, _source_files, codepoint
from .validation import EMBEDDED
from .widget_index import definitions as live_definitions

_DEFINITION = re.compile(r"""<<\s*widget\s+["']?([a-zA-Z_]\w*)""")
_CALL = re.compile(r"<<\s*([a-zA-Z_]\w*)\b")


def bound_units(host, path, prefix, recorded, wanted):
    """Bind source tags as well as the compiled widget marker."""
    result = {}
    for file, lines, blocks, _ in _source_files(path, prefix, recorded):
        for start, end, kind, name, header in blocks:
            if name not in wanted or kind != "passage":
                continue
            body = host.passages[name]
            text = "".join(lines[start:end])
            widget = name in host.widgets and header == f":: {name} [widget]"
            plain = name in getattr(host, "untagged", ()) and header == f":: {name}"
            if (widget or plain) and text.strip() == body.strip():
                result[name] = Unit(file, kind, name, header, start+1, text, body, "trimmed",
                                    widget=widget, untagged=plain)
    return result


def boundaries(left, right):
    """Exclude changed callers and dependencies visible as literal calls in story text."""
    def inventory(host):
        definitions, scopes, edges = Counter(), {}, {}
        for passage, body in host.passages.items():
            definitions.update(_DEFINITION.findall(body))
            unit = Unit("", "passage", passage, "", 1, body, body, "exact", widget=True)
            blocks = _widgets(unit) if passage in host.widgets else {}
            # A commented definition must not qualify via the older, stricter
            # layout proof either. Keep the original caller graph conservative.
            if blocks:
                live, _ = live_definitions(body)
                if blocks.keys() != live.keys() or any(blocks[k][0] != live[k][0] for k in blocks):
                    blocks = {}
            scopes[passage] = blocks
            if blocks:
                for name, (_, _, text, _) in blocks.items():
                    edges[(passage, name)] = (text, set(_CALL.findall(text)))
            else:
                edges[(passage, None)] = (body, set(_CALL.findall(body)))
        return definitions, scopes, edges
    a, old, l = inventory(left)
    b, new, r = inventory(right)
    names = a.keys() | b.keys()
    blocked = {name for name in names if a[name] != 1 or b[name] != 1}
    callers, callees = defaultdict(set), defaultdict(set)
    incoming = set()
    for key in l.keys() | r.keys():
        _, name = key
        calls = (l.get(key, ("", set()))[1] | r.get(key, ("", set()))[1]) & names
        if name:
            callees[name].update(calls)
            for call in calls:
                callers[call].add(name)
        if l.get(key) != r.get(key):
            incoming.update(calls)
            if name:
                blocked.add(name)
    # Follow each direction separately. Two unrelated widgets may share a helper.
    def reach(seed, graph):
        seen, todo = set(seed), list(seed)
        while todo:
            for nxt in graph[todo.pop()] - seen:
                seen.add(nxt)
                todo.append(nxt)
        return seen
    blocked = reach(blocked, callers) | reach(blocked | incoming, callees)
    result = {}
    for n in left.widgets & right.widgets:
        if left.passages[n] == right.passages[n]:
            continue
        for name, (start, end, block, _) in new[n].items():
            prior = old[n].get(name)
            if (prior and name not in blocked and prior[2] == block and not _UNCERTAIN.search(block)):
                result.setdefault(n, []).append((name, prior[0], start, end, block))
    return result


def witness(scopes, before, after, prior, row, text):
    original = row["original"]
    if (before.path != after.path or before.header != after.header or prior["path"] != row["path"]
            or row["path"] != after.path or prior["original"] != original
            or any(x["host"] not in ("exact", "trimmed") or x["origin"] != "primary" for x in (prior, row))
            or any(unit.locate(original, x["position"]) != x["pos"] or unit.context != x["context"]
                   for unit, x in ((before, prior), (after, row)))
            or [m[0] for m in EMBEDDED.finditer(original)] != [m[0] for m in EMBEDDED.finditer(text)]
            or any(key in original+text for key in ("cn_name", "pattern_options", "_text_output"))):
        return None
    if after.untagged:
        if "aliases" in scopes:
            return prefix_witness(scopes, before, after, prior, row)
        return display_witness(scopes, before, after, prior, row, text)
    old_pos = codepoint(before.extra, prior["pos"])
    new_pos = codepoint(after.extra, row["pos"])
    for name, previous, start, end, block in scopes:
        at = new_pos - start
        if (0 < at == old_pos - previous and new_pos+len(original) < end
                and block.find(original) == at == block.rfind(original)):
            return dict(widget=name, block=sha(block), offset=at, old_pos=prior["pos"])
    return None


def additions(cfg, state, data, ledger, previous, before, after, old, baseline):
    scopes = boundaries(before, after)
    plain = set(getattr(before, "untagged", ())) & set(getattr(after, "untagged", ()))
    if plain:
        aliases = renames(before, after)
        for name in {r["name"] for r in data["rows"] if r["issues"] == ["context_changed"]} & plain:
            scope = stable_prefix(before.passages[name], after.passages[name], aliases)
            if not scope:
                scope = display_scope(before.passages[name], after.passages[name])
            if scope:
                scopes[name] = scope
    if not scopes:
        return {}
    units = [bound_units(host, getattr(cfg, side), state["sources"][side]["prefix"],
                          state["inputs"][side], scopes)
             for side, host in (("old", before), ("new", after))]
    refs = {ref["id"]:(ref, rec) for ref, rec in zip(data["refs"], ledger) if rec["status"] == "unresolved"}
    wanted = [row for row in data["rows"] if row["decision"] == "review" and
              row["state"] == "context_changed" and row["issues"] == ["context_changed"]
              and row["kind"] == "passage" and row["name"] in scopes and len(row["refs"]) == 1]
    ids = {row["old_id"] for row in wanted}
    prev = {r["id"]:r for r in previous if r["id"] in ids}
    found = {}
    for row in wanted:
        n, uid = row["name"], row["refs"][0]
        if uid not in refs or n not in units[0] or n not in units[1]:
            continue
        ref, record = refs[uid]
        prior = prev.get(row["old_id"])
        if not prior or prior["name"] != n or prior["kind"] != "passage":
            continue
        k = ("passage", n, row["pos"], row["original"])
        entry = old.get(("passage", n, prior["pos"], row["original"]))
        if (k in baseline or not linked(row, ref, record, entry)
                or ref.get("old_host_pos", ref["pos"]) != prior["pos"]
                or ref["filename"] != PurePosixPath(row["path"]).name
                or row["candidates"] != [ref["translation"]]):
            continue
        proof = witness(scopes[n], units[0][n], units[1][n], prior, row, ref["translation"])
        if proof:
            ensure(k not in found, "non-unique local destination")
            found[k] = (dict(ref["raw"], pos=row["pos"]),
                        dict(proof, id=row["id"], ref=uid, name=n, pos=row["pos"]))
    return found
