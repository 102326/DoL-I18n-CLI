"""Distribution archives must carry both MIT notices and the attribution file."""
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.bundle import build


class Distribution(unittest.TestCase):
    def test_zipapp_notices(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(build(Path(tmp) / "offline.pyz")) as package:
                for name in ("LICENSE", "NOTICE.md", "dol_i18n/extractors/LICENSE"):
                    self.assertEqual(package.read(name), (root / name).read_bytes())
                self.assertIn(b"Number_Sir", package.read("dol_i18n/extractors/LICENSE"))
                self.assertIn(b"102326", package.read("LICENSE"))

    def test_portable_incremental(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = build(Path(tmp) / "offline.pyz")
            root = Path(tmp) / "demo"
            cli = [sys.executable, "-I", str(app)]
            subprocess.check_output(cli + ["demo", str(root)], cwd=tmp)
            import json
            result = json.loads(subprocess.check_output(cli + [
                "build", "--json", "-c", str(root/"dol-i18n.json"), "--incremental",
                "--old-host", str(root/"v1.html"), "--new-host", str(root/"v2.html")
            ], cwd=tmp))["result"]
            self.assertTrue(Path(result["incremental"]["package"]).is_file())
            self.assertTrue(Path(result["incremental"]["queue"]).is_file())
