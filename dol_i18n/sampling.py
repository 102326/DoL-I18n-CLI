"""Explicit two-sided scopes. No recursive discovery or unselected source reads."""
from __future__ import annotations

import stat
import zipfile
from pathlib import PurePosixPath

from .common import hashfile, members, require, safe_name, sha
from .sources import SUFFIXES, detect_version


def scope(value):
    """Canonical paths are relative to game/, never a glob or an absolute path."""
    require(isinstance(value, dict) and set(value) == {"old", "new"}, "SAMPLE_SCOPE",
            "sample 需分别列出 old 和 new 文件，或用 --file 指定共用相对路径")
    result = {}
    for side, paths in value.items():
        require(isinstance(paths, list) and paths, "SAMPLE_SCOPE",
                f"{side} 至少要选择一个源文件。用 --file 或 --{side}-file 指定")
        names = []
        for item in paths:
            require(isinstance(item, str) and item.lower().endswith(SUFFIXES)
                    and not set('*?"<>|').intersection(item), "SAMPLE_PATH",
                    "请逐个指定相对 game/ 的源文件，不能使用通配符")
            name = safe_name(item.replace("\\", "/"))
            require(not PurePosixPath(name).is_absolute() and all(
                part.partition(".")[0].upper() not in _DEVICES for part in name.split("/")),
                "SAMPLE_PATH", f"不能使用系统设备名称: {name}")
            names.append(name)
        require(len(set(n.casefold() for n in names)) == len(names), "DUPLICATE_PATH",
                f"{side} 样本路径重复或大小写冲突")
        result[side] = sorted(names)
    return result


_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{stem}{n}" for stem in ("COM", "LPT") for n in range(1, 10)}


def _path(root, name):
    path = root
    for part in name.split("/"):
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        require(not stat.S_ISLNK(info.st_mode) and
                not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "LINK_INPUT", f"样本路径不能包含链接或目录联接: {name}")
    return path if path.is_file() else None


def selected_files(root, paths):
    """Bind the chosen members, including their paths, without hashing an entire ZIP."""
    if root.is_dir():
        prefix = "game/" if root.name.lower() != "game" and (root/"game").is_dir() else ""
        files = {}
        for name in paths:
            path = _path(root, prefix+name)
            require(path, "SAMPLE_MISSING", f"未找到 {name}，请提供相对 game/ 的路径")
            files[prefix+name] = hashfile(path)
        for name in {"version", prefix+"version"}:
            path = _path(root, name)
            if path:
                files[name] = hashfile(path)
        return prefix, files
    if root.is_file() and root.suffix.lower() == ".zip":
        with zipfile.ZipFile(root) as z:
            entries = members(z)
            # Accept root/game, a wrapped game/, or an archive of game/ itself.
            roots = set()
            for member in entries:
                parts = member.split("/")
                if "game" in parts[:-1] and member.lower().endswith(SUFFIXES):
                    roots.add("/".join(parts[:parts.index("game")+1]) + "/")
            if not roots:
                # Never silently strip an arbitrary subdirectory such as a/ from a/menu.js.
                roots = {""}
                roots.update(n[:-7] for n in entries if n.endswith("/version") and n.count("/") == 1)
            prefixes = {p for p in roots if all(p+n in entries for n in paths)}
            require(len(prefixes) == 1, "SAMPLE_ROOT",
                    "在 ZIP 内无法唯一定位所选文件，请检查 game/ 相对路径或改用目录")
            prefix = next(iter(prefixes))
            versions = {"version", prefix+"version"}
            if prefix == "game/" or prefix.endswith("/game/"):
                versions.add(prefix[:-5]+"version")
            selected = {prefix+n for n in paths} | (versions & entries.keys())
            return prefix, {name: sha(z.read(name)) for name in sorted(selected)}
    require(root.is_file() and paths == [root.name], "SAMPLE_MISSING",
            "单文件输入必须与所选文件名相同，子目录请使用源码根目录")
    return "", {root.name: hashfile(root)}


def source_snapshot(root, version, paths):
    prefix, files = selected_files(root, paths)
    info = detect_version(root, version, files, selected=(prefix, paths))
    return files, info


def dictionary_snapshot(root, paths):
    """Match per-file exports by path. An explicit single file is a monolithic input."""
    from .dictionary import source_path
    suffixes = (".csv", ".json", ".jsonl")
    listing = {}
    if root.is_dir():
        # Look up possible exports directly. Do not walk a tree looking for matches.
        for path in paths:
            base = path[:-5] if path.endswith(".twee") else path
            for folder in ("", "game/", "utf8/", "json/", "csv/", "utf8/game/"):
                for stem in sorted({base, path}):
                    for suffix in suffixes:
                        name = folder + stem + suffix
                        candidate = _path(root, name)
                        if candidate and source_path(name) == path:
                            listing[name] = hashfile(candidate)
    elif root.suffix.lower() == ".zip":
        with zipfile.ZipFile(root) as z:
            entries = members(z)
            if "boot.json" in entries:
                return {"$file": hashfile(root)}
            selected = set(paths)
            for name in entries:
                if name.lower().endswith(suffixes) and source_path(name) in selected:
                    listing[name] = sha(z.read(name))
    else:
        return {"$file": hashfile(root)}
    require(listing, "SAMPLE_DICTIONARY",
            f"找不到与旧版选样路径对应的词典或快照，请指定相对目录根或单份文件: {root}")
    return listing


def relevant(ref, paths, targets):
    if ref["path"]:
        return ref["path"] in paths
    units = targets.get((ref["kind"], ref["name"]), ())
    if not units or not ref["filename"]:
        return bool(units)
    filename = ref["filename"].replace("\\", "/").removeprefix("./").removeprefix("game/")
    if "/" in filename:
        return any(u.path == filename for u in units)
    return any(PurePosixPath(u.path).name == filename for u in units)


def limit_inheritance(rows, old_host, new_host, warnings):
    """Never infer a global TypeB key from one local occurrence."""
    unnamed = {w["name"] for w in warnings if w["code"] == "HOST_SCRIPT_BASENAME"}
    for row in rows:
        if row["kind"] == "js" and row["name"] in unnamed:
            row["issues"].append("sample_script_path_unverified")
        if not new_host:
            row["issues"].append("sample_target_unverified")
        if not old_host and row["refs"]:
            row["issues"].append("sample_old_unverified")
        if row["issues"]:
            row.update(decision="review", translation="", issues=sorted(set(row["issues"])))
