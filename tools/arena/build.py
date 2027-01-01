"""Read only pinned inputs. Build private, disposable route-comparison fixtures."""
import base64
import io
import json
from pathlib import Path
import re
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dol_i18n.common import STORY, OUTPUT, dumps, hashfile, read_json, sha, utf16
from dol_i18n.dictionary import inspect_mod
from dol_i18n.migration import ensure
from dol_i18n.pack import copy_zip, make_boot
from dol_i18n.sources import compiled
from dol_i18n.widget_index import definitions

HERE = Path(__file__).parent
TEA = "Passout Gwylan Hot Cold"
JOURNAL = "Widgets Journal"
TEXT = "Widgets Text"


def fixture(name, file, content, version):
    z = io.BytesIO()
    key = "tweeFileList" if file.endswith(".twee") else "scriptFileList_preload"
    boot = dict(name=name, version="1.0.0", scriptFileList=[], styleFileList=[], tweeFileList=[],
                imgFileList=[], dependenceInfo=[dict(modName="GameVersion", version="="+version)])
    boot[key] = [file]
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, value in [("boot.json", dumps(boot)), (file, content)]:
            archive.writestr(zipfile.ZipInfo(path), value.encode())
    return z.getvalue()


def catalog(payload, cases):
    tea, = [e for e in payload["typeB"][STORY] if e["pN"] == TEA and
            e["f"].startswith("Once you're settled,") and "<<his>>" in e["f"]]
    for text in [tea["f"], tea["t"]]:
        ensure(re.findall(r"<<.*?>>", text) == ["<<he>>", "<<his>>"], "tea order")
    # Test-only distinct forms to detect reversed branches, no edits to setup.foodstuff.
    return dict(tea=dict(source=tea["f"], text=tea["t"], file=tea["fileName"]),
                labels=dict(he={"he": "他", "she": "她"}, his={"his": "他", "her": "她"},
                            persons={"quiet man's": "安静的男人的", "quiet woman's": "安静的女人的"},
                            food={k: [cases[k]["singular"][1], cases[k]["plural"][1]+"（复数）"]
                                  for k in ("red_rose", "rice")}))


def edits(host, cat, dynamic):
    def show(domain, key, fallback, form="0"):
        if dynamic:
            return f'window.DolArenaLookup("{domain}",{key},{form},{fallback})'
        obj = "(" + dumps(cat["labels"][domain]) + ")"
        return f'({obj}[{key}]' + ("?.["+form+"]" if domain == "food" else "") + " ?? "+fallback+")"

    def call(m):
        expr = show(m[1], "_text_output", "_text_output")
        return f'<<silently>>{m[0]}<</silently>><<print {expr}>>'

    tea = cat["tea"]
    yield TEA, tea["file"], tea["source"], re.sub(r"<<(he|his)>>", call, tea["text"])
    block = definitions(host.passages[TEXT])[0]["persons"][2]
    ensure(block.count("<<print _text_output>>") == 1 and "<<person _args[0]>>" in block, "persons")
    expr = show("persons", "_text_output", "_text_output")
    yield TEXT, "text.twee", block, block.replace("<<print _text_output>>", f"<<print {expr}>>")
    diary = definitions(host.passages[JOURNAL])[0]["journalInventory"][2]
    line, = [l.strip() for l in diary.splitlines() if "_tooltip to" in l and "${_itemName}" in l]
    expr = show("food", "_foodstuffKey", "_itemName", "(_item.amount === 1 ? 0 : 1)")
    yield JOURNAL, "journal.twee", line, line.replace("${_itemName}", "${"+expr+"}")


def seed(guard_file):
    guard = read_json(guard_file)
    raw = (guard_file.parent/"host"/"after.html").read_bytes()
    ensure(sha(raw) == guard["html"] == "919c7a2bbb822c346418a267151c7b708429ffafb8a39dccec4c5a6c945405b7", "carrier")
    mods = json.loads(raw.split(b"window.modDataValueZipList = ", 1)[1].split(b";", 1)[0])
    ensure(len(mods) == len(guard["expected"]) == 24 and guard["expected"][-1]["name"] == "ModI18N", "list")
    for value, entry in zip(mods, guard["expected"]):
        ensure(sha(base64.b64decode(value)) == entry["sha256"], "package")
    return json.dumps(mods[:-1])


