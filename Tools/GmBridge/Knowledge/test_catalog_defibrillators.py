from collections import Counter
import json
from pathlib import Path
import unittest

import lookup

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class NativeDefibrillatorEvidenceTests(unittest.TestCase):
    def proof(self):
        p = read('catalog-functions-verification.json')
        self.assertTrue('defibNativeExactEightCatalogueRoutes' in p['evidence'], 'Missing native medical catalogue routes')
        return p, p['evidence']

    def test_exact_eight_catalogue_routes_and_final_cleanup_are_accounted_for(self):
        p, e = self.proof()
        inventory = json.loads((ROOT / 'bin/GmKnowledge/items-inventory.json').read_text(encoding='utf-8-sig'))['items']
        expected = {r['id'] for r in inventory if 'Defibrillator' in r['effectiveComponents']}
        routes = e['defibNativeExactEightCatalogueRoutes']
        self.assertEqual(8, routes['candidateCount'])
        self.assertEqual(expected, {r['id'] for r in routes['rows']})
        self.assertEqual(8, len(routes['rows']))
        for row in routes['rows']:
            self.assertEqual('passed', p['cases'][row['sourceCase']]['status'])
            self.assertEqual(p['cases'][row['sourceCase']]['session'], row['session'])
        self.assertEqual('defib_native_dead_to_critical_consumes_charge',
                         next(r for r in routes['rows'] if r['id']=='Defibrillator')['sourceCase'])
        self.assertEqual(30, len(e['defibNativeFinalThirtyRegisteredFixturesGone']))
        self.assertTrue(all(v is None for v in e['defibNativeFinalThirtyRegisteredFixturesGone'].values()))
        final = e['defibNativeFinalAuditActor']
        self.assertEqual(p['grid'], final['entity']['parent'])
        self.assertEqual(0, final['fields']['Damageable/TotalDamage'])
        self.assertEqual(0, final['fields']['Stamina/StaminaDamage'])
        self.assertTrue(final['fields']['StandingState/Standing'])
        self.assertFalse(final['fields']['CombatMode/IsInCombatMode'])
        self.assertTrue(all(not es for h, es in final['entity']['containers'].items() if h.endswith(' hand')))

    def test_new_native_zaps_use_actual_baselines_and_untreated_controls(self):
        p, e = self.proof()
        cases = read('catalog-functions-cases.json')['cases']
        for name, count, recipe in [
            ('defibNativeAlwaysPoweredMatrix', 2, 'item.defibrillator.native.alwayspowered.onehand'),
            ('defibNativeFilledVariantMatrix', 3, 'item.defibrillator.native.filled.variants'),
            ('defibNativeEmptyVariantMatrix', 2, 'item.defibrillator.native.empty.cell.recovery'),
        ]:
            matrix = e[name]
            self.assertEqual(count, matrix['candidateCount'])
            self.assertEqual(count, len(matrix['rows']))
            self.assertEqual({v['id'] for v in matrix['rows']}, {v['id'] for v in cases if v['recipeId']==recipe})
            for row in matrix['rows']:
                with self.subTest(prototype=row['id']):
                    self.assertEqual('passed', row['status'])
                    patient = next(k for k in row['before'] if k.lower().endswith('patient'))
                    control = next(k for k in row['before'] if k.lower().endswith('control'))
                    before = row['before'][patient]
                    self.assertEqual('Dead', before['MobState/CurrentState'])
                    self.assertEqual('Critical', row['actual']['MobState/CurrentState'])
                    self.assertAlmostEqual(40, before['Damageable/Damage/DamageDict[Asphyxiation]']-
                                           row['actual']['Damageable/Damage/DamageDict[Asphyxiation]'], delta=.06)
                    self.assertAlmostEqual(35, before['Damageable/TotalDamage']-row['actual']['Damageable/TotalDamage'], delta=.06)
                    self.assertEqual(row['before'][control], row['control'])
                    self.assertEqual(row['before'], row.get('off', row.get('missingCell', {}).get('patients')))
                    self.assertTrue(all(v is None for snapshot in row['cleanup'].values() for v in snapshot.values()))
        for row in e['defibNativeAlwaysPoweredMatrix']['rows']:
            self.assertEqual(['False', 'False'], row['noBatteryComponents'])
            self.assertEqual(1, sum(len(es) for h, es in row['oneHandStock']['hands'].items() if h.endswith(' hand')))
        for row in e['defibNativeFilledVariantMatrix']['rows']:
            self.assertEqual(1, len(row['stock']['entity']['containers']['cell_slot']))
            self.assertEqual(100, row['stock']['fields']['PowerCellDraw/UseCharge'])
            if not row['hasSelfRecharger']:
                self.assertLess(row['cellAfter']['Battery/LastCharge'], row['cellBefore']['Battery/LastCharge'])

    def test_empty_recovery_proves_hand_constraints_real_cell_and_virtual_disposal(self):
        p, e = self.proof()
        rows = {r['id']: r for r in e['defibNativeEmptyVariantMatrix']['rows']}
        for row in rows.values():
            self.assertEqual([], row['stock']['entity']['containers']['cell_slot'])
            self.assertFalse(row['missingCell']['toggle']['ItemToggle/Activated'])
            self.assertEqual([], row['missingCell']['slot'])
            self.assertEqual([p['owned'][row['cellKey']]['net']], row['insertedCell']['containers']['cell_slot'])
            self.assertLess(row['cellAfter']['Battery/LastCharge'], row['cellBefore']['Battery/LastCharge'])
        two = rows['DefibrillatorEmpty']; compact = rows['DefibrillatorCompactEmpty']
        self.assertTrue(two['requiresTwoHands'])
        self.assertEqual(two['stock']['handsOneFree'], two['oneFreePickup']['hands'])
        self.assertEqual(2, len(two['virtualItems']))
        self.assertEqual(2, len({v['key'] for v in two['virtualItems']}))
        for virtual in two['virtualItems']:
            self.assertIsNotNone(virtual['before']['MetaData/NetEntity'])
            self.assertIsNone(virtual['afterDrop']['MetaData/NetEntity'])
        self.assertFalse(compact['requiresTwoHands'])
        self.assertEqual([], compact['virtualItems'])
        self.assertEqual(1, sum(len(v) for v in compact['stock']['handsOneFree'].values()))
        self.assertEqual(2, sum(len(v) for v in compact['oneFreePickup']['hands'].values()))
        multi = [r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.multihand.hold.release']
        self.assertTrue({'Defibrillator', 'DefibrillatorEmpty', 'DefibrillatorCompactEmpty'} <= {r['id'] for r in multi})

    def test_original_preparation_is_not_replayed_and_cache_keeps_exact_routes(self):
        p, e = self.proof()
        targets = {v['net'] for k, v in p['owned'].items()
            if k.startswith(('defibNative', 'defibFilledNative_', 'defibEmptyNative_')) and k.lower().endswith(('patient','control'))}
        self.assertEqual(14, len(targets))
        damage = Counter()
        for source in p['sources']:
            if not Path(source['path']).stem.startswith('defib_native_'):
                continue
            for line in (ROOT/source['path']).read_text(encoding='utf-8').splitlines():
                v = json.loads(line)
                if v.get('event')!='mcp_request' or v.get('tool')!='gm_action':
                    continue
                request = v['arguments']
                if request.get('operation')=='console':
                    text = request['arguments'].get('command','')
                    for net in targets:
                        if text=='damage Asphyxiation 205 true '+net:
                            damage[net] += 1
        self.assertEqual({net: 1 for net in targets}, dict(damage))
        self.assertEqual('reconciled', p['cases']['defib_native_alwayspowered_onehand_exact_stock_and_matched_dead_pair']['status'])
        self.assertEqual('reconciled', p['cases']['defib_native_mod_device_standalone_onehand_actual_zap_and_control_cleanup']['status'])
        self.assertEqual(204.99, e['defibNativeOneHandOriginalImmediateDeadRead']['health']['Damageable/TotalDamage'])
        self.assertEqual(205.98, e['defibNativeModPatientActualDead']['Damageable/TotalDamage'])
        for query, expected in {
            'одноручный дефибриллятор без батарейки': 'item.defibrillator.native.alwayspowered.onehand',
            'DefibrillatorCompact штатный разряд': 'item.defibrillator.native.filled.variants',
            'DefibrillatorEmpty вставить батарейку': 'item.defibrillator.native.empty.cell.recovery',
            'одна свободная рука двуручный предмет': 'item.multihand.hold.release',
        }.items():
            with self.subTest(query=query):
                self.assertEqual(expected, lookup.lookup(query)['results'][0]['key'])


if __name__ == '__main__':
    unittest.main()
