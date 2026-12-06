import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing

spec = importlib.util.spec_from_file_location("knowledge", Path(__file__).with_name("build_knowledge.py"))
knowledge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(knowledge)


class KnowledgeTests(unittest.TestCase):
    def test_rebuild_updates_index_with_an_existing_read_connection(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);db=root/'index.sqlite3'
            knowledge.build(root,{'commands':[]},{'entityIds':[]},[],db)
            with closing(sqlite3.connect(db)) as reader:
                reader.execute('select count(*) from entries').fetchall()
                report=knowledge.build(root,{'commands':[]},{'entityIds':['NewRuntimeEntity']},[],db)
                self.assertEqual(report['total'],1)
                with closing(sqlite3.connect(db)) as check:
                    self.assertEqual(check.execute('select key from entries').fetchall(),[('NewRuntimeEntity',)])

    def test_atmos_devices_are_retrieved_by_common_requests(self):
        recipes=json.loads(Path(__file__).with_name('recipes.json').read_text(encoding='utf-8'))
        cases={'вентиляция откачка':'atmos.vent','скруббер CO2':'atmos.scrubber',
               'объемный насос':'atmos.pumps','воздушная сигнализация':'atmos.alarm'}
        by_id={r['id']:r for r in recipes}
        for key in cases.values():
            self.assertTrue(key in by_id,key)
            self.assertEqual(by_id[key]['verification'],'in_game')
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);db=root/'atmos.sqlite3'
            commands=[{'name':name} for name in {c for r in recipes for c in r.get('commands',[])}]
            knowledge.build(root,{'commands':commands},{'entityIds':[]},recipes,db)
            for query,key in cases.items():
                with self.subTest(query=query):
                    self.assertIn(key,[r['key'] for r in knowledge.search(db,query,'recipe',3)])

    def test_power_and_light_methods_are_verified_and_searchable(self):
        recipes=json.loads(Path(__file__).with_name('recipes.json').read_text(encoding='utf-8'))
        cases={'лкп рубильник':'power.apc.breaker','обрыв кабеля':'power.cable.repair',
               'резерв лкп':'power.apc.reserve','заменить лампочку':'light.bulb.replace',
               'выключатель лампы':'light.switch.link'}
        cards=[r for r in recipes if r['id'].startswith(('power.','light.'))]
        by_id={r['id']:r for r in cards}
        for key in cases.values():
            self.assertEqual(by_id[key]['verification'],'in_game')
            self.assertIn('power-light',by_id[key]['evidence'])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);db=root/'power.sqlite3'
            commands=[{'name':name} for name in {c for r in cards for c in r.get('commands',[])}]
            knowledge.build(root,{'commands':commands},{'entityIds':[]},cards,db)
            for query,key in cases.items():
                with self.subTest(query=query):
                    self.assertIn(key,[r['key'] for r in knowledge.search(db,query,'recipe',3)])

    def test_door_methods_are_verified_and_found_by_gm_requests(self):
        recipes=json.loads(Path(__file__).with_name('recipes.json').read_text(encoding='utf-8'))
        cases={'дверь доступ':'door.access', 'заблокировать шлюз болты':'door.force',
               'аварийный доступ':'door.emergency', 'конфигуратор доступа':'door.configurator'}
        doors=[r for r in recipes if r['id'].startswith('door.')]
        by_id={r['id']:r for r in doors}
        for key in cases.values():
            self.assertEqual(by_id[key]['verification'],'in_game')
            self.assertIn('door-access',by_id[key]['evidence'])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); db=root/'doors.sqlite3'
            commands=[{'name':name} for name in {c for r in doors for c in r.get('commands',[])}]
            knowledge.build(root,{'commands':commands},{'entityIds':[]},doors,db)
            for query,key in cases.items():
                with self.subTest(query=query):
                    self.assertIn(key,[r['key'] for r in knowledge.search(db,query,'recipe',3)])

    def test_verified_room_repair_is_found_by_common_gm_requests(self):
        recipes = json.loads(Path(__file__).with_name('recipes.json').read_text(encoding='utf-8'))
        recipe = next((r for r in recipes if r['id'] == 'atmos.room.repair'), None)
        self.assertIsNotNone(recipe, 'A runnable, verified room repair recipe is missing')
        self.assertEqual(recipe['verification'], 'in_game')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            database = root / 'knowledge.sqlite3'
            commands = [{'name': name} for name in recipe['commands']]
            knowledge.build(root, {'commands': commands}, {'entityIds': []}, [recipe], database)
            for query in ['заделай пол', 'герметизация комната', 'заполни комнату воздухом', 'ремонт после взрыва']:
                with self.subTest(query=query):
                    result = knowledge.search(database, query, 'recipe', 1)
                    self.assertEqual([row['key'] for row in result], ['atmos.room.repair'])

    def test_engine_and_runtime_only_prototypes_are_not_lost(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            folder=root/'RobustToolbox/Resources/Prototypes'
            folder.mkdir(parents=True)
            (folder/'engine.yml').write_text('- type: entity\n  id: Audio\n',encoding='utf8')
            db=root/'db.sqlite3'
            knowledge.build(root,{'commands':[]},{'entityIds':['Audio','OnlyAtRuntime']},[],db)
            with closing(sqlite3.connect(db)) as conn:
                rows=dict(conn.execute("select key,meta from entries where kind='entity'"))
                self.assertEqual(set(rows),{'Audio','OnlyAtRuntime'})
                self.assertTrue(json.loads(rows['OnlyAtRuntime'])['runtimeAvailable'])
                self.assertTrue(json.loads(rows['OnlyAtRuntime'])['sourceMissing'])

    def test_engine_prototypes_directory_keeps_source_instead_of_runtime_stub(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / 'RobustToolbox/Resources/EnginePrototypes'
            folder.mkdir(parents=True)
            (folder / 'audio.yml').write_text(
                '- type: entity\n  id: Audio\n  name: Audio\n  components:\n  - type: Transform\n    gridTraversal: false\n',
                encoding='utf8')
            database = root / 'knowledge.sqlite3'
            report = knowledge.build(root, {'commands': []}, {'entityIds': ['Audio']}, [], database)
            with closing(sqlite3.connect(database)) as conn:
                source, meta = conn.execute(
                    "select source,meta from entries where kind='entity' and key='Audio'").fetchone()
                self.assertEqual(source, 'RobustToolbox/Resources/EnginePrototypes/audio.yml')
                self.assertEqual(json.loads(meta)['components'], ['Transform'])
                self.assertNotIn('sourceMissing', json.loads(meta))
            self.assertEqual(report['yamlFiles'], 1)

    def test_registered_component_names_match_native_prefixes_and_attribute(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            folder=root/'Content.Shared'
            folder.mkdir()
            (folder/'SharedInstrumentComponent.cs').write_text('namespace Test.Components; [RegisterComponent] public sealed class SharedInstrumentComponent {} public abstract class FakeBaseComponent {}',encoding='utf8')
            (folder/'PoweredShineComponent.cs').write_text('namespace Test.Components; [NetworkedComponent, RegisterComponent, ComponentProtoName("Pulse")] public sealed class PoweredShineComponent {}',encoding='utf8')
            db=root/'db.sqlite3'
            knowledge.build(root, {'commands':[]}, {'entityIds':[]}, [], db)
            with closing(sqlite3.connect(db)) as conn:
                names=dict(conn.execute("select key,meta from entries where kind='component'"))
                self.assertEqual(set(names), {'Instrument','Pulse'})
                self.assertEqual(json.loads(names['Instrument'])['fullName'],'Test.Components.SharedInstrumentComponent')

    def test_real_yaml_inheritance_custom_tags_and_search(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resources = root / "Resources/Prototypes"
            resources.mkdir(parents=True)
            (resources / "parts.yml").write_text("""- type: entity
  id: BasePart
  abstract: true
  components:
  - type: BodyPart
  - type: Sprite
- type: entity
  id: RightArmReptilian
  parent: BasePart
  name: правая рука
  position: !!tuple [1, 2]
  components:
  - type: Item
  - type: Sprite
    layers: [!type:SpriteLayer {state: arm}]
- type: weather
  id: Rain
""", encoding="utf8")
            commands = {"commands": [{"name": "addbodypart", "help": "usage", "description": "attach", "allowed": True}]}
            recipes = [{"id": "arms.add", "title": "Добавить руки", "category": "body", "priority": 0,
                        "keywords": "руки рука правая левая кисть", "commands": ["addbodypart"],
                        "steps": ["Attach arm, then hand"], "verification": "source_only"}]
            db = root / "knowledge.sqlite3"
            report = knowledge.build(root, commands, {"entityIds": ["RightArmReptilian"]}, recipes, db)
            self.assertEqual(report["parseErrors"], [])
            rows = knowledge.search(db, "правая рука", limit=10)
            self.assertIn("arms.add", [r["key"] for r in rows])
            natural = knowledge.search(db, "Добавь мне 3 правые руки", kind="recipe")
            self.assertEqual(natural[0]["key"], "arms.add")
            with closing(sqlite3.connect(db)) as conn:
                meta = json.loads(conn.execute("select meta from entries where kind='entity' and key='RightArmReptilian'").fetchone()[0])
                self.assertEqual(set(meta["components"]), {"BodyPart", "Sprite", "Item"})
                self.assertTrue(meta["runtimeAvailable"])
                self.assertFalse(meta["abstract"])
                self.assertEqual(conn.execute("select verification from entries where key='arms.add'").fetchone()[0], "source_only")
                self.assertEqual(conn.execute("select count(*) from entries where kind='weather'").fetchone()[0], 1)
                command_meta = json.loads(conn.execute("select meta from entries where kind='command'").fetchone()[0])
                self.assertNotIn("allowed", command_meta)
            self.assertEqual(knowledge.search(db, "'; DROP TABLE entries; --", limit=5), [])

    def test_unknown_recipe_command_is_not_published_as_valid(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "imaginary"):
                knowledge.build(Path(temp), {"commands": []}, {"entityIds": []},
                                [{"id": "bad", "commands": ["imaginary"]}], Path(temp) / "db.sqlite3")

    def test_broken_yaml_is_reported_without_suppressing_valid_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "Resources/Prototypes"
            folder.mkdir(parents=True)
            (folder / "broken.yml").write_text("[invalid", encoding="utf8")
            (folder / "good.yml").write_text("- type: entity\n  id: Crowbar\n", encoding="utf8")
            report = knowledge.build(root, {"commands": []}, {"entityIds": []}, [], root / "db.sqlite3")
            self.assertEqual(len(report["parseErrors"]), 1)
            self.assertEqual(report["counts"]["entity"], 1)


if __name__ == "__main__":
    unittest.main()
