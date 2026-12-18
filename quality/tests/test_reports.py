"""Opt-in regression against actual reports: QUALITY_REPORT=/absolute/report/path."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('report_gate', Path(__file__).parents[1] / 'gate.py')
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

@unittest.skipUnless(os.environ.get('QUALITY_REPORT'), 'Set QUALITY_REPORT to actual reports')
class RealReportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name) / 'reports'
        shutil.copytree(os.environ['QUALITY_REPORT'], cls.out)
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def test_every_required_report_is_required(self):
        for name in gate.REPORTS:
            with self.subTest(report=name):
                path = self.out / name
                saved = path.read_bytes()
                path.unlink()
                try:
                    with self.assertRaises((ValueError, FileNotFoundError)):
                        gate.collect(self.out, self.out/'work')
                finally:
                    path.write_bytes(saved)
    def test_processing_error_despite_valid_hash(self):
        path = self.out/'work/target/pmd.xml'
        manifest_path = self.out/'manifest.json'
        saved, original_manifest = path.read_bytes(), manifest_path.read_bytes()
        try:
            path.write_text('<pmd><error filename="A.java" msg="cannot parse"/></pmd>')
            manifest = json.loads(original_manifest)
            manifest['report_hashes']['work/target/pmd.xml'] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'processing error'):
                gate.collect(self.out,self.out/'work')
        finally:
            path.write_bytes(saved)
            manifest_path.write_bytes(original_manifest)
    def test_changed_report_fails_integrity(self):
        path = self.out/'jdeps-missing.txt'
        saved = path.read_bytes()
        try:
            path.write_text('')
            with self.assertRaisesRegex(ValueError, 'Broken or changed report'):
                gate.collect(self.out,self.out/'work')
        finally:
            path.write_bytes(saved)
