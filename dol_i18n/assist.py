"""Offline work queues and advisory checks over one already validated run."""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

from . import descriptions, elision, pronouns
from .common import dumps, hashfile, read_lines, require, safe_cell, sha
from .drafts import DRAFT_FIELDS, prioritize, stage
from .focus import LATIN, boundaries, display_rows, select, visible
from .labels import _tokens, caption, mixed_address, outside_label, project, protected, title
from .review import FIELDS, HARD, decisions, template
from .validation import PassageChecks

PLAIN = re.compile(r"[A-Za-z][A-Za-z '.,:;!?-]{4,119}")
DISPLAY = ("memory", "candidate", "write", "repair")
MODES = ("contexts", "display", "labels", "slots", "drafts", "pronouns", *DISPLAY, "check", "logic", "script", "blocked", "qa")
COLUMNS = ("queue", "display_text", "action", "translation", "suggested_action", "suggestion", "reference_text",
           "protected_text", "basis", "link_label", "candidate_errors", "source_id", "source", "examples",
           *(k for k in FIELDS if k not in ("action", "translation")))


def _key(row):
    label = caption(row)
    return ("label", label) if label else ("line", row["original"])


def _near(key):
    kind, text = key
    if PLAIN.fullmatch(text):
        return kind, " ".join(text.lower().split()).rstrip(" .?!,;:")
    return None


def _memory(rows, wanted, guarded):
    """Keep translation variants separate, regardless of their frequency."""
    if not wanted:
        return {}, {}
    nearby = {x for key in wanted if (x := _near(key))}
    exact, similar = defaultdict(dict), defaultdict(dict)
    for row in rows:
        if row["kind"] != "passage" or row["decision"] not in ("auto", "approved") or row["id"] in guarded:
            continue
        key = _key(row)
        near = _near(key)
        if key not in wanted and near not in nearby:
            continue
        value = row["translation"]
        if key[0] == "label":
            value = title(value)
        if not value or value == key[1]:
            continue
        if key in wanted:
            exact[key].setdefault(value, []).append(row)
        if near in nearby:
            similar[near].setdefault(value, []).append(row)
    return exact, similar


def _where(row):
    return f"{row['decision']} {row['path']}:{row['line']} [{row['name']}]"


def _closest(sources, row):
    return min(sources, key=lambda s: (s["path"] != row["path"], s["name"] != row["name"],
                                       s["decision"] != "approved", abs(s["line"] - row["line"])))


def _examples(options, row):
    # Include a traceable occurrence, not just a decontextualised word list.
    return " | ".join(f"{_key(r)[1][:85]} → {v[:85]} ({_where(r)})"
                      for v, sources in list(options.items())[:2] for r in [_closest(sources, row)])


def _suggest(row, key, refs, memory, checks):
    exact, similar = memory
    options = exact.get(key, {})
    result = dict(queue="write", link_label=key[1] if key[0] == "label" else "")
    if len(options) > 1:
        result.update(queue="repair", basis="variants", examples=_examples(options, row))
    candidates = row["candidates"]
    if candidates:
        result["queue"] = "repair"
        if len(candidates) != 1:
            result.update(basis="conflict", candidate_errors="translation_conflict")
            return result
        value = candidates[0]
        errors = checks.check(row, value)
        result["candidate_errors"] = ",".join(errors)
        ref = refs[row["refs"][0]] if len(row["refs"]) == 1 else None
        if (not ref or ref["reason"] or not row["old_id"] or ref.get("old_id") != row["old_id"]
                or ref.get("new_id") != row["id"] or ref["original"] != row["original"]
                or ref["translation"] != value or any(i.startswith(("old_", "sample_")) for i in row["issues"])):
            result["basis"] = "unbound"
            return result
        result.update(source_id=ref["id"], source=ref["source"])
        if options and (title(value) if key[0] == "label" else value) not in options:
            result["examples"] = _examples(options, row)
        if not errors:
            result.update(queue="candidate", basis="old_exact", suggestion=value, suggested_action="accept")
            return result
        result["reference_text"] = visible(value, row["name"])[0]
        # Never salvage a callback, destination or other argument. Disclose
        # the whole-row failure even if this one caption can be transplanted.
        if key[0] == "label" and ref["source"] == "mod" and ref["format"] == "typeB":
            short = title(value)
            rebuilt = project(row["original"], short)
            if rebuilt and safe_cell(short) == short and not checks.check(row, rebuilt):
                if outside_label(row["original"], value):
                    result.update(basis="partial_label")
                else:
                    result.update(queue="memory", basis="old_label", suggestion=short, suggested_action="label")
                return result
        result["basis"] = "invalid"
        if options:
            result["examples"] = _examples(options, row)
        return result
    if len(options) == 1:
        value, sources = next(iter(options.items()))
        source = _closest(sources, row)
        whole = project(row["original"], value) if key[0] == "label" else value
        if whole and safe_cell(value) == value and not checks.check(row, whole):
            result.update(queue="memory", basis=key[0], suggestion=value, source_id=source["id"],
                          source=_where(source), suggested_action="label" if key[0] == "label" else "approve")
        else:
            result.update(queue="repair", basis="incompatible", examples=_examples(options, row))
    elif not options and (matches := similar.get(_near(key))):
        result.update(basis="near", examples=_examples(matches, row))
    return result