def build(pair, lab, foods, guard_file, out):
    out.mkdir()
    (out/"seeds.json").write_text(seed(guard_file), encoding="utf8")
    cfg = read_json(pair)
    mod = pair.parent/"ModI18N-0.5.13.8-chs-auto-nightly.mod.zip"
    ensure(hashfile(mod) == "d5aeffd2a2c588da053ba739a9d46376f505d9f71f8b0c66143b572c12a04746", "shell")
    ensure(hashfile(foods) == "1a01a4ee1c278d576694412fb8f5eb068ab6057afa0301084cbdbeed05695c07", "inventory")
    boot, payload = inspect_mod(mod)
    cases = read_json(foods)
    cat = catalog(payload, cases)
    for ver, file, digest in [
        ("0.5.13.8", pair.parent/cfg["new_host"], "f6659c9a6f93c252199d7e5793808d780a96ca62cec506031baa87ff1f17b9ec"),
        ("0.5.14.8", lab/"test.html", "9ec0fd7c0c27ccb5964005b6aa7e0479cb7cea25d4283db92495090dac40abf2")
    ]:
        ensure(hashfile(file) == digest, "host")
        host = compiled(file)
        root = out/ver
        root.mkdir()
        changes = {}
        for route in ("typeb", "hybrid"):
            plan = {}
            rows = []
            for n, fn, f, t in edits(host, cat, route == "hybrid"):
                body = host.passages[n]
                ensure(body.count(f) == 1, n)
                plan[n] = [f, t]
                rows.append(dict(f=f, t=t, fileName=fn, pos=utf16(body[:body.index(f)]), pN=n))
            if route == "typeb":
                base = make_boot(boot, ver, "v"+ver+"-arena")
                copy_zip(mod, root/"typeb.zip", {"boot.json": dumps(base).encode(),
                         "i18n.json": dumps({"typeB": {STORY: rows, OUTPUT: []}}).encode()})
            else:
                js = (HERE/"preload.js").read_text(encoding="utf8")
                (root/"hybrid.zip").write_bytes(fixture("ArenaDisplay", "display.js",
                    js.replace("/*DATA*/[]", dumps([cat["labels"], plan])), ver))
            changes[route] = plan
        # A real upstream Twee override. Same passage name, independently changed wording.
        f = cat["tea"]["source"]
        altered = f.replace("brewing the tea.", "brewing the tea today.")
        ensure(altered != f, "conflict")
        (root/"prior.zip").write_bytes(fixture("ArenaPrior", "change.twee",
            ":: "+TEA+"\n"+host.passages[TEA].replace(f, altered), ver))
        src = file.read_text(encoding="utf8")
        start = src.index('<script type="text/javascript" src="./thalia-p0-')
        end = src.rindex("<script", start, src.index('src="./thalia-before-sc2.js"'))
        # The driver substitutes the same verified 23 Mod list before Loader starts.
        base = src[:start]+src[start:src.index("</script>", src.index("window[\"modDataValueZipList\"]", start))+9]
        base += '<script>window.modDataValueZipListIndexDB=[];/*PACKS*/</script>'+src[end:]
        (root/"index.html").write_text(base, encoding="utf8")
        assets = {}
        for name in re.findall(r'<script[^>]* src="\./([^"]+)"', base):
            ensure(Path(name).name == name, "asset")
            assets[name] = hashfile(file.parent/name)
        pins = {
            "thalia-p0-14d7c8d88418.js": "14d7c8d88418ca3ac1cfb99b3d36c25742aa3b8178155fec569a894db907ded7",
            "thalia-before-sc2.js": "1b38ac88db89803ad9a7656d0b6285f5936dd1a0a1fba041da5b6e8f9686dae4",
            "engine2.js": "8654d2b998b8c0205e48484ac9f97848b28263cb53b5deb00eeb7cbd5138cd02",
            "thalia-script-libraries.js": "7049043ff77da5d2e97199521827e8cf2a18c0672217939fc777b11c4ad5fe79",
            "thalia-script-sugarcube.js": "856287b529369c2c1e2bf9971415e2f1fb3cbc84bd05075c2a9aa022dc667519",
        }
        ensure(len(assets) in (3, 4) and all(pins[k] == v for k, v in assets.items()), "assets")
        (root/"spec.json").write_text(dumps(dict(ver=ver, digest=digest, assets=assets,
            directory=str(file.resolve().parent), cases=cases, changes=changes, altered=altered,
            catalog=cat, packages={p.name:hashfile(p) for p in root.glob("*.zip")})), encoding="utf8")
        print(ver, list(assets), len(rows))


if __name__ == "__main__":
    build(*(Path(x) for x in sys.argv[1:]))
