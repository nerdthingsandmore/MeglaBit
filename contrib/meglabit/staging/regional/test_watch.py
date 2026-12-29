import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import watch


def sample(now=5000):
    return dict(time=now, units={name: 'active' for name in watch.UNITS},
                node=dict(height=107, headers=107, tip='a'*64, header_time=10, work='1'),
                page=dict(height=107, tip='a'*64, updated=now),
                roadmap=dict(steps=87, updated=now, expires=now+watch.EXPIRY_WARNING+1, publisher=True),
                links={key: dict(lastrecv=now, common_height=107) for key in watch.REGIONS},
                disk=12*watch.GIB, memory=2*watch.GIB)


class SnapshotReply(io.BytesIO):
    def __init__(self, body, length=None, status=200, transfer=None):
        super().__init__(body)
        self.status = status
        self.headers = {'Content-Length': str(len(body) if length is None else length),
                        'Transfer-Encoding': transfer}

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read(self, n=-1):
        if not 0 < n <= watch.PAGE_CHUNK:
            raise AssertionError('unbounded snapshot read')
        return super().read(n)


class Snapshot(unittest.TestCase):
    header = b'Local regtest snapshot | Block 109 | Test funds only</p><code>' + b'a'*64 + b'</code>'
    body = header + b'</html>\n'

    def test_large_body_and_split_footer(self):
        body = self.header.ljust(8 * 1024**2 - 2) + b'</html>\n'
        self.assertEqual(watch.check_snapshot(SnapshotReply(body), io.BytesIO(body), len(body)),
                         dict(height=109, tip='a'*64))

    def test_corruption_and_truncation(self):
        body = self.body
        for reply in (SnapshotReply(body, status=503), SnapshotReply(body, transfer='chunked'),
                      SnapshotReply(body, length=1), SnapshotReply(body[:-2], length=len(body)),
                      SnapshotReply(body.replace(b'109', b'108'))):
            with self.assertRaises(ValueError):
                watch.check_snapshot(reply, io.BytesIO(body), len(body))
        for data in (b'', self.header, b'wrong</html>'):
            with self.assertRaises(ValueError):
                watch.check_snapshot(SnapshotReply(data), io.BytesIO(data), len(data))
        with self.assertRaises(ValueError):
            watch.check_snapshot(SnapshotReply(body, length=watch.PAGE_LIMIT+1),
                                 io.BytesIO(body), watch.PAGE_LIMIT+1)

    def test_slow_body(self):
        with patch.object(watch.time, 'monotonic', side_effect=[1, 8]), self.assertRaises(TimeoutError):
            watch.check_snapshot(SnapshotReply(self.body), io.BytesIO(self.body), len(self.body))

    def test_replace_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(watch, 'PAGE_PATH', Path(tmp)/'page'), \
                patch.object(watch.http.client, 'HTTPConnection') as connect:
            watch.PAGE_PATH.write_bytes(b'previous snapshot')

            def replace():
                new = Path(tmp)/'new'
                new.write_bytes(self.body)
                new.replace(watch.PAGE_PATH)
                return SnapshotReply(self.body)

            connect.return_value.getresponse.side_effect = replace
            self.assertEqual(watch.read_page()['height'], 109)
            self.assertEqual(connect.call_count, 2)

    def test_stable_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(watch, 'PAGE_PATH', Path(tmp)/'page'), \
                patch.object(watch.http.client, 'HTTPConnection') as connect:
            watch.PAGE_PATH.write_bytes(self.body)
            connect.return_value.getresponse.return_value = SnapshotReply(b'invalid')
            with self.assertRaises(ValueError):
                watch.read_page()
            self.assertEqual(connect.call_count, 1)


class Roadmap(unittest.TestCase):
    good = b'<li id="step-item" data-state="done"></li></html>'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for key in ('ROADMAP', 'REQUIRED_IDS'):
            override = patch.object(watch, key, Path(tmp.name)/key)
            override.start()
            self.addCleanup(override.stop)
        watch.ROADMAP.write_bytes(self.good)
        watch.REQUIRED_IDS.write_text('item\n')
        command = patch.object(watch.subprocess, 'run')
        self.unit = command.start().return_value
        self.addCleanup(command.stop)
        self.unit.returncode = 0
        self.unit.stdout = 'LoadState=loaded\nResult=success\nActiveState=inactive\n'
        local = patch.object(watch, 'LocalOrigin')
        self.origin = local.start().return_value
        self.addCleanup(local.stop)
        self.origin.expires = 2500000

    def reply(self, data):
        response = SnapshotReply(data)
        response.headers['Content-Type'] = 'text/html; charset=utf-8'
        return response

    def test_healthy_and_retained_page_after_failure(self):
        self.origin.getresponse.side_effect = lambda: self.reply(self.good)
        self.assertTrue(watch.read_roadmap()['publisher'])
        self.unit.stdout = 'LoadState=loaded\nResult=exit-code\nActiveState=failed\n'
        s = sample()
        s['roadmap'] = watch.read_roadmap()
        self.assertEqual(watch.evaluate(s, {})['active'], ['roadmap-publish-failed'])

    def test_truncated_duplicate_and_missing(self):
        for content in (self.good[:-8], self.good*2, self.good.replace(b'item', b'other')):
            watch.ROADMAP.write_bytes(content)
            with self.assertRaises(ValueError):
                watch.read_roadmap()
        self.origin.request.assert_not_called()

    def test_retry_only_on_replacement(self):
        updated = self.good.replace(b'done', b'pending')
        def switch():
            temp = watch.ROADMAP.with_name('next')
            temp.write_bytes(updated)
            temp.replace(watch.ROADMAP)
            return self.reply(updated)
        self.origin.getresponse.side_effect = switch
        self.assertEqual(watch.read_roadmap()['steps'], 1)
        self.assertEqual(self.origin.request.call_count, 2)
        self.origin.getresponse.side_effect = lambda: self.reply(self.good)
        with self.assertRaises(ValueError):
            watch.read_roadmap()
        self.assertEqual(self.origin.request.call_count, 3)

    def test_same_size_stale_response(self):
        self.origin.getresponse.return_value = self.reply(self.good.replace(b'done', b'old!'))
        with self.assertRaises(ValueError):
            watch.read_roadmap()

    def test_expiry_and_failed_read_cannot_clear_alert(self):
        first = sample()
        first['roadmap'].update(expires=first['time']+watch.EXPIRY_WARNING, publisher=False)
        stale = watch.evaluate(first, {})
        self.assertEqual(stale['active'], ['roadmap-certificate', 'roadmap-publish-failed'])
        s = sample()
        s['roadmap'] = None
        lost = watch.evaluate(s, stale)
        self.assertEqual(lost['active'], stale['active']+['roadmap-unavailable'])
        self.assertFalse(watch.evaluate(sample(), lost)['active'])


