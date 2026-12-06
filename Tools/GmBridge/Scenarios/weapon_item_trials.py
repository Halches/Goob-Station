"""Native GM weapon trials, only on the isolated stock server 127.0.0.1:12415.

Default is one Mk58 shot into an owned TargetHuman. Run pistol-reload and
pistol-empty separately after the minimal case works; laser-fire is optional.
The operator supplies an enclosed, aired shooting lane with >=4 metres east
of the observer. No server automation, new prototypes or game C# are used.

A fresh MobHuman uses Hotbar1 for combat mode, verified by server VV. Shooting
uses native MouseLeft down/up, since GunSystem reads CmdStates and the real
mouse pointer each frame. The owned target is three world metres due east;
the default aim is an eastward ray from the main viewport centre. This assumes
the normal centred, unrotated camera. --aim-x/--aim-y permit an operator-selected
pixel ray (also for a headless UI without a MainViewport control).

No failure triggers a retry or automatic cleanup. The durable request journal
contains operationId before transport; reconcile unknown outcomes and owned
fixtures manually before appending a meaningful reconciled row and rerunning.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

from catalog_preflight import spawn_batch, require_test_context
from item_behavior_trials import Journal, JournaledClient, Trial, pending_cases, require, wait_for
from repair_room import GmClient, RepairError


ROOT = Path(__file__).resolve().parents[3]
CASES = {
    'pistol-fire': 'WeaponPistolMk58',
    'pistol-reload': 'WeaponPistolMk58',
    'pistol-empty': 'WeaponPistolMk58',
    'laser-fire': 'WeaponLaserGun',
}
GUN_FIELDS = ('Gun/UseKey', 'Gun/SelectedMode', 'Gun/NextFire', 'Gun/FireRateModified')


def number(value, label):
    require(not isinstance(value, bool) and isinstance(value, (str, int, float)), label + ' unavailable')
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise RepairError(label + ' is not numeric') from None
    require(math.isfinite(result), label + ' is not finite')
    return result


def successful_shot(before, after, *, energy=False):
    """Counter/receipt changes alone must never count as a successful shot."""
    require(number(after['damage'], 'target damage') > number(before['damage'], 'target damage'),
            'No target damage increase; ammunition/counter changes alone are not a hit')
    require(after['nextFire'] != before['nextFire'], 'Gun.NextFire did not change')
    if energy:
        cost = number(before['fireCost'], 'fire cost')
        require(cost > 0 and math.isclose(number(before['charge'], 'charge') -
                                         number(after['charge'], 'charge'), cost, abs_tol=.05),
                'Battery did not spend exactly one native FireCost')
    else:
        require(before['ammo'] - after['ammo'] == 1, 'Mk58 did not consume exactly one round')
        require(before['spent'] is False and after['spent'] is True,
                'The original chambered cartridge was not observed changing to Spent')
    return ['owned target damage increased', 'Gun.NextFire changed',
            'one FireCost consumed' if energy else 'one round consumed',
            'battery readback' if energy else 'original CartridgeAmmo.Spent false -> true']


def successful_empty_attempt(before, after):
    require(before['ammo'] == after['ammo'] == 0, 'Negative case is not empty')
    require(number(after['damage'], 'target damage') == number(before['damage'], 'target damage'),
            'Empty weapon damaged the target')
    # SharedGunSystem advances NextFire on an attempted shot, including empty
    # fire. This distinguishes a real dry-fire path from an input that did nothing.
    require(after['nextFire'] != before['nextFire'], 'No native dry-fire attempt was observed')
    return ['magazine absent', 'chamber empty', 'combat mode true',
            'native fire attempted: Gun.NextFire changed', 'target damage unchanged', 'ammo remains zero']


class WeaponTrial(Trial):
    def __init__(self, client: GmClient, scenario, prototype, source, *, aim=None):
        super().__init__(client, scenario, prototype, source)
        self.aim = aim
        self.target, self.target_uid = None, None
        self.magazine = None
        self.chamber = None
        self.derived = set()

    def entity(self, net):
        return self.client.call('entity', entity=str(net))

    def gun(self):
        return self.entity(self.nets[self.prototype])

    @staticmethod
    def server_children(snapshot, *names):
        # Predicted spawns briefly appear as c-prefixed client entities. They
        # are observations, never valid selectors for remote server VV.
        return all(str(net).isdecimal() for name in names
                   for net in snapshot['containers'].get(name, []))

    def wait_chamber(self, previous=None):
        observed = wait_for(self.gun,
                            lambda g: self.server_children(g, 'gun_chamber') and
                            len(g['containers'].get('gun_chamber', [])) == 1 and
                            g['containers']['gun_chamber'][0] != previous,
                            'Chamber did not resolve to a new server NetEntity; do not repeat input')
        return observed['containers']['gun_chamber'][0]

    def remember_child(self, net, label):
        """Only children of our newly spawned gun/magazine may become owned."""
        net = str(net)
        require(net.isdecimal(), 'Predicted client child cannot be resolved through remote server VV')
        if net in self.nets.values():
            return
        uid = self.client.server_uid(net)
        key = label + ':' + net
        self.owned[key], self.nets[key] = uid, net
        self.derived.add(key)
        self.client.journal.write('owned_child', case=self.client.case,
                                  parent=self.nets[self.prototype], label=label,
                                  netEntity=net, serverUid=uid, session=self.client.session)

    def remember_ammo(self):
        snapshot = wait_for(self.gun, lambda g: self.server_children(g, 'gun_magazine', 'gun_chamber'),
                            'Gun children did not resolve to server NetEntities; do not repeat input')
        containers = snapshot['containers']
        for name in ('gun_magazine', 'gun_chamber'):
            for net in containers.get(name, []):
                self.remember_child(net, name)
                if name == 'gun_magazine':
                    magazine = wait_for(lambda: self.entity(net),
                                        lambda m: self.server_children(m, 'ballistic-ammo'),
                                        'Magazine children did not resolve to server NetEntities; do not repeat input')
                    for child in magazine['containers'].get('ballistic-ammo', []):
                        self.remember_child(child, 'magazine_round')
        return containers

    def uid(self, net):
        matches = [self.owned[key] for key, value in self.nets.items() if value == str(net)]
        require(len(matches) == 1, 'Read/write target is not a uniquely owned fixture')
        return matches[0]

    def cartridge(self, net):
        return self.fields(self.uid(net), 'CartridgeAmmo/Spent')['CartridgeAmmo/Spent']

    def magazine_count(self):
        if self.magazine is None:
            return 0
        # Count is an unannotated getter in this revision and is not available
        # through native VV paths. Derive its exact source formula instead.
        fields = self.fields(self.uid(self.magazine), 'BallisticAmmoProvider/Capacity',
                             'BallisticAmmoProvider/UnspawnedCount')
        contents = self.entity(self.magazine)['containers'].get('ballistic-ammo', [])
        unspawned = number(fields['BallisticAmmoProvider/UnspawnedCount'], 'UnspawnedCount')
        count = unspawned + len(contents)
        capacity = number(fields['BallisticAmmoProvider/Capacity'], 'magazine capacity')
        require(unspawned >= 0 and unspawned.is_integer() and count <= capacity,
                'Magazine UnspawnedCount + physical rounds is outside Capacity')
        return count

    def ammo_state(self, tracked=None):
        gun = self.gun()
        containers = gun['containers']
        mags, chamber = containers.get('gun_magazine', []), containers.get('gun_chamber', [])
        require(len(mags) <= 1 and len(chamber) <= 1, 'Ambiguous Mk58 slot contents')
        state = self.read(*GUN_FIELDS, 'ChamberMagazineAmmoProvider/BoltClosed')
        return {'damage': self.fields(self.target_uid, 'Damageable/TotalDamage')['Damageable/TotalDamage'],
                'nextFire': state['Gun/NextFire'], 'gunFields': state,
                'magazine': mags, 'chamber': chamber,
                'ammo': (self.magazine_count() if mags else 0) + len(chamber),
                'spent': self.cartridge(tracked) if tracked else None}

    def setup(self):
        original = self.client.call('entity')
        require(self.is_ghost(original), 'Start from the dedicated test observer, not a living player')
        super().setup()
        target = spawn_batch(self.client, ['TargetHuman'])
        self.owned.update(target)
        self.target_uid = target['TargetHuman']
        identity = self.fields(self.target_uid, 'MetaData/NetEntity', 'MetaData/EntityPrototype/ID')
        self.target = str(identity['MetaData/NetEntity'])
        require(self.target.isdecimal() and identity['MetaData/EntityPrototype/ID'] == 'TargetHuman',
                'Target identity did not read back')
        self.nets['TargetHuman'] = self.target
        self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                  netEntities=self.nets, originalActor=self.original_actor)
        wait_for(lambda: self.client.call('entities', filter='TargetHuman', limit=2000),
                 lambda rows: any(str(row['entity']) == self.target for row in rows['items']),
                 'Owned TargetHuman not transmitted; do not respawn')
        actor_pos = self.position(self.entity(self.actor))
        expected = {**actor_pos, 'worldX': actor_pos['worldX'] + 3}
        self.client.call('vv.write', path=f'/entity/{self.target_uid}/Transform/WorldPosition',
                         value=f"{expected['worldX']:.9g},{expected['worldY']:.9g}")
        placed = wait_for(lambda: self.position(self.entity(self.target)),
                          lambda p: p['map'] == expected['map'] and
                          math.hypot(p['worldX'] - expected['worldX'], p['worldY'] - expected['worldY']) < .05,
                          'Target did not reach the east shooting lane')
        self.save('lane', {'actor': actor_pos, 'target': placed, 'rangeMetres': 3})
        self.pickup()
        fields = self.read(*GUN_FIELDS)
        require(fields['Gun/UseKey'] is True and fields['Gun/SelectedMode'] == 'SemiAuto',
                'Only ordinary Use-key semi-auto fixtures are eligible')
        self.save('gun_initial', fields)
        if self.prototype == 'WeaponPistolMk58':
            containers = self.remember_ammo()
            require(len(containers.get('gun_magazine', [])) == len(containers.get('gun_chamber', [])) == 1,
                    'Stock Mk58 did not start with one magazine and one cartridge')
            self.magazine, self.chamber = containers['gun_magazine'][0], containers['gun_chamber'][0]
            require(self.entity(self.magazine)['prototype'] == 'MagazinePistol', 'Unexpected stock magazine')
            require(self.cartridge(self.chamber) is False, 'Initial cartridge is not live')
            bolt = self.read('ChamberMagazineAmmoProvider/BoltClosed')['ChamberMagazineAmmoProvider/BoltClosed']
            require(isinstance(bolt, bool), 'Mk58 bolt is unavailable')
            if bolt is False:
                self.input('ActivateItemInWorld', self.nets[self.prototype])
                self.wait_bolt(True)
            self.save('loaded_initial', self.ammo_state(self.chamber))

    def wait_bolt(self, closed):
        return wait_for(lambda: self.read('ChamberMagazineAmmoProvider/BoltClosed'),
                        lambda s: s['ChamberMagazineAmmoProvider/BoltClosed'] is closed,
                        'Native bolt input did not read back; do not repeat')

    def toggle_combat(self, enabled):
        current = self.fields(self.actor_uid, 'CombatMode/IsInCombatMode')['CombatMode/IsInCombatMode']
        require(current is (not enabled), 'Combat mode must be in its expected previous state')
        self.input('Hotbar1')
        observed = wait_for(lambda: self.fields(self.actor_uid, 'CombatMode/IsInCombatMode'),
                            lambda s: s['CombatMode/IsInCombatMode'] is enabled,
                            'Hotbar1 did not toggle combat mode; do not retry or write the flag')
        self.save('combat_' + str(enabled).lower(), observed)

    def aim_east(self):
        ui = self.client.call('ui', filter='Viewport', limit=100)
        if self.aim is None:
            choices = [c for c in ui['controls'] if c['type'] == 'MainViewportContainer']
            require(len(choices) == 1, 'One MainViewportContainer required; use explicit --aim-x/--aim-y after inspecting UI')
            viewport = choices[0]
            x = viewport['x'] + viewport['width'] * .7
            y = viewport['y'] + viewport['height'] * .5
            window = viewport['window']
        else:
            x, y = self.aim
            window = 1
        self.save('aim', {'x': x, 'y': y, 'window': window, 'ui': ui,
                          'assumption': 'normal centred unrotated camera; target due east'})
        self.client.call('input', kind='pointer', x=x, y=y, window=window)

    def fire_once(self):
        require(self.held() == [self.nets[self.prototype]], 'Active hand no longer holds our weapon')
        require(self.fields(self.actor_uid, 'CombatMode/IsInCombatMode')['CombatMode/IsInCombatMode'] is True,
                'Native fire requires verified combat mode')
        self.aim_east()
        # Native key events update CmdStates; a function tap is not a real
        # held mouse state. The bridge also auto-releases after 200ms if the
        # transport becomes unknown. Never send a second mutation in that case.
        self.client.call('input', kind='key', key='MouseLeft', action='down', holdMs=200)
        time.sleep(.12)
        self.client.call('input', kind='key', key='MouseLeft', action='up')
        self.save('fire_input', {'kind': 'native_key', 'key': 'MouseLeft', 'boundedHoldMs': 200,
                                 'explicitRelease': True, 'mode': 'SemiAuto'})

    def eject_magazine(self):
        require(self.held() == [self.nets[self.prototype]], 'Gun must be in active hand for magazine ejection')
        self.input('AltActivateItemInHand')
        observed = wait_for(self.gun, lambda g: g['containers'].get('gun_magazine', []) == [],
                            'Native alternative input did not eject magazine; do not retry')
        hands = self.entity(self.actor)['containers']
        require(any(self.magazine in values for values in hands.values()), 'Same magazine did not reach fixture hands')
        self.save('magazine_ejected', {'gun': observed, 'actorContainers': hands, 'sameMagazine': self.magazine})

    def swap_hands(self):
        previous = self.hand
        self.input('SwapHands')
        self.hand = wait_for(lambda: self.fields(self.actor_uid, 'Hands/ActiveHandId')['Hands/ActiveHandId'],
                             lambda h: isinstance(h, str) and h and h != previous,
                             'SwapHands did not change active hand; do not repeat')

    def pistol_reload(self):
        self.eject_magazine()
        self.swap_hands()
        require(wait_for(self.held, lambda h: h == [self.magazine], 'SwapHands did not select the same magazine') == [self.magazine],
                'Magazine is not active')
        self.input('Use', self.nets[self.prototype])
        inserted = wait_for(self.gun, lambda g: g['containers'].get('gun_magazine', []) == [self.magazine],
                           'Same magazine was not natively reinserted')
        require(self.held() == [], 'Inserted magazine remains in hand')
        self.save('magazine_reinserted', inserted)
        self.swap_hands()
        require(self.held() == [self.nets[self.prototype]], 'Gun hand was not restored')
        initial_count = self.magazine_count()
        old_chamber = self.chamber
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        self.wait_bolt(False)
        opened = wait_for(self.gun, lambda g: g['containers'].get('gun_chamber', []) == [],
                          'Open bolt did not eject chambered round')
        require(self.cartridge(old_chamber) is False, 'Opening bolt spent a live round')
        self.save('bolt_open', {'gun': opened, 'ejectedCartridge': old_chamber, 'spent': False})
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        self.wait_bolt(True)
        chamber = self.wait_chamber(old_chamber)
        self.remember_ammo()
        require(chamber != old_chamber and self.cartridge(chamber) is False and self.magazine_count() == initial_count - 1,
                'Close bolt did not transfer exactly one live round from magazine')
        self.save('bolt_closed', self.ammo_state(chamber))
        self.input('ActivateItemInHand')
        new_round = self.wait_chamber(chamber)
        self.remember_ammo()
        require(self.cartridge(chamber) is False and self.cartridge(new_round) is False and
                self.magazine_count() == initial_count - 2, 'Rack did not eject/chamber live rounds exactly once')
        require(self.read('ChamberMagazineAmmoProvider/BoltClosed')['ChamberMagazineAmmoProvider/BoltClosed'] is True,
                'Rack did not leave bolt closed')
        self.save('rack', {'ejectedCartridge': chamber, 'state': self.ammo_state(new_round)})
        return ['same magazine removed to hands and reinserted', 'empty active hand after insertion',
                'open bolt ejects live chambered round', 'close bolt chambers one magazine round',
                'native rack ejects live round and chambers next', 'magazine count decreased exactly twice'], 'magazine_chamber_bolt_and_rack'

    def pistol_fire(self):
        before = self.save('shot_before', self.ammo_state(self.chamber))
        self.toggle_combat(True)
        self.fire_once()
        after = wait_for(lambda: self.ammo_state(self.chamber),
                         lambda s: number(s['damage'], 'damage') > number(before['damage'], 'damage'),
                         'No owned target hit; do not fire again')
        checks = successful_shot(before, after)
        self.save('shot_after', after)
        self.remember_ammo()
        time.sleep(.4)
        stable = self.ammo_state(self.chamber)
        require(stable['ammo'] == after['ammo'] and stable['damage'] == after['damage'],
                'Weapon continued firing or target damage changed after release')
        self.save('shot_released_stable', stable)
        self.toggle_combat(False)
        return checks + ['ammo and damage stable after release'], 'native_pistol_shot_hit_and_consumption'

    def pistol_empty(self):
        self.eject_magazine()
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        self.wait_bolt(False)
        wait_for(self.gun, lambda g: g['containers'].get('gun_chamber', []) == [], 'Chamber did not empty')
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        self.wait_bolt(True)
        before = self.save('empty_before', self.ammo_state(self.chamber))
        require(before['ammo'] == 0, 'Empty fixture preparation failed')
        self.toggle_combat(True)
        self.fire_once()
        after = wait_for(lambda: self.ammo_state(self.chamber), lambda s: s['nextFire'] != before['nextFire'],
                         'Empty fire did not reach native gun path; do not repeat')
        time.sleep(.6)
        after = self.ammo_state(self.chamber)
        checks = successful_empty_attempt(before, after)
        self.save('empty_after', after)
        require(after['spent'] is False, 'Ejected live cartridge became spent during empty fire')
        self.toggle_combat(False)
        return checks + ['previously ejected live cartridge remains unspent'], 'native_empty_gun_negative_case'

    def energy_state(self):
        fields = self.read(*GUN_FIELDS, 'Battery/LastCharge', 'Battery/ChargeRate', 'BatteryAmmoProvider/FireCost')
        require(fields['Battery/ChargeRate'] == 0, 'Energy fixture must not recharge during trial')
        return {'damage': self.fields(self.target_uid, 'Damageable/TotalDamage')['Damageable/TotalDamage'],
                'nextFire': fields['Gun/NextFire'], 'charge': fields['Battery/LastCharge'],
                'fireCost': fields['BatteryAmmoProvider/FireCost'], 'fields': fields}

    def laser_fire(self):
        before = self.save('energy_before', self.energy_state())
        require(number(before['charge'], 'charge') >= number(before['fireCost'], 'cost') > 0, 'Laser battery is empty')
        self.toggle_combat(True)
        self.fire_once()
        after = wait_for(self.energy_state, lambda s: number(s['damage'], 'damage') > number(before['damage'], 'damage'),
                         'No laser target hit; do not fire again')
        checks = successful_shot(before, after, energy=True)
        self.save('energy_after', after)
        time.sleep(.6)
        stable = self.energy_state()
        require(stable['charge'] == after['charge'] and stable['damage'] == after['damage'], 'Laser continued after release')
        self.save('energy_released_stable', stable)
        self.toggle_combat(False)
        return checks + ['charge and target damage stable after release'], 'native_laser_hit_and_charge_consumption'

    def cleanup(self):
        # Remove tracked children before their owning gun/magazine; inherited
        # cleanup first recreates/verifies the original observer via aghost.
        self.owned = {**{k: self.owned[k] for k in self.owned
                        if k in self.derived and not k.startswith('gun_magazine:')},
                      **{k: v for k, v in self.owned.items() if k.startswith('gun_magazine:')},
                      **{k: v for k, v in self.owned.items() if k not in self.derived}}
        super().cleanup()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'bin/GmKnowledge/weapon-item-trials.jsonl')
    parser.add_argument('--inventory', type=Path, default=ROOT / 'bin/GmKnowledge/items-inventory.json')
    parser.add_argument('--scenario', choices=CASES, action='append')
    parser.add_argument('--aim-x', type=float)
    parser.add_argument('--aim-y', type=float)
    args = parser.parse_args(argv)
    require((args.aim_x is None) == (args.aim_y is None), 'Use --aim-x and --aim-y together')
    aim = None if args.aim_x is None else (number(args.aim_x, 'aim X'), number(args.aim_y, 'aim Y'))
    selected = list(dict.fromkeys(args.scenario or ['pistol-fire']))
    items = {r['id']: r for r in json.loads(args.inventory.read_text(encoding='utf-8-sig'))['items']}
    for scenario in selected:
        prototype = CASES[scenario]
        require(prototype in items and items[prototype].get('runtimeAvailable') and not items[prototype].get('abstract'),
                'Runtime Item catalog does not contain ' + prototype)
    cases = {s + ':' + CASES[s]: s for s in selected}
    with Journal(args.output) as journal:
        remaining = pending_cases(journal.previous, list(cases))
        if not remaining:
            print(json.dumps({'remaining': 0}))
            return 0
        client = JournaledClient(args.process_id, journal)
        status = client.observe_session()
        require_test_context(status, client.session)
        require(Trial.is_ghost(client.call('entity')), 'Restore the dedicated observer before starting another case')
        journal.write('run', session=client.session, processId=args.process_id, server=status['server'],
                      selected=remaining, sourceCatalog=str(args.inventory))
        for case in remaining:
            scenario = cases[case]
            prototype = CASES[scenario]
            client.case = case
            start = len(client.receipts)
            journal.write('case_started', case=case, id=prototype, scenario=scenario, session=client.session)
            trial = WeaponTrial(client, scenario, prototype, items[prototype], aim=aim)
            try:
                trial.setup()
                checks, scope = getattr(trial, scenario.replace('-', '_'))()
                trial.cleanup()
                result = journal.write('result', case=case, id=prototype, scenario=scenario, status='passed',
                                       verification='in_game', checks=checks, gameplayMechanics=scope,
                                       evidence=trial.evidence, session=client.session,
                                       receipts=client.receipts[start:], cleanupVerified=True)
                print(json.dumps({k: result[k] for k in ('id', 'scenario', 'status', 'gameplayMechanics')}), flush=True)
            except Exception as exc:
                journal.write('stopped', case=case, id=prototype, scenario=scenario, status='unknown',
                              error=str(exc), owned=trial.owned, netEntities=trial.nets,
                              originalActor=trial.original_actor, evidence=trial.evidence,
                              receipts=client.receipts[start:], session=client.session, cleanupVerified=False)
                print(json.dumps({'case': case, 'status': 'unknown', 'error': str(exc),
                                  'journal': str(args.output), 'action': 'Reconcile receipts/fixtures; no retry or cleanup'}), file=sys.stderr)
                return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
