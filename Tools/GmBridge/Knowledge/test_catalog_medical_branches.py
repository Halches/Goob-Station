from datetime import datetime
import json
from pathlib import Path
import unittest

import lookup

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


def vv_values(node):
    if isinstance(node, list):
        for value in node:
            yield from vv_values(value)
    elif isinstance(node, dict):
        if 'path' in node and 'value' in node:
            yield node['path'], node['value']
        for value in node.values():
            yield from vv_values(value)


class NativeMedicalBranchTests(unittest.TestCase):
    def proof(self):
        p = read('catalog-functions-verification.json')
        self.assertTrue('defibBranchesNativeFinalTenRegisteredGone' in p['evidence'], 'Missing completed medical branches')
        return p, p['evidence']

    def test_critical_zap_adds_damage_and_gm_restoration_is_separate(self):
        p, e = self.proof()
        before = e['defibCriticalNativeBefore']; pk = 'defibBranchCritical_patient'; ck = 'defibBranchCritical_control'
        actual = e['defibCriticalNativeActualZap']
        self.assertEqual('Critical', actual['MobState/CurrentState'])
        self.assertAlmostEqual(before[pk]['Damageable/Damage/DamageDict[Asphyxiation]'], actual['Damageable/Damage/DamageDict[Asphyxiation]'], delta=.05)
        self.assertAlmostEqual(5, actual['Damageable/TotalDamage']-before[pk]['Damageable/TotalDamage'], delta=.05)
        self.assertEqual(before[ck], e['defibCriticalNativeUntreatedControl'])
        self.assertTrue(e['defibCriticalNativeStock']['fields']['Defibrillator/CanDefibCrit'])
        frame = e['defibCriticalNativeRunningDoAfter']
        self.assertEqual(frame['index'], frame['fields']['Index'])
        self.assertFalse(frame['fields']['Completed'])
        self.assertIsNone(frame['fields']['Cancelled'])  # Unexposed getter, not false.
        self.assertFalse(frame['runningMetadataAvailable'])
        self.assertEqual(str(frame['fields']['Args/Target']), p['owned'][pk]['uid'])
        self.assertEqual('ent n'+p['owned'][pk]['net']+' | rejuvenate ??', e['defibCriticalSeparateGmRecoveryCommand'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0,'Damageable/Damage/DamageDict[Asphyxiation]':0}, e['defibCriticalSeparateGmActualAlive'])
        self.assertEqual('item.defibrillator.native.critical.no.heal', lookup.lookup('дефибриллятор критический не лечит')['results'][0]['key'])

    def test_drop_interrupts_an_observed_record_before_delay_then_held_control_works(self):
        p, e = self.proof()
        running = e['defibCancelNativeOriginalRunningRecord']; frame = running['fields']
        self.assertTrue(running['runningMetadataAvailable'])
        self.assertTrue(frame['Args/NeedHand']); self.assertTrue(frame['Args/BreakOnDropItem'])
        self.assertFalse(frame['Completed']); self.assertIsNone(frame['CancelledTime'])
        self.assertEqual(3, frame['Args/Delay'])
        self.assertLess(e['defibCancelNativeDropElapsedSeconds'], frame['Args/Delay'])
        self.assertIsNone(e['defibCancelNativeAfterDropRecord']['fields']['Index'])
        before = e['defibCancelNativeBefore']; pk = 'defibBranchCancel_patient'; ck = 'defibBranchCancel_control'
        self.assertEqual(before, e['defibCancelNativeBodiesAfterOriginalDeadline'])
        actual = e['defibCancelNativeSamePatientHeldPositive']
        self.assertEqual('Critical', actual['MobState/CurrentState'])
        self.assertAlmostEqual(40, before[pk]['Damageable/Damage/DamageDict[Asphyxiation]']-actual['Damageable/Damage/DamageDict[Asphyxiation]'], delta=.05)
        self.assertEqual(before[ck], e['defibCancelNativeUntreatedControl'])
        case = 'defib_native_running_doafter_drop_cancellation_and_same_patient_held_recovery'
        path = ROOT / next(s['path'] for s in p['sources'] if Path(s['path']).stem==case)
        events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        uses = [v for v in events if v.get('event')=='mcp_request' and v.get('tool')=='gm_action'
                and v['arguments'].get('operation')=='input' and v['arguments']['arguments'].get('function')=='Use'
                and v['arguments']['arguments'].get('entity')==p['owned'][pk]['net']]
        self.assertEqual(2, len(uses))  # Cancelled attempt and distinct held control.
        selector='/entity/'+p['owned']['clinicalOperator']['uid']+'/DoAfter/DoAfters['+str(running['index'])+']/Index'
        removed = [v for v in events if v.get('event')=='mcp_response' and v.get('tool')=='gm_batch'
                   and any(key==selector and (value is None or str(value).strip()=='null') for key,value in vv_values(v.get('value')))]
        self.assertEqual(1, len(removed))
        delta = (datetime.fromisoformat(removed[0]['at'])-datetime.fromisoformat(uses[0]['at'])).total_seconds()
        self.assertLess(delta, frame['Args/Delay'])
        self.assertEqual('item.defibrillator.native.drop.cancel', lookup.lookup('дефибриллятор прервать разряд сброс')['results'][0]['key'])

    def test_unrevivable_is_late_paid_shock_failure_and_removing_only_tag_recovers(self):
        p, e = self.proof(); pk = 'defibBranchUnrevivable_patient'; ck = 'defibBranchUnrevivable_control'
        self.assertEqual(['False'], e['defibUnrevivableNativeOriginallyAbsent'])
        self.assertEqual(['True'], e['defibUnrevivableNativePreparedTag']['has'])
        before = e['defibUnrevivableNativeBeforeTag']; negative = e['defibUnrevivableNativeActualShockWithoutHealing']
        self.assertEqual('Dead', negative['MobState/CurrentState'])
        self.assertAlmostEqual(5, negative['Damageable/TotalDamage']-before[pk]['Damageable/TotalDamage'], delta=.05)
        self.assertAlmostEqual(before[pk]['Damageable/Damage/DamageDict[Asphyxiation]'], negative['Damageable/Damage/DamageDict[Asphyxiation]'], delta=.05)
        late = e['defibUnrevivableNativeLateFailureChargeAndControl']
        self.assertLess(late['cellAfter']['Battery/LastCharge'], late['cellBefore']['Battery/LastCharge'])
        self.assertEqual(before[ck], late['control'])
        removed = e['defibUnrevivableNativeTagRemovedForControl']
        self.assertEqual(['False'], removed['has']); self.assertEqual(negative, removed['health'])
        positive = e['defibUnrevivableNativeSameBodyTagRemovedRecovery']
        self.assertEqual('Critical', positive['MobState/CurrentState'])
        self.assertAlmostEqual(40, negative['Damageable/Damage/DamageDict[Asphyxiation]']-positive['Damageable/Damage/DamageDict[Asphyxiation]'], delta=.05)
        self.assertAlmostEqual(35, negative['Damageable/TotalDamage']-positive['Damageable/TotalDamage'], delta=.05)
        self.assertEqual(before[ck], e['defibUnrevivableNativePositiveCellAndControl']['control'])
        self.assertEqual(10, len(e['defibBranchesNativeFinalTenRegisteredGone']))
        self.assertTrue(all(v is None for v in e['defibBranchesNativeFinalTenRegisteredGone'].values()))
        final = e['defibBranchesNativeFinalActor']
        self.assertEqual(0, final['fields']['Damageable/TotalDamage'])
        self.assertEqual(0, final['fields']['Stamina/StaminaDamage'])
        self.assertTrue(final['fields']['StandingState/Standing'])
        self.assertEqual(p['grid'], final['entity']['parent'])
        self.assertTrue(all(not es for h,es in final['entity']['containers'].items() if h.endswith(' hand')))
        self.assertEqual('item.defibrillator.native.unrevivable.late.failure', lookup.lookup('дефибриллятор Unrevivable заряд тратится')['results'][0]['key'])
        self.assertEqual('item.defibrillator.native.unrevivable.late.failure', lookup.lookup('сними Unrevivable с MobHuman')['results'][0]['key'])


if __name__ == '__main__':
    unittest.main()