class Health(unittest.TestCase):
    def test_on_demand_idle_and_drill_window(self):
        old = watch.evaluate(sample(), {})
        self.assertEqual(old['last_tip']['observed'], 5000)
        self.assertEqual(old['node']['header_time'], 10)
        old['time'] = 7100
        self.assertEqual(watch.evaluate(sample(7200), old)['active'], [])
        self.assertEqual(watch.evaluate(sample(7200), old, (6000, 9000))['active'], [])
        self.assertEqual(watch.evaluate(sample(7200), old, (5400, 9000))['active'], ['block-gap'])
        self.assertEqual(watch.evaluate(sample(7200), old, (5400, 7200))['active'], [])
        new = sample(7200)
        new['node']['tip'] = new['page']['tip'] = 'b'*64
        self.assertEqual(watch.evaluate(new, old, (5400, 9000))['active'], [])

    def test_peer_handshake_grace(self):
        s = sample()
        s['links']['europe'].update(lastrecv=0, connected=4999)
        self.assertFalse(watch.evaluate(s, {})['active'])
        s['links']['europe']['connected'] = 4900
        self.assertEqual(watch.evaluate(s, {})['active'], ['silent-europe'])

    def test_failed_probe_does_not_clear_conflict(self):
        s = sample()
        s['node'] = None
        self.assertEqual(watch.evaluate(s, {'active': ['tip-conflict'], 'time': 4999})['active'],
                         ['node-unavailable', 'tip-conflict'])

    def test_service_and_resource_pressure(self):
        s = sample()
        s['disk'] = 1
        s['memory'] = 2
        s['units']['megb-index.service'] = 'inactive'
        s['links']['singapore']['lastrecv'] -= 301
        del s['links']['europe']
        self.assertEqual(watch.evaluate(s, {})['active'], [
            'inactive-megb-index.service', 'low-disk', 'low-memory',
            'missing-europe', 'silent-singapore'])

    def test_same_height_fork_and_stale_page(self):
        s = sample()
        s['page']['tip'] = 'b'*64
        s['page']['updated'] -= 121
        self.assertEqual(watch.evaluate(s, {})['active'], ['stale-page', 'tip-conflict'])

    def test_grace_and_recovery(self):
        s = sample()
        s['page']['height'] = 106
        s['node']['headers'] += 1
        first = watch.evaluate(s, {})
        self.assertFalse(first['active'])
        second = watch.evaluate(s, first)
        self.assertEqual(second['active'], ['explorer-height', 'headers-ahead'])
        self.assertFalse(watch.evaluate(sample(), second)['active'])

    def test_collector_failures(self):
        with patch.object(watch, 'read_links', side_effect=ConnectionError), \
             patch.object(watch, 'read_node', side_effect=ConnectionError), \
             patch.object(watch, 'read_units', return_value={}), \
             patch.object(watch, 'read_roadmap', side_effect=ConnectionError), \
             patch.object(watch, 'read_page', side_effect=ValueError):
            failed = watch.collect()
        self.assertTrue({'node-unavailable','page-unavailable','links-unavailable','roadmap-unavailable'}
                        <= set(watch.evaluate(failed, {})['active']))

    def test_timer_gap(self):
        self.assertEqual(watch.evaluate(sample(), {'time': 4000})['active'], ['sampling-gap'])

    def test_persistent_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'STATE_DIRECTORY': tmp}):
            s = sample()
            s['disk'] = 1
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                for _ in range(2):
                    with patch.object(watch, 'collect', return_value=s), self.assertRaises(SystemExit):
                        watch.main()
                with patch.object(watch, 'collect', return_value=sample()):
                    watch.main()
            self.assertEqual(output.getvalue().splitlines(), ['<3>ALERT low-disk','<5>CLEARED low-disk'])
            path = Path(tmp)/'health.json'
            self.assertFalse(json.loads(path.read_text())['active'])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
