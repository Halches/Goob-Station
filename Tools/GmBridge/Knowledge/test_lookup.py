import json
import gc
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

import lookup


RECIPES = Path(__file__).with_name('recipes.json')
DATABASE = Path(__file__).resolve().parents[3] / 'bin/GmKnowledge/gm.sqlite3'


class FastLookupTests(unittest.TestCase):
    def test_catalog_closes_connection_before_returning(self):
        gc.collect()
        was_enabled=gc.isenabled();gc.disable()
        try:
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/'empty.sqlite3'
                with closing(sqlite3.connect(path)) as conn:
                    conn.execute('CREATE TABLE entries(key TEXT,kind TEXT)')
                    conn.execute("INSERT INTO entries VALUES('Crowbar','entity')");conn.commit()
                self.assertEqual(lookup.catalog(path,'Crowbar','entity',1)[0]['key'],'Crowbar')
                path.rename(path.with_name('renamed.sqlite3'))
        finally:
            if was_enabled:gc.enable()
            gc.collect()

    def find(self, query, **kwargs):
        return lookup.lookup(query, DATABASE, recipes_path=RECIPES, **kwargs)

    def test_timer_variants_resolve_same_recipe_with_different_parameters(self):
        for seconds in (10, 20, 120):
            result = self.find(f'поставь бомбу синдиката на {seconds} секунд на мой курсор')
            self.assertEqual('spawn.syndicate_bomb.timer', result['results'][0]['key'])
            self.assertEqual(seconds, result['parameters']['seconds'])
            self.assertEqual('cursor', result['parameters']['target'])

    def test_common_gm_requests_find_their_mechanics(self):
        cases = {
            'отрежь обе руки': 'body.remove-arms',
            'заблокируй дверь': 'door.force',
            'выключи свет': 'light.station',
            'заполни комнату воздухом': 'atmos.room.repair',
            'телепортируй игрока': 'entity.teleport',
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertIn(expected, [x['key'] for x in self.find(query)['results']])

    def test_completed_item_routes_are_directly_searchable(self):
        cases = {
            'включить сварку': 'item.welder.toggle',
            'сваркой починить ограждение': 'item.welder.repair',
            'сыграть MIDI на гармошке': 'item.instrument.midi',
            'сыграй MIDI на губной гармошке': 'item.instrument.midi',
            'зарядить батарею в заряднике': 'item.cell.charge',
            'открепить стеллаж омнитулом': 'item.multitool.anchor',
            'переключи омнитул на крепление': 'item.multitool.anchor',
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                result = self.find(query)['results']
                self.assertTrue(result)
                self.assertEqual(expected, result[0]['key'])
                self.assertEqual('in_game', result[0]['verification'])
                self.assertIn('item-functions-completion.json', result[0]['evidence'])

    def test_energy_variant_activation_uses_its_verified_family(self):
        for prototype in ('BananiumSword', 'ToySword', 'EnergyDaggerLoud',
                          'EnergyDaggerLoudBlue', 'CyborgEnergySwordDouble'):
            with self.subTest(prototype=prototype):
                result = self.find('включи ' + prototype)['results']
                self.assertEqual('item.energysword.native.toggle.variants', result[0]['key'])
        self.assertEqual('item.energysword.native.toggle.variants',
                         self.find('EnergyDaggerLoud')['results'][0]['key'])

    def test_energy_palette_search_keeps_exact_variant_scope(self):
        for prototype, expected in {
            'EnergyDaggerLoud': 'item.energysword.native.palette.static',
            'EnergyDaggerLoudBlue': 'item.energysword.native.palette.static',
            'RealBananiumSword': 'item.energysword.native.palette.static',
            'BananiumSword': 'item.energysword.native.palette.missing.ui',
            'ToySword': 'item.energysword.native.palette.missing.ui',
        }.items():
            with self.subTest(prototype=prototype):
                self.assertEqual(expected, self.find(prototype + ' палитра')['results'][0]['key'])

    def test_identifier_prefix_does_not_offer_another_prototypes_mutation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recipes.json'
            path.write_text(json.dumps([{'id': 'quiet.override', 'title': 'Изменить EnergyDagger',
                'keywords': 'EnergyDagger Handle false', 'procedure': 'Prepare quiet dagger',
                'check': 'quiet only', 'verification': 'in_game'}]), encoding='utf-8')
            result = lookup.lookup('EnergyDaggerLoud', DATABASE, recipes_path=path, kind='recipe')
            self.assertEqual([], result['results'])
        self.assertEqual('item.energydagger.native.handled.use.override',
                         self.find('Handle false EnergyDagger')['results'][0]['key'])

    def test_bare_energy_id_defaults_to_normal_activation(self):
        for prototype in ('EnergyDagger', 'BananiumSword', 'ToySword'):
            with self.subTest(prototype=prototype):
                self.assertEqual('item.energysword.native.toggle.variants',
                                 self.find(prototype)['results'][0]['key'])

    def test_energy_rgb_recipe_keeps_its_exact_tested_prototype(self):
        for prototype in ('EnergySword', 'EnergyDaggerLoud', 'ToySword'):
            with self.subTest(prototype=prototype):
                results = self.find('включи RGB ' + prototype)['results']
                self.assertNotIn('item.energysword.native.palette.rgb', [r['key'] for r in results])
                self.assertNotIn('item.energysword.native.toggle.variants', [r['key'] for r in results])
        result = self.find('включи RGB EnergyCutlass')['results'][0]
        self.assertEqual('item.energysword.native.palette.rgb', result['key'])
        self.assertEqual(['EnergyCutlass'], result.get('prototypeIds'))

    def test_explicit_activation_does_not_substitute_another_operation(self):
        for prototype in ('EnergyShield', 'BlueShieldShieldEvilFilled'):
            with self.subTest(prototype=prototype):
                self.assertNotIn('item.shield.native.brace.variants',
                                 [r['key'] for r in self.find('включи ' + prototype)['results']])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recipes.json'
            path.write_text(json.dumps([{'id': 'palette.missing', 'title': 'ToySword без палитры',
                'keywords': 'ToySword палитра', 'procedure': 'Observe missing palette',
                'check': 'No palette', 'verification': 'in_game'}]), encoding='utf-8')
            result = lookup.lookup('включи ToySword', DATABASE, recipes_path=path, kind='recipe')
            self.assertEqual([], result['results'])

    def test_native_action_synonyms_retain_known_retrieval(self):
        for query, expected in {
            'отключи скруббер': 'atmos.scrubber',
            'отключи вентиляцию': 'atmos.vent',
            'найди игрока': 'targets.players',
            'найди прототип сущности': 'prototype.find',
        }.items():
            with self.subTest(query=query):
                result = self.find(query)
                self.assertEqual('recipe', result['results'][0]['kind'])
                self.assertEqual(expected, result['results'][0]['key'])

    def test_new_gm_sections_match_natural_requests(self):
        for query, expected in {
            'сдвинь грид на другую карту': 'shuttle.move',
            'останови игровое событие': 'event.rule-stop',
            'настрой температуру раствора': 'chemistry.solution',
            'станция факс': 'station.fax',
        }.items():
            with self.subTest(query=query):
                result = self.find(query)['results']
                self.assertTrue(result)
                self.assertEqual(expected, result[0]['key'])
                self.assertEqual('in_game', result[0]['verification'])

    def test_exact_recipe_avoids_database_and_retains_evidence_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            result = lookup.lookup('spawn.syndicate_bomb.timer', Path(folder) / 'absent.sqlite3', recipes_path=RECIPES)
        self.assertEqual('exact-recipe', result['route'])
        self.assertEqual('in_game', result['results'][0]['verification'])
        self.assertIn('check', result['results'][0])

    def test_catalog_only_lookup_works_without_recipe_file(self):
        with tempfile.TemporaryDirectory() as folder:
            result = lookup.lookup('Crowbar', DATABASE, recipes_path=Path(folder) / 'absent.json',
                                   kind='entity', limit=1)
        self.assertEqual('catalog', result['route'])
        self.assertEqual([('entity', 'Crowbar')],
                         [(entry['kind'], entry['key']) for entry in result['results']])

    def test_catalog_only_is_not_promoted_to_live_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recipes.json'
            path.write_text(json.dumps([{'id': 'atmos.scrubber', 'title': 'Скруббер', 'keywords': 'скруббер включить', 'procedure': 'source only', 'check': 'not played', 'verification': 'catalog_only'}]), encoding='utf-8')
            result = lookup.lookup('включи скруббер', DATABASE, recipes_path=path)
        self.assertEqual('catalog_only', result['results'][0]['verification'])

    def test_unknown_request_returns_no_invented_match(self):
        result = self.find('квазисингулятор абракадабравектор')
        self.assertEqual([], result['results'])

    def test_generic_activation_does_not_substitute_an_unrelated_object(self):
        # A database may now contain a genuine scrubber recipe. Isolate the
        # original regression: generic activation must not substitute a light.
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'recipes.json'
            path.write_text(json.dumps([{'id':'light.activation','title':'Включить свет',
                'keywords':'включить комната карта игрок свет лампа',
                'procedure':'Activate lamp','check':'lit','verification':'in_game'}]),encoding='utf-8')
            for query in ['включи скруббер', 'включи скруббер в комнате', 'включи скруббер для игрока', 'включи скруббер на карте']:
                with self.subTest(query=query):
                    result=lookup.lookup(query,DATABASE,recipes_path=path)
                    self.assertEqual('catalog',result['route'])
                    self.assertTrue(all(row['kind']!='recipe' for row in result['results']))
        self.assertEqual([], self.find('включи квазисингулятор абракадабравектор')['results'])

    def test_scrubber_requests_use_the_specific_verified_method(self):
        for query in ('включи скруббер','включи скруббер в комнате','включи скруббер на карте','включи скруббер для игрока'):
            with self.subTest(query=query):
                result=self.find(query)
                self.assertEqual('atmos.scrubber',result['results'][0]['key'])
                self.assertEqual('in_game',result['results'][0]['verification'])

    def test_context_nouns_do_not_remove_a_standalone_target(self):
        query='включи скруббер на карте'
        self.assertEqual(['скруббер'],lookup.recipe_subject_terms(query,lookup.terms(query)))
        self.assertEqual(['игрок'],lookup.subject_terms(lookup.terms('найди игрока')))
        self.assertEqual(['карт','капитан'],lookup.subject_terms(lookup.terms('карту капитана')))

    def test_id_cards_remain_objects_in_catalog_search(self):
        result=self.find('выдай карту капитана',kind='entity',limit=10)
        self.assertIn('CaptainIDCard',[r['key'] for r in result['results']])
        self.assertEqual('catalog',self.find('инженерная карта')['route'])

    def test_action_queries_accept_units_and_prototype_qualifiers(self):
        for query, expected in {
            'повернуть объект на 90 градусов': 'entity.rotate',
            'изменить размер Basketball': 'entity.scale',
            'найти прототип сущности': 'prototype.find',
        }.items():
            with self.subTest(query=query):
                self.assertIn(expected, [r['key'] for r in self.find(query)['results']])

    def test_duration_units_do_not_turn_other_quantities_into_seconds(self):
        self.assertEqual(20, self.find('бомба синдиката на 20с')['parameters']['seconds'])
        self.assertEqual(.5, self.find('бомба синдиката на 0,5 секунды')['parameters']['seconds'])
        self.assertNotIn('seconds', self.find('добавь 3 правые руки')['parameters'])

    def test_result_is_bounded_and_does_not_include_duplicate_raw_payload(self):
        result = self.find('бомба синдиката', limit=2)
        self.assertLessEqual(len(result['results']), 2)
        self.assertLess(len(json.dumps(result, ensure_ascii=False)), 6000)
        self.assertNotIn('meta', result['results'][0])
        self.assertNotIn('body', result['results'][0])

    def test_parameter_is_not_a_claim_that_the_variant_was_tested(self):
        result = self.find('бомба синдиката на 20 секунд')
        self.assertEqual(20, result['parameters']['seconds'])
        self.assertEqual('retrieval_only', result['mode'])
        self.assertTrue(result['liveStateRequired'])


if __name__ == '__main__':
    unittest.main()
