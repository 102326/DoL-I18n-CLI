"""Experimental TypeB guards. No approval or changes to normal builds."""
import json
import re

from dol_i18n.macros import MACRO
from dol_i18n.pronouns import _PRESERVED


def actor_trace(text):
    """Ordered calls with arguments and their control boundaries."""
    tokens = [m[1].strip() for m in MACRO.finditer(text) if m[1].strip()]
    actors = _PRESERVED | {"personselect"}
    if not any(t.split()[0] in actors for t in tokens):
        return []
    boundaries = {"if","elseif","else","/if","for","/for","case","default","switch",
                  "/switch","set","run","unset","include","silently","/silently","capture","/capture"}
    return [t for t in tokens if t.split()[0] in actors | boundaries]


def upper_offset(old, new):
    """Only the reviewed shop change may shift offsets in the upper script."""
    before = '\t\t\tshop: ["clothing", "adult"],'
    after = '\t\t\tshop: ["baitShop"],'
    a, b = old.splitlines(True), new.splitlines(True)
    if len(a) != len(b):
        raise ValueError("upper shape")
    diff = [i for i, (x,y) in enumerate(zip(a,b)) if x != y]
    if len(diff) != 1 or a[diff[0]].rstrip('\r\n') != before or b[diff[0]].rstrip('\r\n') != after:
        raise ValueError("unreviewed upper change")
    i = diff[0]
    cut = len(''.join(a[:i]).encode('utf-16-le')) // 2
    def offset(pos):
        if cut <= pos < cut + len(a[i]):
            raise ValueError("inside shop")
        return pos if pos < cut else pos + len(b[i]) - len(a[i])
    return offset


def pattern_field(source, fragment, translated):
    """Rebuild only additive data. Bind labels to ordered English keys."""
    if not source.startswith(fragment) or not fragment.startswith('pattern_options:'):
        raise ValueError("pattern position")
    keys = json.loads(re.sub(r',\s*]$', ']', re.match(r'pattern_options:\s*(\[[^\]]*\])',source)[1]))
    labels = json.loads(re.search(r'pattern_options_cn_name:\s*(\[[^\]]*\])',translated)[1])
    if (not keys or len(keys) != len(labels) or
            not all(isinstance(v,str) and v.strip() for v in labels + keys) or
            len(set(keys)) != len(keys) or len(set(labels)) != len(labels) or
            any(v in ('random','随机','__proto__') or v.isdecimal() for v in labels)):
        return None
    return ('pattern_options_cn_keys:' + json.dumps(keys,ensure_ascii=False) +
            ',pattern_options_cn_name:' + json.dumps(labels,ensure_ascii=False) + ',' + fragment)


def valid(x):
    keys, labels, actual = [x+'.pattern_options'+suffix for suffix in ('_cn_keys','_cn_name','')]
    return (f'(Array.isArray({actual}) && Array.isArray({keys}) && Array.isArray({labels})'
            f' && {actual}.length === {keys}.length && {actual}.length === {labels}.length'
            f' && {actual}.every((v,i) => v === {keys}[i])'
            f' && new Set({labels}).size === {labels}.length'
            f' && {labels}.every(v => typeof v === "string" && v.trim() && !["random","随机","__proto__"].includes(v) && !/^[0-9]+$/.test(v)))')


def mapping(x):
    return (valid(x) + f' ? Object.fromEntries({x}.pattern_options_cn_name.map((cn,i) => [cn,{x}.pattern_options[i]]))'
            f' : {x}.pattern_options')


def consumer(name, pos, f, t):
    if name == 'Widgets Outfits':
        if pos == 53058 and f.startswith('<<set $_pattern_options to '):
            return f + '<<set _item_pattern_options_CN to ' + mapping('$_item') + '>>'
        if pos == 37412 and 'formatList($_clothingStrings.names,' in f:
            return f.replace('names,','names.map(n => setup.clothes["all"].find(item => item.name === n)?.cn_name_cap || n),')
    if name == 'Clothing Shop v2 Widgets':
        if pos == 25682 and f == '<<listbox "$patternaction" autoselect>>':
            return '<<set _pattern_options to ' + mapping('_temp_choice') + '>>' + f
        if pos == 3993 and 'x.cn_name_cap.includes' in t:
            return t.replace('x.cn_name_cap.includes','(x.cn_name_cap || x.name).includes').replace(
                'x.pattern_options_cn_name and',valid('x')+' and')
        if pos == 40678 and '_temp_choice?.pattern_options_cn_name[' in t:
            return t.replace('_temp_choice?.pattern_options_cn_name[',valid('_temp_choice')+' && _temp_choice.pattern_options_cn_name[')
    return t

