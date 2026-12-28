"""Input adapters. A ParaTranz row key is only meaningful within its source file."""
from __future__ import annotations

import csv
import io
import zipfile
from collections import Counter
from pathlib import PurePosixPath

from .common import (STORY, OUTPUT, Problem, decode, members, parse, require, safe_name)
from .sources import read_files

ARCHIVES = {"移除文件", "失效词条", "更新日志"}
COLS = ("key", "original", "translation")


def clean_file(s):
    require(isinstance(s, str), "DICT_PATH", "filepath 字段应是字符串")
    return safe_name(s.replace("\\", "/").removeprefix("./").removeprefix("game/")) if s else ""


def source_path(name):
    path = PurePosixPath(name)
    parts = path.parts
    for anchor in ("game", "utf8", "json", "csv"):
        if anchor in parts[:-1]:
            parts = parts[parts.index(anchor)+1:]
            break
    path = PurePosixPath(*parts).with_suffix("")
    return str(path) if path.suffix.lower() in (".js", ".css", ".twee", ".tw") else str(path)+".twee"


def typeb(payload):
    require(isinstance(payload, dict) and isinstance(payload.get("typeB"), dict),
            "TYPEB_REQUIRED", "缺少 typeB 字典，暂不支持其他格式")
    tb = payload["typeB"]
    for group in (STORY, OUTPUT):
        require(isinstance(tb.get(group), list), "TYPEB_ARRAY", f"{group} 必须是数组")
        for i, r in enumerate(tb[group]):
            require(isinstance(r, dict) and isinstance(r.get("f"), str) and
                    isinstance(r.get("t"), str) and type(r.get("pos")) is int and r["pos"] >= 0,
                    "TYPEB_ROW", f"{group}[{i}] 的 f/t/pos 字段无效")
            if group == STORY:
                require(isinstance(r.get("pN"), str) and r["pN"],
                        "TYPEB_PASSAGE", f"{group}[{i}] 缺少 pN")
            if "fileName" in r:
                require(isinstance(r["fileName"], str), "TYPEB_FILE", f"{group}[{i}] 的 fileName 无效")
    return tb


def inspect_mod(path, dictionary=True):
    with zipfile.ZipFile(path) as z:
        files = members(z)
        require("boot.json" in files and "i18n.json" in files,
                "MOD_ROOT", "需要根目录包含 boot.json 和 i18n.json 的明文 ModI18N ZIP")
        boot = parse(z.read("boot.json"), "boot.json")
        require(isinstance(boot, dict) and boot.get("name") == "ModI18N"
                and isinstance(boot.get("version"), str) and boot["version"],
                "MOD_NAME", "仅支持名称为 ModI18N 且包含 version 的包")
        for key in ("styleFileList", "scriptFileList", "tweeFileList", "imgFileList",
                    "scriptFileList_inject_early", "scriptFileList_earlyload",
                    "scriptFileList_preload", "additionFile", "additionBinaryFile", "replacePatchList"):
            entries = boot.get(key, [] if key not in ("styleFileList", "scriptFileList",
                                                     "tweeFileList", "imgFileList") else None)
            require(isinstance(entries, list) and all(isinstance(f, str) for f in entries),
                    "BOOT_LIST", f"boot.json 的 {key} 需为文件名数组")
            for f in entries:
                require(f in files, "MISSING_MEMBER", f"boot.json 声明了不存在的成员: {f}")
        require("i18n.json" in boot.get("additionFile", []) + boot.get("additionBinaryFile", []),
                "MOD_DICTIONARY", "boot.json 未声明 i18n.json")
        deps = boot.get("dependenceInfo", [])
        require(isinstance(deps, list) and all(isinstance(d, dict) and
                isinstance(d.get("modName"), str) and isinstance(d.get("version"), str)
                for d in deps), "BOOT_DEP", "dependenceInfo 格式无效")
        require(sum(d["modName"] == "GameVersion" for d in deps) <= 1,
                "BOOT_DEP", "GameVersion 声明重复")
        payload = parse(z.read("i18n.json"), "i18n.json") if dictionary else None
        if dictionary:
            typeb(payload)
        return boot, payload


def game_dep(boot):
    return next((d["version"] for d in boot.get("dependenceInfo", [])
                 if d["modName"] == "GameVersion"), "")


def from_mod(payload, source="mod"):
    tb = typeb(payload)
    for group in (STORY, OUTPUT):
        for n, item in enumerate(tb[group]):
            kind = ("passage" if group == STORY else "js" if item.get("js") is True
                    else "css" if item.get("css") is True else "unsupported")
            if group == OUTPUT and item.get("js") and item.get("css"):
                kind = "unsupported"
            file = item.get("fileName", "")
            yield dict(source=source, index=n, group=group, key="", path="", filename=file,
                       name=item["pN"] if group == STORY else file, kind=kind,
                       pos=item["pos"], original=item["f"], translation=item["t"],
                       raw=item, format="typeB")


def csvrows(data, where):
    for i, row in enumerate(csv.reader(io.StringIO(decode(data), newline=""), strict=True), 1):
        if not row or not any(row):
            continue
        if i == 1 and [c.strip().lower() for c in row[:2]] == ["key", "original"]:
            continue
        require(len(row) in (2, 3), "CSV_COLUMNS", f"{where}:{i} 需 key,original[,translation]")
        yield dict(zip(COLS, row))


