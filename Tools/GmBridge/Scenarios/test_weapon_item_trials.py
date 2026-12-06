"""Offline acceptance-contract tests. No named pipe, client or server is opened."""
import unittest
from unittest.mock import Mock, patch

from repair_room import RepairError
from weapon_item_trials import WeaponTrial, successful_empty_attempt, successful_shot


class WeaponAcceptanceTests(unittest.TestCase):
    def test_owned_ammo_waits_for_server_net_ids_before_resolving_children(self):
        client = Mock()
        reads = {'901': 0, '200': 0}

        def entity(op, **fields):
            self.assertEqual(op, 'entity', 'Waiting for prediction must send observations only')
            net = fields['entity']
            reads[net] += 1
            if net == '901':
                return {'containers': {'gun_magazine': ['200'],
                                       'gun_chamber': ['c1838' if reads[net] == 1 else '300']}}
            return {'containers': {'ballistic-ammo': ['c1400' if reads[net] == 1 else '400']}}

        def server_uid(net):
            self.assertTrue(net.isdecimal(), 'Predicted cUID was sent to remote server VV')
            return str(int(net) + 1000)

        client.call.side_effect, client.server_uid.side_effect = entity, server_uid
        trial = WeaponTrial(client, 'pistol-reload', 'WeaponPistolMk58', {})
        trial.nets = {'WeaponPistolMk58': '901'}
        with patch('weapon_item_trials.time.sleep'):
            containers = trial.remember_ammo()
        self.assertEqual(containers['gun_chamber'], ['300'])
        self.assertEqual([call.args[0] for call in client.server_uid.call_args_list], ['200', '400', '300'])
        self.assertEqual(reads, {'901': 2, '200': 2})

    def test_reload_caches_server_chamber_after_close_and_rack_without_repeated_input(self):
        client = Mock()
        trial = WeaponTrial(client, 'pistol-reload', 'WeaponPistolMk58', {})
        trial.nets, trial.magazine, trial.chamber = {'WeaponPistolMk58': '901'}, '200', '100'
        state = {'phase': 'inserted', 'hand': 'gun', 'swaps': 0, 'closes': 0, 'racks': 0}
        sent = []

        def swap():
            state['swaps'] += 1
            state['hand'] = 'magazine' if state['swaps'] == 1 else 'gun'

        def input(function, _=None):
            sent.append(function)
            if function == 'Use':
                state['hand'] = 'empty'
            elif function == 'ActivateItemInWorld':
                state['phase'] = 'open' if state['phase'] == 'inserted' else 'closed'
            elif function == 'ActivateItemInHand':
                state['phase'] = 'racked'

        def gun():
            phase = state['phase']
            if phase == 'closed':
                state['closes'] += 1
                chamber = ['c100' if state['closes'] == 1 else '300']
            elif phase == 'racked':
                state['racks'] += 1
                chamber = ['c1838' if state['racks'] == 1 else '400']
            else:
                chamber = [] if phase == 'open' else ['100']
            return {'containers': {'gun_magazine': ['200'], 'gun_chamber': chamber}}

        def cartridge(net):
            self.assertTrue(net.isdecimal(), 'Cached chamber must use the eventual server NetEntity')
            return False

        trial.eject_magazine = Mock()
        trial.swap_hands, trial.input, trial.gun = swap, input, gun
        trial.held = lambda: {'gun': ['901'], 'magazine': ['200'], 'empty': []}[state['hand']]
        trial.wait_bolt, trial.remember_ammo = Mock(), Mock()
        trial.magazine_count = Mock(side_effect=[12, 11, 10])
        trial.cartridge = cartridge
        trial.read = Mock(return_value={'ChamberMagazineAmmoProvider/BoltClosed': True})
        trial.ammo_state = lambda tracked: {'tracked': tracked}
        trial.save = Mock(side_effect=lambda _, value: value)
        with patch('weapon_item_trials.time.sleep'):
            trial.pistol_reload()
        self.assertEqual(sent.count('ActivateItemInHand'), 1, 'Prediction correction must never repeat Rack')
        self.assertEqual(trial.save.call_args.args, ('rack', {'ejectedCartridge': '300', 'state': {'tracked': '400'}}))

    def test_target_position_write_uses_scalar_vector2_and_reads_back_before_pickup(self):
        # Vector2Serializer implements ITypeSerializer<Vector2, ValueDataNode>.
        # A YAML/JSON sequence is not its native representation, even though
        # sequence values are valid for other VV fields (e.g. gas arrays).
        client = Mock()
        client.call.side_effect = lambda op, **_: ({'prototype': 'AdminObserver'} if op == 'entity'
                                                   else {'items': [{'entity': '900'}]} if op == 'entities'
                                                   else None)
        trial = WeaponTrial(client, 'pistol-fire', 'WeaponPistolMk58', {})
        trial.actor, trial.original_actor = '901', '902'
        trial.fields = Mock(return_value={'MetaData/NetEntity': '900',
                                         'MetaData/EntityPrototype/ID': 'TargetHuman'})
        trial.position = Mock(side_effect=[{'map': '28', 'worldX': 4.25, 'worldY': -4.5},
                                           {'map': '28', 'worldX': 7.25, 'worldY': -4.5}])
        trial.pickup = Mock(side_effect=RuntimeError('stop after target prep'))
        with patch('weapon_item_trials.Trial.setup'), patch('weapon_item_trials.spawn_batch', return_value={'TargetHuman': '100'}):
            with self.assertRaisesRegex(RuntimeError, 'stop after target prep'):
                trial.setup()
        writes = [c for c in client.call.call_args_list if c.args == ('vv.write',)]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0].kwargs, {'path': '/entity/100/Transform/WorldPosition', 'value': '7.25,-4.5'})
        self.assertEqual(trial.position.call_count, 2, 'Target position must read back before pickup/fire')

    def test_pistol_needs_damage_consumption_and_original_spent_cartridge(self):
        before = dict(damage=0, ammo=13, nextFire='00:00:01', spent=False)
        after = dict(damage=20, ammo=12, nextFire='00:00:02', spent=True)
        self.assertTrue(successful_shot(before, after))
        for changed in (dict(damage=0), dict(ammo=13), dict(ammo=11), dict(spent=False), dict(nextFire='00:00:01')):
            with self.subTest(changed=changed), self.assertRaises(RepairError):
                successful_shot(before, {**after, **changed})

    def test_energy_hit_also_requires_exact_native_fire_cost(self):
        before = dict(damage=0, charge=1000, fireCost=62.5, nextFire=1)
        after = dict(damage=20, charge=937.5, nextFire=2)
        self.assertTrue(successful_shot(before, after, energy=True))
        with self.assertRaises(RepairError):
            successful_shot(before, {**after, 'charge': 875}, energy=True)

    def test_empty_requires_native_attempt_and_unchanged_damage(self):
        before = dict(damage=0, ammo=0, nextFire=1)
        after = dict(damage=0, ammo=0, nextFire=2)
        self.assertTrue(successful_empty_attempt(before, after))
        for changed in (dict(nextFire=1), dict(damage=20), dict(ammo=1)):
            with self.subTest(changed=changed), self.assertRaises(RepairError):
                successful_empty_attempt(before, {**after, **changed})

    def test_fire_uses_bounded_native_key_and_never_releases_after_unknown_down(self):
        class Client:
            def __init__(self, fail=False):
                self.calls, self.fail = [], fail

            def call(self, op, **fields):
                self.calls.append((op, fields))
                if self.fail:
                    raise RepairError('unknown after native down')

        for fail in (False, True):
            with self.subTest(fail=fail):
                client = Client(fail)
                trial = WeaponTrial(client, 'pistol-fire', 'WeaponPistolMk58', {})
                trial.nets = {'WeaponPistolMk58': '901'}
                trial.held = lambda: ['901']
                trial.fields = lambda *_: {'CombatMode/IsInCombatMode': True}
                trial.aim_east = lambda: None
                trial.save = lambda *_: None
                with patch('weapon_item_trials.time.sleep'):
                    if fail:
                        with self.assertRaises(RepairError):
                            trial.fire_once()
                    else:
                        trial.fire_once()
                self.assertEqual(client.calls[0], ('input', dict(kind='key', key='MouseLeft', action='down', holdMs=200)))
                self.assertEqual(len(client.calls), 1 if fail else 2)
                if not fail:
                    self.assertEqual(client.calls[1], ('input', dict(kind='key', key='MouseLeft', action='up')))


if __name__ == '__main__':
    unittest.main()
