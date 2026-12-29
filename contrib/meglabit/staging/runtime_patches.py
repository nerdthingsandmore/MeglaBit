#!/usr/bin/env python3
"""Repeat an offline Ubuntu Noble OCI USN patch check for an exact private wallet."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_revision import inspect, read_files, require

OVAL = 'http://oval.mitre.org/XMLSchema/oval-definitions-5'
RESULTS = 'http://oval.mitre.org/XMLSchema/oval-results-5'
COMMON = 'http://oval.mitre.org/XMLSchema/oval-common-5'
INDEPENDENT = OVAL+'#independent'
NS = {'o': OVAL, 'i': INDEPENDENT, 'r': RESULTS, 'c': COMMON}
PATTERN_SUFFIX = r'(?::\w+|)\s+(.*)$'
MAX_XML = 192*1024*1024


def checked_xml(blob):
    require(len(blob) <= MAX_XML and b'<!DOCTYPE' not in blob.upper()
            and b'<!ENTITY' not in blob.upper(), 'unsupported or excessive XML')
    return ET.fromstring(blob)


def manifest_packages(blob):
    require(0 < len(blob) <= 256*1024, 'missing or excessive runtime manifest')
    packages = {}
    for line in blob.decode('ascii').splitlines():
        fields = line.split()
        require(len(fields) == 2, 'invalid runtime entry')
        name, version = fields
        require(re.fullmatch(r'[a-z0-9][a-z0-9+.-]*:amd64', name)
                and re.fullmatch(r'[0-9][A-Za-z0-9.+:~\-]*', version), 'invalid runtime package or version')
        require(name not in packages, 'duplicate runtime package')
        packages[name] = version
    require(0 < len(packages) <= 2048, 'invalid runtime package count')
    return packages


def feed_record(blob, expected_digest, now):
    require(re.fullmatch('[a-f0-9]{64}', expected_digest)
            and sha256(blob).hexdigest() == expected_digest, 'feed digest mismatch')
    root = checked_xml(blob)
    require(root.tag == '{'+OVAL+'}oval_definitions', 'expected an OVAL definitions feed')
    stamp = root.findtext('o:generator/c:timestamp', namespaces=NS)
    require(stamp is not None, 'feed timestamp missing')
    try:
        created = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError('invalid feed timestamp') from exc
    require(timedelta(minutes=-5) <= now-created <= timedelta(days=7), 'feed is stale or from the future')

    def index(section, element):
        group = root.find('o:'+section, NS)
        require(group is not None and len(group) > 0, 'missing feed '+section)
        result = {}
        for entry in group:
            key = entry.get('id', '')
            require(entry.tag == element and key.startswith('oval:com.ubuntu.noble:')
                    and key not in result, 'unsupported or duplicate feed '+section)
            result[key] = entry
        return result

    definitions = index('definitions', '{'+OVAL+'}definition')
    objects = index('objects', '{'+INDEPENDENT+'}textfilecontent54_object')
    tests = index('tests', '{'+INDEPENDENT+'}textfilecontent54_test')
    variables = index('variables', '{'+OVAL+'}constant_variable')
    states = index('states', '{'+INDEPENDENT+'}textfilecontent54_state')
    package_sets = {}
    kernel_patterns = []
    for key, entry in variables.items():
        names = set()
        values = entry.findall('o:value', NS)
        for value in values:
            pattern = value.text or ''
            require(pattern.startswith('^') and pattern.endswith(PATTERN_SUFFIX), 'unsupported package pattern')
            encoded = pattern[1:-len(PATTERN_SUFFIX)]
            # Canonical also groups versioned kernel image names. Those rules
            # still read only manifest; retain their pattern for exact coverage.
            if encoded.startswith('linux-image-'):
                require(len(encoded) <= 200 and set(encoded) <=
                        set('abcdefghijklmnopqrstuvwxyz0123456789-\\.+():?|'), 'unsupported kernel package pattern')
                try:
                    kernel_patterns.append(re.compile('^(?:'+encoded+')$'))
                except re.error as exc:
                    raise ValueError('invalid kernel package pattern') from exc
                continue
            require(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]|\\[+.-])*', encoded),
                    'unsupported package name pattern')
            name = re.sub(r'\\([+.-])', r'\1', encoded)
            names.add(name)
        require(bool(values), 'empty package pattern variable')
        package_sets[key] = names
    object_packages = {}
    for key, entry in objects.items():
        require(entry.findtext('i:path', namespaces=NS) == '.'
                and entry.findtext('i:filename', namespaces=NS) == 'manifest'
                and entry.find('i:filepath', NS) is None, 'feed reads outside the runtime manifest')
        pattern = entry.find('i:pattern', NS)
        require(pattern is not None and pattern.get('var_ref') in package_sets, 'unresolved package variable')
        require({e.tag for e in entry} <= {'{'+INDEPENDENT+'}'+name
                for name in ('path', 'filename', 'pattern', 'instance')}, 'unsupported object traversal')
        object_packages[key] = package_sets[pattern.get('var_ref')]
    test_packages = {}
    for key, entry in tests.items():
        obj = entry.find('i:object', NS)
        refs = entry.findall('i:state', NS)
        require(obj is not None and obj.get('object_ref') in object_packages
                and bool(refs) and all(e.get('state_ref') in states for e in refs), 'unresolved test input')
        test_packages[key] = object_packages[obj.get('object_ref')]
    notices = {}
    control = None
    covered = set().union(*package_sets.values())
    for key, entry in definitions.items():
        require(entry.get('class') == 'patch', 'expected patch definitions')
        platforms = entry.findall('o:metadata/o:affected/o:platform', NS)
        require(platforms and all(p.text == 'Ubuntu 24.04 LTS' for p in platforms), 'wrong feed platform')
        criteria = entry.findall('.//o:criterion', NS)
        require(bool(criteria) and all(e.get('test_ref') in test_packages for e in criteria), 'unresolved definition test')
        require(entry.find('.//o:extend_definition', NS) is None, 'unsupported extended definition')
        refs = entry.findall('o:metadata/o:reference[@source="USN"]', NS)
        require(len(refs) == 1 and re.fullmatch(r'USN-[0-9]+-[0-9]+', refs[0].get('ref_id', '')),
                'invalid USN reference')
        notice = refs[0].get('ref_id')
        require(refs[0].get('ref_url') == 'https://ubuntu.com/security/notices/'+notice, 'invalid USN URL')
        notices[key] = {'notice': notice, 'url': refs[0].get('ref_url'), 'definition_version': entry.get('version')}
        if control is None and len(criteria) == 1 and 'libc6' in test_packages[criteria[0].get('test_ref')]:
            control = key
    require(control is not None, 'no supported libc control definition')
    return {'timestamp': stamp, 'definitions': notices, 'package_rules': covered,
            'kernel_patterns': kernel_patterns, 'control': control}


def result_values(blob, expected, selected=None):
    root = checked_xml(blob)
    require(root.tag == '{'+RESULTS+'}oval_results', 'expected OVAL scan results')
    systems = root.findall('r:results/r:system', NS)
    require(len(systems) == 1, 'expected one evaluated system')
    entries = systems[0].findall('r:definitions/r:definition', NS)
    selected = set(expected) if selected is None else set(selected)
    require(selected and selected <= set(expected), 'invalid selected definitions')
    values = {}
    for entry in entries:
        key = entry.get('definition_id')
        require(key in expected and key not in values, 'unexpected or duplicate definition result')
        require(entry.get('version') == expected[key]['definition_version'], 'result definition version mismatch')
        allowed = ('true', 'false') if key in selected else ('not evaluated',)
        require(entry.get('result') in allowed, 'incomplete or unexpected definition evaluation')
        values[key] = entry.get('result')
    require(set(values) == set(expected), 'missing definition results')
    return values


def scan(args):
    now = datetime.now(timezone.utc)
    require(os.geteuid() != 0, 'run as a regular user')
    require(args.feed.is_file() and not args.feed.is_symlink()
            and args.feed.stat().st_size <= MAX_XML, 'invalid feed file')
    feed = feed_record(args.feed.read_bytes(), args.feed_sha256, now)
    artifact = inspect(args.package, args.revision, args.sha256)
    require(artifact['package'] == 'meglabit-qt-regtest-linux-x86_64', 'expected the Ubuntu desktop archive')
    package_bytes = args.package.read_bytes()
    require(sha256(package_bytes).hexdigest() == args.sha256, 'package changed during preparation')
    _, files = read_files(package_bytes)
    runtime = files.get('RUNTIME.txt', b'')
    packages = manifest_packages(runtime)
    require('libc6:amd64' in packages, 'runtime missing libc control package')
    require(args.oscap.is_absolute() and args.oscap.is_file() and os.access(args.oscap, os.X_OK), 'invalid scanner path')
    args.output.mkdir(mode=0o700)
    work = args.output.resolve()
    # Retain the exact verified feed used by every scanner invocation.
    source = work/'feed.xml'
    source.write_bytes(args.feed.read_bytes())
    require(sha256(source.read_bytes()).hexdigest() == args.feed_sha256, 'feed changed during preparation')
    scanner = str(args.oscap)

    def execute(arguments, directory, log):
        with log.open('xb') as stream:
            subprocess.run([scanner, *arguments], cwd=directory, stdout=stream,
                           stderr=subprocess.STDOUT, check=True, timeout=600)

    execute(['oval', 'validate', '--skip-schematron', str(source)], work, work/'validation.log')
    control = feed['control']
    for name, content, expected in (
        ('old-control', b'libc6:amd64\t0:0\n', 'true'),
        ('empty-control', b'', 'false'),
    ):
        directory = work/name
        directory.mkdir(mode=0o700)
        (directory/'manifest').write_bytes(content)
        execute(['oval', 'eval', '--id', control, '--results', str(directory/'results.xml'), str(source)],
                directory, directory/'evaluation.log')
        values = result_values((directory/'results.xml').read_bytes(), feed['definitions'], {control})
        require(values[control] == expected, name+' did not produce the expected result')
    directory = work/'recorded'
    directory.mkdir(mode=0o700)
    (directory/'manifest').write_bytes(runtime)
    execute(['oval', 'eval', '--results', str(directory/'results.xml'), str(source)],
            directory, directory/'evaluation.log')
    values = result_values((directory/'results.xml').read_bytes(), feed['definitions'])
    flagged = [dict(definition=key, **feed['definitions'][key]) for key in sorted(values) if values[key] == 'true']
    matched = sorted(p for p in packages if p.split(':')[0] in feed['package_rules']
                     or any(pattern.fullmatch(p.split(':')[0]) for pattern in feed['kernel_patterns']))
    missing = sorted(set(packages)-set(matched))
    report = {'schema': 'meglabit-runtime-patch-recheck-v1', 'created_utc': now.isoformat(),
              'status': 'patches_required' if flagged else 'no_published_patch_matches',
              'release_security_approval': None, 'artifact': artifact,
              'feed_timestamp': feed['timestamp'], 'feed_sha256': args.feed_sha256,
              'runtime_manifest_sha256': sha256(runtime).hexdigest(),
              'runtime_packages': len(packages), 'matched_packages': matched, 'no_usn_rule': missing,
              'evaluation_counts': dict(Counter(values.values())),
              'controls_passed': True, 'control_definition': control,
              'source_level_notices': flagged,
              'limitations': ['Source-package patch signals require binary and application triage.',
                              'A missing USN rule or false result does not prove absence of vulnerabilities.',
                              'This check never grants release security approval.']}
    temporary = work/'report.tmp'
    temporary.write_text(json.dumps(report, indent=2)+'\n')
    temporary.replace(work/'report.json')
    print(f"Completed {len(values)} definitions, {len(flagged)} source-level patch signals, "
          f"{len(missing)} runtime packages without USN rules. Release security approval remains separate.")
    return 2 if flagged else 3 if missing else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--feed', type=Path, required=True)
    parser.add_argument('--feed-sha256', required=True)
    parser.add_argument('--oscap', type=Path, default=Path('/usr/bin/oscap'))
    parser.add_argument('--output', type=Path, required=True, help='new private evidence directory')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        return scan(args)
    except (OSError, ValueError, UnicodeError, EOFError, tarfile.TarError, zipfile.BadZipFile,
            ET.ParseError, subprocess.SubprocessError) as exc:
        print('Patch recheck incomplete: '+str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
