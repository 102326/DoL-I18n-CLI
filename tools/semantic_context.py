"""V0.4, read-only local evidence for the frozen V0.3 worksheet."""
from collections import Counter
from difflib import SequenceMatcher
from html import escape
from pathlib import Path
import re
import sys

from semantic import (V0, V1, PINS, MACRO, candidates, compiled, dumps, ensure, hashfile,
                      lines, locate_line, read_json, trace)
from semantic_check import index
from semantic_review import FILES, RUN, review
from semantic_scope import view
from dol_i18n.link_migration import active_macros

SHEET = "72a43426d7906a79a5f609b011a0637cc5e7865499c70e33d7bd31ed32614e66"
VAR = re.compile(r"(?<![\w$])(?:[$_][a-zA-Z]\w*|C\.npc)(?:\.\w+)*")
ACTOR = re.compile(r"(?:person\d*|personselect|npc|clearsinglenpc|setnpc|switchperson)", re.I)
PRONOUN = re.compile(r"(?:he|his|him|hers|she|her|persons)", re.I)
LABELS = {"condition": "核对进入条件", "state_signal": "核对前置变量与参数",
          "actor_signal": "核对人物线索", "widget_changed": "追查新旧调用者"}


def marker_change(f, t):
    a, b = [[m[0] for m in MACRO.finditer(text)] for text in (f, t)]
    if a == b:
        return "相同" if a else "无内联宏"
    lost, added = Counter(a)-Counter(b), Counter(b)-Counter(a)
    if not lost and not added:
        return "顺序变化"
    return "缺少 " + str(list(lost.elements())) + " / 新增 " + str(list(added.elements()))


def hunks(a, b):
    return [(l, a[l:h], r, b[r:k]) for op, l, h, r, k in
            SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != "equal"]


def signals(before, after):
    # Lexical evidence only. A call in a different branch may never execute.
    def tokens(src):
        return [m[0] for m in active_macros(src)]
    def select(seq, matcher):
        return [s for s in seq if matcher.fullmatch(s[2:-2].strip().split()[0])]
    a, b = tokens(before), tokens(after)
    def changes(x, y):
        return [[u, v] for _, u, _, v in hunks(x, y)]
    def writes(ts):
        return [s for s in ts if re.match(r"<<\s*(?:set|unset|run|remember|forget)\b", s, re.I)]
    return dict(actors=changes(select(a, ACTOR), select(b, ACTOR)),
                pronouns=changes(select(a, PRONOUN), select(b, PRONOUN)),
                variables=changes(VAR.findall(before), VAR.findall(after)),
                operations=changes(writes(a), writes(b)))


def evidence(m, hosts):
    name, f = m["name"], m["source"]
    sides = []
    for host in hosts:
        hit = locate_line(candidates(host, name), f)
        ensure(not isinstance(hit, str), "no unique occurrence")
        widget, pos, body, i = hit
        ensure(host.passages[name][pos:pos+len(f)] == f, "binding")
        frame = view(body, i, i+len(f))
        sides.append(dict(widget=widget, body=body, i=i, line=body.count("\n", 0, i)+1,
                          start=host.passages[name].count("\n", 0, pos-i)+1,
                          guards=frame[1] if frame else None,
                          safe=bool(frame and not frame[0])))
    a, b = sides
    prior, current = [s["body"][:s["i"]] for s in sides]
    changes = hunks(prior.splitlines(True), current.splitlines(True))
    same_tail = a["body"][a["i"]:] == b["body"][b["i"]:]
    local = all(s["safe"] for s in sides)
    marker = marker_change(f, m["translation"])
    single = len(changes) == 1 and max(len(changes[0][1]), len(changes[0][3])) == 1
    # A compact local diff is not evidence that the caller or character stayed the same.
    if marker not in ("相同", "无内联宏") or trace(f) != trace(m["translation"]):
        level = "标记异常"
    elif a["widget"] != b["widget"]:
        level = "查调用者"
    elif not local:
        level = "查源码"
    elif single and same_tail:
        level = "单行定位"
    else:
        level = "展开差异"
    card = dict(level=level, marker=marker, local=local, prefix_changes=len(changes),
                same_tail=same_tail, **signals(prior, current))
    if single and same_tail:
        card["single"] = changes[0]
    for s in sides:
        s.pop("i")
    bodies = tuple(s.pop("body") for s in sides)
    return dict(card, old=a, new=b), bodies


def fmt(changes):
    return "\n".join((" ".join(x) or "∅")+" → "+(" ".join(y) or "∅")
                     for x, y in changes) or "未检出序列变化"


def explain(card):
    hints = []
    if not card["local"]:
        hints.append("分支证据不完整，需看源码")
    elif card["old"]["guards"] != card["new"]["guards"]:
        hints.append("进入条件链有变，核对同一句话现在对谁说、何时出现")
    else:
        hints.append("局部外层条件链一致，仍需核对前置操作")
    if card["old"]["widget"] != card["new"]["widget"]:
        hints.append("Widget 改名或迁移，查调用位置与实参")
    if card["actors"]:
        hints.append("前方人物调用序列变化，核对实际选人分支")
    elif card["reason"] == "actor_signal":
        hints.append("原人物提示未定位到所列选人调用变化，查属性和代词")
    if card["pronouns"]:
        hints.append("前方指代调用有变化，查初见状态及归属")
    if card["operations"]:
        hints.append("前方赋值或执行语句有变化，核对读写次序")
    elif card["variables"]:
        hints.append("变量字面变化，不能推断发生写入")
    if not card["same_tail"]:
        hints.append("后文也有变化")
    return "。".join(hints)+"。"


