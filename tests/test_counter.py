"""Offline CLI and station transport exercise the scan and receipt workflow."""
from contextlib import redirect_stdout
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
from threading import Thread
import unittest
from unittest.mock import patch

from tests.fixtures import card, testing_book, ticket, witness
from sortfolio.__main__ import main
from sortfolio.counter import bench, demo, fuzz, listener
from sortfolio.counter.socket import BodyError, read_payload
from sortfolio.logbook import Unknown


class TestCounter(unittest.TestCase):
    def setUp(self):
        self.counter, self.db = testing_book(self)
        self.mark = ticket(present=('seam', 'tear'))

    def reviewed(self):
        return dict(card(), witnesses=[witness('qa-hold', 'hold', ('seam', 'tear')),
                                       witness('qa-release', 'release')])

    def test_demo_persists_two_distinct_physical_cart_receipts(self):
        reply = demo(self.counter)
        self.assertEqual('sealed', reply['confirmed']['state'])
        receipts = [self.counter.do('read', {'shift': 'sales-morning', 'cart': f'field-{index}'})
                    for index in (1, 2)]
        self.assertEqual(['quarantine-lane', 'restock-belt'], [item['belt'] for item in receipts])

    def test_bench_measures_a_short_final_worker_file(self):
        reply = bench(self.counter, 62, 2)
        self.assertEqual((62, 2, 2), (reply['records'], reply['files'], reply['repeat']))
        self.assertGreater(reply['rows_per_second'], 0)
        self.assertGreater(reply['peak_bytes'], 0)
        with self.assertRaises(ValueError):
            bench(self.counter, 62, 0)

    def test_fuzz_shuffles_files_and_refuses_each_conflicting_retry(self):
        reply = fuzz(self.counter, 4, 12)
        self.assertEqual({'rounds': 4, 'seed': 12, 'matched': 4, 'conflicts_rejected': 4}, reply)

    def test_cli_reads_standard_input_and_a_persisted_card(self):
        self.counter.do('seal-reviewed', self.reviewed())
        stdout = StringIO()
        with patch('sys.stdin', StringIO(json.dumps(self.mark))), redirect_stdout(stdout):
            main(['--db', str(self.db), 'scan'])
        receipt = json.loads(stdout.getvalue())
        self.assertEqual('quarantine-lane', receipt['belt'])
        self.assertEqual(receipt, self.counter.do('read', {'shift': 'early', 'cart': 'three'}))

    def test_unqualified_candidate_does_not_claim_shift(self):
        body = self.reviewed()
        denied = self.counter.do('seal-reviewed', dict(body, witnesses=[]))
        self.assertEqual('blocked', denied['state'])
        with self.assertRaises(Unknown):
            self.counter.do('card', {'shift': 'early'})
        self.assertEqual('sealed', self.counter.do('seal-reviewed', body)['state'])

    def test_preview_reserves_no_cart_and_agrees_with_committed_scan(self):
        self.counter.do('seal-reviewed', self.reviewed())
        preview = self.counter.do('preview-tray', {'shift': 'early', 'tickets': [self.mark]})
        with self.assertRaises(Unknown):
            self.counter.do('read', {'shift': 'early', 'cart': 'three'})
        committed = self.counter.do('scan', self.mark)
        self.assertEqual('quarantine-lane', committed['belt'])
        self.assertEqual([committed], preview['receipts'])
        self.assertEqual(committed, self.counter.do('scan', self.mark))

    def test_body_rejects_duplicate_keys_truncation_and_invalid_unicode(self):
        repeated = b'{"card":1,"card":2}'
        for payload, length in ((repeated, len(repeated)), (b'{}', 3), (b'\xff', 1)):
            with self.subTest(payload=payload), self.assertRaises(BodyError) as invalid:
                read_payload({'Content-Type': 'application/json', 'Content-Length': str(length)}, BytesIO(payload))
            self.assertEqual(400, invalid.exception.status)
        body = b'{"cart":"\xe9\x80\x80"}'
        parsed = read_payload({'Content-Type': 'application/json; charset=utf-8',
                               'Content-Length': str(len(body))}, BytesIO(body))
        self.assertEqual({'cart': '退'}, parsed)

    def test_body_rejects_oversize_before_reading(self):
        source = BytesIO(b'{}')
        with self.assertRaises(BodyError) as oversized:
            read_payload({'Content-Type': 'application/json', 'Content-Length': '2097153'}, source)
        self.assertEqual(413, oversized.exception.status)
        self.assertEqual(0, source.tell())

    def test_real_http_sends_a_durable_receipt_and_reports_conflicts(self):
        with listener('127.0.0.1', 0, self.counter) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
            thread.start()
            try:
                def request(method, route, body=None, mime='application/json'):
                    conn = HTTPConnection(*server.server_address, timeout=2)
                    try:
                        conn.request(method, route, json.dumps(body) if body is not None else None,
                                     {'Content-Type': mime})
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()

                self.assertEqual((200, {'service': 'sortfolio', 'state': 'ready'}), request('GET', '/healthz'))
                self.assertIn('/api/seal-reviewed', request('GET', '/routes')[1]['POST'])
                self.assertEqual(404, request('GET', '/unassigned')[0])
                self.assertEqual(405, request('GET', '/api/scan')[0])
                self.assertEqual(415, request('POST', '/api/scan', self.mark, 'text/plain')[0])
                self.assertEqual(422, request('POST', '/api/scan', {})[0])
                self.assertEqual(404, request('POST', '/api/scan', self.mark)[0])
                self.assertEqual('sealed', request('POST', '/api/seal-reviewed', self.reviewed())[1]['state'])
                status, receipt = request('POST', '/api/scan', self.mark)
                self.assertEqual((200, 'quarantine-lane'), (status, receipt['belt']))
                self.assertEqual((200, receipt), request('POST', '/api/read', {'shift': 'early', 'cart': 'three'}))
                self.assertEqual(409, request('POST', '/api/scan', dict(self.mark, present=[]))[0])
            finally:
                server.shutdown()
                thread.join(timeout=2)