def order_conflict(original, translated):
    """Diagnostic only. Detect reorder and selector hazards, not all omissions."""
    from dol_i18n.pronouns import _ACTORS, _OPTIONAL

    a, b = actor_trace(original), actor_trace(translated)
    if a == b:
        return False
    if any(t.split()[0] in _ACTORS | {"personselect"} for t in a + b):
        if [t for t in a if t not in _OPTIONAL] != [t for t in b if t not in _OPTIONAL]:
            return True

    def calls(tokens):
        return [t for t in tokens if t.split()[0] in _PRESERVED | {"personselect"}]

    left, right = calls(a), calls(b)
    if [t for t in left if t.startswith("person")] != [t for t in right if t.startswith("person")]:
        return True
    common = set(left) & set(right)
    shorter, longer = sorted(([t for t in row if t in common] for row in (left, right)), key=len)
    remaining = iter(longer)
    return not all(t in remaining for t in shorter)


def guarded_payload(old_payload, trial, strict, old_host, new_host, *, mode="guard"):
    """Replay the pinned .11 -> .13 experiment in memory, never sign off a row."""
    from .migration import ensure, groups, locate, render
    from dol_i18n.common import sha, dumps

    ensure(mode in ("guard", "order"), "unknown experimental mode")
    ensure(sha(dumps(trial)) == "87ae27d3857c75e0f399e1eaeaa1bd9e48230c1dd5e003926b61fa8dddc4909a",
           "wrong migration batch")
    upper = "clothing-upper.js"
    offset = upper_offset(old_host.lookup("js", upper)[0], new_host.lookup("js", upper)[0])
    js, story = "TypeBOutputText", "TypeBInputStoryScript"
    fields = []
    for (kind, name, pos, f), (t, group, i) in locate(old_payload, old_host, legacy=True).items():
        if (kind, name) != ("js", upper):
            continue
        if "cn_name_cap" in t:
            label = json.loads(t.split("cn_name_cap:")[1].strip().rstrip(","))
            ensure(f.startswith("name_cap:") and isinstance(label, str) and label.strip(), "name field")
            t = f + "cn_name_cap:" + json.dumps(label, ensure_ascii=False) + ","
        elif "pattern_options_cn_name" not in t:
            continue
        fields.append(dict(old_payload["typeB"][group][i], t=t, pos=offset(pos)))
    ensure(len(fields) == 257 and sum("cn_name_cap" in r["t"] for r in fields) == 238, "upper fields")
    scripts, passages, dropped, held, changed = [], [], [], [], []
    for row in trial["typeB"][js] + fields:
        if "pattern_options_cn_name" in row["t"]:
            body = new_host.lookup("js", row["fileName"])[0]
            tail = body.encode("utf-16-le")[2 * row["pos"]:].decode("utf-16-le")
            t = pattern_field(tail, row["f"], row["t"])
            if t is None:
                dropped.append((row["fileName"], row["pos"]))
                continue
            row = dict(row, t=t)
        scripts.append(row)
    baseline = locate(strict, new_host, legacy=False)
    for row in trial["typeB"][story]:
        name, pos, f, t = (row[k] for k in ("pN", "pos", "f", "t"))
        if ("passage", name, pos, f) not in baseline:
            conflict = order_conflict(f, t) if mode == "order" else actor_trace(f) != actor_trace(t)
            if conflict:
                held.append((name, pos))
                continue
        replacement = consumer(name, pos, f, t)
        if replacement != t:
            changed.append((name, pos))
        passages.append(dict(row, t=replacement))
    ensure(len(changed) == 5, "incomplete clothing consumers")
    scripts.sort(key=lambda r: (r["fileName"], r["pos"]))
    result = {"typeB": {js: scripts, story: passages}}
    checked = locate(result, new_host, legacy=False)
    ensure(all(k in checked and checked[k][0] == v[0] for k, v in baseline.items()), "strict drift")
    for key, entries in groups(checked).items():
        render(new_host.lookup(*key)[0], entries)
    return result, held, dropped
