#!/usr/bin/env python3
"""Finalize root-POM analyzer reports with jdeps and the unchanged finding baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

import gate

NS = {'m': 'http://maven.apache.org/POM/4.0.0'}


def configuration(root, *, allow_drift=False):
    """The old profile is evidence only; all executable configuration is in pom.xml."""
    fixture = root / 'quality/tests/fixtures/m107-plugins.xml'
    old = ET.parse(fixture).getroot().findall('m:build/m:plugins/m:plugin', NS)
    profiles = ET.parse(root / 'pom.xml').getroot().findall('m:profiles/m:profile', NS)
    current = next(p for p in profiles if p.findtext('m:id', namespaces=NS) == 'quality')
    plugins = current.findall('m:build/m:plugins/m:plugin', NS)
    def shape(node):
        return (node.tag, (node.text or '').strip(), sorted(node.attrib.items()),
                [shape(n) for n in node if n.tag.split('}')[-1] != 'executions'])
    changed = []
    for previous in old:
        name = previous.findtext('m:artifactId', default='', namespaces=NS)
        candidates = [p for p in plugins if p.findtext('m:artifactId', namespaces=NS) == name]
        if len(candidates) != 1 or shape(previous) != shape(candidates[0]):
            changed.append(name)
    if changed and not allow_drift:
        raise ValueError(f'Quality configuration changed: {", ".join(changed)}; explicit baseline review required')
    result = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in (root / 'quality').glob('*.xml')}
    result['plugins.xml'] = hashlib.sha256(fixture.read_bytes()).hexdigest()
    if changed:
        result['root-quality-profile'] = hashlib.sha256(ET.tostring(current)).hexdigest()
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--java-home', type=Path, required=True)
    ap.add_argument('--coverage', choices=['true', 'false'], default='false')
    ap.add_argument('--reports-only', choices=['true', 'false'], default='false')
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    out = root / 'target/quality'
    # Never leave a previous successful decision after failure.
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    reports_only = args.reports_only == 'true'
    config = configuration(root, allow_drift=reports_only)
    work = out / 'work'
    sources = {}
    for source in sorted((root / 'src/main/java').rglob('*.java')):
        name = source.relative_to(root)
        dest = work / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        sources[str(name)] = hashlib.sha256(source.read_bytes()).hexdigest()
    reports = gate.required_reports(args.coverage == 'true')
    for name in reports:
        if name.startswith('work/'):
            source = root / name.removeprefix('work/')
            dest = out / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
    for source in (root / 'target/surefire-reports').glob('TEST-*.xml'):
        name = 'work/target/surefire-reports/' + source.name
        dest = out / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        reports.append(name)
    jars = sorted((root / 'target/freecol/jars').glob('*.jar'))
    if not jars:
        raise ValueError('Missing runtime jars')
    common = [str(args.java_home / 'bin/jdeps'), '--multi-release', '25', '--class-path', os.pathsep.join(map(str, jars))]
    inputs = [str(root / 'target/classes')] + list(map(str, jars))
    manifest = {'sources': sources, 'quality_config': config, 'commands': [],
                'java_home': str(args.java_home), 'coverage_required': args.coverage == 'true',
                'reports_only': reports_only}
    for kind, flags in [('missing', ['--missing-deps']), ('internals', ['--jdk-internals']), ('dependencies', ['-verbose:class', '-filter:none'])]:
        cmd = common + flags + inputs
        with (out / f'jdeps-{kind}.txt').open('w') as stream:
            result = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT)
        manifest['commands'].append({'argv': cmd, 'returncode': result.returncode})
        if result.returncode:
            raise ValueError(f'jdeps {kind} failed ({result.returncode})')
    manifest['report_hashes'] = {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in reports}
    manifest['complete'] = True
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    findings = gate.collect(out, work)
    (out / 'findings.json').write_text(json.dumps(findings, indent=2) + '\n')
    if reports_only:
        print('Reports only: baseline gate not run')
    else:
        print(json.dumps(gate.check(out, root / 'quality/baseline.json', root / 'quality/approvals.json'), indent=2))


if __name__ == '__main__':
    main()
