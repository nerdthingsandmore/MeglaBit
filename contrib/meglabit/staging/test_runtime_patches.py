"""Fail-closed checks for feed freshness, package manifests and scan completion."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest

from runtime_patches import feed_record, manifest_packages, result_values

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
LIBC = 'oval:com.ubuntu.noble:def:1'
QT = 'oval:com.ubuntu.noble:def:2'


def fixture():
    definitions = []
    tests = []
    objects = []
    states = []
    variables = []
    for number, package in ((1, 'libc6'), (2, 'libqt5core5t64')):
        prefix = 'oval:com.ubuntu.noble:'
        definitions.append(f'''<definition id="{prefix}def:{number}" version="1" class="patch">
          <metadata><affected><platform>Ubuntu 24.04 LTS</platform></affected>
          <reference source="USN" ref_id="USN-{number}-1" ref_url="https://ubuntu.com/security/notices/USN-{number}-1"/></metadata>
          <criteria><criterion test_ref="{prefix}tst:{number}"/></criteria></definition>''')
        tests.append(f'''<i:textfilecontent54_test id="{prefix}tst:{number}">
          <i:object object_ref="{prefix}obj:{number}"/><i:state state_ref="{prefix}ste:{number}"/>
          </i:textfilecontent54_test>''')
        objects.append(f'''<i:textfilecontent54_object id="{prefix}obj:{number}">
          <i:path>.</i:path><i:filename>manifest</i:filename><i:pattern var_ref="{prefix}var:{number}"/>
          <i:instance>1</i:instance></i:textfilecontent54_object>''')
        states.append(f'<i:textfilecontent54_state id="{prefix}ste:{number}"/>')
        variables.append(fr'''<constant_variable id="{prefix}var:{number}">
          <value>^{package}(?::\w+|)\s+(.*)$</value></constant_variable>''')
    return ('''<oval_definitions xmlns="http://oval.mitre.org/XMLSchema/oval-definitions-5"
        xmlns:i="http://oval.mitre.org/XMLSchema/oval-definitions-5#independent"
        xmlns:c="http://oval.mitre.org/XMLSchema/oval-common-5">
        <generator><c:timestamp>2026-12-25T12:00:00</c:timestamp></generator>'''+
        ''.join(f'<{name}>'+''.join(items)+f'</{name}>' for name, items in
                (('definitions', definitions), ('tests', tests), ('objects', objects),
                 ('states', states), ('variables', variables)))+'</oval_definitions>').encode()


def feed(blob=None, now=NOW):
    blob = fixture() if blob is None else blob
    return feed_record(blob, sha256(blob).hexdigest(), now)


def results(entries):
    return ('''<oval_results xmlns="http://oval.mitre.org/XMLSchema/oval-results-5">
      <results><system><definitions>'''+''.join(entries)+
      '</definitions></system></results></oval_results>').encode()


def entry(key=LIBC, value='false', version='1'):
    return f'<definition definition_id="{key}" result="{value}" version="{version}"/>'


class RuntimePatches(unittest.TestCase):
    def test_isolated_cli_startup(self):
        result = subprocess.run([sys.executable, '-IB', str(Path(__file__).with_name('runtime_patches.py')), '--help'],
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--feed-sha256', result.stdout)

    def test_valid_feed_and_control(self):
        record = feed()
        self.assertEqual(record['control'], LIBC)
        self.assertEqual(record['package_rules'], {'libc6', 'libqt5core5t64'})
        self.assertEqual(len(record['definitions']), 2)

    def test_pin_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            feed_record(fixture(), '0'*64, NOW)

    def test_stale_and_future_feed(self):
        for offset in (timedelta(days=9), timedelta(days=-2)):
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, 'stale or from the future'):
                feed(now=NOW+offset)

    def test_boundary_feed_age(self):
        self.assertTrue(feed(now=NOW+timedelta(days=6)))
        with self.assertRaises(ValueError):
            feed(now=NOW+timedelta(days=6, seconds=1))

    def test_manifest_traversal_and_unresolved_inputs(self):
        for before, after in ((b'<i:path>.</i:path>', b'<i:path>/etc</i:path>'),
                              (b'<i:filename>manifest', b'<i:filename>passwd'),
                              (b'var:1"', b'var:missing"'),
                              (b'tst:1"/', b'tst:missing"/'),
                              (b'<i:instance>1', b'<i:behaviors recurse="symlinks"/><i:instance>1')):
            with self.subTest(after=after), self.assertRaises(ValueError):
                feed(fixture().replace(before, after, 1))

    def test_wrong_platform_and_nonpatch_feed(self):
        for before, after in ((b'Ubuntu 24.04 LTS', b'Ubuntu 22.04 LTS'),
                              (b'class="patch"', b'class="vulnerability"')):
            with self.subTest(after=after), self.assertRaises(ValueError):
                feed(fixture().replace(before, after))

    def test_untrusted_patterns_and_notice_url(self):
        for before, after in ((b'^libc6(', b'^.*('),
                              (b'https://ubuntu.com/security/notices/USN-1-1', b'https://example.invalid/USN-1-1')):
            with self.subTest(after=after), self.assertRaises(ValueError):
                feed(fixture().replace(before, after))

    def test_escaped_package_punctuation(self):
        for encoded, decoded in ((br'libstdc\+\+6', 'libstdc++6'),
                                 (br'libboost\-filesystem1\.83\.0', 'libboost-filesystem1.83.0')):
            record = feed(fixture().replace(b'^libqt5core5t64(', b'^'+encoded+b'('))
            self.assertIn(decoded, record['package_rules'])
        for encoded in (br'libstdc++6', br'libc\w', br'libc.*', br'libc\d'):
            with self.subTest(encoded=encoded), self.assertRaises(ValueError):
                feed(fixture().replace(b'^libqt5core5t64(', b'^'+encoded+b'('))

    def test_kernel_package_patterns(self):
        encoded = br'linux-image-(?:unsigned-)?6\.8\.0\-\d+(?:\-generic|\-generic\-64k)'
        record = feed(fixture().replace(b'^libqt5core5t64(', b'^'+encoded+b'('))
        pattern, = record['kernel_patterns']
        self.assertIsNotNone(pattern.fullmatch('linux-image-6.8.0-99-generic'))
        self.assertIsNone(pattern.fullmatch('libqt5core5t64'))

    def test_doctype_and_entities(self):
        for prefix in (b'<!DOCTYPE oval_definitions []>', b'<!ENTITY external SYSTEM "file:///etc/passwd">'):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                feed(prefix+fixture())

    def test_runtime_manifest(self):
        self.assertEqual(manifest_packages(b'libc6:amd64\t2.39-0ubuntu8.14\n'),
                         {'libc6:amd64': '2.39-0ubuntu8.14'})

    def test_invalid_runtime_manifest(self):
        for blob in (b'', b'libc6:amd64 1\nlibc6:amd64 2\n', b'libc6:arm64 1\n',
                     b'../libc6:amd64 1\n', b'libc6:amd64 unknown\n', b'libc6:amd64 1 extra\n'):
            with self.subTest(blob=blob), self.assertRaises(ValueError):
                manifest_packages(blob)

    def test_complete_results(self):
        expected = feed()['definitions']
        self.assertEqual(result_values(results([entry(), entry(QT, 'true')]), expected),
                         {LIBC: 'false', QT: 'true'})

    def test_selected_control_results(self):
        expected = feed()['definitions']
        blob = results([entry(value='true'), entry(QT, 'not evaluated')])
        self.assertEqual(result_values(blob, expected, {LIBC})[LIBC], 'true')
        with self.assertRaises(ValueError):
            result_values(blob, expected)
        for qt_value in ('true', 'false', 'unknown'):
            with self.subTest(qt_value=qt_value), self.assertRaises(ValueError):
                result_values(results([entry(value='true'), entry(QT, qt_value)]), expected, {LIBC})

    def test_missing_or_duplicate_results(self):
        for entries in ([], [entry()], [entry(), entry(), entry(QT)]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                result_values(results(entries), feed()['definitions'])

    def test_unknown_error_or_unexpected_results(self):
        for value in ('unknown', 'error', 'not evaluated', 'not applicable'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                result_values(results([entry(), entry(QT, value)]), feed()['definitions'])
        with self.assertRaises(ValueError):
            result_values(results([entry(), entry(QT), entry('unrecognized')]), feed()['definitions'])

    def test_version_and_system_mismatch(self):
        with self.assertRaises(ValueError):
            result_values(results([entry(), entry(QT, version='2')]), feed()['definitions'])
        with self.assertRaises(ValueError):
            result_values(results([]).replace(b'<system>', b'<system/><system>'), {})


if __name__ == '__main__':
    unittest.main()
