#!/usr/bin/env python3
"""Real Checkstyle regression: remove one old violation, add one new, same total."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gate

ap = argparse.ArgumentParser()
ap.add_argument('--maven', required=True)
ap.add_argument('--maven-repo', required=True)
ap.add_argument('--output', type=Path, required=True)
args = ap.parse_args()
root = args.output.resolve()
root.mkdir(parents=True, exist_ok=False)
(root / 'src').mkdir()
quality = Path(__file__).resolve().parents[1]
(root / 'quality').symlink_to(quality, target_is_directory=True)
ET.register_namespace('', 'http://maven.apache.org/POM/4.0.0')
ns = '{http://maven.apache.org/POM/4.0.0}'
plugin = next(p for p in ET.parse(quality.parent / 'pom.xml').getroot().find(ns+'profiles').find("%sprofile[%sid='quality']" % (ns, ns)).find(ns+'build').find(ns+'plugins') if p.find(ns+'artifactId').text == 'maven-checkstyle-plugin')
pom = ET.fromstring('<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion><groupId>probe</groupId><artifactId>probe</artifactId><version>1</version><build><sourceDirectory>src</sourceDirectory><plugins/></build></project>')
pom.find(ns+'build').find(ns+'plugins').append(plugin)
ET.ElementTree(pom).write(root/'pom.xml')
env = dict(os.environ)
results = []
for stage, bad in [('before', 'A'), ('after', 'B')]:
    for name in ['A', 'B']:
        (root/'src'/f'{name}.java').write_text(f'public class {name} {{\n' + ('\t' if bad == name else '    ') + 'int value;\n}\n')
    cmd = [args.maven, '-o', '-B', '-ntp', '-Dmaven.repo.local='+args.maven_repo, 'org.apache.maven.plugins:maven-checkstyle-plugin:3.6.0:checkstyle']
    with (root/f'{stage}.log').open('w') as stream:
        subprocess.run(cmd, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
    report = root/'target/checkstyle-result.xml'
    (root/f'{stage}.xml').write_bytes(report.read_bytes())
    def relative(name):
        return Path(name).relative_to(root).as_posix()
    def context(path, line):
        lines = (root/path).read_text().splitlines(); start=int(line)
        return '\n'.join(x.strip() for x in lines[max(0,start-2):min(len(lines),start+1)])
    records = gate.checkstyle_findings(report, relative, context)
    results.append({gate.finding_key('checkstyle', data)+':1' for data, _ in records})
assert len(results[0]) == len(results[1]) == 1, results
new = gate.compare(results[0], results[1], {})
assert len(new) == 1, 'Gate incorrectly accepted equal-count replacement'
assert gate.compare(results[0], results[1], {new[0]: 'Explicit regression test approval'}) == []
(root/'regression.json').write_text(json.dumps({'status':'pass','before_ids':sorted(results[0]),'after_ids':sorted(results[1]),'new_ids':new,'unapproved_gate':'fail','approved_gate':'pass','commands':cmd},indent=2)+'\n')
print('PASS: real analyzer replacement blocked despite equal totals')
