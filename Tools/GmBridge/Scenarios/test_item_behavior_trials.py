"""Offline protocol tests; no game or named pipe is opened."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from item_behavior_trials import Journal, JournaledClient, Trial, pending_cases
from repair_room import RepairError


GOOD = dict(server='127.0.0.1:12415', session='fixture-session',
            connected=True, permitted=True, paused=False, actor='10')


class TrialProtocolTests(unittest.TestCase):
    def test_cleanup_restores_fractional_position_with_native_vector_scalar(self):
        with tempfile.TemporaryDirectory() as directory:
            state = {'actor': '20', 'position': '2.5,4.5', 'writes': []}
            observer = dict(entity='10', clientUid='30', prototype='AdminObserver',
                            components=['GhostComponent'], map='28', localX=4.5, localY=4.5)
            def transport(request):
                if request['op'] == 'status': return {**GOOD, 'actor': state['actor']}
                if request['op'] == 'console':
                    if request['command'] == 'aghost': state['actor'] = '40'
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                if request['op'] == 'entity': return {**observer, 'entity': state['actor']}
                if request['op'] == 'vv.read': return state['position']
                if request['op'] == 'vv.write':
                    state['writes'].append(request)
                    state['position'] = request['value']
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                raise AssertionError(request)
            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport); client.observe_session()
                trial = Trial(client, 'door', 'AirlockSecurityLocked', {})
                trial.original_actor, trial.actor = '10', '20'
                trial.evidence.update(original_actor=observer,
                                      original_position={'map':'28','worldX':4.5,'worldY':4.5})
                with patch.object(client, 'server_uid', return_value='400'), \
                     patch('item_behavior_trials.wait_for', side_effect=lambda read, predicate, message, **kw:
                           read() if predicate(read()) else (_ for _ in ()).throw(RepairError(message))):
                    trial.cleanup()
                self.assertEqual(state['position'], '4.5,4.5')
                self.assertEqual(state['writes'][0]['path'], '/entity/400/Transform/WorldPosition')

    def test_multiple_tool_waits_between_two_mode_activations_without_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            clock = [100.0]
            state = {'mode': 0, 'ready': 0, 'inputs': []}

            def sleep(seconds):
                clock[0] += seconds

            def transport(request):
                if request['op'] == 'status':
                    return GOOD
                if request['op'] == 'entity':
                    return dict(entity='901', clientUid='88', prototype='JawsOfLife',
                                components=['MultipleToolComponent', 'ToolComponent', 'UseDelayComponent'])
                if request['op'] == 'input':
                    state['inputs'].append(clock[0])
                    if clock[0] >= state['ready']:
                        state['mode'] = 1 - state['mode']
                        state['ready'] = clock[0] + 1.0
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                if request['op'] == 'vv.readMany':
                    values = []
                    for path in request['paths']:
                        value = (str(state['mode']) if path.endswith('/CurrentEntry') else
                                 '[Prying]' if path.endswith('/Qualities') and state['mode'] == 0 else
                                 '[Cutting]' if path.endswith('/Qualities') else
                                 '1.0' if path.endswith('/Delays[default]/Length') else 'null')
                        values.append({'path': path, 'value': value})
                    return {'items': values}
                raise AssertionError('Unexpected native operation: ' + request['op'])

            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                source = {'componentData': {'MultipleTool': {'entries': [
                    {'behavior': ['Prying']}, {'behavior': ['Cutting']}]}}}
                trial = Trial(client, 'multiple-tool', 'JawsOfLife', source)
                trial.owned, trial.nets = {'JawsOfLife': '900'}, {'JawsOfLife': '901'}
                failure = None
                with patch('item_behavior_trials.time.monotonic', side_effect=lambda: clock[0]), \
                     patch('item_behavior_trials.time.sleep', side_effect=sleep):
                    try:
                        trial.multiple_tool()
                    except RepairError as exc:
                        failure = str(exc)
                self.assertIsNone(failure, 'Return to original mode must wait for native cooldown')
                self.assertEqual(len(state['inputs']), 2)
                self.assertGreaterEqual(state['inputs'][1] - state['inputs'][0], 1.05 - 1e-9)
                self.assertEqual(state['mode'], 0)

    def test_light_waits_for_native_cooldown_before_one_off_mutation(self):
        # Sending off inside UseDelay silently does nothing; retrying it would
        # hide the scenario defect and duplicate a potentially unknown mutation.
        with tempfile.TemporaryDirectory() as directory:
            clock = [100.0]
            state = {'active': False, 'ready': 0, 'inputs': []}

            def sleep(seconds):
                clock[0] += seconds

            def transport(request):
                if request['op'] == 'status':
                    return GOOD
                if request['op'] == 'entity':
                    return dict(entity='901', clientUid='88', prototype='LampInterrogator',
                                components=['HandheldLightComponent', 'UseDelayComponent'])
                if request['op'] == 'input':
                    state['inputs'].append(clock[0])
                    if clock[0] >= state['ready']:
                        state['active'] = not state['active']
                        state['ready'] = clock[0] + 1.0
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                if request['op'] == 'vv.read':
                    return str(state['active'])
                if request['op'] == 'vv.readMany':
                    values = []
                    for path in request['paths']:
                        value = (state['active'] if path.endswith('/Activated') else
                                 True if path.endswith('/ToggleOnInteract') else
                                 1.0 if path.endswith('/Delays[default]/Length') else None)
                        values.append({'path': path, 'value': str(value)})
                    return {'items': values}
                raise AssertionError('Unexpected native operation: ' + request['op'])

            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                trial = Trial(client, 'light', 'LampInterrogator', {'componentData': {'UseDelay': {}}})
                trial.owned, trial.nets = {'LampInterrogator': '900'}, {'LampInterrogator': '901'}
                failure = None
                with patch('item_behavior_trials.time.monotonic', side_effect=lambda: clock[0]), \
                     patch('item_behavior_trials.time.sleep', side_effect=sleep):
                    try:
                        trial.light()
                    except RepairError as exc:
                        failure = str(exc)
                self.assertIsNone(failure, 'Off must wait for the native default cooldown before being sent')
                self.assertEqual(len(state['inputs']), 2)
                self.assertGreaterEqual(state['inputs'][1] - state['inputs'][0], 1.0)
                self.assertFalse(state['active'])

    def test_cleanup_recreates_disposable_ghost_and_accepts_its_new_identity(self):
        # Reattaching the old ghost ID is a bug: GhostSystem deletes it on detach.
        with tempfile.TemporaryDirectory() as directory:
            state = {'actor': '150371', 'prototype': 'MobHuman', 'commands': []}
            original = dict(entity='116334', clientUid='22', prototype='AdminObserver',
                            components=['GhostComponent'], map='28', parent='100',
                            localX=12.5, localY=-3.25, containers={})

            def transport(request):
                if request['op'] == 'status':
                    return {**GOOD, 'actor': state['actor']}
                if request['op'] == 'console':
                    state['commands'].append(request['command'])
                    if request['command'] == 'aghost':
                        state.update(actor='150400', prototype='AdminObserver')
                    # controlmob 116334 is dispatched but server rejects its deleted ID.
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                if request['op'] == 'entity':
                    return {**original, 'entity': state['actor'], 'clientUid': '29',
                            'prototype': state['prototype'], 'components': ['GhostComponent']}
                if request['op'] == 'vv.read':
                    return '12.5,-3.25'
                raise AssertionError('Unexpected native operation: ' + request['op'])

            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                trial = Trial(client, 'light', 'FlashlightLantern', {})
                trial.original_actor, trial.actor = '116334', '150371'
                trial.evidence['original_actor'] = original
                trial.evidence['original_position'] = {'map': '28', 'worldX': 12.5, 'worldY': -3.25}
                failure = None
                try:
                    trial.cleanup()
                except RepairError as exc:
                    failure = str(exc)
                self.assertIsNone(failure, 'Disposable ghost cleanup must recreate an observer instead of using deleted ID')
                self.assertEqual(state['commands'], ['aghost'])
                self.assertEqual(trial.evidence['cleanup']['returnedActor'], '150400')

    def test_cleanup_preserves_return_to_a_living_original_body(self):
        with tempfile.TemporaryDirectory() as directory:
            state = {'actor': '150371', 'commands': []}
            original = dict(entity='30', clientUid='20', prototype='MobHuman',
                            components=['HandsComponent'], map='28', parent='100',
                            localX=4, localY=5, containers={})

            def transport(request):
                if request['op'] == 'status':
                    return {**GOOD, 'actor': state['actor']}
                if request['op'] == 'console':
                    state['commands'].append(request['command'])
                    if request['command'] == 'controlmob 30':
                        state['actor'] = '30'
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                if request['op'] == 'entity':
                    return original
                if request['op'] == 'vv.read':
                    return '4,5'
                raise AssertionError('Unexpected native operation: ' + request['op'])

            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                trial = Trial(client, 'light', 'FlashlightLantern', {})
                trial.original_actor, trial.actor = '30', '150371'
                trial.evidence['original_actor'] = original
                trial.evidence['original_position'] = {'map': '28', 'worldX': 4, 'worldY': 5}
                trial.cleanup()
                self.assertEqual(state['commands'], ['controlmob 30'])
                self.assertEqual(trial.evidence['cleanup']['returnedActor'], '30')

    def test_timeout_persists_operation_before_send_and_never_resends_mutation(self):
        # Losing the reply after a successful server send must never cause a duplicate.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'trials.jsonl'
            sent = []

            def transport(request):
                if request['op'] == 'status':
                    return GOOD
                if request['op'] == 'operation':
                    return {'status': 'dispatched', 'result': {'dispatched': True}}
                sent.append(request)
                records = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertTrue(any(r.get('event') == 'request' and
                                    r['request'].get('operationId') == request['operationId']
                                    for r in records))
                raise RepairError('Reply lost after dispatch')

            with Journal(path) as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                with self.assertRaises(RepairError):
                    client.call('console', command='setbatterypercent 20 50', remote=True)
                with self.assertRaises(RepairError):
                    client.call('console', command='setbatterypercent 20 50', remote=True)
                self.assertEqual(len(sent), 1)
                operation_id = sent[0]['operationId']
                self.assertEqual(client.call('operation', operationId=operation_id)['status'], 'dispatched')
            self.assertTrue(any(r['event'] == 'mutation_uncertain'
                                for r in map(json.loads, path.read_text().splitlines())))

    def test_changed_context_prevents_the_first_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            sent = []

            def transport(request):
                sent.append(request['op'])
                return {**GOOD, 'session': 'different-session'}

            with Journal(Path(directory) / 'trials.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.session = GOOD['session']
                with self.assertRaises(ValueError):
                    client.call('input', kind='function', function='ActivateItemInHand')
            self.assertEqual(sent, ['status'])

    def test_crash_blocks_its_case_without_blocking_other_families(self):
        for events in ([{'event': 'case_started', 'case': 'light:FlashlightLantern'}],
                       [{'event': 'case_started', 'case': 'light:FlashlightLantern'},
                        {'event': 'stopped', 'case': 'light:FlashlightLantern'}]):
            with self.subTest(events=events):
                with self.assertRaises(ValueError):
                    pending_cases(events, ['light:FlashlightLantern'])
                self.assertEqual(pending_cases(events, ['battery:PowerCellMedium']), ['battery:PowerCellMedium'])

    def test_resume_skips_completed_cases_but_keeps_other_families(self):
        events = [{'event': 'case_started', 'case': 'light:FlashlightLantern'},
                  {'event': 'result', 'case': 'light:FlashlightLantern',
                   'status': 'native_behavior_verified', 'cleanupVerified': True}]
        self.assertEqual(pending_cases(events, ['light:FlashlightLantern', 'battery:PowerCellMedium']),
                         ['battery:PowerCellMedium'])
        # A result without proven cleanup cannot hide a still-controlled fixture.
        events[-1]['cleanupVerified'] = False
        with self.assertRaises(ValueError):
            pending_cases(events, ['light:FlashlightLantern'])


if __name__ == '__main__':
    unittest.main()
