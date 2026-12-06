import tempfile
from pathlib import Path
import unittest

from place_syndicate_bomb import place_bomb


class ClientFixture:
    def __init__(self, fail_placement=False):
        self.calls = []
        self.receipts = []
        self.entities_reads = 0
        self.ui_reads = 0
        self.fail_placement = fail_placement

    def observe_session(self):
        self.calls.append(('status', {}))
        return {'session': 'fresh-session', 'server': 'fixture-server', 'launchAccount': 'Fixture'}

    def server_uid(self, entity):
        assert entity == '42'
        return '900'

    def read_many(self, paths):
        return {paths[0]: float(self.written), paths[1]: False}

    def call(self, op, **fields):
        self.calls.append((op, fields))
        if op == 'vv.read':
            return '(526, 167, W1)'
        if op == 'entities':
            self.entities_reads += 1
            return {'items': [] if self.entities_reads == 1 else [{'entity': '42', 'prototype': 'SyndicateBomb', 'map': 'fixture'}]}
        if op == 'ui':
            self.ui_reads += 1
            return {'snapshot': str(self.ui_reads), 'controls': [{'id': 'search', 'name': 'SearchBar'}] if self.ui_reads == 1 else [{'id': 'bomb', 'tooltip': 'SyndicateBomb\nreal bomb'}]}
        if op == 'input' and fields.get('key') == 'MouseLeft' and self.fail_placement:
            raise RuntimeError('placement outcome unknown')
        if op == 'vv.write':
            self.written = fields['value']
        return {}


class BombExecutorTests(unittest.TestCase):
    def test_twenty_seconds_is_written_to_resolved_server_uid_without_activation(self):
        client = ClientFixture()
        with tempfile.TemporaryDirectory() as folder:
            result = place_bomb(client, 20, expected_server='fixture-server', report_path=Path(folder) / 'receipt.json')
        writes = [fields for op, fields in client.calls if op == 'vv.write']
        self.assertEqual([{'path': '/entity/900/TimerTrigger/Delay', 'value': '20'}], writes)
        self.assertEqual(20, result['seconds'])
        self.assertFalse(result['activated'])
        self.assertFalse(any(op == 'console' for op, _ in client.calls))

    def test_unknown_placement_is_not_repeated_and_report_survives(self):
        client = ClientFixture(fail_placement=True)
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / 'receipt.json'
            with self.assertRaisesRegex(RuntimeError, 'unknown'):
                place_bomb(client, 10, expected_server='fixture-server', report_path=report)
            self.assertTrue(report.exists())
        self.assertEqual(1, sum(op == 'input' and fields.get('key') == 'MouseLeft' for op, fields in client.calls))
        self.assertFalse(any(op == 'vv.write' for op, _ in client.calls))
        self.assertTrue(any(op == 'input' and fields.get('key') == 'Escape' for op, fields in client.calls))

    def test_invalid_delay_does_not_touch_game(self):
        for seconds in (-1, float('nan'), float('inf')):
            client = ClientFixture()
            with self.assertRaises(ValueError):
                place_bomb(client, seconds, expected_server='fixture-server')
            self.assertEqual([], client.calls)

    def test_fractional_timer_is_not_silently_rounded(self):
        client = ClientFixture()
        result = place_bomb(client, 10.123456, expected_server='fixture-server')
        self.assertEqual('10.123456', client.written)
        self.assertEqual('verified', result['status'])

    def test_wrong_server_is_refused_before_mutation(self):
        client = ClientFixture()
        with self.assertRaisesRegex(RuntimeError, 'server'):
            place_bomb(client, 20, expected_server='other-server')
        self.assertEqual(['status'], [op for op, _ in client.calls])


if __name__ == '__main__':
    unittest.main()
