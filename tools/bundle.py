"""Create an offline zipapp from an explicit whitelist; never package user inputs."""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = """__init__ __main__ assist audit branches cli common config demo descriptions dictionary diffs drafts matching observe pack pipeline prepare
elision focus history labels lower_names macros pronouns regression review sampling sources undies validation extractors/__init__ extractors/base extractors/javascript
extractors/rules extractors/twee""".split()


def build(path):
    files = ["dol_i18n/"+module+".py" for module in SOURCES]
    files.extend(["dol_i18n/extractors/LICENSE", "dol_i18n/assets/probe.js", "LICENSE", "NOTICE.md"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("__main__.py"), "from dol_i18n.cli import main\nraise SystemExit(main())\n")
        for name in sorted(files):
            z.writestr(zipfile.ZipInfo(name), (ROOT/name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return path


if __name__ == "__main__":
    print(build(ROOT/"dist"/"dol-i18n.pyz"))
