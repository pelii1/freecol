#!/usr/bin/env python3
"""Isolated M1.07 measurements. Never writes the checked-in baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def inventory(root):
    src = root / ('src/main/java' if (root / 'src/main/java').is_dir() else 'src')
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(src.rglob('*.java'))}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', type=Path, required=True, help='New, nonexistent output directory')
    ap.add_argument('--maven', default='./mvnw', help='Optional cached Maven 3.9.16 executable')
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--maven-repo', type=Path, required=True, help='Writable Maven repository seeded per M1.02')
    ap.add_argument('--reports-only', action='store_true', help='Collect without baseline comparison; explicit bootstrap only')
    args = ap.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    work = out / 'work'
    work.mkdir()
    before = inventory(ROOT)
    for name in ['src', 'test', 'quality', '.mvn', 'build-support']:
        if (ROOT / name).exists():
            shutil.copytree(ROOT / name, work / name, ignore=shutil.ignore_patterns('__pycache__'))
    for name in ['data', 'schema', 'jars', 'build']:
        (work / name).symlink_to(ROOT / name, target_is_directory=True)
    for name in ['pom.xml', 'mvnw', 'LICENSE']:
        shutil.copy2(ROOT / name, work / name)
    if before != inventory(work) or before != inventory(ROOT):
        raise RuntimeError('Production sources changed during snapshot; retry after relocation')
    env = dict(os.environ)
    env['ALSA_CONFIG_PATH'] = '/dev/null'
    manifest = {'sources': before, 'commands': []}
    def run(cmd, log):
        with (out / log).open('w') as stream:
            result = subprocess.run(cmd, cwd=work, env=env, stdout=stream, stderr=subprocess.STDOUT)
        manifest['commands'].append({'argv': cmd, 'log': log, 'returncode': result.returncode})
        (out / 'runner.json').write_text(json.dumps(manifest, indent=2) + '\n')
        return result.returncode
    code = run([args.maven, *(['-o'] if args.offline else []), '-B', '-ntp',
         '-Dmaven.repo.local=' + str(args.maven_repo.resolve()),
         *(['-Dfreecol.quality.reportsOnly=true'] if args.reports_only else []),
         '-Pcoverage,quality', 'clean', 'verify'], 'maven.log')
    for name in ['manifest.json', 'findings.json', 'gate-result.json',
                 'jdeps-missing.txt', 'jdeps-internals.txt', 'jdeps-dependencies.txt']:
        report = work / 'target/quality' / name
        if report.is_file():
            shutil.copy2(report, out / name)
    if code:
        raise SystemExit(f'{out / "maven.log"}: command failed ({code})')
    expected = 'findings.json' if args.reports_only else 'gate-result.json'
    if not (out / expected).is_file():
        raise SystemExit(f'Missing expected evidence: {out / expected}')
    print(out)

if __name__ == '__main__':
    main()
