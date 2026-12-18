"""M1.13 contracts, separate from the unchanged Java reference suite."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
NS = {'m': 'http://maven.apache.org/POM/4.0.0'}

class Contracts(unittest.TestCase):
    def test_independent_profiles(self):
        pom = ET.parse(ROOT / 'pom.xml')
        profiles = {p.findtext('m:id', namespaces=NS): p for p in pom.findall('m:profiles/m:profile', NS)}
        self.assertEqual(set(profiles), {'quality', 'coverage', 'release'})
        for profile in profiles.values():
            self.assertIsNone(profile.find('m:activation', NS))
        quality = ET.tostring(profiles['quality']).decode()
        for name in ['maven-pmd-plugin', 'spotbugs-maven-plugin', 'maven-checkstyle-plugin', 'quality/verify.py']:
            self.assertIn(name, quality)
        self.assertNotIn('jacoco', quality)
        self.assertEqual(profiles['release'].findtext('m:properties/m:maven.deploy.skip', namespaces=NS), 'true')

    def test_bootstrap_checks_before_install_and_uses_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            (work / 'jars').symlink_to(ROOT / 'jars')
            wrapper = work / 'mvnw'
            wrapper.write_text('#!/bin/bash\nprintf "%s\\n" "$*" >> calls\n')
            wrapper.chmod(0o755)
            env = dict(os.environ, FREECOL_M2=str(work / 'm2'))
            result = subprocess.run(['bash', str(ROOT / 'build-support/bootstrap-vendor.sh')], cwd=work, env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            calls = (work / 'calls').read_text().splitlines()
            self.assertEqual(len(calls), 4)
            self.assertTrue(all('maven-install-plugin:3.1.4:install-file' in c for c in calls))
            (work / 'jars').unlink()
            (work / 'jars').mkdir()
            (work / 'jars/cortado-0.6.0.jar').write_text('corrupt')
            result = subprocess.run(['bash', str(ROOT / 'build-support/bootstrap-vendor.sh')], cwd=work, env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((work / 'calls').read_text().splitlines(), calls)

    def test_workflow_readonly_and_documented_commands(self):
        workflow = (ROOT / '.github/workflows/build.yml').read_text()
        docs = (ROOT / 'DEVELOPMENT.md').read_text()
        for text in ['pull_request:', 'sf-auto-merge', 'master', 'contents: read', 'persist-credentials: false']:
            self.assertIn(text, workflow)
        for text in ['nightly-release', 'secrets.', 'automatic-releases', ' deploy', 'ant -']:
            self.assertNotIn(text, workflow)
        for line in workflow.splitlines():
            command = line.strip()
            if command.startswith(('./mvnw ', 'bash build-support/')):
                self.assertIn(command, docs)

    def test_quality_configuration_compatibility_and_drift(self):
        import sys
        sys.path.insert(0, str(ROOT / 'quality'))
        import verify
        import json
        expected = json.loads((ROOT / 'quality/baseline.json').read_text())['quality_config']
        self.assertEqual(verify.configuration(ROOT), expected)
        with tempfile.TemporaryDirectory() as d:
            import shutil
            root = Path(d)
            shutil.copytree(ROOT / 'quality', root / 'quality')
            (root / 'pom.xml').write_text((ROOT / 'pom.xml').read_text().replace('<minimumTokens>100', '<minimumTokens>101'))
            with self.assertRaisesRegex(ValueError, 'configuration'):
                verify.configuration(root)
            self.assertNotEqual(verify.configuration(root, allow_drift=True), expected)

    def test_quality_runner_preserves_failed_gate_evidence(self):
        import shutil
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'quality').mkdir()
            shutil.copyfile(ROOT / 'quality/run.py', root / 'quality/run.py')
            (root / 'pom.xml').touch()
            (root / 'LICENSE').touch()
            wrapper = root / 'mvnw'
            wrapper.write_text('#!/bin/bash\nmkdir -p target/quality\nprintf "{}" > target/quality/gate-result.json\nexit 7\n')
            wrapper.chmod(0o755)
            out = root / 'report'
            result = subprocess.run(['python3', str(root / 'quality/run.py'), '--maven-repo', str(root / 'm2'),
                                     '--output', str(out)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((out / 'gate-result.json').read_text(), '{}')

if __name__ == '__main__':
    unittest.main()
