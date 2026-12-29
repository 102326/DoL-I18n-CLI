"""Read-only, occurrence-level comparison of two analyses of exactly the same inputs."""
from __future__ import annotations

from collections import Counter, defaultdict, namedtuple
from hashlib import sha256
from itertools import chain
import re

from .common import SCHEMA, dumps, read_json, read_lines, require, sha
from .pipeline import checked

FILES = ("summary.json", "rows.jsonl", "refs.jsonl", "ledger.jsonl")
AUTO = {"auto", "retained", "replaced"}
IDENTITY = ("path", "kind", "name", "line", "position", "original", "context")
SOURCE_FIELDS = ("format", "path", "filename", "kind", "name", "key", "pos", "original", "translation")
TARGET_FIELDS = ("translation", "position", "role", "body", "old_anchor")
Target = namedtuple("Target", TARGET_FIELDS + ("links",))
Reference = namedtuple("Reference", "id source fingerprint status destination old_position")


def _archive(folder):
    manifest = read_json(folder/"manifest.json")
    require(isinstance(manifest, dict) and isinstance(manifest.get("run"), str)
            and isinstance(manifest.get("state"), dict), "BAD_MANIFEST", "请指定 runs 下的分析批次目录", 3)
    run = manifest["run"]
    summary = checked(folder, run, required=FILES)
    state = manifest["state"]
    require(state.get("schema") == SCHEMA and isinstance(summary, dict)
            and all(isinstance(state.get(k), dict) for k in ("inputs", "sources", "names")),
            "BAD_MANIFEST", "分析格式不兼容或缺少输入指纹", 3)
    return run, {k: v for k, v in state.items() if k not in ("rules", "rule_sha256", "version")}, summary


def _valid(ok, table):
    require(ok, "RUN_RECORDS", "分析记录重复、格式错误或关联不一致，无法逐条比较", 3, table=table)


def _counts(summary, total, histogram, actual):
    expected = summary.get(histogram)
    require(type(summary.get(total)) is int and summary[total] == sum(actual.values())
            and isinstance(expected, dict) and all(type(v) is int for v in expected.values())
            and dict(actual) == expected, "RUN_COUNTS", "实际记录数或状态分布与摘要不一致", 3,
            field=histogram)


def _digest(text):
    return sha256(text.encode("utf8")).digest()


def _targets(folder, summary):
    # Keep fingerprints, locations and local IDs, never the source bodies or translations.
    targets, counts = {}, Counter()
    for row in read_lines(folder/"rows.jsonl"):
        _valid(isinstance(row, dict) and all(k in row for k in IDENTITY)
               and row.get("id") == sha(dumps([row[k] for k in IDENTITY]))[:24] and row["id"] not in targets
               and row.get("decision") in ("auto", "review") and type(row.get("pos")) is int
               and isinstance(row.get("refs"), list)
               and isinstance(row.get("translation"), str)
               and bool(row["translation"]) == (row["decision"] == "auto"), "rows")
        counts[row["decision"]] += 1
        value = _digest(row["translation"]) if row["translation"] else None
        targets[row["id"]] = Target(value, row["pos"], row.get("lower_name", ""), row.get("body_hash"),
                                    row.get("old_id", ""), tuple(row["refs"]))
    _counts(summary, "targets", "decisions", counts)
    return targets


def _key(item):
    return _digest(dumps([item["source"], item["group"], item["index"]]))


def _source(item):
    return (isinstance(item, dict) and item.get("source") in ("mod", "dictionary")
            and isinstance(item.get("group"), str) and type(item.get("index")) is int
            and item["index"] >= 0 and isinstance(item.get("id"), str)
            and re.fullmatch(r"ref-[1-9][0-9]*", item["id"]))


def _references(folder, summary, targets):
    # ref-N is a local foreign key, not a cross-run identity. Rows can arrive in any order.
    refs = {}
    for item in read_lines(folder/"refs.jsonl"):
        _valid(_source(item) and item["id"] not in refs and all(k in item for k in SOURCE_FIELDS)
               and isinstance(item["translation"], str) and isinstance(item.get("new_id", ""), str), "refs")
        dest = item.get("new_id", "")
        _valid(not dest or dest in targets, "refs")
        target = targets.get(dest)
        _valid(not target or (item["id"] in target.links and target.old_anchor == item.get("old_id", "")),
               "refs")
        if item.get("reason") == "untranslated":
            status = "untranslated"
        elif target and target.translation:
            status = "retained" if target.translation == _digest(item["translation"]) else "replaced"
        else:
            status = "unresolved"
        fingerprint = _digest(dumps([item[k] for k in SOURCE_FIELDS]))
        position = item.get("old_host_pos", item["pos"])
        _valid(position is None or type(position) is int, "refs")
        refs[item["id"]] = (_key(item), Reference(item["id"], item["source"], fingerprint, status, dest, position))
    counts = Counter()
    for entry in read_lines(folder/"ledger.jsonl"):
        _valid(_source(entry) and entry["id"] in refs, "ledger")
        key, ref = refs.pop(entry["id"])
        _valid(key == _key(entry) and entry.get("destination") == ref.destination
               and entry.get("status") == ref.status, "ledger")
        counts[ref.status] += 1
        yield key, ref
    _valid(not refs, "ledger")
    _counts(summary, "reference_count", "history", counts)


