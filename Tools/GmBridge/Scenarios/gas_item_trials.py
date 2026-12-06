"""Native gas-valve trials in the prepared, breathable isolated room on12415."""
import argparse
import json
import math
from pathlib import Path
import sys
import time

from item_behavior_trials import Journal, JournaledClient, Trial, wait_for, require, pending_cases
from catalog_preflight import require_test_context, spawn_batch
from repair_room import tile_path


ROOT = Path(__file__).resolve().parents[3]
TANKS = ('OxygenTankFilled', 'AirTankFilled', 'EmergencyOxygenTankFilled', 'OxygenTank')


def validate_internals(actor, tank, observed_user, observed_tank, before, after):
    if str(observed_user) != str(actor) or str(observed_tank) != str(tank):
        raise ValueError('Internals endpoints do not agree')
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)) or before - after <= .0001:
        raise ValueError('No actual breathing gas consumption observed')


def validate_retention(closed, later, *, empty):
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in (closed, later)):
        raise ValueError('Actual tank gas quantities are required')
    if not empty and closed <= .0001:
        raise ValueError('A tank empty at close cannot prove gas retention')
    if abs(later - closed) >= .0001:
        raise ValueError('Closed tank continues losing gas')


def validate_release(tank_before, tank_after, room_before, room_after, *, empty):
    values = (tank_before, tank_after, room_before, room_after)
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in values):
        raise ValueError('Finite, nonnegative gas quantities are required')
    if empty:
        if tank_before > .0001 or tank_after > .0001:
            raise ValueError('Negative test requires an actually empty tank')
        return
    lost = tank_before - tank_after
    gained = room_after - room_before
    if lost <= .001 or gained <= max(.001, lost * .2):
        raise ValueError('Valve flag alone does not prove release into the chamber')


class GasTrial(Trial):
    def __init__(self, client, prototype, source, fixture):
        super().__init__(client, 'gas-valve', prototype, source)
        self.fixture = fixture

    def room_moles(self):
        paths = [tile_path(self.grid_uid, (x, y)) + '/Air/TotalMoles'
                 for y in range(1, 8) for x in range(1, 8)]
        values = self.client.read_many(paths)
        require(all(isinstance(v, (int, float)) and math.isfinite(v) for v in values.values()),
                'Prepared chamber atmosphere is unavailable')
        return sum(values.values())

    def execute(self):
        require(self.client.call('entity')['map'] == str(self.fixture['mapId']), 'Prepared room/map required')
        self.grid_uid = self.client.server_uid(self.fixture['grid'])
        before = self.save('tank_before', self.read('GasTank/Air/TotalMoles', 'GasTank/Air/Pressure',
                           'GasTank/IsValveOpen', 'GasTank/IsConnected', 'GasTank/OutputPressure',
                           'GasTank/TankLeakPressure'))
        require(before['GasTank/IsValveOpen'] is False and before['GasTank/IsConnected'] is False,
                'Own tank must start closed and disconnected')
        require(before['GasTank/Air/Pressure'] < before['GasTank/TankLeakPressure'],
                'Do not confuse passive overpressure leakage with valve release')
        require(before['GasTank/OutputPressure'] > 0, 'Valve output pressure must be positive')
        empty = self.prototype == 'OxygenTank'
        if not empty:
            # Keep a measurable reserve even in the small emergency tank. This
            # is explicit fixture preparation, not a claim about stock output.
            self.client.call('vv.write', path=f'/entity/{self.owned[self.prototype]}/GasTank/OutputPressure', value='1')
            prepared = self.read('GasTank/OutputPressure')
            require(prepared['GasTank/OutputPressure'] == 1, 'Controlled valve test pressure did not read back')
            self.save('controlled_output_pressure', {'originalKPa': before['GasTank/OutputPressure'],
                                                      'testKPa': 1, 'scope': 'valve_test_only_not_internals'})
        self.pickup()
        room_before = self.room_moles()
        self.input('AltActivateItemInWorld', self.nets[self.prototype])
        self.save('valve_open', wait_for(lambda: self.read('GasTank/IsValveOpen'),
                  lambda s: s['GasTank/IsValveOpen'] is True, 'Native valve opening not observed'))
        start_moles = before['GasTank/Air/TotalMoles']
        if empty:
            time.sleep(1.2)
        else:
            wait_for(lambda: self.read('GasTank/Air/TotalMoles'),
                     lambda s: s['GasTank/Air/TotalMoles'] < start_moles - .001,
                     'Open valve did not consume actual tank gas')
        # Let the native atmosphere tick mix the released gas in the room.
        time.sleep(.6)
        after_moles = self.read('GasTank/Air/TotalMoles')['GasTank/Air/TotalMoles']
        room_after = self.room_moles()
        validate_release(start_moles, after_moles, room_before, room_after, empty=empty)
        self.save('gas_effect', {'tankBefore': start_moles, 'tankAfter': after_moles,
                                'roomBefore': room_before, 'roomAfter': room_after, 'empty': empty})
        self.input('AltActivateItemInWorld', self.nets[self.prototype])
        closed = wait_for(lambda: self.read('GasTank/IsValveOpen', 'GasTank/Air/TotalMoles'),
                          lambda s: s['GasTank/IsValveOpen'] is False, 'Native valve close not observed')
        time.sleep(1.2)
        stable = self.read('GasTank/IsValveOpen', 'GasTank/Air/TotalMoles')
        require(stable['GasTank/IsValveOpen'] is False, 'Valve reopened')
        validate_retention(closed['GasTank/Air/TotalMoles'], stable['GasTank/Air/TotalMoles'], empty=empty)
        self.save('closed_stability', {'first': closed, 'after1_2s': stable})
        return (['native pickup', 'native alternative valve open/close',
                 'tank moles and chamber moles verified' if not empty else 'empty tank has no transferable gas',
                 'closed empty tank stays empty' if empty else 'closed tank retains positive gas reserve'],
                'empty_tank_valve_negative_only' if empty else 'valve_release_to_atmosphere_and_close_only')


