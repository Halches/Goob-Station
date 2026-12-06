import json
from pathlib import Path
import unittest

import lookup

HERE = Path(__file__).parent
ROOT = HERE.parents[2]


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class NativeShieldEvidenceTests(unittest.TestCase):
    def test_all_exact_shield_consumers_have_native_brace_cycles_and_cleanup(self):
        proof = read('catalog-functions-verification.json')
        e = proof['evidence']
        self.assertTrue('blockingNativeBraceMatrix' in e, 'Missing native shield matrix')
        matrix = e['blockingNativeBraceMatrix']
        inventory = json.loads((ROOT / 'bin/GmKnowledge/items-inventory.json').read_text(encoding='utf-8-sig'))
        expected = {r['id'] for r in inventory['items'] if 'Blocking' in r['effectiveComponents']}
        self.assertEqual(17, matrix['candidateCount'])
        self.assertEqual(expected, {r['id'] for r in matrix['rows']})
        self.assertEqual(17, len(matrix['rows']))
        for row in matrix['rows']:
            with self.subTest(prototype=row['id']):
                self.assertEqual('passed', row['status'])
                self.assertEqual(row['before'], row['restored'])
                self.assertFalse(row['before']['shield']['Blocking/IsBlocking'])
                self.assertTrue(row['on']['shield']['Blocking/IsBlocking'])
                self.assertTrue(row['on']['actor']['Transform/Anchored'])
                self.assertEqual('Static', row['on']['actor']['Physics/BodyType'])
                self.assertTrue(row['on']['actor']['Fixtures/Fixtures[blocking-active]']['hard'])
                self.assertEqual(row['before']['shield']['ItemToggle/Activated'], row['on']['shield']['ItemToggle/Activated'])
                self.assertIsNone(row['cleanup']['parent']['MetaData/EntityName'])
                self.assertTrue(all(v is None for v in row['cleanup']['children'].values()))
        cases = read('catalog-functions-cases.json')['cases']
        self.assertEqual(expected, {r['id'] for r in cases if r['recipeId']=='item.shield.native.brace.variants'})
        self.assertEqual({'Eye/DrawLight': True, 'Eye/DrawFov': True}, e['blockingNativeViewRestored'])
        final = e['blockingNativeFinalActor']
        self.assertEqual(proof['grid'], final['entity']['parent'])
        self.assertEqual(0, final['fields']['Damageable/TotalDamage'])
        self.assertEqual(0, final['fields']['Stamina/StaminaDamage'])
        self.assertFalse(final['fields']['Transform/Anchored'])
        self.assertIsNone(final['fields']['BlockingUser/BlockingItem'])

    def test_real_native_self_hits_distinguish_off_passive_and_braced_absorption(self):
        proof = read('catalog-functions-verification.json'); e = proof['evidence']
        self.assertTrue('blockingNativeSelfOffActualHit' in e, 'Missing original actual native hit')
        hits = [e['blockingNativeSelfOffActualHit'], e['blockingNativeSelfPassiveActualHit'], e['blockingNativeSelfBracedActualHit']]
        self.assertEqual([8, 2.8, 0], [v['actor']['Damageable/TotalDamage'] for v in hits])
        self.assertEqual([0, 15.6, 25.6], [v['shield']['shield']['Damageable/TotalDamage'] for v in hits])
        self.assertEqual([600, 584.4, 574.4], [v['shield']['shield']['Battery/LastCharge'] for v in hits])
        for suffix, case in [('Off','blocking_native_one_real_self_crowbar_hit_unpowered_control'),
                             ('Passive','blocking_native_one_real_self_crowbar_hit_powered_passive_comparison'),
                             ('Braced','blocking_native_one_real_self_crowbar_hit_powered_braced_comparison')]:
            with self.subTest(phase=suffix):
                restored = e['blockingNativeSelf'+suffix+'ActorRestored']
                self.assertEqual(0, restored['Damageable/TotalDamage'])
                self.assertEqual(0, restored['Stamina/StaminaDamage'])
                journal = ROOT / next(s['path'] for s in proof['sources'] if Path(s['path']).stem==case)
                requests = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
                presses = [v['arguments']['arguments']['action'] for v in requests
                    if v.get('event')=='mcp_request' and v.get('tool')=='gm_action'
                    and v['arguments'].get('operation')=='input'
                    and v['arguments']['arguments'].get('key')=='MouseLeft']
                self.assertEqual(['down','up'], presses)
        self.assertEqual('reconciled', proof['cases']['blocking_native_one_real_self_crowbar_hit_unpowered_control']['status'])
        self.assertEqual('91ef1b807a1d47a3b23462ca78f6a2ef', e['blockingNativeOriginalLazyHealOperation']['id'])
        self.assertGreater(e['blockingNativeOriginalHealActualStillDamaged']['Damageable/TotalDamage'], 0)

    def test_eligibility_drop_release_and_search_keep_their_scope(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertTrue('blockingNativeOverlapBefore' in e, 'Missing native occupied tile control')
        self.assertEqual(e['blockingNativeOverlapBefore'], e['blockingNativeOverlapActualRefusal'])
        self.assertTrue(e['blockingNativeClearedTileActualBrace']['actor']['Transform/Anchored'])
        self.assertIsNone(e['blockingNativeOriginalGuestActuallyGone']['MetaData/EntityName'])
        self.assertEqual('d2f37ae634504508a65dccca3daf3b84', e['blockingNativeOriginalGuestDeleteOperation']['id'])
        drop = e['blockingNativeBracedDropActualRelease']
        self.assertFalse(drop['actor']['Transform/Anchored'])
        self.assertIsNone(drop['actor']['Fixtures/Fixtures[blocking-active]'])
        self.assertIsNone(drop['shield']['Blocking/User'])
        self.assertTrue(drop['shield']['ItemToggle/Activated'])
        for query, expected in {
            'подними RiotShield': 'item.shield.native.brace.variants',
            'включи BlueShieldShield': 'item.shield.native.power.toggle',
            'щит сброс из руки снимает блокирование': 'item.shield.native.brace.drop.release',
            'щит соседний персонаж мешает поднять': 'item.shield.native.brace.occupied.tile',
            'щит монтировка поглощение урона': 'item.shield.native.crowbar.absorption',
        }.items():
            with self.subTest(query=query):
                self.assertEqual(expected, lookup.lookup(query)['results'][0]['key'])


if __name__ == '__main__':
    unittest.main()
