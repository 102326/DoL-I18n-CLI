"""Read source directories or ZIPs without extracting a member or executing a script."""
from __future__ import annotations

import re
import zipfile
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath

from .common import (Problem, decode, dumps, hashfile, members, normalize_version,
                     path_entries, require, sha)
from .extractors import create_default_registry

SUFFIXES = (".twee", ".tw", ".js", ".css")
HEADER = re.compile(r"^::\s*(.*?)(?:\s*\[([^\]]*)\])?(?:\s*\{.*\})?\s*$")
RESERVED = {"StoryTitle", "StoryData"}
REGISTRY = create_default_registry()


def inventory(root, suffixes=SUFFIXES):
    if root.is_dir():
        return {name: hashfile(path) for name, path in path_entries(root, suffixes)}
    require(root.is_file(), "NOT_FILE", f"不支持的路径: {root}")
    return {"$file": hashfile(root)}


def read_files(root, suffixes, recorded):
    if root.is_dir():
        for name in sorted(recorded):
            data = (root / name).read_bytes()
            require(sha(data) == recorded[name], "INPUT_CHANGED", f"输入已改变，请重跑: {name}")
            yield name, data
    elif root.suffix.lower() == ".zip":
        with zipfile.ZipFile(root) as z:
            for name in sorted(members(z) if "$file" in recorded else recorded):
                if name.lower().endswith(suffixes) or name.split("/")[-1] == "version":
                    data = z.read(name)
                    if "$file" not in recorded:
                        require(sha(data) == recorded[name], "INPUT_CHANGED", f"输入已改变: {name}")
                    yield name, data
    else:
        require(root.name.lower().endswith(suffixes), "INPUT_TYPE", f"不支持的输入: {root}")
        yield root.name, root.read_bytes()


def discover(root, recorded):
    if root.is_dir():
        names = list(recorded)
    elif root.suffix.lower() == ".zip":
        with zipfile.ZipFile(root) as z:
            names = list(members(z))
    else:
        names = [root.name]
    targets = [n for n in names if n.lower().endswith(SUFFIXES)]
    require(targets, "NO_SOURCE", f"未发现 .twee/.tw/.js/.css: {root}")
    # Prefer a repository's game/ over unrelated scripts under its tools/.
    prefixes = set()
    for name in targets:
        parts = name.split("/")
        if "game" in parts[:-1] and name.lower().endswith((".twee", ".tw")):
            prefixes.add("/".join(parts[:parts.index("game")+1]) + "/")
    require(len(prefixes) <= 1, "AMBIGUOUS_ROOT", f"发现多个 game 目录: {sorted(prefixes)}")
    prefix = next(iter(prefixes), "")
    if not prefix and root.suffix.lower() == ".zip" and len({x.split("/")[0] for x in targets}) == 1:
        if "/" in targets[0]:
            prefix = targets[0].split("/")[0] + "/"
    selected = {n for n in targets if n.startswith(prefix)}
    require(len({n.casefold() for n in selected}) == len(selected),
            "DUPLICATE_PATH", "源文件路径大小写冲突")
    versions = [n for n in names if n == "version" or n.endswith("/version")]
    return prefix, selected, versions


def detect_version(root, version, recorded, selected=None):
    if selected is None:
        prefix, selected, versions = discover(root, recorded)
    else:
        prefix, selected = selected
        versions = recorded
    preferred = ["version", prefix + "version"]
    if prefix == "game/" or prefix.endswith("/game/"):
        preferred.insert(0, prefix[:-5] + "version")
    member = next((n for n in preferred if n in versions), None)
    found = ""
    if member:
        if root.is_dir():
            found = decode((root / member).read_bytes()).strip()
        else:
            with zipfile.ZipFile(root) as z:
                found = decode(z.read(member)).strip()
    elif root.is_dir() and root.name.lower() == "game" and (root.parent / "version").is_file():
        candidate = root.parent / "version"
        require(not candidate.is_symlink(), "LINK_INPUT", "不读取链接版本文件")
        found = decode(candidate.read_bytes()).strip()
    if found:
        found = normalize_version(found)
    if version:
        version = normalize_version(version)
        require(not found or found == version, "VERSION_MISMATCH",
                f"指定版本 {version} 与源 version 文件 {found} 不一致")
    return dict(version=version or found, prefix=prefix, files=len(selected))


