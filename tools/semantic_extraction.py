"""Compare display slices with the existing line pipeline. No approvals or build writes."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

from semantic import (PINS, V0, V1, compiled, community, dumps, ensure, hashfile,
                      read_json, read_lines)
from dol_i18n.common import safe_cell, write_csv, write_json
from dol_i18n.macros import MACRO, LINK, display_spans, link_label
from dol_i18n.pipeline import checked
from dol_i18n.sources import _source_files, astrals, offset16
from dol_i18n.validation import TAG, VARIABLE, FORMAT, PassageChecks
from dol_i18n.review import HARD, code_fingerprint

RUN = "97b114445d78bcdfd827cd88cebce5bb4c1d169e2ff53643b3f11dccb1503938"
EN = re.compile(r"[A-Za-z]{2}")
ZH = re.compile(r"[\u3400-\u9fff]")
OPEN = re.compile(r'<!--|/\*|/%|"""|\{\{\{|<<|\[\[|<|[$_][A-Za-z_]|\?[A-Za-z_]|'
                  r'&(?:#?\w+);|@@|\x60')
END = {"<!--": "-->", "/*": "*/", "/%": "%/", '"""': '"""', "{{{": "}}}"}
FIELD = re.compile(r"""\s+[\w:-]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?""")
ATTR = re.compile(r"""\s+(title|alt|placeholder|aria-label|aria-description|data-label)\s*=\s*(["'])(.*?)\2""", re.I)
CONTROL = re.compile(r"(?:/?(?:if|switch|for)|elseif|else|case|default|break|continue|set|unset|run|"
                     r"/?(?:widget|capture|silently))(?=\s|$)")
HAZARD = re.compile(r"""[\[\]<>{}$_\\\x60@|&=]|''|//|\?[A-Za-z_]|/\*|\*/|/%|%/|[\r\n]""")
RAW = {"script", "twinescript", "compute", "nowiki", "html", "style", "textarea", "code", "pre"}


def scan(body, name):
    """Partition once across lines. A malformed opening quarantines the remainder."""
    intervals = []
    labels = []
    i = 0
    while m := OPEN.search(body, i):
        start, token = m.start(), m[0]
        end, kind = None, "opaque"
        if token in END:
            stop = body.find(END[token], m.end())
            if stop >= 0 and body.find(token, m.end(), stop) == -1:
                end = stop + len(END[token])
                kind = "comment" if token in ("<!--", "/*", "/%") else "raw"
        elif token == "<<":
            hit = MACRO.match(body, start)
            if hit:
                end = hit.end()
                code = hit[1]
                head = (code.strip().split() or [""])[0]
                if head.lower() in RAW:
                    close = "<</"+head+">>"
                    stop = body.find(close, end)
                    end = stop+len(close) if stop >= 0 else None
                    kind = "raw"
                else:
                    kind = "control" if CONTROL.match(code.strip()) else "macro"
                    for a, b in display_spans(code, passage=name):
                        labels.append((hit.start(1)+a, hit.start(1)+b, "macro:"+head))
        elif token == "[[":
            hit = LINK.match(body, start)
            if hit:
                end, kind = hit.end(), "link"
                span = link_label(hit[1])
                if span:
                    labels.append((hit.start(1)+span[0], hit.start(1)+span[1], "link"))
        elif token == "<":
            hit = TAG.match(body, start)
            if hit:
                end, kind = hit.end(), "tag"
                tag = re.match(r"<([a-z]+)\b", hit[0], re.I)
                if tag and tag[1].lower() in RAW:
                    close = re.search(r"</"+tag[1]+r"\s*>", body[end:], re.I)
                    end = end+close.end() if close else None
                    kind = "raw"
                else:
                    for field in FIELD.finditer(hit[0]):
                        a = ATTR.fullmatch(field[0])
                        if not a:
                            continue
                        labels.append((start+field.start()+a.start(3), start+field.start()+a.end(3), "attr:"+a[1].lower()))
        elif token[0] in "$_":
            hit = VARIABLE.match(body, start)
            if hit:
                end, kind = hit.end(), "variable"
        elif token[0] == "?":
            end, kind = re.compile(r"\?\w+").match(body, start).end(), "template"
        elif token.startswith("&"):
            end, kind = m.end(), "entity"
        elif token == "@@":
            end, kind = m.end(), "format"
        if end is None:
            intervals.append((start, len(body), "unknown"))
            break
        intervals.append((start, end, kind))
        i = end
    return intervals, labels


def partition(body, name):
    intervals, labels = scan(body, name)
    i = j = base = 0
    for line in body.splitlines(keepends=True):
        f = line.strip()
        start = base+len(line)-len(line.lstrip())
        base += len(line)
        if not f:
            continue
        end = start+len(f)
        while i < len(intervals) and intervals[i][1] <= start:
            i += 1
        while j < len(labels) and labels[j][1] <= start:
            j += 1
        kinds = set()
        slots = []
        at, k = start, i
        while k < len(intervals) and intervals[k][0] < end:
            a, b, tag = intervals[k]
            kinds.add(tag)
            if a < start or b > end:
                kinds.add("partial")
            if at < a:
                slots.append((at, a, "text"))
            at = max(at, b)
            k += 1
        if at < end:
            slots.append((at, end, "text"))
        k = j
        while k < len(labels) and labels[k][0] < end:
            a, b, tag = labels[k]
            if start <= a < b <= end:
                slots.append(labels[k])
            k += 1
        clean = []
        for a, b, tag in sorted(slots):
            val = body[a:b]
            if not val.strip() or HAZARD.search(val) or FORMAT.search(val):
                continue
            clean.append((a-start, b-start, tag))
        if "unknown" in kinds or "raw" in kinds or "partial" in kinds:
            role = "uncertain"
        elif any(EN.search(f[a:b]) for a, b, _ in clean):
            role = "mixed" if kinds else "plain"
        elif kinds and kinds <= {"control", "comment"} and not clean and not slots:
            role = "control" if "control" in kinds else "comment"
        else:
            role = "other"
        yield start, f, role, clean


def skeleton(text, spans):
    fixed = []
    i = 0
    for a, b, tag in spans:
        fixed.append((text[i:a], tag))
        i = b
    return (*fixed, text[i:])


def align(f, t, name, spans):
    """Keep only old pairs whose *entire* non-text skeleton round-trips."""
    lines = list(partition(t, name))
    if len(lines) != 1 or lines[0][1] != t or lines[0][2] == "uncertain":
        return
    other = lines[0][3]
    if skeleton(f, spans) != skeleton(t, other):
        return
    return [t[a:b] for a, b, _ in other]


def normalize(s):
    return re.sub(r'[\s，。、！？“”‘’….,!?【】：「」；]', '', s)


def group_codes(queues, uncertain=()):
    groups = defaultdict(list)
    for version, reason, name, pos, uid, source, fingerprint in queues:
        if reason == "code_candidate":
            groups[fingerprint].append((name, pos, uid, source))
    for fingerprint, members in sorted(groups.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        name, pos, uid, source = members[0]
        ensure(all((n, f) == (name, source) for n, _, _, f in members), "code grouping drift")
        status = "check_context" if any(member[2] in uncertain for member in members) else "compare_code"
        yield [fingerprint, len(members), safe_cell(name), safe_cell(source), uid, pos, status]


def main(out):
    root = Path("work/v10/cache/runs")/RUN[:20]
    checked(root, RUN, ["old.jsonl", "rows.jsonl", "units.jsonl"])
    state = read_json(root/"manifest.json")["state"]
    cfg = read_json(Path("work/v10/project.json"))
    old = defaultdict(set)
    old_freq = Counter()
    new_freq = Counter()
    proposals, queues, stats = [], [], {}
    for side, version, table in (("old", V0, "old"), ("new", V1, "rows")):
        hostfile = Path(cfg[side+"_host"])
        ensure(hashfile(hostfile) == PINS[version], "host")
        host = compiled(hostfile)
        source = Path(cfg[side])
        rows, scripts = {}, {}
        counts, matrix, code = Counter(), Counter(), {}
        protected = set()
        if side == "new":
            checks = PassageChecks.from_units(read_lines(root/"units.jsonl"))
        for row in read_lines(root/(table+".jsonl")):
            if row["kind"] != "passage":
                counts["non_passage"] += 1
                if row["kind"] == "js":
                    scripts[row["name"],row["pos"],row["original"]] = row["origin"]
                continue
            key = (row["name"], row["pos"], row["original"])
            ensure(key not in rows, "duplicate row")
            rows[key] = row["origin"], row.get("decision",""), bool(row.get("candidates")), row["id"]
            counts[row["origin"]] += 1
            if row.get("decision") == "review":
                if HARD.intersection(row["issues"]):
                    protected.add(key)
                if fingerprint := code_fingerprint(row, checks):
                    code[key] = fingerprint
        if side == "old":
            file = Path(cfg["mod"])
            ensure(hashfile(file) == PINS["old"], "old translation")
            ref, excluded = community(file, host)
        source_keys, slots_by_key, classified = set(), set(), {}
        for path, lines, blocks, _ in _source_files(source, state["sources"][side]["prefix"], state["inputs"][side]):
            for first, last, kind, n, header in blocks:
                if kind != "passage":
                    continue
                body, dup = host.lookup(kind, n)
                original = "".join(lines[first:last])
                if body is None or dup or original.strip() != body.strip():
                    counts["unbound_units"] += 1
                    continue
                shift = len(body)-len(body.lstrip())-len(original)+len(original.lstrip())
                ext = astrals(body)
                counts["bound_units"] += 1
                for at, f, role, spans in partition(original, n):
                    ensure(at+shift >= 0 and body.startswith(f, at+shift), "source drift")
                    pos = offset16(ext, at+shift)
                    key = n, pos, f
                    ensure(key not in source_keys, "duplicate source")
                    source_keys.add(key)
                    origin, decision, has_old, uid = rows.get(key, ("absent", "", False, ""))
                    if key in rows:
                        classified[key] = role
                    matrix[origin+"/"+role] += 1
                    if decision:
                        counts[decision+"_"+role] += 1
                    if role in ("control","comment") and decision == "review" and not has_old:
                        if role == "comment" or re.fullmatch(r'<<(?:/?if|else|elseif|switch|/switch|case|default|set|unset|run|break|continue)(?:\s+[\w.$\[\]\s=><!+-]+)?>>', f):
                            counts["narrow_queue"] += 1
                            if key not in code:
                                queues.append([version, "inspect_"+role, n, pos, uid, f, ""])
                            else:
                                counts["already_code"] += 1
                    if role not in ("mixed", "plain"):
                        continue
                    slots_by_key.add(key)
                    if origin == "absent":
                        queues.append([version, "extra_"+role, n, pos, uid, f, ""])
                    if role == "mixed" and len(spans)>1:
                        counts["fragmented"] += 1
                    counts["english_slots"] += sum(bool(EN.search(f[a:b])) for a,b,_ in spans)
                    if side == "old":
                        t = ref.get(("passage", *key))
                        parsed = align(f,t,n,spans) if t else None
                        if parsed:
                            counts["reversible_community"] += 1
                    keys = []
                    for idx, (a,b,tag) in enumerate(spans):
                        text = f[a:b]
                        if not EN.search(text):
                            continue
                        k = (n, tag, text)
                        keys.append((a,b,k))
                        if side == "old":
                            old_freq[k] += 1
                            if parsed and ZH.search(parsed[idx]):
                                old[k].add(parsed[idx])
                        else:
                            new_freq[k] += 1
                    if side == "new" and decision == "review" and keys:
                        proposals.append((key, uid, keys, has_old, role))
        counts["not_whole_line"] = len(rows.keys()-source_keys)
        counts["not_whole_auto"] = sum(rows[k][1]=="auto" for k in rows.keys()-source_keys)
        if side == "new":
            suggested = {}
            counts["fingerprintable"] = len(code)
            counts["unique_code"] = len(set(code.values()))
            for (n, pos, f), fingerprint in code.items():
                queues.append([version, "code_candidate", n, pos, rows[n,pos,f][3], f, fingerprint])
            for key, uid, keys, has_old, role in proposals:
                n,pos,f = key
                if not all(old_freq[k]==new_freq[k]==len(old[k])==1 for a,b,k in keys):
                    continue
                t = f
                for a,b,k in reversed(keys):
                    t = t[:a]+next(iter(old[k]))+t[b:]
                sample = dict(kind="passage", name=n, pos=pos, original=f)
                if key in protected or checks.explicit(sample, t):
                    continue
                suggested[key] = t,uid,has_old,role
            file = Path("work/next138/ModI18N-0.5.13.8-chs-auto-nightly.mod.zip")
            ensure(hashfile(file)==PINS["reference"],"comparison")
            ref,excluded = community(file,host)
        comparable = {(n,i,f):t for (kind,n,i,f),t in ref.items() if kind=="passage"}
        for kind, n, pos, f in ref:
            if kind == "js":
                counts["script_reference"] += 1
                counts["script_"+scripts.get((n,pos,f),"absent")] += 1
        counts["reference"] = len(comparable)
        counts["reference_excluded"] = sum(excluded.values())
        for k in comparable:
            if k in rows:
                counts["reference_"+rows[k][0]] += 1
            if k in slots_by_key:
                counts["reference_slice"] += 1
            if k in slots_by_key and k not in rows:
                counts["extra_reference"] += 1
            if k in rows and k not in slots_by_key:
                counts["lost_reference"] += 1
                counts["lost_"+classified.get(k, "partial")] += 1
        if side == "new":
            counts["code_in_community"] = len(code.keys() & comparable.keys())
            counts["code_in_auto"] = sum(rows[k][1] == "auto" for k in code)
            counts["code_outside_control"] = sum(classified.get(k) != "control" for k in code)
            counts["code_targets"] = len({k[0] for k in code})
            for key,(t,uid,has_old,role) in suggested.items():
                status = "absent" if key not in comparable else "equal" if comparable[key]==t else "different"
                counts[("known_" if has_old else "fresh_")+status] += 1
                if not has_old and status == "different":
                    changed = MACRO.findall(t) != MACRO.findall(comparable[key])
                    counts["fresh_macro_difference"] += int(changed)
                    counts["fresh_punctuation_only"] += int(not changed and
                        normalize(t) == normalize(comparable[key]))
                if not has_old:
                    queues.append([version,"draft_"+status,*key[:2],uid,key[2],t])
        stats[version] = dict(counts=counts, matrix=matrix)
        print(version,dumps(stats[version]),flush=True)
    out.mkdir(parents=True,exist_ok=False)
    write_csv(out/"desk.csv",["version","reason","passage","utf16","id","original","draft_or_fingerprint"],
              ([safe_cell(str(x)) for x in row] for row in queues))
    uncertain = {rows[k][3] for k in code if classified.get(k) != "control"}
    grouped = list(group_codes(queues, uncertain))
    write_csv(out/"code-groups.csv",["fingerprint","count","name","source","first_id","first_utf16","route"],
              grouped)
    ensure(sum(g[1] for g in grouped) == len(code), "position count")
    for g in grouped:
        counts[g[-1]+"_groups"] += 1
        counts[g[-1]+"_positions"] += g[1]
    write_csv(out/"drafts.csv",["id","passage","utf16","original","suggestion","comparison"],
              ([uid, safe_cell(n), pos, safe_cell(f), safe_cell(t), tag] for _, tag, n, pos, uid, f, t in queues
               if tag.startswith("draft_")))
    write_json(out/"summary.json",stats)


if __name__=="__main__":
    main(Path(sys.argv[1]))
