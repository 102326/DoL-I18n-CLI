"""Join a browser observation to an exact local package. No network, DOM or user data access."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from .common import Problem, dumps, parse, require, sha, write_json


def capture_pair(directory, package):
    """Use two unambiguous downloads only. Never guess based on file modification times."""
    require(package["probe"], "NOT_PROBE", "--captures 需要诊断版 ZIP", 4)
    require(directory.is_dir(), "CAPTURE_DIR", f"未找到导出目录: {directory}")
    prefix = "dol-i18n-" + package["dictionary_sha256"][:12] + "-"
    candidates = []
    for path in directory.glob(prefix + "*.json"):
        match = re.fullmatch(r"([0-9]+)-(miss|hit|unknown)(?: \([0-9]+\))?\.json", path.name[len(prefix):])
        if match and not path.is_symlink() and path.is_file():
            candidates.append((int(match[1]), path))
    require(len(candidates) == 2, "CAPTURE_COUNT",
            f"该目录找到 {len(candidates)} 份本词典的观测文件，需要恰好两份。"
            "请确认下载已完成，有多组时用 --pair 明确指定文件", 4, prefix=prefix)
    require(candidates[0][0] != candidates[1][0], "CAPTURE_NAME",
            "两次采集的文件名时间相同，请检查下载文件并用 --pair 指定顺序", 4)
    return [path for _, path in sorted(candidates)]


def observe(path, package, targets, *, check_name=False):
    raw = path.read_bytes()
    obj = parse(raw, str(path))
    require(isinstance(obj, dict) and obj.get("schema") == "dol-i18n/probe-2"
            and isinstance(obj.get("game", ""), str)
            and obj.get("gameSource", "") in ("", "Version", "StartConfig.version", "Version+StartConfig.version")
            and bool(obj.get("game")) == bool(obj.get("gameSource"))
            and obj.get("cache") in ("miss", "hit", "unknown")
            and isinstance(obj.get("protocol"), str) and obj["protocol"].strip()
            and all(type(obj.get(k)) is int for k in ("startedAt", "capturedAt", "runs", "calls"))
            and 0 < obj["startedAt"] <= obj["capturedAt"] and obj["runs"] >= 0
            and ("groups" not in obj or type(obj["groups"]) is int and obj["groups"] >= 0)
            and isinstance(obj.get("errors"), list) and all(isinstance(s, str) for s in obj["errors"])
            and isinstance(obj.get("targets"), list)
            and isinstance(obj.get("order"), list)
            and all(isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip()
                    and isinstance(m.get("version"), str) for m in obj["order"])
            and all(isinstance(t, dict) and isinstance(t.get("target"), str)
                    and type(t.get("count")) is int and t["count"] > 0 for t in obj["targets"]),
            "PROBE_SCHEMA", "诊断 JSON 格式或版本不符。请用当前 CLI 重新准备诊断包并导出观测", 4)
    require(package["probe"], "NOT_PROBE", "--runtime 需要对应的诊断版 ZIP", 4)
    if check_name:
        prefix = package["dictionary_sha256"][:12]
        require(path.name == f"dol-i18n-{prefix}-{obj['capturedAt']}-{obj['cache']}.json",
                "CAPTURE_NAME", "下载文件名与观测时间或缓存状态不符，请核实后用 --pair 指定两份观测", 4)
    errors = []
    if obj.get("dependencies") is not True:
        errors.append("dependency_failed" if obj.get("dependencies") is False else "dependency_unverified")
    if not isinstance(obj.get("loader"), str) or not obj["loader"].strip():
        errors.append("loader_unavailable")
    if not isinstance(obj.get("source"), str) or not obj["source"].strip():
        errors.append("source_unavailable")
    if obj.get("phase") != "replaced" or obj.get("runs") != 1:
        errors.append("not_replaced")
    if obj["calls"] < len(obj["targets"]):
        errors.append("call_count")
    if obj.get("errors") != []:
        errors.append("probe_error")
    if obj.get("dictionary") != package["dictionary_sha256"]:
        errors.append("dictionary_tag")
    if obj.get("version") != package["mod_version"]:
        errors.append("version")
    if obj.get("game") and "="+obj["game"] != package["game_dep"]:
        errors.append("game_version")
    selected = [m.get("version") for m in obj["order"] if m.get("name") == "ModI18N"]
    if selected != [package["mod_version"]]:
        errors.append("mod_selection")
    actual = {t["target"]: t for t in obj["targets"]}
    if len(actual) != len(obj["targets"]):
        errors.append("duplicate_runtime_target")
    if set(actual)-set(targets) or (obj.get("phase") == "replaced" and obj.get("groups") != len(targets)):
        errors.append("unexpected_group")
    details = []
    counts = Counter()
    for k, expected in targets.items():
        observed = actual.get(k)
        if not observed:
            reason = "unobserved"
        elif observed.get("count") != expected["count"] or observed.get("signature") != expected["signature"]:
            reason = "dictionary_drift"
        elif observed.get("before") != expected.get("before"):
            reason = "host_drift"
        elif observed.get("after") != expected.get("after"):
            reason = "unchanged" if observed.get("before") == observed.get("after") else "output_mismatch"
        else:
            reason = "exact"
        counts[reason] += expected["count"]
        if reason != "exact":
            details.append(dict(name=expected["name"], kind=expected["kind"], reason=reason,
                                count=expected["count"]))
    return dict(passed=not errors and not details, cache=obj["cache"], sha256=sha(raw),
                phase=obj.get("phase", ""), expected_game=package["game_dep"],
                loader=obj.get("loader", ""), source=obj.get("source", ""),
                dependencies=obj.get("dependencies"),
                started_at=obj.get("startedAt"), captured_at=obj.get("capturedAt"),
                protocol=obj.get("protocol","unknown"),
                game=obj.get("game", ""), game_source=obj.get("gameSource", ""),
                selection=[dict(name=m["name"], version=m["version"]) for m in obj["order"]], errors=errors,
                probe_errors=obj.get("errors"), entries=dict(counts), differences=details)


def changed_fields(observations):
    fields = ("selection", "game", "game_source", "protocol", "loader", "source")
    return [k for k in fields if any(e.get(k) != observations[0].get(k) for e in observations[1:])]


def series(observations, check_cache):
    first = observations[0]
    modes = [e["cache"] for e in observations]
    changed = changed_fields(observations)
    if check_cache:
        require(all(e["game"] for e in observations), "GAME_UNOBSERVED",
                "没有读到游戏版本，请在两次游戏启动完成后分别导出诊断", 4)
        require(not changed, "MOD_ORDER_CHANGED", "两次加载的环境不一致，请核对变化字段", 4, changed=changed)
        require(modes[0] == "miss" and modes[1] == "hit", "CACHE_SEQUENCE",
                "未观察到冷启动 miss 后紧接热启动 hit", 4, cache=modes)
        times = [(e.get("started_at"),e.get("captured_at")) for e in observations]
        require(all(type(a) is int and type(b) is int and a <= b for a,b in times)
                and all(b <= c and a < c for (a,b),(c,d) in zip(times,times[1:])),
                "CACHE_TIMING", "采集时间缺失或顺序异常，建议每次启动后先导出再刷新", 4)
    return dict(passed=True, cache=modes, same_environment=not changed, changed=changed,
                checked_cache=check_cache, entries=first["entries"],
                observations=observations)


def _joint_record(folder, result, observations, error):
    """Record the pair verdict separately from the individual replacement checks."""
    package = result["package"]
    captures = []
    for item in observations:
        summary = {k: item[k] for k in ("sha256", "passed", "cache", "started_at", "captured_at", "entries")}
        captures.append(dict(summary, record=Path(item["record"]).name))
    changed = changed_fields(observations)
    record = dict(schema="dol-i18n/pair-1", run=result["run"], probe_sha256=package["sha256"],
                  ordinary_sha256=result.get("ordinary", {}).get("sha256"),
                  dictionary_sha256=package["dictionary_sha256"], mod_version=package["mod_version"],
                  captures=captures, cache=[c["cache"] for c in captures],
                  checked_cache=all(c["passed"] for c in captures),
                  target_count=package["target_count"], expected_entries=package["entries"],
                  same_environment=not changed, changed=changed, passed=error is None,
                  failure=error.code if error else None,
                  manual=dict(interaction="unverified", rollback="unverified"))
    if not error:
        record["entries"] = observations[0]["entries"]
    dest = folder/("pair-"+sha(dumps(record))[:32]+".json")
    write_json(dest, record)
    return str(dest)


def verify_observations(args, output, result, targets):
    package = result["package"]
    folder = output/"observations"/result["run"][:20]
    if args.check_cache:
        require(args.runtime and len(args.runtime) == 2, "CACHE_INPUT",
                "缓存核对需要恰好两份观测，可用 --pair cold.json hot.json")
    # Parse both before writing. Missing or malformed files do not constitute a pair.
    observations = [observe(p, package, targets, check_name=bool(args.captures)) for p in args.runtime]
    if not args.dry_run:
        for evidence in observations:
            dest = folder/(package["sha256"][:12]+"-"+evidence["sha256"][:24]+".json")
            write_json(dest, dict(package=package, observation=evidence))
            evidence["record"] = str(dest)
    try:
        for path, evidence in zip(args.runtime, observations):
            require(evidence["passed"], "RUNTIME_MISMATCH", "运行时证据未通过，检查差异清单", 4,
                    source=str(path), observation=evidence.get("record"), errors=evidence["errors"],
                    phase=evidence["phase"], game=evidence["game"], expected_game=package["game_dep"],
                    game_source=evidence["game_source"], loader=evidence["loader"],
                    selected_from=evidence["source"], probe_errors=evidence["probe_errors"],
                    entries=evidence["entries"], differences=evidence["differences"][:10])
        if len(observations) == 1:
            return observations[0]
        runtime = series(observations, args.check_cache)
    except Problem as error:
        if args.check_cache and not args.dry_run:
            error.details["record"] = _joint_record(folder, result, observations, error)
        raise
    if args.check_cache and not args.dry_run:
        runtime["record"] = _joint_record(folder, result, observations, None)
    return runtime