class Tally:
    def __init__(self, limit):
        self.limit = limit
        self.counts = Counter(dict(before_auto=0, after_auto=0, gained=0, lost=0,
                                   changed=0, unchanged_auto=0, added=0, removed=0))
        self.transitions = Counter()
        self.changes = Counter()
        self.examples = defaultdict(list)

    def _example(self, key, item):
        if self.limit and len(self.examples[key]) < self.limit:
            self.examples[key].append(item)

    def add(self, before, after, changes, example):
        self.transitions[before+"->"+after] += 1
        left, right = before in AUTO, after in AUTO
        self.counts["before_auto"] += left
        self.counts["after_auto"] += right
        if "absent" in (before, after):
            key = "added" if before == "absent" else "removed"
            self.counts[key] += 1
            self._example(key, example)
        if left != right:
            key = "lost" if left else "gained"
        elif left and changes:
            key = "changed"
            self.changes.update(changes)
            example["changes"] = changes
        elif left:
            self.counts["unchanged_auto"] += 1
            return
        else:
            return
        self.counts[key] += 1
        self._example(key, example)

    def report(self):
        return dict(self.counts, changes=dict(self.changes), transitions=dict(self.transitions),
                    examples=dict(self.examples))


def _changes(left, right):
    if not (left and right and left.translation and right.translation):
        return []
    # Links contain batch-local ref-N values and can be renumbered.
    return [field for field, a, b in zip(TARGET_FIELDS, left, right) if a != b]


def _decision(row):
    return "absent" if row is None else ("auto" if row.translation else "review")


def compare_runs(before, after, limit=10, event=lambda *a, **kw: None):
    require(limit >= 0, "ARGUMENT", "--limit 应为非负整数")
    event("manifests")
    old_id, first, old_summary = _archive(before)
    new_id, second, new_summary = _archive(after)
    require(first == second, "RUN_INPUTS", "两批的输入、版本或样本范围不同，不能据此计算规则影响", 3)
    event("targets")
    old, new = _targets(before, old_summary), _targets(after, new_summary)
    targets, references = Tally(limit), Tally(limit)
    for uid in chain(old, (key for key in new if key not in old)):
        a, b = old.get(uid), new.get(uid)
        targets.add(_decision(a), _decision(b), _changes(a, b), dict(id=uid))
    event("references")
    pending = {}
    for key, ref in _references(before, old_summary, old):
        _valid(key not in pending, "refs")
        pending[key] = ref
    sources = defaultdict(lambda: Tally(0))
    for key, b in _references(after, new_summary, new):
        a = pending.pop(key, None)
        require(a and a.fingerprint == b.fingerprint, "RUN_REFERENCES",
                "旧记录的来源、位置或内容不同，无法逐条比较", 3)
        changes = _changes(old.get(a.destination), new.get(b.destination))
        if a.destination != b.destination:
            changes.append("destination")
        if a.old_position != b.old_position:
            changes.append("old_position")
        example = dict(before_id=a.id, after_id=b.id, before_destination=a.destination,
                       after_destination=b.destination)
        references.add(a.status, b.status, changes, example)
        sources[a.source].add(a.status, b.status, changes, {})
    require(not pending, "RUN_REFERENCES", "新批次缺少部分旧记录，无法逐条比较", 3)
    return dict(before=old_id, after=new_id, sampled="sample" in first, targets=targets.report(),
                references=dict(references.report(), total=new_summary["reference_count"],
                                by_source={k: v.report() for k, v in sources.items()}))


def describe(result):
    scope = "局部样本" if result["sampled"] else "相同输入"
    lines = [f'{scope}  {result["before"][:20]} → {result["after"][:20]}']
    for label, key in (("旧记录", "references"), ("目标行", "targets")):
        cell = result[key]
        lines.append(f'{label}  自动 {cell["before_auto"]} → {cell["after_auto"]}  '
                     f'新增自动 {cell["gained"]}  退出自动 {cell["lost"]}  仍自动但有变化 {cell["changed"]}')
        if cell["changes"]:
            lines.append("  变化项（可重叠）  "+dumps(cell["changes"]))
        if cell["added"] or cell["removed"]:
            lines.append(f'  新出现 {cell["added"]}  不再出现 {cell["removed"]}')
    lines.append("仅比较分析时的自动决定。加 --json 查看转移统计和定位 ID。")
    return "\n".join(lines)
