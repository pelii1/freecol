"""Focused launcher contract tests; optional real packaged-JAR smoke tests."""
import hashlib
import os
from pathlib import Path
import subprocess
import signal
import time
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parents[1] / 'freecol-diagnostic.sh'


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='freecol diagnostic ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.jar = self.root / 'FreeCol.jar'
        self.jar.write_bytes(b'actual build bytes')
        self.java = self.root / 'java'
        self.java.write_text('''#!/bin/bash
[[ -z ${JAVA_TOOL_OPTIONS+x}${JDK_JAVA_OPTIONS+x}${_JAVA_OPTIONS+x} ]] || exit 98
if [[ $1 == -version ]]; then echo 'test JVM 25' >&2; exit 0; fi
[[ $1 == -jar && $3 == --log-file && $5 == --log-level ]] || exit 99
printf 'native JUL %s\\n' "$6" > "$4"
echo stdout-message
echo stderr-message >&2
[[ ${7:-} != fail ]] || exit 37
''')
        self.java.chmod(0o700)

    def run_launcher(self, args=(), java=None, jar=None, level='INFO'):
        env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        for kind in ['CACHE', 'CONFIG', 'DATA']:
            directory = self.root / ('xdg-' + kind.lower())
            directory.mkdir(exist_ok=True)
            env['XDG_' + kind + '_HOME'] = str(directory)
        env.update({key: 'metadata-secret-canary' for key in
                    ['JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS']})
        return subprocess.run(['bash', str(LAUNCHER), '--java', str(java or self.java),
                               '--jar', str(jar or self.jar), '--run-root', str(self.root / 'runs'),
                               '--level', level, '--', *args], capture_output=True, text=True,
                              timeout=45, env=env)

    def runs(self):
        return sorted((self.root / 'runs').iterdir())

    def test_isolation_identity_output_and_status(self):
        for args, status in [(('private-argument',), 0), (('fail',), 37)]:
            result = self.run_launcher(args, level='FINE')
            self.assertEqual(result.returncode, status, result.stderr)
        runs = self.runs()
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertEqual(run.stat().st_mode & 0o777, 0o700)
            metadata = (run / 'report.txt').read_text()
            self.assertIn('run_id=' + run.name, metadata)
            self.assertIn('jar_sha256=' + hashlib.sha256(self.jar.read_bytes()).hexdigest(), metadata)
            self.assertNotIn('private-argument', metadata)
            self.assertNotIn('metadata-secret-canary', metadata + (run / 'jvm-version.txt').read_text())
            self.assertIn('state=finished', metadata)
            self.assertIn('test JVM 25', (run / 'jvm-version.txt').read_text())
            self.assertIn('native JUL FINE', (run / 'freecol.log').read_text())
            self.assertIn('stdout-message', (run / 'output.log').read_text())
            self.assertIn('stderr-message', (run / 'output.log').read_text())
            for file in run.iterdir():
                self.assertEqual(file.stat().st_mode & 0o077, 0)
        self.assertTrue(any('application_exit_status=37' in (r / 'report.txt').read_text() for r in runs))

    def test_reject_native_overrides_and_abbreviations(self):
        for option in ['--log-file', '--log-file=x', '-log-file=x', '--log-f=x',
                       '-log-f', '--log-level=OFF', '-log-level', '--log-l', '--log', '-l']:
            with self.subTest(option=option):
                result = self.run_launcher([option, 'secret-value'])
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn('secret-value', result.stderr)
        self.assertFalse((self.root / 'runs').exists())

    def test_attached_native_overrides(self):
        for option in ['-log-file' + str(self.root / 'escaped.log'), '-log-levelOFF']:
            with self.subTest(option=option):
                result = self.run_launcher([option])
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn(option, result.stderr)
        self.assertFalse((self.root / 'runs').exists())

    def test_cdpath_relative_run_root(self):
        env = dict(os.environ, CDPATH=str(self.root))
        result = subprocess.run(['bash', str(LAUNCHER), '--java', str(self.java),
                                 '--jar', str(self.jar), '--run-root', 'runs', '--'],
                                cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.runs()[0] / 'report.txt').is_file())

    def test_final_report_io_failure(self):
        for failure in ['open', 'write', 'rename']:
            with self.subTest(failure=failure):
                sabotage = {
                    'open': 'mkdir "$run/report.tmp"',
                    'write': 'ln -s /dev/full "$run/report.tmp"',
                    'rename': 'rm "$run/report.txt"; mkdir "$run/report.txt"; touch "$run/report.txt/report.tmp"',
                }[failure]
                self.java.write_text('#!/bin/bash\n'
                                     '[[ $1 != -version ]] || exit 0\n'
                                     'run=${4%/*}\n' + sabotage + '\nexit 37\n')
                result = self.run_launcher()
                self.assertEqual(result.returncode, 37, result.stderr)
                self.assertIn('WARNING: final report', result.stderr)

    def check_signal(self, group, sig, real_java=False):
        self.java.write_text('#!/usr/bin/python3\n'
                             'import os, sys, time\n'
                             'if sys.argv[1] == "-version": sys.exit(0)\n'
                             'open(os.path.join(os.path.dirname(sys.argv[4]), "ready"), "w").write(str(os.getpid()))\n'
                             'while True: time.sleep(1)\n')
        if real_java:
            source = self.root / 'SignalProbe.java'
            source.write_text('import java.nio.file.*; class SignalProbe { '
                              'public static void main(String[] args) throws Exception { '
                              'Files.writeString(Path.of(args[0]).resolveSibling("ready"), '
                              'Long.toString(ProcessHandle.current().pid())); '
                              'Thread.sleep(60000); }}')
            import shlex
            java = os.environ.get('FREECOL_DIAGNOSTIC_JAVA', '/usr/lib/jvm/java-25-openjdk/bin/java')
            self.java.write_text('#!/bin/bash\n'
                                 '[[ $1 != -version ]] || exit 0\n'
                                 'exec ' + shlex.quote(java) + ' ' + shlex.quote(str(source)) + ' "$4"\n')
        process = subprocess.Popen(['bash', str(LAUNCHER), '--java', str(self.java),
                                    '--jar', str(self.jar), '--run-root', str(self.root / 'runs'), '--'],
                                   start_new_session=True, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        child = None
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                ready = list((self.root / 'runs').glob('*/ready'))
                if ready:
                    child = int(ready[0].read_text())
                    break
                time.sleep(0.02)
            self.assertIsNotNone(child, 'child did not become ready')
            if group:
                os.killpg(process.pid, sig)
            else:
                process.send_signal(sig)
            try:
                _, stderr = process.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                self.fail('wrapper failed to terminate/reap child')
            self.assertEqual(process.returncode, 128 + sig, stderr)
            with self.assertRaises(ProcessLookupError):
                os.kill(child, 0)
            report = (self.runs()[0] / 'report.txt').read_text()
            self.assertIn('state=finished', report)
            self.assertIn('application_exit_status=' + str(128 + sig), report)
            self.assertIn('launcher_exit_status=' + str(128 + sig), report)
        finally:
            for pid in [child, process.pid]:
                if pid:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            process.communicate(timeout=5)

    def test_wrapper_term(self):
        self.check_signal(False, signal.SIGTERM)

    def test_group_term(self):
        self.check_signal(True, signal.SIGTERM)

    def test_wrapper_int(self):
        self.check_signal(False, signal.SIGINT)

    def test_group_int(self):
        self.check_signal(True, signal.SIGINT)

    def test_wrapper_hup(self):
        self.check_signal(False, signal.SIGHUP)

    def test_group_hup(self):
        self.check_signal(True, signal.SIGHUP)

    @unittest.skipUnless(os.environ.get('FREECOL_DIAGNOSTIC_JAVA'), 'set FREECOL_DIAGNOSTIC_JAVA for JVM signal probe')
    def test_real_jvm_wrapper_term(self):
        self.check_signal(False, signal.SIGTERM, real_java=True)

    @unittest.skipUnless(os.environ.get('FREECOL_DIAGNOSTIC_JAVA'), 'set FREECOL_DIAGNOSTIC_JAVA for JVM signal probe')
    def test_real_jvm_group_int(self):
        self.check_signal(True, signal.SIGINT, real_java=True)

    def test_stdin_preserved(self):
        self.java.write_text('#!/bin/bash\n[[ $1 != -version ]] || exit 0\n'
                             'read -r line\n[[ $line == stdin-canary ]]\n')
        result = subprocess.run(['bash', str(LAUNCHER), '--java', str(self.java),
                                 '--jar', str(self.jar), '--run-root', str(self.root / 'runs'), '--'],
                                input='stdin-canary\n', capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_level(self):
        self.assertEqual(self.run_launcher(level='secret-invalid').returncode, 2)

    def test_missing_jar_has_report(self):
        result = self.run_launcher(jar=self.root / 'missing.jar')
        self.assertNotEqual(result.returncode, 0)
        report = (self.runs()[0] / 'report.txt').read_text()
        self.assertIn('application_exit_status=not_started', report)
        self.assertIn('jar_sha256=unavailable', report)

    def test_preflight_failure_has_report(self):
        result = self.run_launcher(java=self.root / 'missing-java')
        self.assertNotEqual(result.returncode, 0)
        report = (self.runs()[0] / 'report.txt').read_text()
        self.assertIn('application_exit_status=not_started', report)
        self.assertIn('state=preflight_failed', report)
        self.assertIn(self.runs()[0].name, result.stderr)

    @unittest.skipUnless(os.environ.get('FREECOL_DIAGNOSTIC_JAR'), 'set FREECOL_DIAGNOSTIC_JAR for parser probe')
    def test_packaged_attached_parser(self):
        jar = Path(os.environ['FREECOL_DIAGNOSTIC_JAR']).resolve()
        java = os.environ.get('FREECOL_DIAGNOSTIC_JAVA', '/usr/lib/jvm/java-25-openjdk/bin/java')
        # Exercise the actual distribution parser directly, with every writable
        # application path confined to this test's temporary directory.
        dirs = []
        for kind in ['cache', 'config', 'data']:
            directory = self.root / kind
            directory.mkdir()
            dirs += ['--user-' + kind + '-directory', str(directory)]
        log = self.root / 'attached.log'
        env = {k: v for k, v in os.environ.items() if k not in
               ('JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'DISPLAY', 'WAYLAND_DISPLAY')}
        for kind in ['cache', 'config', 'data']:
            env['XDG_' + kind.upper() + '_HOME'] = str(self.root / kind)
        result = subprocess.run([java, '-jar', str(jar), '-log-file' + str(log),
                                 '-log-levelOFF', '--headless', *dirs], cwd=jar.parent,
                                env=env, capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(log.is_file(), result.stderr)
        self.assertNotIn('INFO', log.read_text())
        result = self.run_launcher(['-log-file' + str(log), '-log-levelOFF'], java=java, jar=jar)
        self.assertEqual(result.returncode, 2, result.stderr)

    @unittest.skipUnless(os.environ.get('FREECOL_DIAGNOSTIC_JAR'), 'set FREECOL_DIAGNOSTIC_JAR for packaged smoke')
    def test_packaged_jar(self):
        jar = Path(os.environ['FREECOL_DIAGNOSTIC_JAR']).resolve()
        java = os.environ.get('FREECOL_DIAGNOSTIC_JAVA', '/usr/lib/jvm/java-25-openjdk/bin/java')
        user_dirs = []
        for kind in ['cache', 'config', 'data']:
            directory = self.root / kind
            directory.mkdir()
            user_dirs += ['--user-' + kind + '-directory', str(directory)]
        # --version exits normally before JUL; bad CLI exits early; headless
        # without debug initializes JUL then deliberately exits with status 1.
        for args, status, native, level in [(['--version'], 0, False, 'INFO'),
                                            (['--not-a-freecol-option'], 1, False, 'INFO'),
                                            (['--headless', *user_dirs], 1, True, 'INFO'),
                                            (['--headless', *user_dirs], 1, True, 'OFF')]:
            before = set(self.runs()) if (self.root / 'runs').exists() else set()
            result = self.run_launcher(args, java=java, jar=jar, level=level)
            self.assertEqual(result.returncode, status, result.stderr)
            run, = set(self.runs()) - before
            report = (run / 'report.txt').read_text()
            self.assertIn('application_exit_status=' + str(status), report)
            self.assertIn('jar_sha256=' + hashlib.sha256(jar.read_bytes()).hexdigest(), report)
            if native:
                self.assertTrue((run / 'freecol.log').exists(), (run / 'output.log').read_text())
                self.assertGreater((run / 'freecol.log').stat().st_size, 0)
                log = (run / 'freecol.log').read_text()
                if level == 'INFO':
                    self.assertIn('INFO', log)
                else:
                    self.assertNotIn('INFO', log)
            self.assertIn(run.name, result.stderr)


if __name__ == '__main__':
    unittest.main()
