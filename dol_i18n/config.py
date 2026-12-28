"""Resolve one project file. Paths inside a project are relative to that file."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .common import Problem, read_json, require, write_json

PATHS = ("old", "new", "dictionary", "snapshot", "mod", "old_host", "new_host", "output")
VALUES = ("old_version", "new_version", "mod_version")
KEYS = PATHS + VALUES


@dataclass(frozen=True)
class Project:
    old: Path | None = None
    new: Path | None = None
    dictionary: Path | None = None
    snapshot: Path | None = None
    mod: Path | None = None
    old_host: Path | None = None
    new_host: Path | None = None
    output: Path = Path(".dol-i18n")
    old_version: str = ""
    new_version: str = ""
    mod_version: str = ""
    sample: dict | None = None

    def guard(self):
        if self.sample is not None:
            from .sampling import scope
            require(self.old and self.new and self.old != self.new, "SAMPLE_INPUTS",
                    "选样需要两份不同的 --old 和 --new 源码")
            require(scope(self.sample) == self.sample, "SAMPLE_SCOPE", "样本路径需要规范化")
        for key in PATHS[:-1]:
            item = getattr(self, key)
            if item:
                require(item.exists(), "MISSING_INPUT", f"{key} 路径不存在: {item}")
                require(item != self.output and self.output not in item.parents
                        and (not item.is_dir() or item not in self.output.parents),
                        "OUTPUT_OVERLAP", f"输出目录不能与 {key} 输入重叠: {self.output}")
        if self.snapshot:
            require(self.dictionary, "MISSING_DICTIONARY", "snapshot 需搭配 dictionary 使用")
        if self.old_host:
            require(self.old, "MISSING_OLD", "old_host 需搭配 old 使用")


def _resolve(path, cfg, args=None):
    result = {}
    common = getattr(args, "file", None) or []
    old = common + (getattr(args, "old_file", None) or [])
    new = common + (getattr(args, "new_file", None) or [])
    if old or new or "sample" in cfg:
        from .sampling import scope
        result["sample"] = scope({"old": old, "new": new} if old or new else cfg["sample"])
    if getattr(args, "command", "") == "sample":
        require("sample" in result, "SAMPLE_SCOPE",
                "请指定 --file，或同时指定 --old-file 和 --new-file")
    for k in KEYS:
        cli = getattr(args, k, None)
        value = cli if cli is not None else cfg.get(k)
        require(value is None or isinstance(value, str), "CONFIG_VALUE", f"{k} 应为字符串")
        if k in PATHS and value:
            result[k] = ((Path.cwd() if cli else path.parent) / Path(value).expanduser()).resolve()
        elif k in VALUES and value:
            result[k] = value
    result.setdefault("output", path.parent / ".dol-i18n")
    return result


def project(args, init=False):
    path = Path(args.config or "dol-i18n.json").resolve()
    cfg = {}
    require(not path.exists() or path.is_file(), "CONFIG_FORMAT", f"配置路径必须是文件: {path}")
    if init:
        require(not path.exists(), "EXISTS", f"已存在配置，未覆盖: {path}")
    elif path.is_file():
        if path.suffix.lower() == ".toml":
            try:
                import tomllib
            except ImportError as e:
                raise Problem("TOML_VERSION", "TOML 需 Python 3.11+，也可使用 JSON") from e
            cfg = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        else:
            cfg = read_json(path)
    elif args.config and getattr(args, "command", "") not in ("prepare", "sample"):
        raise Problem("NO_CONFIG", f"配置文件不存在: {path}")
    require(isinstance(cfg, dict) and not set(cfg).difference((*KEYS, "sample")),
            "CONFIG_KEYS", f"配置字段仅支持 {', '.join(KEYS)}, sample")
    result = _resolve(path, cfg, args)
    if init:
        require(path.suffix.lower() == ".json", "CONFIG_FORMAT", "init 写入 .json 项目配置")
        data = {}
        for key in KEYS:
            val = result.get(key, "")
            if isinstance(val, Path):
                try:
                    val = Path(os.path.relpath(val, path.parent)).as_posix()
                except ValueError:  # different drive letters on Windows
                    val = val.as_posix()
            data[key] = val
        if "sample" in result:
            data["sample"] = result["sample"]
        if not args.dry_run:
            write_json(path, data)
        return {"config": str(path), "inputs": data}
    resolved = Project(**result)
    if getattr(args, "command", "") in ("prepare", "sample") and path.exists():
        saved = Project(**_resolve(path, cfg))
        require(resolved == saved, "CONFIG_CONFLICT",
                f"参数与 {path} 的内容不同。请编辑该配置，或用 -c 指定新文件。")
    return resolved