class StoryHTML(HTMLParser):
    """Read static passage and script boundaries without executing or fetching anything."""
    # SC2DataInfoCache splits at these markers, including whitespace after the comment.
    script_marker = re.compile(r"""/\* twine-user-script #[0-9]+: "([^'"]+)" \*/""")

    def __init__(self, wanted=None):
        super().__init__(convert_charrefs=True)
        self.wanted = wanted
        self.saw_passage = False
        self.current = None
        self.parts = []
        self.passages = {}
        self.untagged = set()
        self.widgets = set()
        self.scripts = defaultdict(list)
        self.in_story = False
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        if tag == "tw-passagedata":
            name = dict(attrs).get("name")
            require(name and name not in self.passages and self.current is None,
                    "HOST_PASSAGE", "编译 HTML 含空名称、嵌套或重复 Passage")
            if (self.in_story and sum(k == "name" for k, _ in attrs) == 1
                    and not any(k == "tags" and v != "" for k, v in attrs)):
                self.untagged.add(name)
            if (self.in_story and sum(k == "name" for k, _ in attrs) == 1
                    and [v for k, v in attrs if k == "tags"] == ["widget"]):
                self.widgets.add(name)
            self.current = name
            self.parts = []
        elif self.current:
            raise Problem("HOST_MARKUP", "tw-passagedata 内存在未转义 HTML，无法可靠还原")
        elif tag == "tw-storydata":
            self.in_story = True
        elif self.in_story and tag == "script":
            self.in_script = True
            self.parts = []

    def handle_data(self, data):
        if self.in_script or (self.current and
                               (self.wanted is None or ("passage", self.current) in self.wanted)):
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "tw-passagedata" and self.current:
            self.saw_passage = True
            if self.wanted is None or ("passage", self.current) in self.wanted:
                self.passages[self.current] = "".join(self.parts)
            self.current = None
        elif tag == "tw-storydata":
            self.in_story = False
        elif tag == "script" and self.in_script:
            blocks = self.script_marker.split("".join(self.parts))
            for path, body in zip(blocks[1::2], blocks[2::2]):
                name = path.replace("\\", "/").rsplit("/", 1)[-1]
                if self.wanted is None or ("js", name) in self.wanted:
                    self.scripts[name].append((path, body))
            self.in_script = False
            self.parts = []

    def lookup(self, kind, name):
        if kind == "passage":
            return self.passages.get(name), []
        scripts = self.scripts.get(name, ())
        if len(scripts) > 1:
            return None, [path for path, _ in scripts]
        return (scripts[0][1] if scripts else None), []


def compiled(path, wanted=None):
    if not path:
        return None
    parser = StoryHTML(wanted)
    with path.open(encoding="utf-8-sig", newline=None) as stream:
        for chunk in iter(lambda: stream.read(512 * 1024), ""):
            parser.feed(chunk)
    parser.close()
    require(parser.saw_passage and parser.current is None and not parser.in_script, "HOST_FORMAT",
            "未找到完整 tw-passagedata，请提供未压缩的编译 HTML 或省略 host 参数")
    return parser


def astrals(s):
    return [m.start() for m in re.finditer("[\U00010000-\U0010ffff]", s)]


def offset16(extra, position):
    return position + bisect_left(extra, position)


def codepoint(extra, offset):
    lo, hi = max(0, offset-len(extra)), offset
    while lo < hi:
        mid = (lo + hi) // 2
        if offset16(extra, mid) < offset:
            lo = mid + 1
        else:
            hi = mid
    return lo if offset16(extra, lo) == offset else -1


@dataclass
class Unit:
    path: str
    kind: str
    name: str
    header: str
    first: int
    source: str
    body: str
    host: str
    rows: list = field(default_factory=list)
    untagged: bool = False
    script_path: str = ""
    widget: bool = False

    def __post_init__(self):
        self.extra = astrals(self.body)
        self.context = sha(self.header + "\n" + self.source)
        self.body_hash = sha(self.body)
        self.shift = len(self.body) - len(self.body.lstrip()) - len(self.source) + len(self.source.lstrip())

    @property
    def target(self):
        return self.kind, self.name

    def locate(self, original, position):
        if self.host in ("missing", "different"):
            return -1
        pos = position + self.shift
        if pos >= 0 and self.body.startswith(original, pos):
            return offset16(self.extra, pos)
        return -1


class Corpus:
    def __init__(self, version):
        self.version = version
        self.units = []
        self.targets = defaultdict(list)
        self.paths = defaultdict(list)
        self.warnings = []
        self.audit = []
        self.skipped = []

    def add(self, unit):
        self.units.append(unit)
        self.targets[unit.target].append(unit)
        self.paths[unit.path].append(unit)

    def rows(self):
        return (row for u in self.units for row in u.rows)


def sections(lines, path):
    if path.lower().endswith((".js", ".css")):
        yield 0, len(lines), path.rsplit(".", 1)[1].lower(), PurePosixPath(path).name, ""
        return
    starts = [i for i, line in enumerate(lines) if line.startswith("::")]
    if not starts or starts[0]:
        yield 0, starts[0] if starts else len(lines), "unscoped", path, ""
    for j, start in enumerate(starts):
        header = lines[start].rstrip("\r\n")
        match = HEADER.fullmatch(header)
        require(match and match.group(1).strip(), "BAD_HEADER", f"{path}:{start+1} 无法识别段名")
        name = match.group(1).strip()
        tags = (match.group(2) or "").lower().split()
        kind = "passage"
        if name in RESERVED or "script" in tags or "stylesheet" in tags:
            kind = "special"
        yield start+1, starts[j+1] if j+1 < len(starts) else len(lines), kind, name, header