def _save(output, run, mode, digest, fields, rows, stats):
    key = sha(dumps([mode, digest, fields, rows]))[:16]
    path = output / "review" / f"{run[:20]}-assist-{mode}-{key}.csv"
    stats["csv"] = str(path)
    try:
        stream = path.open("x", encoding="utf-8-sig", newline="")
    except FileExistsError:
        require(path.is_file(), "ASSIST_PATH", "辅助表路径不是文件")
        stats["file_status"] = "preserved"
        return
    with stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        for row in rows:
            writer.writerow(safe_cell(str(row.get(k, ""))) for k in fields)
    stats["file_status"] = "created"


def _quality(output, run, rows, chosen, digest, dry_run, guarded):
    approved = [r for r in chosen if r["decision"] == "approved"]
    targets = [r for r in approved if r["kind"] == "passage" and r["id"] not in guarded]
    exact, _ = _memory(rows, {_key(r) for r in targets}, guarded)
    lines = []
    counts = Counter()
    # Focus may not include the widget. Look for the actual reviewed n edits
    # in the whole selection before flagging possible mixed references.
    possessives = set()
    for row in rows:
        if (row["decision"] == "approved" and row["kind"] == "passage"
                and row["name"] == pronouns.WIDGETS and row["pos"] in pronouns.SHARED):
            branch, src, value = pronouns.SHARED[row["pos"]]
            if (branch in ("his:n", "His:n")
                    and (row["original"], row["translation"]) == (src, value)):
                possessives.add("<<" + branch.split(":")[0] + ">>")
    elided_rows = elided_slots = 0
    for row in targets:
        value = row["translation"]
        hidden = elision.positions(row["original"], value)
        if hidden:
            # The diagnostic echo is accounted for in the reviewed template.
            # Never strip arbitrary reads of _text_output or merge variants.
            elided_rows += 1
            elided_slots += len(hidden)
            for template in elision.OUTPUT.values():
                value = value.replace(template, "")
        text, dynamic = visible(value, row["name"])
        variants = exact.get(_key(row), {})
        flags = []
        if possessives and mixed_address(_tokens(value), possessives):
            flags.append("n_mix")
        if dynamic:
            flags.append("dynamic")
        if LATIN.search(text):
            flags.append("latin")
        if len(variants) > 1:
            flags.append("variants")
        if (caption(row) and len(row["candidates"]) == 1
                and outside_label(row["original"], row["candidates"][0])
                and project(row["original"], title(row["translation"])) == row["translation"]):
            flags.append("outside_label")
        if flags:
            counts.update(flags)
            lines.append(dict(id=row["id"], flags=",".join(flags), display_text=text,
                              expressions=" | ".join(dynamic), path=row["path"], name=row["name"],
                              line=row["line"], original=row["original"], translation=row["translation"],
                              examples=_examples(variants, row) if len(variants) > 1 else "",
                              old_candidate=row["candidates"][0] if "outside_label" in flags else ""))
    qa = dict(checked=len(targets), other_approved=len(approved)-len(targets),
              flagged=len(lines), flags=dict(counts))
    if elided_rows:
        qa.update(elided_rows=elided_rows, elided_slots=elided_slots)
    if lines and not dry_run:
        _save(output, run, "qa", digest, list(lines[0]), lines, qa)
    return qa


