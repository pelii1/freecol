import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / 'release.py'

class ReleaseTests(unittest.TestCase):
    def test_complete_reproducible_archive_and_missing_input(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            stage = root / 'freecol'
            for name in ['FreeCol.jar', 'FreeCol-metaserver.jar', 'data/base/resources.properties', 'schema/data.xsd', 'jars/dependency.jar', 'LICENSE']:
                p = stage / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(name)
            cmd = ['python3', str(SCRIPT), str(stage), str(root / 'release'), '2026-12-14T12:01:05Z']
            subprocess.run(cmd, check=True, capture_output=True)
            archive = root / 'release/FreeCol.zip'
            first = archive.read_bytes()
            with zipfile.ZipFile(archive) as z:
                self.assertIn('freecol/FreeCol-metaserver.jar', z.namelist())
                self.assertIn('freecol/jars/dependency.jar', z.namelist())
                self.assertIn('freecol/data/base/resources.properties', z.namelist())
            self.assertIn(hashlib.sha256(first).hexdigest(), (root / 'release/SHA256SUMS').read_text())
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(first, archive.read_bytes())
            (stage / 'FreeCol-metaserver.jar').unlink()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertFalse(archive.exists(), 'A failed rehearsal must not leave an old release')