def dictionaries(path, listing, source):
    # A full mod and a standalone i18n.json are valid dictionary inputs as well.
    if path.suffix.lower() == ".zip" and path.is_file():
        with zipfile.ZipFile(path) as z:
            listing_names = set(members(z))
        if "boot.json" in listing_names:
            require(source != "snapshot", "SNAPSHOT_FORMAT", "snapshot 需要带键 JSON 树")
            _, payload = inspect_mod(path)
            yield from from_mod(payload, source)
            return
    seen = 0
    # ParaTranz exports may contain several encodings of the same tree.
    names = list(listing)
    if path.is_file() and path.suffix.lower() == ".zip" and "$file" in listing:
        names = listing_names
    csv_tree = any("utf8" in PurePosixPath(f).parts[:-1] and f.lower().endswith(".csv") for f in names)
    for name, data in read_files(path, (".json", ".csv", ".jsonl"), listing):
        parts = PurePosixPath(name).parts
        if csv_tree and "utf8" not in parts[:-1]:
            continue
        if (set(parts) & ARCHIVES or any(p.startswith(".") for p in parts)
                or parts[-1] in ("version", "merge_manifest.json", "manifest.json")):
            continue
        if name.lower().endswith(".csv"):
            rows = csvrows(data, name)
        elif name.lower().endswith(".jsonl"):
            rows = (parse(line, name) for line in decode(data).splitlines() if line.strip())
        else:
            obj = parse(data, name)
            if isinstance(obj, dict) and "typeB" in obj:
                require(source != "snapshot", "SNAPSHOT_FORMAT", "snapshot 需带 key 和 filepath 的提取 JSON")
                for r in from_mod(obj, source):
                    seen += 1
                    yield r
                continue
            require(isinstance(obj, list), "DICTIONARY_FORMAT", f"{name} 需为词条数组或 typeB")
            rows = obj
        for n, row in enumerate(rows, 1):
            require(isinstance(row, dict) and isinstance(row.get("key"), str)
                    and isinstance(row.get("original"), str)
                    and isinstance(row.get("translation", ""), str),
                    "DICTIONARY_ROW", f"{name}:{n} 需包含字符串 key, original 和可选 translation")
            filename = clean_file(row.get("filepath") or row.get("path") or source_path(name))
            key = row["key"].strip()
            require(key and row["original"].strip(), "EMPTY_KEY", f"{name}:{n} 键和原文不能为空")
            kind = "js" if filename.endswith(".js") else "css" if filename.endswith(".css") else "passage"
            passage = row.get("passage") or row.get("name") or ""
            pos = row.get("position", row.get("pos"))
            require(isinstance(passage, str) and (pos is None or type(pos) is int and pos >= 0),
                    "SNAPSHOT_FORMAT", f"{name}:{n} passage/pos 无效")
            if source == "snapshot":
                require(pos is not None and (passage or kind != "passage"),
                        "SNAPSHOT_FORMAT", f"{name}:{n} 缺上下文或位置")
            seen += 1
            yield dict(source=source, index=n, group=name, key=key, path=filename,
                       filename=PurePosixPath(filename).name, kind=kind,
                       name=passage if kind == "passage" else PurePosixPath(filename).name,
                       pos=pos, original=row["original"], translation=row.get("translation", ""),
                       format="rows")
    require(seen, "EMPTY_DICTIONARY", f"没有找到词条: {path}")


def read_references(cfg, files, payload, include=None):
    def selected(items):
        return [r for r in items if include is None or include(r)]
    refs = selected(from_mod(payload)) if payload is not None else []
    if cfg.dictionary:
        rows = selected(dictionaries(cfg.dictionary, files["dictionary"], "dictionary"))
        seen = Counter((r["path"], r["key"]) for r in rows if r["format"] == "rows")
        dup = next((k for k, v in seen.items() if v > 1), None)
        require(dup is None, "DUPLICATE_KEY", f"词典文件内存在重复键: {dup}")
        if cfg.snapshot:
            snapshot = {}
            for ctx in dictionaries(cfg.snapshot, files["snapshot"], "snapshot"):
                if cfg.sample and ctx["path"] not in cfg.sample["old"]:
                    continue
                pair = ctx["path"], ctx["key"]
                require(pair not in snapshot, "DUPLICATE_KEY", f"快照重复键: {pair}")
                snapshot[pair] = ctx
            for row in rows:
                pair = row["path"], row["key"]
                ctx = snapshot.get(pair)
                require(ctx and ctx["original"] == row["original"],
                        "SNAPSHOT_JOIN", f"快照缺键或原文不一致: {pair}")
                require((not row["name"] or row["name"] == ctx["name"]) and
                        (row["pos"] is None or row["pos"] == ctx["pos"]),
                        "SNAPSHOT_JOIN", f"快照与词典上下文不一致: {pair}")
                row.update(name=ctx["name"], pos=ctx["pos"])
        refs.extend(rows)
    for i, row in enumerate(refs):
        row["id"] = f"ref-{i+1}"
    return refs
