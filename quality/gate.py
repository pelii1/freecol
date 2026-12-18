#!/usr/bin/env python3
"""Fail-closed, per-finding quality gate; baseline updates are always manual."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


REPORTS = ['work/target/pmd.xml', 'work/target/cpd.xml', 'work/target/spotbugsXml.xml',
           'work/target/checkstyle-result.xml', 'work/target/site/jacoco/jacoco.xml',
           'jdeps-missing.txt', 'jdeps-internals.txt', 'jdeps-dependencies.txt']

def required_reports(coverage=True):
    return [name for name in REPORTS if coverage or '/jacoco/' not in name]


def compare(baseline, current, approvals):
    if not isinstance(approvals, dict) or any(not isinstance(v, str) or not v.strip() for v in approvals.values()):
        raise ValueError('Each approved ID requires a nonempty review reason')
    return sorted(current - baseline - approvals.keys())


def xml(path, tag):
    root = ET.parse(path).getroot()
    for node in root.iter():
        node.tag = node.tag.split('}')[-1]
    if root.tag != tag:
        raise ValueError(f'{path}: expected {tag}, got {root.tag}')
    for node in root.iter():
        if node.tag.lower() in {'error', 'processingerror', 'configerror', 'exception', 'missingclass', 'analysiserror'}:
            # Checkstyle calls ordinary violations "error"; exceptions remain fatal.
            if tag == 'checkstyle' and node.tag == 'error' and node.get('source', '').startswith('com.puppycrawl.tools.checkstyle.checks.'):
                continue
            raise ValueError(f'{path}: processing error: {ET.tostring(node, encoding="unicode")}')
    return root


def checkstyle_findings(report, relative, context):
    cs = xml(report, 'checkstyle')
    if not cs.findall('file'):
        raise ValueError('Checkstyle analyzed no files')
    findings = []
    for file in cs.findall('file'):
        path = relative(file.attrib['name'])
        for e in file.findall('error'):
            findings.append(({'path': path, 'rule': e.attrib['source'], 'message': e.attrib['message'],
                              'code': context(path, e.attrib['line'])}, int(e.attrib['line'])))
    return findings


def finding_key(tool, data):
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=True)
    return tool + ':' + hashlib.sha256(canonical.encode()).hexdigest()


def collect(out, work):
    manifest = json.loads((out / 'manifest.json').read_text())
    if manifest.get('complete') is not True or not manifest.get('commands') or any(c['returncode'] != 0 for c in manifest['commands']):
        raise ValueError('Incomplete or failed analyzer run')
    hashes = manifest.get('report_hashes', {})
    if not set(required_reports(manifest.get('coverage_required', True))).issubset(hashes):
        raise ValueError('Missing report integrity manifest')
    for name, digest in hashes.items():
        if hashlib.sha256((out / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Broken or changed report: {name}')
    sources = manifest['sources']
    if not sources:
        raise ValueError('Empty production source inventory')
    for path, digest in sources.items():
        if hashlib.sha256((work / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f'Source changed since measurement: {path}')
    findings = []
    occurrences = Counter()
    def relative(name):
        p = Path(name)
        if p.is_absolute():
            matches = [name for name in sources if p.as_posix().endswith('/' + name)]
            if len(matches) != 1:
                raise ValueError(f'Ambiguous report source: {name}')
            p = Path(matches[0])
        result = p.as_posix()
        if result not in sources:
            raise ValueError(f'Uninventoried source: {name}')
        return result
    def context(path, start, end=None):
        lines = (work / path).read_text().splitlines()
        start = int(start)
        end = int(end or start)
        if start < 1 or end < start or end > len(lines):
            raise ValueError(f'Invalid source location: {path}:{start}-{end}')
        return '\n'.join(line.strip() for line in lines[max(0, start-2):min(len(lines), end+1)])
    def add(tool, data, location=None):
        key = finding_key(tool, data)
        occurrences[key] += 1
        findings.append({'id': f'{key}:{occurrences[key]}', 'tool': tool, 'context': data, 'location': location})
    target = work / 'target'
    pmd = xml(target / 'pmd.xml', 'pmd')
    for file in pmd.findall('file'):
        path = relative(file.attrib['name'])
        for v in file.findall('violation'):
            add('pmd', {'path': path, 'rule': v.attrib['rule'], 'message': ' '.join((v.text or '').split()),
                        'symbol': [v.get(k, '') for k in ('package', 'class', 'method', 'variable')],
                        'code': context(path, v.attrib['beginline'], v.get('endline'))}, int(v.attrib['beginline']))
    cpd = xml(target / 'cpd.xml', 'pmd-cpd')
    if {relative(f.attrib['path']) for f in cpd.findall('file')} != set(sources):
        raise ValueError('CPD source coverage differs from production inventory')
    for dup in cpd.findall('duplication'):
        blocks = []
        for f in dup.findall('file'):
            path = relative(f.attrib['path'])
            blocks.append({'path': path, 'code': context(path, f.attrib['line'], int(f.attrib['line']) + int(dup.attrib['lines']) - 1)})
        if len(blocks) < 2:
            raise ValueError('Broken CPD duplication')
        add('cpd', {'blocks': sorted(blocks, key=lambda x: (x['path'], x['code'])), 'tokens': dup.attrib['tokens']})
    cs_inventory = xml(target / 'checkstyle-result.xml', 'checkstyle')
    if {relative(f.attrib['name']) for f in cs_inventory.findall('file')} != set(sources):
        raise ValueError('Checkstyle source coverage differs from production inventory')
    for data, line in checkstyle_findings(target / 'checkstyle-result.xml', relative, context):
        add('checkstyle', data, line)
    sb = xml(target / 'spotbugsXml.xml', 'BugCollection')
    errors = sb.find('Errors')
    summary = sb.find('FindBugsSummary')
    if errors is None or any(int(errors.get(k, '-1')) != 0 for k in ['errors', 'missingClasses']) or summary is None or int(summary.get('total_classes', '0')) <= 0:
        raise ValueError('SpotBugs incomplete analysis')
    for bug in sb.findall('BugInstance'):
        src = bug.find('SourceLine')
        source = src.get('sourcepath') if src is not None else None
        matches = [p for p in sources if source and p.endswith('/' + source)]
        if len(matches) != 1 or not bug.get('instanceHash'):
            raise ValueError('SpotBugs finding lacks unique source/hash')
        add('spotbugs', {'path': matches[0], 'rule': bug.attrib['type'], 'instanceHash': bug.attrib['instanceHash'],
                         'symbols': [dict(n.attrib) for n in bug if n.tag in ('Class', 'Method', 'Field')]})
    for kind in ['missing', 'internals', 'dependencies']:
        content = (out / f'jdeps-{kind}.txt').read_text()
        diagnostics = content.replace('Warning: JDK internal APIs are unsupported and private to JDK implementation that are', '')
        if re.search(r'(?im)^(error:|exception|warning:)', diagnostics):
            raise ValueError(f'jdeps {kind}: diagnostic error')
        if content.strip() and '->' not in content:
            raise ValueError(f'Unrecognized jdeps {kind} report')
        if kind == 'dependencies':
            if '->' not in content:
                raise ValueError('Empty jdeps dependency report')
            continue
        for line in content.splitlines():
            if line.startswith(' ') and '->' in line and (kind == 'missing' and 'not found' in line or kind == 'internals' and re.search(r'JDK (removed )?internal API', line)):
                add('jdeps-' + kind, {'edge': ' '.join(line.split())})
    if manifest.get('coverage_required', True):
        coverage = xml(target / 'site/jacoco/jacoco.xml', 'report')
        if not coverage.findall('package/class') or not any(c.get('type') == 'LINE' and int(c.get('covered', '0')) > 0 for c in coverage.findall('counter')):
            raise ValueError('Empty coverage report')
    suites = list((target / 'surefire-reports').glob('TEST-*.xml'))
    if not suites:
        raise ValueError('Missing test reports')
    tests = 0
    for path in suites:
        suite = xml(path, 'testsuite')
        tests += int(suite.attrib['tests'])
        if any(int(suite.get(k, '-1')) != 0 for k in ['errors', 'failures', 'skipped']):
            raise ValueError('Failed/skipped reference tests')
    if tests != 439:
        raise ValueError(f'Expected 439 reference tests, got {tests}')
    return sorted(findings, key=lambda f: f['id'])


def ids(findings):
    result = {f['id'] for f in findings}
    if len(result) != len(findings):
        raise ValueError('Duplicate finding IDs')
    return result


def check(out, baseline_path, approvals_path):
    (out / 'gate-result.json').unlink(missing_ok=True)
    current = collect(out, out / 'work')
    baseline = json.loads(baseline_path.read_text())
    if baseline.get('schema') != 1 or baseline.get('status') != 'established':
        raise ValueError('Baseline has not been established')
    manifest = json.loads((out / 'manifest.json').read_text())
    if baseline.get('quality_config') != manifest.get('quality_config') or not manifest.get('quality_config'):
        raise ValueError('Quality configuration changed; explicit baseline review required')
    old = ids(baseline['findings'])
    now = ids(current)
    new = compare(old, now, json.loads(approvals_path.read_text()))
    result = {'status': 'fail' if new else 'pass', 'new_ids': new, 'resolved_ids': sorted(old - now),
              'counts': dict(Counter(f['tool'] for f in current))}
    (out / 'gate-result.json').write_text(json.dumps(result, indent=2) + '\n')
    if new:
        raise ValueError(f'{len(new)} unapproved new IDs; see {out}/gate-result.json')
    return result

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('report', type=Path)
    ap.add_argument('--baseline', type=Path, default=Path(__file__).with_name('baseline.json'))
    ap.add_argument('--approvals', type=Path, default=Path(__file__).with_name('approvals.json'))
    args = ap.parse_args()
    try:
        print(json.dumps(check(args.report.resolve(), args.baseline, args.approvals), indent=2))
    except (ValueError, KeyError, OSError, ET.ParseError) as error:
        ap.exit(1, f'QUALITY GATE FAILED: {error}\n')
