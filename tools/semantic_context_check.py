"""Re-read the saved panel against both hosts and the original review sheet."""
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import sys

from semantic import V0, V1, compiled, PINS, ensure, hashfile, read_json, read_lines
from semantic_context import SHEET, marker_change
from semantic_check import index
from dol_i18n.review import decisions
from dol_i18n.link_migration import active_macros
from dol_i18n.widget_index import definitions


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.targets = set()

    def handle_starttag(self, tag, attrs):
        ensure(tag not in ("script", "iframe", "img", "object", "form"), "active markup")
        for k, v in attrs:
            ensure(not k.startswith("on"), "handler")
            if k == "id":
                ensure(v not in self.ids, "duplicate anchor")
                self.ids.add(v)
            if k == "href":
                ensure(v.startswith("#"), "external link")
                self.targets.add(v[1:])


def frames(text):
    stack = []
    for m in active_macros(text):
        name = m[1].strip().split()[0]
        if name in ("if", "switch"):
            stack.append([m[0]])
        elif name in ("else", "elseif", "default", "case"):
            stack[-1].append(m[0])
        elif name in ("/if", "/switch"):
            stack.pop()
    return stack


def verify(pair, frozen, sheet, folder):
    ensure(hashfile(sheet) == SHEET, "changed sheet")
    rows = list(decisions(sheet))
    panel = list(read_lines(folder/"context.jsonl"))
    ensure(len(panel) == 120 and {c["id"] for c in panel} ==
           {r["id"] for r in rows if r["queue"] == "sensitive"}, "panel")
    messages, audit = index(frozen/"catalog.jsonl"), index(frozen/"audit.jsonl")
    checks = Counter()
    for uid, m in messages.items():
        group = audit[uid]["cohort"]
        if group.startswith("lost_") or group in ("stable", "mixed", "moved"):
            status = marker_change(m["source"], m["translation"])
            is_loss = group.startswith("lost_")
            ensure(is_loss == status.startswith("缺少"), "marker classification")
            if not is_loss:
                ensure(status in ("相同", "无内联宏"), "spurious alert")
            checks["loss" if is_loss else "preserved"] += 1
    page = Page()
    page.feed((folder/"index.html").read_text(encoding="utf8"))
    page.close()
    ensure(page.targets <= page.ids, "broken link")
    cfg = read_json(pair)
    for version, side in [(V0, "old"), (V1, "new")]:
        path = pair.parent/cfg[side+"_host"]
        ensure(hashfile(path) == PINS[version], "host")
        host = compiled(path)
        for c in panel:
            m, r, s = messages[c["message"]], rows[c["record"]-1], c[side]
            ensure(r["message"] == c["message"] and r["id"] == c["id"]
                   and "m"+c["message"] in page.targets and "d"+str(c["group"]) in page.targets,
                   "wrong target")
            f, passage = m["source"], host.passages[m["name"]]
            body = definitions(passage)[0][s["widget"]][2] if s["widget"] else passage
            ensure(body.count(f) == 1, "target occurrence")
            prefix = body[:body.index(f)]
            ensure(f in passage.split("\n")[s["start"]+s["line"]-2], "line")
            if c["local"]:
                ensure(frames(prefix) == s["guards"], "outer path")
                checks["frames"] += 1
            if c["level"] == "单行定位":
                if side == "old":
                    c["before"] = body
                else:
                    i, a, j, b = c["single"]
                    old = c["before"].splitlines(True)
                    ensure(i == j and old[i:i+len(a)] == a and
                           "".join(old[:i]+b+old[i+len(a):]) == body, "incomplete single change")
                    checks["single"] += 1
            if side == "new" and r["before_context"] == r["after_context"]:
                checks["identical previews"] += 1
    print(checks)


if __name__ == "__main__":
    verify(*(Path(v) for v in sys.argv[1:]))
