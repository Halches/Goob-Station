import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent


class ItemQueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inventory = self.root / 'inventory.json'
        self.families = self.root / 'families.json'
        self.evidence = self.root / 'preflight.jsonl'
        self.behaviors = self.root / 'behaviors.jsonl'
        self.runtime = self.root / 'runtime.json'
        items = []
        for proto_id in ['GrenadeExactBox', 'GrenadeExact', 'GrenadeOther', 'GrenadeThird']:
            items.append({'id': proto_id, 'name': 'учебная граната', 'source': 'grenades.yml',
                          'runtimeAvailable': True, 'sourceYaml': 'DO_NOT_PRINT' * 10000,
                          'effectiveComponents': ['Item', 'TimerTrigger', 'TriggerOnUse'],
                          'componentData': {'Item': {'type': 'Item', 'size': 'Small'},
                                            'TimerTrigger': {'type': 'TimerTrigger', 'delay': 3},
                                            'TriggerOnUse': {'type': 'TriggerOnUse'}}})
        self.inventory.write_text(json.dumps({'metadata': {}, 'items': items}), encoding='utf8')
        self.families.write_text(json.dumps({'families': [{'id': 'trigger.timer', 'verification': 'in_game',
            'match': {'all': ['TimerTrigger'], 'any': ['TriggerOnUse', 'TriggerOnActivate']},
            'native': [{'input': 'ActivateItemInHand', 'condition': 'In active hand'}]}]}), encoding='utf8')
        self.evidence.write_text(json.dumps({'event': 'result', 'id': 'GrenadeExact',
            'status': 'gm_operations_verified', 'checks': ['spawn', 'Item.Size.edit', 'delete'],
            'gameplayMechanics': 'not_tested'}) + '\n{"event":', encoding='utf8')
        self.runtime.write_text(json.dumps({'ids': ['GrenadeOther']}), encoding='utf8')

    def query(self, *args):
        process = subprocess.run([sys.executable, str(HERE / 'query_item.py'), *args,
            '--database', str(self.inventory), '--families', str(self.families),
            '--evidence', str(self.evidence), '--behaviors', str(self.behaviors)],
            capture_output=True, text=True, encoding='utf8')
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertNotIn('DO_NOT_PRINT', process.stdout)
        if '--full' not in args:
            self.assertLess(len(process.stdout.encode('utf8')), 12000)
        return json.loads(process.stdout)

    def test_exact_id_wins_and_output_respects_limit_and_omits_raw_yaml(self):
        exact = self.query('grenadeexact', '--limit', '1')
        self.assertEqual([item['id'] for item in exact['results']], ['GrenadeExact'])
        russian = self.query('учебная', 'граната', '--limit', '3')
        self.assertEqual(len(russian['results']), 3)
        self.assertEqual(russian['matched'], 4)

    def test_gm_operations_and_family_match_do_not_verify_gameplay(self):
        item = self.query('GrenadeExact')['results'][0]
        self.assertEqual(item['evidence']['gmOperations']['status'], 'gm_operations_verified')
        self.assertEqual(item['evidence']['gameplayMechanics']['preflightStatus'], 'not_tested')
        self.assertEqual(item['evidence']['gameplayMechanics']['trials'], [])
        self.assertEqual(item['sourceOnly']['nativeActivation'][0]['level'], 'source_only_family')
        self.assertEqual(item['sourceOnly']['nativeActivation'][0]['catalogVerification'], 'in_game')
        self.assertEqual(item['sourceOnly']['componentData']['TimerTrigger']['delay'], 3)
        self.assertTrue(item['runtime_available'])
        sibling = self.query('GrenadeOther')['results'][0]
        self.assertEqual(sibling['evidence']['gmOperations']['status'], 'not_recorded')

    def test_fast_routes_preserve_preparation_and_inapplicable_conditions(self):
        inventory = json.loads(self.inventory.read_text(encoding='utf8'))
        for item in inventory['items']:
            item['effectiveComponents'].append('Clothing')
            item['componentData']['Clothing'] = {'type': 'Clothing', 'quickEquip': False}
        self.inventory.write_text(json.dumps(inventory), encoding='utf8')
        families = {'families': [
            {'id': 'inventory.clothing', 'match': {'all': ['Item', 'Clothing']},
             'native': [{'input': 'ActivateItemInHand', 'condition': 'Clothing.QuickEquip=true'}]},
            {'id': 'trigger.timer', 'match': {'all': ['TimerTrigger']},
             'before': ['timer inactive'], 'contraindications': ['no live players'],
             'native': [{'route': 'activate_on_floor', 'steps': ['Add TriggerOnActivate; align KeyOut/KeysIn; ActivateItemInWorld']}]}]}
        self.families.write_text(json.dumps(families), encoding='utf8')
        routes = self.query('GrenadeExact', '--limit', '1')['results'][0]['sourceOnly']['nativeActivation']
        self.assertEqual(routes[0]['family'], 'trigger.timer')
        floor = routes[0]['native'][0]
        self.assertTrue(floor['requiresPreparation'])
        self.assertTrue(floor['mandatoryDetailsBeforeExecution'])
        clothing = next(r for r in routes if r['family'] == 'inventory.clothing')['native'][0]
        self.assertTrue(clothing['notApplicableInSource'])
        detailed = self.query('GrenadeExact', '--limit', '1', '--full')['results'][0]['sourceOnly']['nativeActivation'][0]
        self.assertEqual(detailed['before'], ['timer inactive'])
        self.assertEqual(detailed['contraindications'], ['no live players'])

    def test_runtime_snapshot_overrides_cached_inventory_and_trials_stay_exact_item(self):
        self.behaviors.write_text(json.dumps({'id': 'GrenadeOther', 'scenario': 'activation',
            'status': 'in_game_verified', 'checks': ['timer_started']}), encoding='utf8')
        item = self.query('GrenadeExact', '--runtime', str(self.runtime))['results'][0]
        self.assertFalse(item['runtime_available'])
        self.assertEqual(item['evidence']['gameplayMechanics']['trials'], [])
        other = self.query('GrenadeOther', '--runtime', str(self.runtime))['results'][0]
        self.assertTrue(other['runtime_available'])
        self.assertEqual(other['evidence']['gameplayMechanics']['trials'][0]['status'], 'in_game_verified')
        self.assertEqual(other['evidence']['gameplayMechanics']['trials'][0]['scope'], 'exact_item_and_scenario_only')

    def test_fast_output_whitelists_fields_and_full_retains_selected_item_details(self):
        inventory = json.loads(self.inventory.read_text(encoding='utf8'))
        item = inventory['items'][1]
        item['effectiveComponents'] += ['Sprite', 'Fixtures', 'Physics', 'Destructible']
        item['componentData']['TimerTrigger']['unselectedField'] = 'full detail'
        for name in ['Sprite', 'Fixtures', 'Physics', 'Destructible']:
            item['componentData'][name] = {'type': name, 'irrelevant': 'large display data'}
        self.inventory.write_text(json.dumps(inventory), encoding='utf8')
        fast = self.query('GrenadeExact', '--limit', '1')
        fields = fast['results'][0]['sourceOnly']['componentData']
        self.assertNotIn('unselectedField', fields['TimerTrigger'])
        self.assertNotIn('Sprite', fields)
        self.assertNotIn('Fixtures', fields)
        self.assertNotIn('Physics', fields)
        self.assertNotIn('Destructible', fields)
        self.assertLess(len(json.dumps(fast, ensure_ascii=False).encode('utf8')), 3000)
        full = self.query('GrenadeExact', '--limit', '1', '--full')
        self.assertEqual(full['results'][0]['sourceOnly']['componentData']['TimerTrigger']['unselectedField'], 'full detail')

    def test_default_preserves_trial_level_without_dumping_observation_payload(self):
        self.behaviors.write_text(json.dumps({'id': 'GrenadeExact', 'scenario': 'timer',
            'status': 'passed', 'gameplayMechanics': 'timer_started_only',
            'evidence': {'observations': {'large_snapshot': 'full-only-detail'}}}), encoding='utf8')
        fast = self.query('GrenadeExact', '--limit', '1')['results'][0]
        trial = fast['evidence']['gameplayMechanics']['trials'][0]
        self.assertEqual(trial['status'], 'passed')
        self.assertEqual(trial['gameplayMechanics'], 'timer_started_only')
        self.assertNotIn('evidence', trial)
        self.assertTrue(trial['evidenceOmitted'])
        full = self.query('GrenadeExact', '--limit', '1', '--full')['results'][0]
        self.assertEqual(full['evidence']['gameplayMechanics']['trials'][0]['evidence']['observations']['large_snapshot'], 'full-only-detail')


