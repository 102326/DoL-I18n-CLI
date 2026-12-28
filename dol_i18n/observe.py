"""Join a browser observation to an exact local package. No network, DOM or user data access."""
from __future__ import annotations

from collections import Counter
from .common import read_json, require


def observe(path, package, targets):
    obj = read_json(path)
    require(isinstance(obj, dict) and obj.get("schema") == "dol-i18n/probe-1"
            and isinstance(obj.get("targets"), list)
            and isinstance(obj.get("order"), list)
            and all(isinstance(m, dict) and isinstance(m.get("name"), str) for m in obj["order"])
            and all(isinstance(t, dict) and isinstance(t.get("target"), str) for t in obj["targets"]),
            "PROBE_SCHEMA", "诊断 JSON 格式不符", 4)
    require(package["probe"], "NOT_PROBE", "--runtime 需要对应的诊断版 ZIP", 4)
    errors = []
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
    if set(actual)-set(targets) or obj.get("groups") != len(targets):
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
                game=obj.get("game", ""), selection=obj["order"], errors=errors,
                probe_errors=obj.get("errors"), entries=dict(counts), differences=details)
