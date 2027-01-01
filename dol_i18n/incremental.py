"""Build an unapproved companion without modifying the strict review ledger."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

from .common import (OUTPUT, STORY, dumps, hashfile, read_json, read_lines, require,
                     safe_cell, sha, write_csv, write_json, write_lines)
from .dictionary import game_dep, inspect_mod
from .guard_migration import actor_trace, guarded_payload
from .intro_migration import INTRO, variants
from .macros import MACRO
from .migration import groups, locate, propose, render
from .pack import copy_zip, make_boot, verify_shell
from .pipeline import snapshot
from .sources import compiled

PIN = ("44618ba0eb1dbd2ad53d753c9f79538680f154c128dc1b925a5bbc28c2e81637",
       "9ecc02d91e481054bed564a4fe1975dd5c2e38edc051e9fac350ae5bebe282a5",
       "6abc7dfd1ae02610349f80a204c2c2f08d6e2de230f7ceec395dd90773501899",
       "87ae27d3857c75e0f399e1eaeaa1bd9e48230c1dd5e003926b61fa8dddc4909a")


def introductions(text):
    # Literal markup inside a quoted macro argument isn't a direct invocation.
    return sum(m[1] == "He" for m in MACRO.finditer(text))


def fixed(base, shadow, strict, before, after, extra):
    value, _, _ = guarded_payload(base, shadow, strict, before, after, mode="order")
    kept, fallback = [], set()
    for item in value["typeB"][STORY]:
        f, t = item["f"], item["t"]
        k = ("passage", item["pN"], item["pos"], f)
        if k in extra and introductions(f) > introductions(t):
            text, _, slices = variants(f, t)
            if text is None:
                continue
            if any(part[1].startswith(INTRO) for part in slices):
                fallback.add(k)
            item = dict(item, t=text)
        kept.append(item)
    value["typeB"][STORY] = kept
    require(sha(dumps(value)) == "db0349774f0072016e374c58f51c8a9fb2189e6870e1d4635b54f66a17faba5b",
            "INCREMENTAL_DRIFT", "固定试验词典未能精确重放", 4)
    return value, fallback


def portable(strict, shadow, candidates, chosen):
    # No partial replay of a changed target and no assumption that a new
    # version shares the old widgets, JS providers or clothing field layout.
    blocked = set()
    for item in shadow["typeB"][STORY]:
        f, t = item["f"], item["t"]
        k = ("passage", item["pN"], item["pos"], f)
        if k not in chosen:
            continue
        if (actor_trace(f) != actor_trace(t) or
                any(word in f+t for word in ("cn_name", "pattern_options", "_text_output")) or
                set(candidates[k]["flags"]) - {"macro", "delimiter", "call_sequence"}):
            blocked.add(item["pN"])
    rows = [r for r in shadow["typeB"][STORY] if r["pN"] not in blocked]
    rows.extend(r for r in strict["typeB"][STORY] if r["pN"] in blocked)
    rows.sort(key=lambda r: (r["pN"], r["fileName"], r["pos"]))
    return {**strict, "typeB": {**strict["typeB"], STORY: rows}}, set()


def queue(rows, actual, fallback, candidates, counts, refs, ledger):
    for r in rows:
        if r["decision"] != "review":
            continue
        k = r["kind"], r["name"], r["pos"], r["original"]
        if k in actual:
            task = "initial_en" if k in fallback else "check_trial"
        elif k in candidates:
            task = "held"
        elif "possible_nontext" in r["issues"] or r["origin"] == "audit":
            task = "check_scope"
        elif r["candidates"]:
            task = "review_old"
        else:
            task = "needs_text"
        counts[task] += 1
        yield [safe_cell(str(v)) for v in (
            task, r["id"], r["path"], r["line"], r["name"], r["pos"], r["state"],
            "|".join(r["issues"]), "|".join(candidates.get(k, {}).get("flags", [])),
            r["original"], actual[k][0] if k in actual else "")]

    for ref, record in zip(refs, ledger):
        require(ref["id"] == record["id"], "QUEUE_DRIFT", "旧词条顺序不一致", 4)
        if record["status"] == "unresolved" and not record["destination"]:
            counts["legacy_unmapped"] += 1
            yield [safe_cell(str(v)) for v in (
                "legacy_unmapped", ref["id"], ref["path"] or ref["filename"], "", ref["name"],
                ref["pos"], "", ref.get("reason", ""), "", ref["original"], "")]


def deliver(cfg, result, data):
    run, build = result["run"], result["build"]
    strict_file = Path(build["artifacts"][0]["path"])
    require(hashfile(strict_file) == build["artifacts"][0]["sha256"], "STRICT_CHANGED", "严格包已变化")
    strict = inspect_mod(strict_file)[1]
    boot, base = inspect_mod(cfg.mod)
    before, after = compiled(cfg.old_host), compiled(cfg.new_host)
    old = locate(base, before, legacy=True)
    baseline = locate(strict, after, legacy=False)
    ledger = list(read_lines(strict_file.parent/"ledger.jsonl"))
    require(len(ledger) == len(data["refs"]), "QUEUE_DRIFT", "旧账本数量不一致", 4)
    shadow, candidates, chosen = propose(data["rows"], data["refs"], data["units"], ledger,
                                           base, before, after, old, baseline)
    pins = tuple(hashfile(p) for p in (cfg.old_host, cfg.new_host, cfg.mod)) + (sha(dumps(shadow)),)
    food = {}
    descriptions = {}
    feats = {}
    omissions = {}
    mixed, choices, links = {}, {}, {}
    local, prefixes, displays, actors, visible = {}, {}, {}, {}, {}
    if pins == PIN:
        profile = "fixed-intro"
        value, fallback = fixed(base, shadow, strict, before, after, chosen)
    else:
        profile = "portable"
        value, fallback = portable(strict, shadow, candidates, chosen)
        from .widget_migration import additions
        state = read_json(Path(result["folder"])/"manifest.json")["state"]
        version = result["sources"]["old"]["version"]
        if version and game_dep(boot) == "=" + version:
            additions_by_key = additions(cfg, state, data, ledger, read_lines(Path(result["folder"])/"old.jsonl"),
                              before, after, old, baseline)
            from .actor_migration import actor_rows
            actors = actor_rows(pins[:3], before, after, old, data, ledger, baseline.keys() | additions_by_key.keys())
            from .widget_display import recover
            visible = recover(pins[:3], before, after, old, data, ledger,
                              baseline.keys() | additions_by_key.keys() | actors.keys() | chosen)
            rows = value["typeB"][STORY]
            from .link_migration import recover as link_rows
            links = link_rows(pins[:3], before, after, old, data, ledger,
                              baseline.keys() | additions_by_key.keys() | actors.keys() | chosen | visible.keys())
            from .choice_migration import recover as choice_rows
            choices = choice_rows(pins[:3], before, after, old, data, ledger,
                                  baseline.keys() | additions_by_key.keys() | actors.keys() | chosen
                                  | visible.keys() | links.keys())
            from .mixed_migration import recover as mixed_rows
            # Whole-target proposals blocked by portable() are not installed.
            # Only the separately proved hidden-call path can revisit those rows.
            installed = {("passage", r["pN"], r["pos"], r["f"]) for r in rows}
            mixed = mixed_rows(pins[:3], before, after, old, data, ledger,
                               installed | additions_by_key.keys() | actors.keys()
                               | visible.keys() | links.keys() | choices.keys(),
                               omissions=omissions, reserved=chosen)
            for k, (item, proof) in omissions.items():
                rows.append(item)
                candidates[k] = {"flags": ["elided_"+proof["mode"]]}
            for k, (item, proof) in mixed.items():
                rows.append(item)
                candidates[k] = {"flags": ["mixed_"+proof["mode"]]}
            for k, (item, _) in choices.items():
                rows.append(item)
                candidates[k] = {"flags": ["fixed_choice"]}
            for k, (item, _) in links.items():
                rows.append(item)
                candidates[k] = {"flags": ["fixed_link"]}
            for k, (item, _) in visible.items():
                rows.append(item)
                candidates[k] = {"flags": ["widget_display"]}
            for k, (item, _) in actors.items():
                rows.append(item)
                candidates[k] = {"flags": ["fixed_actor"]}
            rows.extend(item for item, _ in additions_by_key.values())
            rows.sort(key=lambda r: (r["pN"], r["fileName"], r["pos"]))
            for k, entry in additions_by_key.items():
                if "display_sha256" in entry[1]:
                    bucket, flag = displays, "first_display"
                elif "prefix_end" in entry[1]:
                    bucket, flag = prefixes, "stable_prefix"
                else:
                    bucket, flag = local, "unchanged_widget"
                bucket[k] = entry
                candidates[k] = {"flags": [flag]}
            from .feat_migration import recover as feat_rows
            feats = feat_rows(pins[:3], before, after, old, data, ledger, baseline, hints=True)
            from .clothing_description import recover as clothing_rows
            descriptions = clothing_rows(pins[:3], before, after, old, data, ledger, baseline)
            from .food_names import recover as food_rows
            food = food_rows(pins[:3], before, after, old, data, ledger, baseline)
            if feats or descriptions or food:
                # portable() shares the strict script list until the first JS addition.
                scripts = list(value["typeB"][OUTPUT])
                for k, (item, proof) in feats.items():
                    scripts.append(item)
                    candidates[k] = {"flags": ["feat_"+proof["field"]]}
                for k, (item, _) in descriptions.items():
                    scripts.append(item)
                    candidates[k] = {"flags": ["clothing_description"]}
                for k, (item, proof) in food.items():
                    scripts.append(item)
                    candidates[k] = {"flags": ["food_"+proof["field"]]}
                value["typeB"][OUTPUT] = sorted(scripts, key=lambda r: (r["fileName"], r["pos"]))
    actual = locate(value, after, legacy=False)
    require(all(k in actual and actual[k][0] == v[0] for k, v in baseline.items()),
            "STRICT_DRIFT", "兼容结果改变了严格版译文", 4)
    affected = {key[:2] for key in visible}
    mixed_targets = {key[:2] for key in mixed}
    omission_targets = {key[:2] for key in omissions}
    grouped = groups(actual)
    if omissions:
        from .omission_migration import TEXT_SHA, normalized
        widgets = render(after.passages["Widgets Text"], grouped.get(("passage", "Widgets Text"), []))
        require(sha(widgets) == TEXT_SHA, "OMISSION_WIDGET", "人物宏定义不匹配", 4)
    for target, entries in grouped.items():
        body = after.lookup(*target)[0]
        result_body = render(body, entries)
        if target in omission_targets:
            from .mixed_migration import trace
            prior = render(body, [e for e in entries if (*target, e[0], e[1]) not in omissions])
            require(trace(normalized(result_body)) == trace(normalized(prior)),
                    "OMISSION_CONTROL", "省略迁移改变了执行标记", 4)
        if target in mixed_targets:
            from .mixed_migration import trace
            prior = render(body, [e for e in entries if (*target, e[0], e[1]) not in mixed])
            require(trace(prior) == trace(result_body), "MIXED_CONTROL", "正文迁移改变了执行标记", 4)
        if target in affected:
            from .widget_display import control_trace
            prior_entries = [e for e in entries if (*target, e[0], e[1]) not in visible]
            require(control_trace(render(body, prior_entries)) == control_trace(result_body),
                    "WIDGET_CONTROL", "显示迁移改变了执行标记", 4)
    raw = dumps(value).encode("utf8")
    digest = sha(raw)
    game = result["sources"]["new"]["version"]
    version = f"v{game}-UNREVIEWED-compat-{digest[:12]}"
    stem = "incremental-m1b-" if prefixes else ("incremental-m1-" if local else "incremental-v2-")
    if any(proof["mode"] == "outside_link" for _, proof in visible.values()):
        stem = "incremental-m1r-"
    elif food:
        stem = "incremental-m1p-"
    elif descriptions:
        stem = "incremental-m1o-"
    elif feats:
        stem = "incremental-m1n-"
    elif omissions:
        stem = "incremental-m1l-"
    elif mixed:
        stem = "incremental-m1k-"
    elif choices:
        stem = "incremental-m1i-"
    elif links:
        stem = "incremental-m1h-"
    elif visible:
        stem = "incremental-m1f-"
    elif actors:
        stem = "incremental-m1e-"
    elif displays:
        stem = "incremental-m1d-"
    dest = strict_file.parent / (stem + digest[:16])
    name = "ModI18N-UNREVIEWED-compat.mod.zip"
    counts = Counter()
    with TemporaryDirectory(dir=str(strict_file.parent)) as tmp:
        stage = Path(tmp)/"result"
        stage.mkdir()
        package = stage/name
        copy_zip(cfg.mod, package, {"i18n.json": raw, "boot.json": dumps(make_boot(boot, game, version)).encode()})
        verify_shell(cfg.mod, package)
        with zipfile.ZipFile(package) as z:
            require(z.read("i18n.json") == raw, "ROUND_TRIP", "兼容包词典回读不一致", 4)
        write_csv(stage/"remaining.csv", ["task","id","path","line","name","pos","state",
                  "issues","flags","original","trial_text"], queue(data["rows"], actual, fallback, candidates, counts, data["refs"], ledger))
        require(sum(counts.values()) - counts["legacy_unmapped"] == build["stats"]["pending"] and
                counts["check_trial"] + counts["initial_en"] == len(actual)-len(baseline),
                "QUEUE_DRIFT", "兼容增量与待审清单不一致", 4)
        meta = dict(run=run, policy=profile, approved=False, strict=hashfile(strict_file),
                    baseline=len(baseline), entries=len(actual), added=len(actual)-len(baseline),
                    dictionary_sha256=digest, sha256=hashfile(package), counts=dict(counts),
                    queue_sha256=hashfile(stage/"remaining.csv"), unexplained=build["stats"]["unexplained"])
        if local:
            write_lines(stage/"widgets.jsonl", (proof for _, proof in local.values()))
            meta.update(widget_entries=len(local), widgets_sha256=hashfile(stage/"widgets.jsonl"))
        if prefixes:
            write_lines(stage/"prefixes.jsonl", (proof for _, proof in prefixes.values()))
            meta.update(prefix_entries=len(prefixes), prefixes_sha256=hashfile(stage/"prefixes.jsonl"))
        if displays:
            write_lines(stage/"displays.jsonl", (proof for _, proof in displays.values()))
            meta.update(display_entries=len(displays), displays_sha256=hashfile(stage/"displays.jsonl"))
        if actors:
            write_lines(stage/"actors.jsonl", (proof for _, proof in actors.values()))
            meta.update(actor_entries=len(actors), actors_sha256=hashfile(stage/"actors.jsonl"))
        if visible:
            write_lines(stage/"visible.jsonl", (proof for _, proof in visible.values()))
            meta.update(visible_entries=len(visible), visible_sha256=hashfile(stage/"visible.jsonl"))
        if links:
            write_lines(stage/"links.jsonl", (proof for _, proof in links.values()))
            meta.update(link_entries=len(links), links_sha256=hashfile(stage/"links.jsonl"))
        if choices:
            write_lines(stage/"choices.jsonl", (proof for _, proof in choices.values()))
            meta.update(choice_entries=len(choices), choices_sha256=hashfile(stage/"choices.jsonl"))
        if food:
            write_lines(stage/"food.jsonl", (proof for _, proof in food.values()))
            meta.update(food_entries=len(food), food_sha256=hashfile(stage/"food.jsonl"))
        if descriptions:
            write_lines(stage/"descriptions.jsonl", (proof for _, proof in descriptions.values()))
            meta.update(description_entries=len(descriptions), descriptions_sha256=hashfile(stage/"descriptions.jsonl"))
        if feats:
            write_lines(stage/"feats.jsonl", (proof for _, proof in feats.values()))
            meta.update(feat_entries=len(feats), feats_sha256=hashfile(stage/"feats.jsonl"))
        if omissions:
            write_lines(stage/"omissions.jsonl", (proof for _, proof in omissions.values()))
            meta.update(omission_entries=len(omissions), omissions_sha256=hashfile(stage/"omissions.jsonl"))
        if mixed:
            write_lines(stage/"mixed.jsonl", (proof for _, proof in mixed.values()))
            meta.update(mixed_entries=len(mixed), mixed_sha256=hashfile(stage/"mixed.jsonl"))
        write_json(stage/"summary.json", meta)
        require(snapshot(cfg)[0] == run and hashfile(strict_file) == build["artifacts"][0]["sha256"],
                "INPUT_CHANGED", "输入或严格包已变化", 3)
        if dest.exists():
            require(read_json(dest/"summary.json") == meta and hashfile(dest/name) == meta["sha256"]
                    and hashfile(dest/"remaining.csv") == meta["queue_sha256"]
                    and (not food or hashfile(dest/"food.jsonl") == meta["food_sha256"])
                    and (not descriptions or hashfile(dest/"descriptions.jsonl") == meta["descriptions_sha256"])
                    and (not feats or hashfile(dest/"feats.jsonl") == meta["feats_sha256"])
                    and (not omissions or hashfile(dest/"omissions.jsonl") == meta["omissions_sha256"])
                    and (not mixed or hashfile(dest/"mixed.jsonl") == meta["mixed_sha256"])
                    and (not choices or hashfile(dest/"choices.jsonl") == meta["choices_sha256"])
                    and (not links or hashfile(dest/"links.jsonl") == meta["links_sha256"])
                    and (not local or hashfile(dest/"widgets.jsonl") == meta["widgets_sha256"])
                    and (not visible or hashfile(dest/"visible.jsonl") == meta["visible_sha256"])
                    and (not actors or hashfile(dest/"actors.jsonl") == meta["actors_sha256"])
                    and (not displays or hashfile(dest/"displays.jsonl") == meta["displays_sha256"])
                    and (not prefixes or hashfile(dest/"prefixes.jsonl") == meta["prefixes_sha256"]),
                    "INCREMENTAL_CHANGED", "已有双包交付已变动，保留现场", 4)
        else:
            stage.rename(dest)
    if food:
        meta["food"] = str(dest/"food.jsonl")
    if descriptions:
        meta["descriptions"] = str(dest/"descriptions.jsonl")
    if feats:
        meta["feats"] = str(dest/"feats.jsonl")
    if omissions:
        meta["omissions"] = str(dest/"omissions.jsonl")
    if mixed:
        meta["mixed"] = str(dest/"mixed.jsonl")
    if choices:
        meta["choices"] = str(dest/"choices.jsonl")
    if links:
        meta["links"] = str(dest/"links.jsonl")
    if visible:
        meta["visible"] = str(dest/"visible.jsonl")
    if actors:
        meta["actors"] = str(dest/"actors.jsonl")
    if displays:
        meta["displays"] = str(dest/"displays.jsonl")
    if local:
        meta["widgets"] = str(dest/"widgets.jsonl")
    if prefixes:
        meta["prefixes"] = str(dest/"prefixes.jsonl")
    return dict(meta, package=str(dest/name), queue=str(dest/"remaining.csv"))
