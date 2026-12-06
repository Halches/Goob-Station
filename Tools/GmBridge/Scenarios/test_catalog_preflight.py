import unittest
import io
import json
from unittest.mock import patch
from repair_room import GmClient
from catalog_preflight import parse_spawn_rows, require_test_context, server_items, completed_progress


class CatalogPreflightTests(unittest.TestCase):
    def test_exact_nonce_rows_prove_unique_owned_entities(self):
        self.assertEqual(parse_spawn_rows(['begin', 'Crowbar', '123', '1', 'FlashlightLantern', '124', '1', 'end'],
                                         'begin', 'end', ['Crowbar', 'FlashlightLantern']),
                         {'Crowbar': '123', 'FlashlightLantern': '124'})

    def test_incomplete_duplicate_or_error_output_never_proves_spawn_failure(self):
        for rows in (['begin', 'Crowbar', '123'], ['begin', 'Crowbar', '123', '2', 'end'],
                     ['begin', 'Crowbar', '123', '1', 'Crowbar', '123', '1', 'end'],
                     ['begin', 'Crowbar', 'error', '1', 'end']):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse_spawn_rows(rows, 'begin', 'end', ['Crowbar'])

    def test_user_server_and_changed_session_are_rejected(self):
        good = dict(server='127.0.0.1:12415', session='test', connected=True, permitted=True, paused=False)
        require_test_context(good, 'test')
        for changed in ({'server': '127.0.0.1:12414'}, {'session': 'new'}, {'connected': False}, {'paused': True}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                require_test_context({**good, **changed}, 'test')

    def test_client_preview_and_unrelated_prototypes_are_not_targets(self):
        rows = [{'entity': 'c12', 'prototype': 'Crowbar'}, {'entity': '12', 'prototype': 'Crowbar'},
                {'entity': '13', 'prototype': 'Other'}]
        self.assertEqual(server_items(rows, {'Crowbar'}), [{'entity': '12', 'prototype': 'Crowbar'}])

    def test_stop_before_uid_evidence_blocks_automatic_retry(self):
        with self.assertRaises(ValueError):
            completed_progress([{'event': 'stopped', 'batch': ['Crowbar'], 'error': 'timeout'}])
        with self.assertRaises(ValueError):
            completed_progress([{'event': 'owned', 'entities': {'Crowbar': '123'}}])
        with self.assertRaises(ValueError):
            completed_progress([{'event': 'batch_started', 'prototypes': ['Crowbar']}])

    def test_operation_id_is_durable_before_transport_can_fail(self):
        from catalog_preflight import DurableClient
        journal = io.StringIO()
        client = DurableClient(1, journal)
        client.session = 'observed'
        def fail(request):
            row = json.loads(journal.getvalue().splitlines()[-1])
            self.assertEqual(row['request']['operationId'], request['operationId'])
            self.assertEqual(row['request']['session'], 'observed')
            raise OSError('pipe closed')
        with patch.object(GmClient, '_exchange', side_effect=fail), self.assertRaises(OSError):
            client.call('console', command='self spawn:on Crowbar', remote=True)

    def test_transient_result_is_recorded_without_being_retried(self):
        self.assertEqual(completed_progress([{'event': 'owned', 'entities': {'Spawner': '123'}},
                                            {'event': 'result', 'id': 'Spawner', 'status': 'requires_individual_scenario'}]), {'Spawner'})


if __name__ == '__main__':
    unittest.main()