def _source_files(root, prefix, recorded):
    for member, data in read_files(root, SUFFIXES, recorded):
        if not member.startswith(prefix) or not member.lower().endswith(SUFFIXES):
            continue
        path = member[len(prefix):]
        try:
            raw = decode(data)
        except UnicodeError as exc:
            raise Problem("ENCODING", f"{path} 需 UTF-8 或带 BOM 的 UTF-16") from exc
        text = raw.replace("\r\n", "\n").replace("\r", "\n")
        lines = text.splitlines(keepends=True)
        yield path, lines, list(sections(lines, path)), "\r" in raw


def extract(root, info, recorded, host_path=None, *, sampled=False):
    from .audit import audit_unit
    corpus = Corpus(info["version"])
    inputs = _source_files(root, info["prefix"], recorded)
    wanted = None
    if sampled and host_path:
        # A supplied HTML container must be scanned for duplicate target keys.
        # Retain only selected bodies, including all matches for each selected JS basename.
        inputs = list(inputs)
        wanted = {(kind, name) for _, _, blocks, _ in inputs for _, _, kind, name, _ in blocks}
    host = compiled(host_path, wanted)
    suffix = info["version"].removeprefix("0.").replace(".", "_")
    for path, lines, blocks, changed_newlines in inputs:
        virtual = Path("/game") / path
        if virtual.suffix.lower() == ".tw":
            virtual = virtual.with_suffix(".twee")
        engine = REGISTRY.get(virtual)
        mask = engine.extract_mask(lines, virtual) if engine else [False]*len(lines)
        require(len(mask) == len(lines), "EXTRACT_MASK", f"提取行数错位: {path}")
        if changed_newlines:
            corpus.warnings.append(dict(code="LF_NORMALIZED", path=path))
        for start, end, kind, name, header in blocks:
            source = "".join(lines[start:end])
            if kind in ("unscoped", "special"):
                if source.strip():
                    corpus.skipped.append(dict(path=path, name=name, kind=kind, line=start+1))
                continue
            body, status, origin = source, "source", ""
            if host is not None and kind in ("passage", "js"):
                match, collisions = host.lookup(kind, name)
                if kind == "js" and match is not None:
                    # Some Windows builds double the backslashes inside the marker.
                    origin = re.sub(r"[\\/]+", "/", host.scripts[name][0][0]).removeprefix("./")
                    origin = origin.rsplit("/game/", 1)[-1].removeprefix("game/")
                if sampled and kind == "js" and match is not None:
                    if "/" in origin and origin != path:
                        corpus.warnings.append(dict(code="HOST_SCRIPT_PATH", path=path, name=name))
                        match = None
                    elif "/" not in origin:
                        corpus.warnings.append(dict(code="HOST_SCRIPT_BASENAME", path=path, name=name))
                body = match or ""
                status = ("missing" if match is None else "exact" if body == source
                          else "trimmed" if source.strip() == body.strip() else "different")
                if collisions:
                    corpus.warnings.append(dict(code="HOST_SCRIPT_COLLISION", path=path,
                                                name=name, paths=collisions))
                elif status in ("missing", "different"):
                    corpus.warnings.append(dict(code="HOST_"+status.upper(), path=path,
                                                kind=kind, name=name))
            u = Unit(path, kind, name, header, start+1, source, body, status)
            # Persist only an exact relative path, never a build machine prefix.
            u.script_path = origin if origin == path else ""
            if host and kind == "passage":
                u.untagged = name in host.untagged
                u.widget = name in host.widgets and header == f":: {name} [widget]"
            cursor = 0
            for n in range(start, end):
                line = lines[n]
                en = line.strip()
                if mask[n] and en:
                    pos = cursor + len(line)-len(line.lstrip())
                    runtime_pos = u.locate(en, pos)
                    uid = sha(dumps([path, kind, name, n+1, pos, en, u.context]))[:24]
                    u.rows.append(dict(id=uid, path=path, kind=kind, name=name, line=n+1,
                                       key=f"{n+1}_{suffix}|" if suffix else "",
                                       original=en, position=pos, pos=runtime_pos,
                                       context=u.context, host=status, body_hash=u.body_hash))
                cursor += len(line)
            corpus.add(u)
            corpus.audit.extend(audit_unit(u))
    for target, units in corpus.targets.items():
        if len(units) > 1:
            corpus.warnings.append(dict(code="TARGET_COLLISION", kind=target[0],
                                        name=target[1], paths=[u.path for u in units]))
    if host is not None and not sampled:
        for name in sorted(set(host.passages) - {u.name for u in corpus.units if u.kind == "passage"} - RESERVED):
            corpus.warnings.append(dict(code="HOST_ONLY", name=name))
        for name in sorted(set(host.scripts) - {u.name for u in corpus.units if u.kind == "js"}):
            corpus.warnings.append(dict(code="HOST_ONLY_JS", name=name))
    require(corpus.units, "NO_UNITS", f"{root} 没有可定位的文本单元")
    return corpus