def render(cards, groups, messages):
    yield """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>V0.4 敏感文案核对</title><style>
body{margin:auto;max-width:1050px;padding:24px;background:#f1f5f8;color:#173245;font:16px/1.6 system-ui}
section,article{background:white;padding:18px;margin:16px auto;border-radius:10px;overflow-wrap:anywhere}
summary,a{color:#065a84;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:8px}
.old{background:#ffefea}.new{background:#e2f6ed}small{color:#435568}h2{font-size:18px}
</style><h1>敏感文案核对 · 12.13 → 13.8</h1>
<p>只读。按编号查 V0.3 review.csv 的 message 列。行号从编译后 Passage 首行算起。
旧版在左或上方。∅ 表示该侧无对应项。所有判断只覆盖当前 Widget 或 Passage。
人物调用只查 person、person 加数字、personselect、npc、clearsinglenpc、setnpc、switchperson。前方调用可能位于其他分支，变量按字面提取，含字符串和注释。未检出变化不保证角色或状态相同。
分支可疑时请回源。不要在这里签批。</p>"""
    for level, n in Counter(c["level"] for c in cards).items():
        yield f'<a href="#{level}">{level} · {n}</a>　'
    for level in dict.fromkeys(c["level"] for c in cards):
        yield f'<h2 id="{level}">{level}</h2>'
        for c in cards:
            if c["level"] != level:
                continue
            m = messages[c["message"]]
            yield f'<article id="m{c["message"]}"><b>{escape(m["name"])} · {LABELS[c["reason"]]}</b>'
            yield f'　<a href="#d{c["group"]}">差异组 {c["group"]}</a>　<small>{c["message"]}</small>'
            yield f'<p>{escape(explain(c))}</p>'
            yield f'<p>{escape(m["source"])}<br>{escape(m["translation"])}</p>'
            yield f'<small>工作表第 {c["record"]} 条 / 新源码 {escape(c["path"])} L{c["source_line"]}</small><br>'
            yield f'<b>句内宏</b>　{escape(c["marker"])}　前方 {c["prefix_changes"]} 处变更'
            if not c["local"]:
                yield '　<b>条件解析不可靠，回源确认</b>'
            for side in ("old", "new"):
                s = c[side]
                path = " / ".join(" ".join(g) for g in s["guards"] or [])
                label = path or ("无外层条件" if s["guards"] == [] and s["safe"] else "未知")
                title = ("旧 " if side == "old" else "新 ")+(s["widget"] or "Passage")+" L"+str(s["start"]+s["line"]-1)
                yield f'<pre class="{side}">{escape(title)}　{escape(label)}</pre>'
            if c["marker"] == "相同":
                yield f'<small>　{escape(" ".join(t[0] for t in MACRO.finditer(m["source"])))}</small>'
            if "single" in c:
                i, a, j, b = c["single"]
                yield f'<b>前方唯一改动</b><pre class="old">旧 L{c["old"]["start"]+i}　{escape("".join(a) or "∅")}</pre>'
                yield f'<pre class="new">新 L{c["new"]["start"]+j}　{escape("".join(b) or "∅")}</pre>'
            for key, title in [("actors","人物调用"),("pronouns","代词调用"),
                               ("variables","变量字面"),("operations","赋值与执行")]:
                if c[key]:
                    yield f'<details><summary>{title} · {len(c[key])} 处</summary><pre>{escape(fmt(c[key]))}</pre></details>'
                else:
                    yield f'<small>{title}未见差异　</small>'
            yield '</article>'
    for (name, x, y), number in groups.items():
        yield f'<section id="d{number}"><b>差异组 {number} · {escape(name)}</b>　'
        members = [c for c in cards if c["group"] == number]
        for c in members:
            yield f'<a href="#m{c["message"]}">返回 {c["message"][:8]}</a>　'
        for i, a, j, b in hunks(x.splitlines(True), y.splitlines(True)):
            for side, start, chunk in [("old", i, a), ("new", j, b)]:
                line = members[0][side]["start"]+start
                yield f'<pre class="{side}">L{line}　{escape("".join(chunk) or "∅")}</pre>'
        yield '</section>'
    yield "</html>"


def build(pair, frozen, sheet, out):
    ensure(hashfile(sheet) == SHEET, "use unedited V0.3 worksheet")
    for name, digest in FILES.items():
        ensure(hashfile(frozen/name) == digest, name)
    cfg = read_json(pair)
    hosts = []
    for key, version in [("old_host", V0), ("new_host", V1)]:
        path = pair.parent/cfg[key]
        ensure(hashfile(path) == PINS[version], version)
        hosts.append(compiled(path))
    messages = index(frozen/"catalog.jsonl")
    cards, groups = [], {}
    for record, row in enumerate(review.decisions(sheet), 1):
        if row["queue"] != "sensitive":
            continue
        uid = row["message"]
        m = messages[uid]
        ensure(row["run"] == RUN and not row["action"] and not row["translation"], "review drift")
        c, bodies = evidence(m, hosts)
        group = (m["name"], *bodies)
        cards.append(dict(c, record=record, path=row["path"], source_line=int(row["line"]),
                          message=uid, id=row["id"], reason=row["reason"],
                          group=groups.setdefault(group, len(groups)+1)))
    ensure(len(cards) == len({c["id"] for c in cards}) == 120, "panel")
    out.mkdir()
    lines(out/"context.jsonl", cards)
    (out/"index.html").write_text("\n".join(render(cards, groups, messages)), encoding="utf8")
    print(len(groups), Counter((c["level"], c["reason"]) for c in cards))
    print({k:sum(bool(c[k]) for c in cards) for k in ("actors","pronouns","operations","variables","local")})


if __name__ == "__main__":
    build(*(Path(p) for p in sys.argv[1:]))