class InternalsTrial(Trial):
    def __init__(self, client, source, mask):
        super().__init__(client, 'gas-internals', 'OxygenTankFilled', source)
        self.mask = mask

    def breath_tools(self):
        handles = []
        try:
            parent = self.client.call('vv.open', entity=self.actor,
                                      component='Content.Shared.Body.Components.InternalsComponent')
            handles.append(parent['handle'])
            groups = self.client.call('vv.data', handle=parent['handle'])
            member = next(m for g in groups for m in g['members'] if m['name'] == 'BreathTools')
            child = self.client.call('vv.open', parent=parent['handle'], member=member['index'])
            handles.append(child['handle'])
            require('Enumerable' in child['traits'], 'BreathTools does not expose native Enumerable')
            entries = self.client.call('vv.data', handle=child['handle'], kind='enumerable',
                                       **{'from': 0, 'limit': 16, 'refresh': True})
            return [str(e['text']) for e in entries if e.get('type') == 'NetEntity']
        finally:
            for handle in reversed(handles):
                self.client.call('vv.close', handle=handle)

    def execute(self):
        owned = spawn_batch(self.client, [self.mask])
        self.owned.update(owned)
        identity = self.fields(owned[self.mask], 'MetaData/NetEntity', 'MetaData/EntityPrototype/ID')
        require(identity['MetaData/EntityPrototype/ID'] == self.mask, 'Own mask identity mismatch')
        self.nets[self.mask] = str(identity['MetaData/NetEntity'])
        self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                  netEntities=self.nets, originalActor=self.original_actor)
        self.pickup(self.mask)
        self.input('ActivateItemInHand')
        mask_slots = wait_for(lambda: self.client.call('entity', entity=self.actor)['containers'],
                              lambda s: s.get('mask') == [self.nets[self.mask]], 'Native mask equip not observed')
        require(self.held() == [], 'Mask equip left active hand occupied')
        self.save('mask_equipped', {'maskSlot': mask_slots['mask'], 'maskPrototype': self.mask})
        self.pickup()
        initial = self.save('internals_before', self.read('GasTank/IsValveOpen', 'GasTank/IsConnected', 'GasTank/Air/TotalMoles'))
        require(initial['GasTank/IsValveOpen'] is False and initial['GasTank/IsConnected'] is False,
                'Own tank must start closed and disconnected')
        tools = self.save('registered_breath_tools', self.breath_tools())
        require(self.nets[self.mask] in tools, 'Equipped mask did not register a breathing tool')
        self.input('ActivateItemInWorld', self.nets[self.prototype])

        def button():
            ui = self.client.call('ui')
            buttons = [b for b in ui['controls'] if b['type'] == 'Button' and b.get('text') in ('Переключить', 'Toggle')
                       and not b.get('disabled')]
            return (ui, buttons[0]) if len(buttons) == 1 and any(b['type'] == 'GasTankWindow' for b in ui['controls']) else None

        ui, toggle = wait_for(button, bool, 'Gas tank native toggle UI unavailable')
        self.client.call('ui.act', snapshot=ui['snapshot'], id=toggle['id'], action='click')
        connected = wait_for(lambda: self.read('GasTank/IsConnected', 'GasTank/User', 'GasTank/Air/TotalMoles'),
                             lambda s: s['GasTank/IsConnected'] is True, 'Native internals connection not observed')
        tank_uid = self.owned[self.prototype]
        body_tank = self.fields(self.actor_uid, 'Internals/GasTankEntity')['Internals/GasTankEntity']
        consumed = wait_for(lambda: self.read('GasTank/Air/TotalMoles'),
                            lambda s: s['GasTank/Air/TotalMoles'] < connected['GasTank/Air/TotalMoles'] - .0001,
                            'Connected tank gas is not consumed by breathing', timeout=6)
        validate_internals(self.actor_uid, tank_uid, connected['GasTank/User'], body_tank,
                           connected['GasTank/Air/TotalMoles'], consumed['GasTank/Air/TotalMoles'])
        self.save('breathing', {'connection': connected, 'bodyTankUid': body_tank, 'afterBreathing': consumed})
        ui, toggle = wait_for(button, bool, 'Internals disconnect UI still unavailable after cooldown')
        self.client.call('ui.act', snapshot=ui['snapshot'], id=toggle['id'], action='click')
        disconnected = wait_for(lambda: self.read('GasTank/IsConnected', 'GasTank/User', 'GasTank/IsValveOpen'),
                                lambda s: s['GasTank/IsConnected'] is False, 'Native internals disconnect not observed')
        require(disconnected['GasTank/User'] is None and disconnected['GasTank/IsValveOpen'] is False,
                'Tank user/valve did not reset after disconnect')
        require(self.fields(self.actor_uid, 'Internals/GasTankEntity')['Internals/GasTankEntity'] is None,
                'Body retained disconnected tank')
        self.save('internals_disconnected', disconnected)
        return ['native mask quick-equip', 'native tank pickup and UI connect/disconnect',
                'tank user and body tank endpoints agree', 'actual breathing consumes tank gas',
                'both endpoints clear after disconnect'], 'mask_tank_internals_connection_and_breathing_only'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'bin/GmKnowledge/item-behavior-trials.jsonl')
    parser.add_argument('--fixture', type=Path, default=ROOT / 'bin/GmTest/12415/priority-fixture.json')
    parser.add_argument('--ids', nargs='+', choices=TANKS, default=TANKS)
    parser.add_argument('--internals', action='store_true', help='Test native mask/tank connection instead of valves')
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text(encoding='utf-8-sig'))
    items = {x['id']: x for x in json.loads((ROOT / 'bin/GmKnowledge/items-inventory.json').read_text(encoding='utf-8'))['items']}
    with Journal(args.output) as journal:
        selected = ({f'gas-internals-{mask}:OxygenTankFilled': 'OxygenTankFilled'
                     for mask in ('ClothingMaskGas', 'ClothingMaskBreath')} if args.internals
                    else {f'gas-valve:{p}': p for p in args.ids})
        remaining = pending_cases(journal.previous, list(selected))
        client = JournaledClient(args.process_id, journal)
        status = client.observe_session()
        require_test_context(status, client.session)
        require(client.session == fixture['session'], 'Stale fixture session; rebuild/read the test room')
        require(Trial.is_ghost(client.call('entity')), 'Begin from the dedicated observer, not an unresolved body fixture')
        for case in remaining:
            prototype = selected[case]
            client.case = case
            scenario = case.split(':')[0]
            journal.write('case_started', case=case, id=prototype, scenario=scenario, session=client.session)
            trial = (InternalsTrial(client, items[prototype], scenario.removeprefix('gas-internals-')) if args.internals
                     else GasTrial(client, prototype, items[prototype], fixture))
            try:
                trial.setup()
                checks, scope = trial.execute()
                trial.cleanup()
                journal.write('result', case=case, id=prototype, scenario=scenario, status='passed',
                              verification='in_game', checks=checks, gameplayMechanics=scope,
                              evidence=trial.evidence, session=client.session, cleanupVerified=True)
                print(json.dumps({'case': case, 'status': 'passed', 'gameplayMechanics': scope}), flush=True)
            except Exception as exc:
                journal.write('stopped', case=case, id=prototype, scenario=scenario, status='unknown',
                              error=str(exc), owned=trial.owned, netEntities=trial.nets,
                              originalActor=trial.original_actor, evidence=trial.evidence, cleanupVerified=False)
                print(json.dumps({'case': case, 'status': 'unknown', 'error': str(exc)}), file=sys.stderr)
                return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
