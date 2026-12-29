"""Shared input checks, UTF-8 serialization, file fingerprints and atomic writes."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterable

SCHEMA = "dol-i18n/1"
# Bump after any change in extraction, alignment, validation or report format.
RULES = "scope.3"
STORY = "TypeBInputStoryScript"
OUTPUT = "TypeBOutputText"
MAX_MEMBER = 512 * 1024 * 1024
MAX_TOTAL = 2 * 1024**3


class Problem(Exception):
    def __init__(self, code: str, message: str, status: int = 2, **details):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details


def require(ok, code, message, status=2, **details):
    if not ok:
        raise Problem(code, message, status, **details)


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hashfile(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def dumps(data, pretty=False):
    return json.dumps(data, ensure_ascii=False, allow_nan=False,
                      indent=2 if pretty else None, separators=None if pretty else (",", ":"))


def decode(data):
    return data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")


def _object(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise Problem("DUPLICATE_JSON_KEY", f"JSON 键重复: {key}")
        obj[key] = val
    return obj


def _nonfinite(token):
    raise Problem("BAD_JSON", f"非法 JSON 数值: {token}")


def parse(data, where="JSON"):
    try:
        return json.loads(decode(data) if isinstance(data, bytes) else data,
                          object_pairs_hook=_object, parse_constant=_nonfinite)
    except (ValueError, RecursionError) as err:
        raise Problem("BAD_JSON", f"{where} 不是有效 JSON: {err}") from err


def read_json(path):
    return parse(path.read_bytes(), str(path))


def read_lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        for i, line in enumerate(stream, 1):
            if line.strip():
                yield parse(line, f"{path}:{i}")


def atomic(path: Path, writer):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    os.close(fd)
    try:
        writer(Path(tmp))
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def write_json(path, obj):
    atomic(path, lambda p: p.write_bytes((dumps(obj, True) + "\n").encode("utf-8")))


def write_lines(path, items: Iterable):
    def writer(tmp):
        with tmp.open("w", encoding="utf-8", newline="\n") as stream:
            for obj in items:
                stream.write(dumps(obj) + "\n")
    atomic(path, writer)


def write_csv(path, fields, rows):
    def writer(tmp):
        with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
            out = csv.writer(stream)
            out.writerow(fields)
            for row in rows:
                out.writerow(row)
    atomic(path, writer)


def safe_cell(value):
    # Spreadsheet preview only. Never use this transformation as source text.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def safe_name(name):
    parts = name.rstrip("/").split("/")
    require(name and not name.startswith("/") and "\\" not in name and ":" not in name
            and all(p and p not in (".", "..") and p == p.rstrip(" .") and
                    not re.search(r"[\x00-\x1f]", p) for p in parts),
            "UNSAFE_PATH", f"不安全或含糊的路径: {name!r}")
    return PurePosixPath(name).as_posix()


def members(z):
    seen = set()
    total = 0
    entries = {}
    for info in z.infolist():
        require(info.filename == info.orig_filename, "UNSAFE_PATH", "ZIP 成员名含非法字符")
        name = safe_name(info.filename)
        require(name.casefold() not in seen, "ZIP_DUPLICATE", f"ZIP 成员重复: {name}")
        seen.add(name.casefold())
        require(not (info.flag_bits & 1) and not stat.S_ISLNK(info.external_attr >> 16),
                "ZIP_UNSUPPORTED", f"加密或链接成员: {name}")
        require(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                "ZIP_UNSUPPORTED", f"不支持的压缩方式: {name}")
        total += info.file_size
        require(info.file_size <= MAX_MEMBER and total <= MAX_TOTAL,
                "ZIP_TOO_LARGE", "ZIP 解压尺寸超过上限，检查输入后改用目录")
        if not info.is_dir():
            entries[name] = info
    return entries


def path_entries(root, suffixes):
    def fail(error):
        raise error
    for base, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules", ".dol-i18n", "__pycache__"))
        file_names = set(files)
        for name in dirs + sorted(files):
            p = Path(base) / name
            require(not p.is_symlink() and not getattr(p, "is_junction", lambda: False)(),
                    "LINK_INPUT", f"不读取链接: {p}")
            if name in file_names and (name.lower().endswith(suffixes) or name == "version"):
                yield safe_name(p.relative_to(root).as_posix()), p


def utf16(s):
    return len(s.encode("utf-16-le")) // 2


def normalize_version(value):
    v = re.sub("^[vV]", "", str(value).strip())
    require(re.fullmatch(r"[0-9]+(?:\.[0-9A-Za-z_]+){1,6}(?:[-+][0-9A-Za-z._-]+)?", v),
            "VERSION_FORMAT", f"请明确提供游戏版本号，当前为 {value!r}")
    return v
