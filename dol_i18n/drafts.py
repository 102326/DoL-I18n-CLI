"""File-only exchange for protected prose. A reply is never a review action."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from .common import dumps, hashfile, read_lines, require, safe_cell, sha
from .labels import ELIDED, SLOT, _restore, _tokens, mixed_address
from .macros import MACRO
from .validation import FORMAT, TAG, VARIABLE

DRAFT_FIELDS = ("draft_key", "draft_status", "draft_issue", "draft_wording", "draft_edits",
                "draft_owners", "draft_elisions", "draft_checks", "draft_slots")
HAN = re.compile(r"[\u3400-\u9fff]")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ud800-\udfff\ufeff]")


def _hints(row, roles):
    # Specific triage hints. No set of these tests establishes translation quality.
    old = row["candidates"][0]
    previous = {m[1].split()[0] for m in MACRO.finditer(old) if m[1].strip()}
    if "He" in roles or "He" in previous:
        yield "intro"
    if roles.intersection({"variable", "format", "print", "=", "-", "a", "A"}):
        yield "value"
    if (previous.difference({"he", "He", "his", "His", "him", "Him", "person"})
            or VARIABLE.search(old) or FORMAT.search(old)):
        yield "old_output"
    if "context_changed" in row["issues"]:
        yield "context"


def prioritize(repairs, refs):
    first, later, counts = [], [], Counter()
    for row, meta in repairs:
        if not (meta.get("basis") == "invalid" and meta["protected_text"] and meta["source"] == "mod"
                and refs[meta["source_id"]]["format"] == "typeB" and HAN.search(meta["reference_text"])):
            continue
        roles = [_role(t) for t in _tokens(row["original"])]
        flags = list(_hints(row, set(roles)))
        meta.update(draft_checks=",".join(flags), draft_slots=",".join(roles))
        counts.update(flags)
        (later if flags else first).append((row, meta))
    return first + later, dict(without_hints=len(first), flagged=len(later), flags=dict(counts))


def _role(token):
    # Keep variable names, expressions, attributes and macro arguments local.
    macro = MACRO.fullmatch(token)
    if macro:
        return macro[1].split()[0]
    if TAG.fullmatch(token):
        return re.match(r"<(/?[a-zA-Z]+)", token)[1]
    return "variable" if VARIABLE.fullmatch(token) else "format"


def _answers(path, keys):
    digest = hashfile(path)
    result = {}
    for i, item in enumerate(read_lines(path), 1):
        require(isinstance(item, dict) and set(item) == {"key", "draft"}
                and isinstance(item["key"], str) and isinstance(item["draft"], str),
                "DRAFT_INPUT", f"第 {i} 项只能包含字符串 key 和 draft", 3)
        key = item["key"]
        require(key in keys and key not in result, "DRAFT_INPUT",
                f"第 {i} 项重复或不属本批，请核对选区和原审核表", 3)
        result[key] = item["draft"]
    require(keys and result.keys() == keys, "DRAFT_INPUT", "请按原批次逐条回复，暂不翻译填空字符串", 3)
    require(hashfile(path) == digest, "DRAFT_INPUT", "读取期间译稿发生变化", 3)
    return result, digest


def _edits(old, new):
    """Show small changes in visible wording. Never infer slot placement from a diff."""
    if max(len(old), len(new)) > 512:
        return "长句，请对照全文"
    parts = []
    for op, a, b, c, d in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op != "equal":
            parts.append(f"「{old[a:b]}」→「{new[c:d]}」")
    return " | ".join(parts)


def _owners(text, roles):
    # A possessive in English may refer to the subject itself. Inserting
    # a non-empty pronoun can change whose object the reader imagines.
    parts = re.split(r"(⟦[1-9][0-9]*省?⟧)", text)
    return " | ".join(f"{parts[i*2-2][-7:]}{parts[i*2-1]}{parts[i*2][:7]}"
                      for i, role in enumerate(roles, 1) if role in ("his", "His"))


def _apply(row, meta, text, checks):
    if text == "":
        meta.update(draft_status="deferred")
        return
    hidden = ELIDED.findall(text)
    restored = _restore(row["original"], text, elide=bool(hidden))
    if CONTROL.search(text) or safe_cell(text) != text or not HAN.search(text):
        issue = "text"
    elif restored is None:
        issue = "slots"
    else:
        issue = ",".join((checks.explicit if hidden else checks.check)(row, restored))
    if issue:
        meta.update(draft_status="rejected", draft_issue=issue)
    else:
        # Re-inserting a token and rewriting the existing Chinese are different
        # tasks. This comparison says nothing about where a token belongs.
        old = "".join(meta["reference_text"].split())
        new = "".join(SLOT.sub("", ELIDED.sub("", text)).split())
        roles = meta["draft_slots"].split(",")
        # A possible ambiguity in the reviewed n branch. Neither the source
        # binding nor the actual branch is inferred from proximity.
        shown = (t for i, t in enumerate(_tokens(row["original"]), 1) if str(i) not in hidden)
        if checks.shared and mixed_address(shown):
            meta["draft_checks"] = ",".join(filter(None, (meta.get("draft_checks"), "n_mix")))
        meta.update(draft_status="suggested", suggested_action="elide" if hidden else "slots", suggestion=text,
                    draft_elisions=" | ".join(f"⟦{i}省⟧ {roles[int(i)-1]}" for i in hidden),
                    draft_wording="same" if old == new else "changed",
                    draft_edits="" if old == new else _edits(old, new),
                    draft_owners=_owners(text, roles))


def stage(output, run, batch, answers, stats, checks, dry_run):
    prompts = [dict(text=m["protected_text"], slots=m["draft_slots"].split(","),
                    reference=m["reference_text"]) for _, m in batch]
    # Bind the whole selection, not just each English string. Repeated occurrences
    # may differ in context. Replies can be shuffled but must cover exactly this set.
    batch_id = sha(dumps(["drafts/1", run, stats["source_sha256"], [r["id"] for r, _ in batch], prompts]))
    requests = []
    for (row, meta), prompt in zip(batch, prompts):
        key = "d-" + sha(dumps([batch_id, row["id"]]))[:24]
        requests.append(dict(key=key, **prompt))
        meta.update(draft_key=key, draft_status="pending")
    if answers:
        replies, stats["answers_sha256"] = _answers(answers, {p["key"] for p in requests})
        for row, meta in batch:
            _apply(row, meta, replies[meta["draft_key"]], checks)
        stats["drafts"] = dict(Counter(m["draft_status"] for _, m in batch))
        stats["wording"] = dict(Counter(m["draft_wording"] for _, m in batch if "draft_wording" in m))
        stats["owner_review"] = sum(bool(m.get("draft_owners")) for _, m in batch)
        elided = sum(len(ELIDED.findall(m.get("suggestion", ""))) for _, m in batch)
        if elided:
            stats["elided_slots"] = elided
    if dry_run or not requests:
        return
    data = "".join(dumps(p) + "\n" for p in requests).encode("utf-8")
    path = output / "review" / f"{run[:20]}-drafts-{batch_id[:16]}.jsonl"
    try:
        with path.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        require(path.is_file() and hashfile(path) == sha(data), "DRAFT_EXISTS",
                f"本批请求文件已有改动，已保留。请勿直接把答复写入 {path}", 3)
    stats.update(requests=str(path), requests_sha256=sha(data))