def _carried(run, data, path, digest):
    if not path:
        return []
    actions = {d["id"]: (d["action"].strip().lower(), d.get("translation", ""))
               for d in decisions(path) if d.get("action", "").strip().lower() not in ("", "defer")}
    require(hashfile(path) == digest, "REVIEW_CHANGED", "接续期间审核表发生变化", 3)
    # Rebuild the original preview even for compact JSONL input. Do not
    # propagate edited suggestion columns or blank rows into the next batch.
    chosen = [r for r in data["rows"] if r["id"] in actions]
    refs = [r for r in data["refs"] if r["id"] in actions]
    items = list(template(run, chosen, refs, (dict(status="unresolved", destination="") for _ in refs)))
    require(len(items) == len(actions), "ASSIST_INPUT", "无法保留全部已审核操作", 3)
    for item in items:
        action, value = actions[item["id"]]
        require(safe_cell(value) == value, "ASSIST_CELL",
                f"{item['id']} 已批准译文不宜转入电子表格，请保留原表", 3)
        item.update(action=action, translation=value, queue="carried")
    return items


def _shared(run, chosen, checks, data):
    """Keep shared assignments out of the prose/AI queues. Leave the active
    value untouched, including existing automatic choices, until approved."""
    if not checks.shared:
        return
    for row in chosen:
        if (row["kind"] != "passage" or row["name"] != pronouns.WIDGETS
                or row["path"] != pronouns.WIDGET_PATH or row["origin"] != "primary"
                or row["decision"] not in ("review", "auto") or HARD.intersection(row["issues"])):
            continue
        if row["pos"] in pronouns.SHARED:
            key, original, value = pronouns.SHARED[row["pos"]]
            if (row["original"] != original or row["translation"] == value
                    or checks.explicit(row, value)):
                continue
        elif descriptions.role_site(row):
            key = "person:role"
            value = descriptions.role_option(data["rows"], data["refs"])
            if not value or not descriptions.role_exact(row["pos"], row["original"], value,
                                                        checks.check(row, value)):
                continue
        elif value := descriptions.extend(row):
            key = "person:i,n,t"
        else:
            continue
        preview = next(template(run, [dict(row, decision="review")], (), ()))
        yield dict(preview, queue="pronouns", basis=key, suggested_action="approve", suggestion=value,
                   source=row["decision"], reference_text=row["translation"] or row["original"])


def _call_sites(rows, offers):
    """Count textual matches across the whole selected dictionary, even under --focus."""
    names = {o["basis"].split(":")[0] for o in offers}
    if not names:
        return {}
    pattern = re.compile(r"<<(" + "|".join(sorted(names)) + r")(?=\s|>>)")
    counts = Counter()
    for row in rows:
        if (row["kind"] == "passage" and row["name"] != pronouns.WIDGETS
                and row["decision"] in ("approved", "auto")):
            counts.update(set(pattern.findall(row["translation"])))
    for offer in offers:
        name = offer["basis"].split(":")[0]
        offer["examples"] = f"其他已选段落译文中有 {counts[name]} 条包含 {name} 调用字样。实际分支需另核。"
    return {name: counts[name] for name in sorted(names)}


def context_batch(run, rows, chosen, index, limit, checks, stats):
    """The audit index orders the work. Only the current run supplies review data."""
    current = {r["id"]: r for r in rows}
    pending = {r["id"] for r in chosen if r["decision"] == "review"}
    seen, batch = set(), []
    groups = spans = eligible = shown_groups = 0
    queues = Counter()
    for group in read_lines(index):
        require(isinstance(group, dict), "CONTEXT_INDEX", "需要逐行的上下文索引")
        if group.get("type") == "field":
            continue
        chunks = group.get("spans")
        require(group.get("type") == "context" and group.get("run") == run
                and all(type(group.get(k)) is int and group[k] >= 0 for k in ("old_start_cp", "new_start_cp"))
                and isinstance(group.get("window"), str) and isinstance(chunks, list) and chunks,
                "CONTEXT_INDEX", "索引缺少当前批次或差异摘要，请重新生成", 3)
        items = []
        for number, chunk in enumerate(chunks, 1):
            require(isinstance(chunk, list) and chunk, "CONTEXT_INDEX", "无效的分段")
            active = False
            for uid in chunk:
                require(isinstance(uid, str) and uid in current and uid not in seen,
                        "CONTEXT_INDEX", "未知或重复的位置", 3)
                seen.add(uid)
                row = current[uid]
                require(row["name"] == group.get("name") and row["kind"] == "passage"
                        and row["issues"] == ["context_changed"] and len(row["candidates"]) == 1,
                        "CONTEXT_INDEX", "上下文目标或候选不符", 3)
                if uid in pending:
                    items.append((number, row))
                    active = True
            spans += active
        if not items:
            continue
        groups += 1
        eligible += len(items)
        if len(batch) >= limit:
            continue
        shown_groups += 1
        for number, row in items[:limit-len(batch)]:
            errors = checks.explicit(row, row["candidates"][0])
            queue = "repair" if errors else "context"
            queues[queue] += 1
            item = next(template(run, [row], (), ()))
            batch.append(dict(item, queue=queue, scope=group["spans"][0][0], span=number,
                              old_start_cp=group["old_start_cp"], new_start_cp=group["new_start_cp"],
                              change=group["window"], protected_text=protected(row["original"]),
                              candidate_errors=",".join(errors)))
    require(seen, "CONTEXT_INDEX", "没有正文位置")
    stats.update(indexed=len(seen), eligible=eligible, groups=groups, spans=spans,
                 shown_groups=shown_groups, shown=len(batch), queues=dict(queues))
    return batch


