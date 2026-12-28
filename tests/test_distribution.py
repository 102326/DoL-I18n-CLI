"""Distribution archives must carry both MIT notices and the attribution file."""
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
