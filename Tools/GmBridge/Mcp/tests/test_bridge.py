import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import GmBridge, BridgeError

ROOT = Path(__file__).resolve().parents[4]


class NativeFixture:
    def __init__(self):
        self.calls = []
        self.session = 'session-1'
        self.fail_reply = False

    def __call__(self, pid, request):
        self.calls.append(dict(request))
        op = request['op']
        if op == 'status':
            return {'processId': pid, 'connected': True, 'permitted': True, 'paused': False,
                    'server': '127.0.0.1:12418', 'session': self.session, 'launchAccount': 'Fixture', 'controlSessionGuard': True}
        if op == 'console':
            if self.fail_reply:
                raise TimeoutError('lost reply after dispatch')
            return {'id': request['operationId'], 'status': 'failed' if request['command'] == 'fail' else 'dispatched', 'result': {'fixture': True}}
        if op == 'operation':
            return {'id': request['operationId'], 'status': 'dispatched', 'result': {'fixture': True}}
        if op == 'entities':
            return {'items': []}
        if op == 'control':
            return {'session': 'session-after-control', 'paused': request['action'] != 'resume',
                    'cancelledTarget': request.get('operationId') if request['action'] == 'cancel' else None}
        raise AssertionError(op)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.selection = self.folder / 'session.json'
        self.selection.write_text(json.dumps({'processId': 42}), encoding='utf-8')
        self.native = NativeFixture()
        self.bridge = self.create_bridge()

    def create_bridge(self):
        return GmBridge(ROOT, self.selection, self.folder / 'journal', self.native)

    def action(self, **overrides):
        args = dict(operation='console', arguments={'command': 'fixture'}, expected_server='127.0.0.1:12418',
                    session='session-1', operation_id='unique-action', wait_ms=0)
        return self.bridge.action(**(args | overrides))

    def test_search_does_not_need_a_running_game_and_preserves_seconds(self):
        result = self.bridge.search(['поставь бомбу синдиката на 20 секунд на мой курсор'], limit=1)
        self.assertEqual(20, result[0]['parameters']['seconds'])
        self.assertEqual('spawn.syndicate_bomb.timer', result[0]['results'][0]['key'])
        self.assertEqual([], self.native.calls)

    def test_read_route_cannot_smuggle_a_write(self):
        for operation, arguments in [('console', {'command': 'anything'}), ('status', {'op': 'console'})]:
            with self.assertRaises(BridgeError):
                self.bridge.observe(operation, arguments)
        self.assertEqual([], self.native.calls)

    def test_wrong_server_and_stale_session_are_rejected_before_effect(self):
        for overrides in [{'expected_server': 'public-server'}, {'session': 'stale'}]:
            with self.assertRaises(BridgeError):
                self.action(**overrides)
        self.assertTrue(all(x['op'] == 'status' for x in self.native.calls))

    def test_same_operation_replays_without_native_mutation(self):
        first = self.action()
        again = self.action()
        self.assertEqual(first['native'], again['native'])
        self.assertTrue(again['replayed'])
        self.assertEqual(1, sum(x['op'] == 'console' for x in self.native.calls))

    def test_operation_id_cannot_be_reused_with_other_parameters(self):
        self.action()
        with self.assertRaises(BridgeError):
            self.action(arguments={'command': 'different'})
        self.assertEqual(1, sum(x['op'] == 'console' for x in self.native.calls))

    def test_lost_reply_is_durable_and_never_automatically_resent(self):
        self.native.fail_reply = True
        with self.assertRaisesRegex(BridgeError, 'unique-action'):
            self.action()
        self.assertTrue(any((self.folder / 'journal').glob('*.json')))
        self.bridge = self.create_bridge()
        with self.assertRaises(BridgeError):
            self.action()
        self.assertEqual(1, sum(x['op'] == 'console' for x in self.native.calls))
        receipt = self.bridge.operation('unique-action')
        self.assertEqual('completed', receipt['state'])

    def test_batch_validates_all_steps_before_effects(self):
        with self.assertRaises(BridgeError):
            self.bridge.batch([{'operation': 'console', 'arguments': {'command': 'fixture'}, 'operation_id': 'one'},
                               {'operation': 'not-a-native-channel', 'arguments': {}}],
                              expected_server='127.0.0.1:12418', session='session-1')
        self.assertEqual([], self.native.calls)

    def test_batch_stops_at_failure_and_retains_previous_receipt(self):
        result = self.bridge.batch([{'operation': 'console', 'arguments': {'command': cmd}, 'operation_id': str(i)}
                                    for i, cmd in enumerate(['fixture', 'fail', 'never'])],
                                   expected_server='127.0.0.1:12418', session='session-1')
        self.assertFalse(result['ok'])
        self.assertEqual(2, len(result['steps']))
        self.assertEqual(['fixture', 'fail'], [x['command'] for x in self.native.calls if x['op'] == 'console'])

    def test_selected_pid_is_read_at_call_time(self):
        self.assertEqual(42, self.bridge.status()['processId'])
        self.selection.write_text(json.dumps({'processId': 43}), encoding='utf-8')
        self.assertEqual(43, self.bridge.status()['processId'])

    def test_reserved_write_arguments_are_rejected(self):
        with self.assertRaises(BridgeError):
            self.action(arguments={'command': 'fixture', 'session': 'other'})
        self.assertEqual([], self.native.calls)

    def test_cancel_has_its_own_id_and_targets_the_original_native_operation(self):
        self.action(operation_id='original-work')
        receipt = self.bridge.control('cancel', target_operation_id='original-work',
                                      operation_id='cancel-command', expected_server='127.0.0.1:12418', session='session-1')
        self.assertEqual('original-work', receipt['native']['cancelledTarget'])
        self.assertEqual('cancel-command', receipt['operationId'])

    def test_recipe_refuses_context_change_between_preflight_and_executor(self):
        from unittest.mock import patch
        original = self.native
        status_count = 0

        def transport(pid, request):
            nonlocal status_count
            result = original(pid, request)
            if request['op'] == 'status':
                status_count += 1
                if status_count == 1:
                    original.session = 'new-round-session'
            return result
        self.bridge.transport = transport
        with patch('place_syndicate_bomb.place_bomb', side_effect=lambda client, *a, **kw: client.observe_session()):
            with self.assertRaises(BridgeError):
                self.bridge.recipe('spawn.syndicate_bomb.timer', {'seconds': 20},
                                   operation_id='recipe-context', expected_server='127.0.0.1:12418', session='session-1')
        self.assertEqual(['status', 'status'], [request['op'] for request in original.calls])

    def test_native_id_length_limit_is_rejected_before_transport(self):
        for operation_id in ['x' * 129, '💣' * 65]:
            with self.assertRaises(BridgeError):
                self.action(operation_id=operation_id)
        self.assertEqual([], self.native.calls)

    def test_transport_budget_covers_native_twenty_second_wait(self):
        from unittest.mock import patch
        from bridge import NativeTransport
        with patch('win32pipe.WaitNamedPipe'), patch('bridge.GmClient') as client:
            client.return_value._exchange.return_value = {}
            NativeTransport()(42, {'op': 'wait', 'timeoutMs': 20000})
            self.assertGreaterEqual(client.call_args.kwargs['timeout'], 25)

    def test_process_crash_releases_lock_and_completed_receipt_can_replay(self):
        import subprocess
        self.action()
        path = self.bridge._path(42, 'unique-action')
        code = "import sys,os;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from bridge import GmBridge\nwith GmBridge()._lock(Path(sys.argv[2])): os._exit(0)"
        subprocess.run([sys.executable, '-c', code, str(Path(__file__).resolve().parents[1]), str(path)], check=True)
        self.assertTrue(self.action()['replayed'])
        self.assertEqual(1, sum(x['op'] == 'console' for x in self.native.calls))

    def test_batch_stops_observation_on_context_transition(self):
        original = self.native
        def transport(pid, request):
            response = original(pid, request)
            if request['op'] == 'entities':
                original.session = 'changed-between-steps'
            return response
        self.bridge.transport = transport
        result = self.bridge.batch([{'operation': 'entities', 'arguments': {}}, {'operation': 'entities', 'arguments': {}}],
                                  expected_server='127.0.0.1:12418', session='session-1')
        self.assertFalse(result['ok'])
        self.assertEqual(1, sum(x['op'] == 'entities' for x in original.calls))

    def test_control_fails_closed_for_client_without_native_session_guard(self):
        original = self.native
        def transport(pid, request):
            response = original(pid, request)
            if request['op'] == 'status':
                response.pop('controlSessionGuard')
            return response
        self.bridge.transport = transport
        with self.assertRaisesRegex(BridgeError, 'guard'):
            self.bridge.control('resume', operation_id='new-control', expected_server='127.0.0.1:12418', session='session-1')
        self.assertTrue(all(x['op'] == 'status' for x in original.calls))

    def test_two_instances_cannot_execute_the_same_recipe_concurrently(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import patch
        entered, release = Event(), Event()
        effects = []
        def runner(*args, **kwargs):
            effects.append('one-executor')
            entered.set()
            if not release.wait(3):
                raise RuntimeError('fixture release timeout')
            return {'status': 'verified', 'activated': False}
        args = dict(recipe_id='spawn.syndicate_bomb.timer', parameters={'seconds': 20},
                    expected_server='127.0.0.1:12418', session='session-1', operation_id='concurrent-recipe')
        with patch('place_syndicate_bomb.place_bomb', side_effect=runner), ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.bridge.recipe, **args)
            try:
                self.assertTrue(entered.wait(2))
                with self.assertRaisesRegex(BridgeError, 'in progress'):
                    self.create_bridge().recipe(**args)
            finally:
                release.set()
            self.assertEqual('completed', first.result()['state'])
            self.assertTrue(self.create_bridge().recipe(**args)['replayed'])
        self.assertEqual(['one-executor'], effects)


if __name__ == '__main__':
    unittest.main()
