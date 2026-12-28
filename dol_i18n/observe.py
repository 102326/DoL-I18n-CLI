"""Join a browser observation to an exact local package. No network, DOM or user data access."""
from __future__ import annotations

import re
from collections import Counter
from .common import read_json, require


def capture_pair(directory, package):
    """Use two unambiguous downloads only. Never guess based on file modification times."""
    require(package["probe"], "NOT_PROBE", "--captures 需要诊断版 ZIP", 4)
    require(directory.is_dir(), "CAPTURE_DIR", f"未找到导出目录: {directory}")
    prefix = "dol-i18n-" + package["dictionary_sha256"][:12] + "-"
    candidates = []
    for path in directory.glob(prefix + "*.json"):
        match = re.fullmatch(r"(\d+)-(miss|hit|unknown)\.json", path.name[len(prefix):])
        if match and not path.is_symlink() and path.is_file():
            candidates.append((int(match[1]), path))
    require(len(candidates) == 2, "CAPTURE_COUNT",
            f"该目录找到 {len(candidates)} 份本词典的观测文件，需要恰好两份。"
            "请确认下载已完成，有多组时用 --pair 明确指定文件", 4, prefix=prefix)
    return [path for _, path in sorted(candidates)]


def observe(path, package, targets):
    obj = read_json(path)
    require(isinstance(obj, dict) and obj.get("schema") == "dol-i18n/probe-2"
            and isinstance(obj.get("game", ""), str)
            and obj.get("gameSource", "") in ("", "Version", "StartConfig.version", "Version+StartConfig.version")
            and isinstance(obj.get("targets"), list)
            and isinstance(obj.get("order"), list)
            and all(isinstance(m, dict) and isinstance(m.get("name"), str) for m in obj["order"])
            and all(isinstance(t, dict) and isinstance(t.get("target"), str) for t in obj["targets"]),
            "PROBE_SCHEMA", "诊断 JSON 格式或版本不符。请用当前 CLI 重新准备诊断包并导出观测", 4)
    require(package["probe"], "NOT_PROBE", "--runtime 需要对应的诊断版 ZIP", 4)
    errors = []
    if obj.get("dependencies") is not True:
        errors.append("dependency_failed" if obj.get("dependencies") is False else "dependency_unverified")
    if not isinstance(obj.get("loader"), str) or not obj["loader"]:
        errors.append("loader_unavailable")
    if not isinstance(obj.get("source"), str) or not obj["source"]:
        errors.append("source_unavailable")
    if obj.get("phase") != "replaced" or obj.get("runs") != 1:
        errors.append("not_replaced")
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
    return dict(passed=not errors and not details, cache=obj.get("cache", "unknown"),
                phase=obj.get("phase", ""), expected_game=package["game_dep"],
                loader=obj.get("loader", ""), source=obj.get("source", ""),
                dependencies=obj.get("dependencies"),
                started_at=obj.get("startedAt"), captured_at=obj.get("capturedAt"),
                protocol=obj.get("protocol","unknown"),
                game=obj.get("game", ""), game_source=obj.get("gameSource", ""),
                selection=obj["order"], errors=errors,
                probe_errors=obj.get("errors"), entries=dict(counts), differences=details)


def series(observations, check_cache):
    first = observations[0]
    modes = [e["cache"] for e in observations]
    same = all(e["selection"] == first["selection"] and e["game"] == first["game"]
               and e.get("game_source") == first.get("game_source")
               and e.get("protocol") == first.get("protocol")
               and e.get("loader") == first.get("loader") and e.get("source") == first.get("source")
               for e in observations)
    if check_cache:
        require(all(e["game"] for e in observations), "GAME_UNOBSERVED",
                "没有读到游戏版本，请在两次游戏启动完成后分别导出诊断", 4)
        require(same, "MOD_ORDER_CHANGED", "两次加载的游戏版本、版本来源、加载器、协议、选包来源或 Mod 顺序不同", 4)
        require(modes[0] == "miss" and modes[1] == "hit", "CACHE_SEQUENCE",
                "未观察到冷启动 miss 后紧接热启动 hit", 4, cache=modes)
        times = [(e.get("started_at"),e.get("captured_at")) for e in observations]
        require(all(type(a) is int and type(b) is int and a <= b for a,b in times)
                and all(b <= c and a < c for (a,b),(c,d) in zip(times,times[1:])),
                "CACHE_TIMING", "采集时间缺失或顺序异常，建议每次启动后先导出再刷新", 4)
    return dict(passed=True, cache=modes, same_environment=same, entries=first["entries"],
                observations=observations)