def assist(output, run, data, args, digest):
    rows = data["rows"]
    chosen, outside, _ = select(rows, args.focus, data.get("old"))
    stats = dict(mode=args.assist, source_sha256=digest, outside_pending=outside)
    if args.assist == "contexts":
        carried = _carried(run, data, args.review, digest)
        stats["carried"] = len(carried)
        batch = context_batch(run, rows, chosen, args.context_index, args.limit or 50,
                              PassageChecks.from_units(data["units"]), stats)
        if batch and not args.dry_run:
            fields = ("queue", "scope", "span", "change", "original", "candidates", "action", "translation",
                      "candidate_errors", "protected_text", "old_start_cp", "new_start_cp",
                      *(k for k in FIELDS if k not in ("original", "candidates", "action", "translation")))
            _save(output, run, args.assist, digest, fields, batch + carried, stats)
        return stats
    if args.assist == "pronouns":
        carried = _carried(run, data, args.review, digest)
        checks = PassageChecks.from_units(data["units"])
        offers = list(_shared(run, chosen, checks, data))
        batch = offers[:args.limit or 50]
        stats.update(shared_host=checks.shared, selected_mentions=_call_sites(rows, offers),
                     eligible=len(offers), shown=len(batch), carried=len(carried),
                     queues=dict(Counter(x["source"] for x in offers)))
        if batch and not args.dry_run:
            _save(output, run, args.assist, digest, COLUMNS, batch + carried, stats)
        return stats
    guarded = boundaries(rows, data["units"])
    if args.assist == "qa":
        require(hashfile(args.review) == digest, "REVIEW_CHANGED", "复查期间审核表发生变化", 3)
        stats["qa"] = _quality(output, run, rows, chosen, digest, args.dry_run, guarded)
        return stats

    carried = _carried(run, data, args.review, digest)
    pending = [r for r in chosen if r["decision"] == "review"]
    buckets, work = display_rows(pending, data["units"], guarded)
    memory = _memory(rows, {_key(row) for row in pending if row["id"] in work}, guarded)
    refs = {r["id"]: r for r in data["refs"]}
    checks = PassageChecks.from_units(data["units"])
    choices = defaultdict(list)
    bases = Counter()
    for row in pending:
        uid = row["id"]
        if uid in work:
            meta = _suggest(row, _key(row), refs, memory, checks)
            meta["display_text"] = work[uid]
            meta["protected_text"] = protected(row["original"])
            if meta.get("basis"):
                bases[meta["basis"]] += 1
        else:
            meta = dict(queue=buckets[uid])
        choices[meta["queue"]].append((row, meta))
    queues = {k:len(v) for k, v in choices.items()}
    if args.assist == "drafts":
        eligible, stats["draft_review"] = prioritize(choices["repair"], refs)
    else:
        modes = DISPLAY if args.assist in ("display", "labels", "slots") else (args.assist,)
        eligible = [(row, meta) for mode in modes for row, meta in choices[mode]
                    if (args.assist != "labels" or meta.get("link_label"))
                    and (args.assist != "slots" or meta.get("protected_text"))]
    batch = eligible[:args.limit or 50]
    stats.update(queues=queues, bases=dict(bases), eligible=len(eligible),
                 shown=len(batch), carried=len(carried),
                 repair_references=sum(bool(m.get("reference_text")) for _, m in choices["repair"]),
                 protected={k:sum(bool(m["protected_text"]) for _, m in choices[k]) for k in DISPLAY})
    fields = COLUMNS
    if args.assist == "drafts":
        stage(output, run, batch, args.answers, stats, checks, args.dry_run)
        split = COLUMNS.index("protected_text") + 1
        fields = COLUMNS[:split] + DRAFT_FIELDS + COLUMNS[split:]
    if batch and not args.dry_run:
        items = [dict(next(template(run, [row], (), ())), **meta) for row, meta in batch]
        _save(output, run, args.assist, digest, fields, items + carried, stats)
    return stats