class ItemInventoryCliTests(unittest.TestCase):
    def test_cli_uses_explicit_root_runtime_and_output_and_inherits_item(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / 'Resources/Prototypes'
            folder.mkdir(parents=True)
            (folder / 'item.yml').write_text('- type: entity\n  id: BaseTestItem\n  abstract: true\n  components:\n  - type: Item\n- type: entity\n  id: TestItem\n  parent: BaseTestItem\n  suffix: Test\n', encoding='utf8')
            runtime = root / 'runtime.json'
            runtime.write_text('{"ids":["TestItem"]}', encoding='utf8')
            database = root / 'knowledge.sqlite3'
            with closing(sqlite3.connect(database)) as conn:
                conn.executescript('CREATE TABLE entries(kind TEXT,key TEXT,title TEXT,meta TEXT,body TEXT); CREATE TABLE metadata(key TEXT,value TEXT);')
                conn.execute('INSERT INTO metadata VALUES(?,?)', ('report', '{}'))
                conn.commit()
            output = root / 'custom/inventory.json'
            process = subprocess.run([sys.executable, str(HERE / 'build_item_inventory.py'),
                '--root', str(root), '--runtime', str(runtime), '--database', str(database), '--output', str(output)],
                capture_output=True, text=True, encoding='utf8')
            self.assertEqual(process.returncode, 0, process.stderr)
            inventory = json.loads(output.read_text(encoding='utf8'))
            self.assertEqual([item['id'] for item in inventory['items']], ['TestItem'])
            self.assertEqual(inventory['items'][0]['suffix'], 'Test')
            self.assertEqual(inventory['items'][0]['effectiveComponents'], ['Item'])
            self.assertTrue(inventory['items'][0]['runtimeAvailable'])
            self.assertEqual(inventory['metadata']['componentDataVerification'],
                             'source_only_composition; runtime_effective_fields_not_verified')
            self.assertTrue(output.with_name('inventory-summary.json').exists())


if __name__ == '__main__':
    unittest.main()
