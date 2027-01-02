"""Create an offline zipapp from an explicit whitelist; never package user inputs."""
import argparse
import ast
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = """__init__ __main__ assist audit branches cli common config demo descriptions dictionary diffs drafts matching observe pack pipeline prepare
elision focus history labels lower_names macros pronouns regression review sampling sources undies validation extractors/__init__ extractors/base extractors/javascript
extractors/rules extractors/twee
actor_migration actor_module choice_migration clothing_description feat_migration guard_migration
incremental intro_migration link_migration migration mixed_migration omission_migration
prefix_migration widget_display widget_index widget_migration""".split()


def build(path):
    files = ["dol_i18n/"+module+".py" for module in SOURCES]
    files.extend(["dol_i18n/extractors/LICENSE", "dol_i18n/assets/probe.js", "LICENSE", "NOTICE.md"])
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("__main__.py"), "from dol_i18n.cli import main\nraise SystemExit(main())\n")
        for name in sorted(files):
            z.writestr(zipfile.ZipInfo(name), (ROOT/name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return path


def share(out):
    version = ast.literal_eval((ROOT/"dol_i18n/__init__.py").read_text("utf8").split("__version__ = ")[1].strip())
    name = "DoL-I18n-CLI-v"+version
    pyz = build(out/"dol-i18n.pyz")
    launcher = (ROOT/"dol-i18n.cmd").read_text("ascii").replace("__main__.py", pyz.name)
    demo = """@echo off
setlocal
pushd "%~dp0" || exit /b 1
call dol-i18n.cmd demo "demo-%RANDOM%-%RANDOM%"
set "rc=%errorlevel%"
if "%rc%"=="0" (echo PASS: 50 neutral entries verified.) else (echo Demo failed. See README.txt.)
popd
pause
exit /b %rc%
"""
    entries = {
        "demo.cmd": demo.replace("\n", "\r\n").encode("ascii"),
        pyz.name: pyz.read_bytes(),
        "dol-i18n.cmd": launcher.replace("\n", "\r\n").encode("ascii"),
        "README.txt": (ROOT/"docs/SHARE.md").read_text("utf8").replace("\n", "\r\n").encode("utf-8-sig"),
    }
    for f in ("LICENSE", "NOTICE.md", "dol_i18n/extractors/LICENSE"):
        entries[f] = (ROOT/f).read_bytes()
    target = out/(name+".zip")
    with zipfile.ZipFile(target, "x") as z:
        for filename, data in entries.items():
            z.writestr(zipfile.ZipInfo(name+"/"+filename), data, compress_type=zipfile.ZIP_DEFLATED)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--share", type=Path, help="Create a portable ZIP in the given directory")
    args = parser.parse_args()
    print(share(args.share) if args.share else build(ROOT/"dist"/"dol-i18n.pyz"))
