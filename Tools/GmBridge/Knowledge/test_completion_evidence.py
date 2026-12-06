"""Acceptance checks for the recorded GM trial, never a substitute for playing it."""
import json
from pathlib import Path
import unittest

HERE = Path(__file__).parent


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class CompletionEvidenceTests(unittest.TestCase):
    def test_toolshed_inventory_instructions_use_explicit_net_entities(self):
        cards = {c['id']: c for c in read('recipes.json')}
        for key in ('inventory.spawn', 'inventory.move', 'inventory.copy', 'storage.insert'):
            with self.subTest(recipe=key):
                text = cards[key]['procedure']
                self.assertNotIn('ServerUid', text)
                self.assertIn('ent n<', text)

    def test_promotions_have_successful_cases_and_scoped_instructions(self):
        proof = read('gm-completion-verification.json')
        initial = set(proof['initialCatalogOnlyIds'])
        passed = {key for case in proof['cases'].values() if case['status'] == 'passed'
                  for key in case.get('recipeIds', [])}
        self.assertEqual(47, len(initial))
        self.assertEqual(initial, passed)
        self.assertEqual(initial, set(proof['appliedRecipeIds']))
        self.assertEqual([], proof['testedAwaitingDocumentation'])
        cards = {c['id']: c for c in read('recipes.json')}
        for key in initial:
            with self.subTest(recipe=key):
                card = cards[key]
                self.assertEqual('in_game', card['verification'])
                for field in ('procedure', 'check', 'testedCase', 'scope', 'evidence'):
                    self.assertTrue(card[field])
                self.assertIn('gm-completion-verification.json', card['evidence'])

    def test_station_light_effect_and_exact_restore_cover_every_frozen_target(self):
        e = read('gm-completion-verification.json')['evidence']
        before, off, restored = (e[k] for k in
            ('fullStationLightBefore', 'fullStationLightOff', 'fullStationLightRestored'))
        self.assertEqual(before, restored)
        targets = e['allStationLampRaw']
        self.assertEqual(46, len(set(targets)))
        for raw in targets:
            self.assertIs(off[f'/entity/{raw}/PointLight/Enabled'], False)
        self.assertIs(e['lightStationOutsideUnaffected']['PointLight/Enabled'], True)
        self.assertTrue(any(v is True for p, v in before.items() if p.endswith('/PointLight/Enabled')))

    def test_fax_delivery_and_search_are_actual_effects(self):
        e = read('gm-completion-verification.json')['evidence']
        paper = e['faxDeliveredPaper']
        marker = paper['MetaData/EntityName']
        self.assertIn(marker, paper['Paper/Content'])
        positive = [c['text'] for c in e['adminLogsPositive']['controls'] if c['type'] == 'AdminLogLabel']
        self.assertTrue(any(marker in text for text in positive))
        negative = [c for c in e['adminLogsNegative']['controls'] if c['type'] == 'AdminLogLabel']
        self.assertEqual([], negative)

    def test_welding_and_midi_include_real_effect_and_stop(self):
        e = read('gm-completion-verification.json')['evidence']
        self.assertGreater(float(e['railingDamaged']['Damageable/TotalDamage']), 0)
        self.assertEqual(0, float(e['railingRepaired']['Damageable/TotalDamage']))
        self.assertLess(e['welderFuelAfterRepair']['Solution/Solution/Volume'],
                        e['welderFuelBefore']['Solution/Solution/Volume'])
        self.assertIs(e['welderOn']['Welder/Enabled'], True)
        self.assertIs(e['welderOff']['Welder/Enabled'], False)
        self.assertGreater(e['midiPlayingLater']['PlayerTick'], e['midiPlayingBefore']['PlayerTick'])
        self.assertIs(e['midiStopped']['IsMidiOpen'], False)
        self.assertIs(e['midiServerPlaying']['Instrument/Playing'], True)
        self.assertIs(e['midiServerStopped']['Instrument/Playing'], False)

    def test_emergency_launch_moves_through_ftl_to_linked_destination(self):
        e = read('gm-completion-verification.json')['evidence']
        history = e['evacLaunchHistory']
        self.assertTrue(any(x['FTL/State'] == 'Starting' for x in history))
        self.assertTrue(any(x['FTL/State'] == 'Travelling' for x in history))
        final = e['evacCentcommFinal']
        dest = e['evacLinkedDestinationMap']
        self.assertEqual(dest, final['Transform/MapID'])
        self.assertNotEqual(e['evacLaunchBefore']['Transform/MapID'], final['Transform/MapID'])
        self.assertIn(final['FTL/State'], (None, 'Available', 'Cooldown'))


if __name__ == '__main__':
    unittest.main()
