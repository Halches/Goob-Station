"""Offline evidence checks; no game process or named pipe is opened."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from repair_room import RepairError
from item_behavior_trials import Journal, JournaledClient


class MedicalEvidenceTests(unittest.TestCase):
    def check_transfer(self, *args):
        spec = importlib.util.find_spec('medical_item_trials')
        self.assertIsNotNone(spec, 'Medical transfer evidence validator is required')
        from medical_item_trials import assert_transfer
        return assert_transfer(*args)

    def test_equal_volume_with_wrong_reagent_is_not_proof_of_transfer(self):
        source = {'volume': 30, 'contents': {'Water': 30}}
        empty = {'volume': 0, 'contents': {}}
        with self.assertRaises(RepairError):
            self.check_transfer(source, empty,
                                {'volume': 25, 'contents': {'Water': 25}},
                                {'volume': 5, 'contents': {'Toxin': 5}}, 5)

    def test_matching_water_dose_is_accepted(self):
        self.check_transfer({'volume': 30, 'contents': {'Water': 30}},
                            {'volume': 0, 'contents': {}},
                            {'volume': 25, 'contents': {'Water': 25}},
                            {'volume': 5, 'contents': {'Water': 5}}, 5)

    def test_consuming_medicine_without_reducing_wound_is_not_healing(self):
        from medical_item_trials import assert_healing
        with self.assertRaises(RepairError):
            assert_healing({'damage': 5, 'woundSeverity': 5, 'stack': 15},
                           {'damage': 0, 'woundSeverity': 5, 'stack': 14})

    def test_real_healing_requires_wound_damage_and_stack_changes(self):
        from medical_item_trials import assert_healing
        assert_healing({'damage': 5, 'woundSeverity': 5, 'stack': 15},
                       {'damage': 0, 'woundSeverity': 0, 'stack': 14})

    def test_native_solution_contents_yaml_proves_actual_reagent_and_quantity(self):
        from medical_item_trials import MedicalTrial
        samples = {'Volume': '30', 'MaxVolume': '30',
                   'Contents': '- ReagentId: Water\n  data: []\n  Quantity: 30'}

        def transport(request):
            self.assertEqual(request['op'], 'vv.readMany')
            return {'items': [{'path': p, 'value': samples.get(p.rsplit('/', 1)[-1], 'null')}
                              for p in request['paths']]}

        with tempfile.TemporaryDirectory() as directory:
            with Journal(Path(directory) / 'trial.jsonl') as journal:
                trial = MedicalTrial(JournaledClient(999, journal, transport=transport),
                                     'syringe-transfer', 'Syringe', {})
                self.assertEqual(trial.solution('116331'),
                                 {'serverUid': '116331', 'volume': 30.0, 'maxVolume': 30.0,
                                  'contents': {'Water': 30.0}})

    def test_dispatched_passive_suspension_is_rejected_if_regeneration_stays_enabled(self):
        from medical_item_trials import MedicalTrial
        good = dict(server='127.0.0.1:12415', session='fixture-session',
                    connected=True, permitted=True, paused=False, actor='10')

        def transport(request):
            if request['op'] == 'status':
                return good
            if request['op'] == 'vv.writeMany':
                return {'status': 'dispatched', 'result': {'dispatched': True}}
            if request['op'] == 'vv.readMany':
                return {'items': [{'path': p, 'value': '[Alive]' if p.endswith('/AllowedStates') else '0'}
                                  for p in request['paths']]}
            self.fail('Unexpected operation: ' + request['op'])

        with tempfile.TemporaryDirectory() as directory:
            with Journal(Path(directory) / 'trial.jsonl') as journal:
                client = JournaledClient(999, journal, transport=transport)
                client.observe_session()
                trial = MedicalTrial(client, 'topical-burn', 'Ointment', {})
                trial.actor_uid = '100'
                with self.assertRaises(RepairError):
                    trial.disable_fixture_regeneration('101')


if __name__ == '__main__':
    unittest.main()
