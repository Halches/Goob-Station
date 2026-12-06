import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from build_function_inventory import subscriptions, classify_items, build


class FunctionInventoryTests(unittest.TestCase):
    def test_nested_event_generics_and_named_arguments_keep_source_lines(self):
        source = '''// header
SubscribeLocalEvent<InjectorComponent, GetVerbsEvent<AlternativeVerb>>(
    OnVerb, after: new[] { typeof(OtherSystem) });
SubscribeLocalEvent<StackComponent, ActivateInWorldEvent>(OnUse);
'''
        rows = subscriptions(source)
        self.assertEqual(['InjectorComponent', 'StackComponent'], [r['componentClass'] for r in rows])
        self.assertEqual('GetVerbsEvent<AlternativeVerb>', rows[0]['event'])
        self.assertEqual('OnVerb', rows[0]['handler'])
        self.assertEqual(2, rows[0]['line'])

    def test_comments_and_strings_do_not_invent_subscriptions(self):
        source = '''// SubscribeLocalEvent<FakeComponent, FakeEvent>(Nope);
/* SubscribeLocalEvent<FakeComponent, FakeEvent>(Nope); */
var text = "SubscribeLocalEvent<FakeComponent, FakeEvent>(Nope)";
SubscribeLocalEvent<RealComponent, RealEvent>(Handle);
'''
        self.assertEqual(['RealComponent'], [r['componentClass'] for r in subscriptions(source)])

    def test_configuration_variants_and_every_item_are_accounted_for(self):
        rows = classify_items([
            {'id': 'A', 'effectiveComponents': ['Item', 'Injector'], 'componentData': {'Injector': {'type': 'Injector', 'dose': 5}}},
            {'id': 'B', 'effectiveComponents': ['Item', 'Injector'], 'componentData': {'Injector': {'dose': 5, 'type': 'Injector'}}},
            {'id': 'C', 'effectiveComponents': ['Item', 'Injector'], 'componentData': {'Injector': {'type': 'Injector', 'dose': 10}}},
            {'id': 'D', 'effectiveComponents': ['Marker'], 'componentData': {}},
        ])
        self.assertEqual(3, rows['Injector']['itemCount'])
        self.assertEqual(2, len(rows['Injector']['configurationGroups']))
        self.assertEqual(['A', 'B'], rows['Injector']['configurationGroups'][0]['itemIds'])
        self.assertEqual(['D'], rows['Marker']['itemIds'])
        self.assertEqual('pending', rows['Injector']['reviewStatus'])
        self.assertEqual('not_inferred', rows['Injector']['gameplayVerification'])

    def test_goobstation_systems_and_generic_bindings_are_not_omitted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'Content.Goobstation.Shared'
            folder.mkdir()
            (folder / 'RealSystem.cs').write_text('''
class EffectSystem : BaseEffectSystem<SmokeOnTriggerComponent> {}
class NativeSystem { void Initialize() {
    SubscribeLocalEvent<SmokeOnTriggerComponent, TriggerEvent>(Handle);
} }
''', encoding='utf-8')
            inventory = root / 'items.json'
            inventory.write_text(json.dumps({'metadata': {}, 'items': [
                {'id': 'SmokeGrenade', 'effectiveComponents': ['SmokeOnTrigger'], 'componentData': {}}
            ]}), encoding='utf-8')
            database = root / 'index.sqlite3'
            with closing(sqlite3.connect(database)) as db:
                db.execute('CREATE TABLE entries(key TEXT,kind TEXT,source TEXT,meta TEXT)')
                db.commit()
            result = build(root, inventory, database)
            component = result['components'][0]
            self.assertEqual('TriggerEvent', component['directSubscriptions'][0]['event'])
            self.assertEqual('EffectSystem', component['genericBindingsToReview'][0]['systemClass'])
            self.assertEqual('pending', component['reviewStatus'])

            self.assertNotIn('sourceRevision', result)
            self.assertIn('scannedSources', result)
            first_hash = result['scannedSources']['manifestSha256']
            (folder / 'RealSystem.cs').write_text('''
class NativeSystem { void Initialize() {
    SubscribeLocalEvent<SmokeOnTriggerComponent, ChangedEvent>(Handle);
} }
''', encoding='utf-8')
            changed = build(root, inventory, database)
            self.assertNotEqual(first_hash, changed['scannedSources']['manifestSha256'])
            self.assertEqual(result['inventory'], changed['inventory'])


if __name__ == '__main__':
    unittest.main()
