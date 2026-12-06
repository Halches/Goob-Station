"""Native item trials on stock 127.0.0.1:12415, never a server automation API.

Run from the repository root. Default: five families with small fixture cases.
--family may be repeated. --ids and --all-matched apply to battery, light and
multiple-tool only, and use a conservative source allowlist, not every Item.
Timer trials prove timer activation only; deletion is attempted promptly, but a
bridge timeout can let a live ten-second fuse expire. Use an isolated test floor.
No live behavior is claimed until the recorded readback and cleanup succeed.

An unfinished case is never retried automatically. Inspect its request rows,
operation IDs, fixture IDs and actor state. After manual reconciliation append
{"event":"reconciled","case":"family:Prototype","note":"what was checked"}
to permit that case to be explicitly tried again. Other cases remain runnable.
Never append reconciliation merely to silence a failure.
"""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import uuid

from repair_room import GmClient, RepairError, native
from catalog_preflight import spawn_batch, delete_owned, require_test_context


ROOT = Path(__file__).resolve().parents[3]
DEFAULTS = {
    'timer-use': ['ExGrenade', 'GrenadeFlashBang', 'SmokeGrenade'],
    'light': ['FlashlightLantern'],
    'battery': ['PowerCellMedium'],
    'multiple-tool': ['PowerDrill'],
    'storage': ['ClothingBackpack'],
}
EXTRA = {'timer-activate': ['ExGrenade']}


def require(value, message):
    if not value:
        raise RepairError(message)


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.previous = [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines()
                         if line.strip()] if self.path.exists() else []
        self.stream = None

    def __enter__(self):
        self.stream = self.path.open('a', encoding='utf-8')
        return self

    def __exit__(self, *_):
        self.stream.close()

    def write(self, event, **fields):
        row = {'event': event, 'at': datetime.now(timezone.utc).isoformat(), **fields}
        self.stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        return row


def pending_cases(events, requested):
    active, complete = set(), set()
    for row in events:
        case = row.get('case')
        if row.get('event') == 'case_started':
            active.add(case)
        elif row.get('event') == 'result' and row.get('cleanupVerified') is True:
            active.discard(case)
            complete.add(case)
        elif row.get('event') == 'reconciled' and row.get('note'):
            active.discard(case)
    blocked = active.intersection(requested)
    if blocked:
        raise ValueError('Reconcile unfinished case/receipts before retrying: ' + ', '.join(sorted(blocked)))
    return [case for case in requested if case not in complete]


class JournaledClient(GmClient):
    """Persist the actual operation ID before the pipe write, including timeouts."""
    def __init__(self, process_id, journal, *, transport=None):
        super().__init__(process_id)
        self.journal, self.transport = journal, transport
        self.case, self.halted = None, False

    def _exchange(self, request):
        self.journal.write('request', case=self.case, request=request)
        try:
            result = self.transport(request) if self.transport else super()._exchange(request)
        except Exception as exc:
            self.journal.write('exchange_error', case=self.case, operationId=request.get('operationId'),
                               op=request['op'], error=str(exc))
            raise
        self.journal.write('response', case=self.case, operationId=request.get('operationId'),
                           op=request['op'], result=result)
        return result

    def call(self, op, **fields):
        mutation = op in self.MUTATIONS
        if mutation:
            if self.halted:
                raise RepairError('Mutation outcome is unresolved; no later mutation or cleanup was sent')
            require_test_context(super().call('status'), self.session)
        try:
            return super().call(op, **fields)
        except Exception as exc:
            if mutation:
                self.halted = True
                self.journal.write('mutation_uncertain', case=self.case, op=op, error=str(exc),
                                   receipts=self.receipts[-1:])
            raise


def source_candidates(family, items):
    """Conservative routing only. Runtime fields and effects still need readback."""
    result = {}
    denied = {'TimerTrigger', 'AutoShootGun', 'Gun', 'MobState', 'Body',
              'GhostRole', 'RandomSpawner', 'EntityTableSpawner', 'Unremoveable',
              'Welder', 'IgnitionSource', 'Storage', 'ActivatableUI'}
    for item in items:
        if item.get('abstract') or not item.get('runtimeAvailable'):
            continue
        data = item.get('componentData', {})
        names = set(data)
        if names.intersection(denied) or any(name.startswith('TriggerOn') for name in names):
            continue
        if family == 'battery':
            matched = ('Battery' in names and 'BatterySelfRecharger' not in names
                       and ('Explosive' not in names or 'PowerCell' in names)
                       and data.get('Riggable', {}).get('isRigged', False) is False
                       and float(data['Battery'].get('maxCharge', 0)) > 0)
        elif family == 'multiple-tool':
            entries = data.get('MultipleTool', {}).get('entries', [])
            matched = ('Tool' in names and 'ItemToggle' not in names and len(entries) > 1
                       and all(isinstance(entry.get('behavior'), list) and entry['behavior'] for entry in entries))
        elif family == 'light':
            slot_id = data.get('PowerCellSlot', {}).get('cellSlotId')
            slot = data.get('ItemSlots', {}).get('slots', {}).get(slot_id, {})
            matched = ({'HandheldLight', 'PointLight', 'PowerCellSlot'} <= names
                       and 'ItemToggle' not in names and bool(slot.get('startingItem'))
                       and data['HandheldLight'].get('toggleOnInteract', True) is True)
        else:
            matched = False
        if matched:
            result[item['id']] = item
    return result


def choose_cases(families, items, ids=None, all_matched=False):
    require(not (ids and all_matched), 'Use either --ids or --all-matched')
    require(not ids or len(families) == 1, '--ids requires exactly one --family')
    require(not (ids or all_matched) or set(families) <= {'battery', 'light', 'multiple-tool'},
            '--ids/--all-matched support only battery, light, multiple-tool')
    rows = {item['id']: item for item in items}
    cases = {}
    for family in families:
        selected = DEFAULTS.get(family, EXTRA.get(family))
        if ids or all_matched:
            candidates = source_candidates(family, items)
            selected = sorted(candidates) if all_matched else ids
            require(not set(selected) - set(candidates),
                    'IDs outside conservative family classifier: ' + ', '.join(sorted(set(selected) - set(candidates))))
        for prototype in selected:
            require(re.fullmatch(r'[A-Za-z0-9_]+', prototype), 'Invalid prototype ID')
            row = rows.get(prototype)
            require(row and row.get('runtimeAvailable') and not row.get('abstract'),
                    'Source/runtime Item catalog does not contain concrete ' + prototype)
            cases[f'{family}:{prototype}'] = (family, prototype, row)
    return cases


def wait_for(read, predicate, message, *, timeout=4):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if predicate(value):
            return value
        if time.monotonic() >= deadline:
            raise RepairError(message)
        time.sleep(.05)


class Trial:
    def __init__(self, client, family, prototype, source):
        self.client, self.family, self.prototype, self.source = client, family, prototype, source
        self.owned, self.nets, self.evidence = {}, {}, {}
        self.original_actor = None
        self.actor = None
        self.actor_uid = None
        self.hand = None

    def save(self, label, value):
        self.evidence[label] = value
        self.client.journal.write('evidence', case=self.client.case, id=self.prototype,
                                  scenario=self.family, label=label, value=value)
        return value

    def fields(self, uid, *fields):
        paths = [f'/entity/{uid}/{field}' for field in fields]
        values = self.client.read_many(paths)
        return {field: values[path] for field, path in zip(fields, paths)}

    def read(self, *fields):
        return self.fields(self.owned[self.prototype], *fields)

    def input(self, function, entity=None):
        fields = {'kind': 'function', 'function': function, 'action': 'tap'}
        if entity is not None:
            fields['entity'] = str(entity)
        self.client.call('input', **fields)

    def command(self, value):
        return self.client.call('console', command=value, remote=True)

    def position(self, entity):
        value = native(self.client.call('vv.read', side='client',
                       path=f"/entity/{entity['clientUid']}/Transform/WorldPosition"))
        require(isinstance(value, str) and len(value.split(',')) == 2,
                'Native world position is unavailable')
        x, y = map(float, value.split(','))
        require(math.isfinite(x) and math.isfinite(y), 'Native world position is not finite')
        return {'map': str(entity['map']), 'worldX': x, 'worldY': y}

    @staticmethod
    def is_ghost(entity):
        return ('GhostComponent' in entity.get('components', []) or
                str(entity.get('prototype', '')).startswith(('AdminObserver', 'Ghost', 'Observer')))

    def setup(self):
        status = self.client.call('status')
        require_test_context(status, self.client.session)
        self.original_actor = str(status.get('actor') or '')
        require(self.original_actor.isdecimal(), 'A live attached original GM actor is required')
        original = self.save('original_actor', self.client.call('entity', entity=self.original_actor))
        if self.family != 'battery':
            self.save('original_position', self.position(original))
        prototypes = [self.prototype]
        if self.family != 'battery':
            prototypes.append('MobHuman')
        if self.family == 'storage':
            prototypes.append('Crowbar')
        self.owned = spawn_batch(self.client, prototypes)
        identity = {p: self.fields(uid, 'MetaData/NetEntity', 'MetaData/EntityPrototype/ID')
                    for p, uid in self.owned.items()}
        for prototype, values in identity.items():
            net = str(values['MetaData/NetEntity'])
            require(net.isdecimal() and values['MetaData/EntityPrototype/ID'] == prototype,
                    'Spawned fixture identity differs from requested prototype')
            self.nets[prototype] = net
        self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                  netEntities=self.nets, originalActor=self.original_actor)
        self.save('identity', identity)
        wait_for(lambda: self.client.call('entities', filter=self.prototype, limit=2000),
                 lambda rows: any(str(r['entity']) == self.nets[self.prototype] for r in rows['items']),
                 'Fixture was not transmitted; do not respawn')
        if self.family != 'battery':
            self.actor, self.actor_uid = self.nets['MobHuman'], self.owned['MobHuman']
            self.command('controlmob ' + self.actor)
            wait_for(lambda: self.client.call('status'), lambda s: str(s.get('actor')) == self.actor,
                     'ControlMob did not attach fixture; do not repeat')
            before = self.fields(self.actor_uid, 'Hands/ActiveHandId', 'CombatMode/IsInCombatMode')
            require(before['CombatMode/IsInCombatMode'] is False, 'Fixture must start outside combat mode')
            self.hand = before['Hands/ActiveHandId']
            require(isinstance(self.hand, str) and self.hand, 'Fixture has no active hand')
            require(self.held() == [], 'Fixture active hand is not empty')
            self.save('actor_fixture', {'netEntity': self.actor, 'serverUid': self.actor_uid, **before})

    def held(self):
        return self.client.call('entity', entity=self.actor)['containers'].get(self.hand, [])

    def pickup(self, prototype=None):
        net = self.nets[prototype or self.prototype]
        require(self.held() == [], 'Pickup requires an empty fixture active hand')
        self.input('Use', net)
        self.save('pickup_' + (prototype or self.prototype),
                  wait_for(self.held, lambda held: held == [net], 'Native pickup was not observed; do not retry'))

    def cleanup(self):
        returned_actor = self.original_actor
        if self.actor:
            original = self.evidence['original_actor']
            ghost = self.is_ghost(original)
            # GhostSystem deletes ghosts on PlayerDetached/MindRemoved. Their
            # old NetEntity cannot be a return target after native ControlMob.
            self.command('aghost' if ghost else 'controlmob ' + self.original_actor)
            status = wait_for(lambda: self.client.call('status'),
                              lambda s: (str(s.get('actor') or '').isdecimal() and
                                         str(s['actor']) not in (self.actor, self.original_actor)) if ghost
                              else str(s.get('actor')) == self.original_actor,
                              'Return actor was not attached; fixtures retained')
            returned_actor = str(status['actor'])
            restored = self.client.call('entity', entity=returned_actor)
            require(self.is_ghost(restored) if ghost else restored.get('prototype') == original.get('prototype'),
                    'Return actor has the wrong kind/prototype; fixtures retained')
            target = self.evidence['original_position']

            def at_original(position):
                return (position['map'] == target['map'] and
                        math.hypot(position['worldX'] - target['worldX'],
                                   position['worldY'] - target['worldY']) <= .05)

            position = self.position(restored)
            if not at_original(position):
                require(target['map'].isdecimal(), 'Original map cannot be addressed by native tp')
                if position['map'] != target['map']:
                    self.command(f"tp 0 0 {target['map']}")
                    wait_for(lambda: self.client.call('entity', entity=returned_actor),
                             lambda e: e['map'] == target['map'], 'Original map was not restored; fixtures retained')
                # Console tp parses fractional numbers using the server culture.
                # Native VV uses the invariant Vector2 scalar, including on RU servers.
                returned_uid = self.client.server_uid(returned_actor)
                self.client.call('vv.write',
                                 path=f"/entity/{returned_uid}/Transform/WorldPosition",
                                 value=f"{target['worldX']:.9g},{target['worldY']:.9g}")
                position = wait_for(lambda: self.position(self.client.call('entity', entity=returned_actor)),
                                    at_original, 'Original map/world position was not restored; fixtures retained')
            self.save('actor_return', {'route': 'aghost_recreate' if ghost else 'controlmob_existing_body',
                                      'originalActor': self.original_actor, 'returnedActor': returned_actor,
                                      'entity': restored, 'position': position})
        if self.owned:
            delete_owned(self.client, self.owned)
        require(str(self.client.call('status').get('actor')) == returned_actor,
                'Return actor was lost during fixture deletion')
        self.save('cleanup', {'originalActorRestored': True, 'returnedActor': returned_actor,
                              'ownedFixturesDeleted': True})

    def timer(self):
        before = self.read('TimerTrigger/Delay', 'TimerTrigger/NextTrigger',
                           'TimerTrigger/KeysIn', 'TimerTrigger/KeyOut')
        self.save('timer_before', before)
        require('ActiveTimerTriggerComponent' not in self.client.call('entity', entity=self.nets[self.prototype])['components'],
                'Fixture timer is already active')
        uid = self.owned[self.prototype]
        self.client.call('vv.write', path=f'/entity/{uid}/TimerTrigger/Delay', value='10')
        delay = self.read('TimerTrigger/Delay')['TimerTrigger/Delay']
        require(isinstance(delay, (int, float)) and abs(delay - 10) < .001, 'Timer delay 10 did not read back')
        if self.family == 'timer-activate':
            self.command('addcomp ' + self.nets[self.prototype] + ' TriggerOnActivate')
            adapted = self.read('TriggerOnActivate/KeyOut', 'TriggerOnActivate/RequireComplex')
            require(adapted['TriggerOnActivate/KeyOut'] in before['TimerTrigger/KeysIn']
                    and adapted['TriggerOnActivate/RequireComplex'] is True,
                    'Added TriggerOnActivate is missing or key/complex fields differ')
            self.save('component_adaptation', adapted)
        else:
            key = self.read('TriggerOnUse/KeyOut')['TriggerOnUse/KeyOut']
            require(key in before['TimerTrigger/KeysIn'], 'Original TriggerOnUse is not connected to timer')
            self.pickup()
        started = time.monotonic()
        if self.family == 'timer-use':
            self.input('ActivateItemInHand')
            self.input('Drop')
        else:
            self.input('ActivateItemInWorld', self.nets[self.prototype])
        state = wait_for(lambda: self.client.call('entity', entity=self.nets[self.prototype]),
                         lambda e: 'ActiveTimerTriggerComponent' in e['components'],
                         'Active timer not observed; never retry arming')
        after = self.read('TimerTrigger/Delay', 'TimerTrigger/NextTrigger')
        require(after['TimerTrigger/Delay'] == 10 and after['TimerTrigger/NextTrigger'] != before['TimerTrigger/NextTrigger'],
                'Active timer fields did not change as expected')
        require(self.nets[self.prototype] not in self.held(), 'Armed grenade remains in the fixture hand')
        self.save('timer_active', {'state': state, 'fields': after, 'secondsSinceActivation': time.monotonic() - started,
                                  'mechanism': 'original_pickup_use_drop' if self.family == 'timer-use' else 'added_TriggerOnActivate_world_input',
                                  'payload': 'not_tested'})
        # Do not wait for explosion/flash/smoke. A timeout can still let the live fuse expire.
        delete_owned(self.client, {self.prototype: self.owned[self.prototype]})
        self.owned.pop(self.prototype)
        return ['Delay=10 readback', 'native activation', 'ActiveTimerTrigger', 'NextTrigger changed',
                'outside actor hand', 'fixture deleted'], 'timer_activation_only'

    def battery(self):
        before = self.read('Battery/MaxCharge', 'Battery/LastCharge', 'Battery/ChargeRate')
        if 'Riggable' in self.source['componentData']:
            require(self.read('Riggable/IsRigged')['Riggable/IsRigged'] is False, 'Rigged/unknown battery is not eligible')
        self.save('battery_before', before)
        maximum = before['Battery/MaxCharge']
        require(isinstance(maximum, (int, float)) and maximum > 0 and before['Battery/ChargeRate'] == 0,
                'Battery requires a positive MaxCharge and zero runtime ChargeRate')
        for percent in (50, 100):
            self.command(f'setbatterypercent {self.nets[self.prototype]} {percent}')
            state = wait_for(lambda: self.read('Battery/LastCharge', 'Battery/MaxCharge', 'Battery/ChargeRate'),
                             lambda s: s['Battery/ChargeRate'] == 0 and s['Battery/MaxCharge'] == maximum
                             and isinstance(s['Battery/LastCharge'], (int, float))
                             and math.isclose(s['Battery/LastCharge'], maximum * percent / 100, abs_tol=.01),
                             'Battery percentage did not read back; do not resend')
            self.save('battery_' + str(percent), state)
        return ['native setbatterypercent 50', 'LastCharge/MaxCharge=0.5',
                'native setbatterypercent 100', 'LastCharge/MaxCharge=1', 'ChargeRate=0'], 'gm_battery_charge_command_only'

    def wait_use_delay(self, confirmed_at, label):
        if 'UseDelayComponent' not in self.client.call('entity', entity=self.nets[self.prototype])['components']:
            return
        field = 'UseDelay/Delays[default]/Length'
        length = self.read(field)[field]
        require(isinstance(length, (int, float)) and not isinstance(length, bool)
                and math.isfinite(length) and 0 <= length <= 60,
                'Native default UseDelay length is unavailable or outside bounded trial')
        # Readback is later than activation. Wait once before the next native
        # input rather than retrying a mutation that the cooldown might ignore.
        time.sleep(max(0, confirmed_at + length - time.monotonic()) + .05)
        self.save(label, {'field': field, 'lengthSeconds': length,
                         'waitedSinceReadbackSeconds': time.monotonic() - confirmed_at,
                         'strategy': 'native Length after successful readback plus 50ms margin'})

    def light(self):
        state = self.read('HandheldLight/Activated', 'HandheldLight/ToggleOnInteract')
        self.save('light_before', state)
        require(state == {'HandheldLight/Activated': False, 'HandheldLight/ToggleOnInteract': True},
                'Light must be off and natively toggleable')
        for active in (True, False):
            self.input('ActivateItemInWorld', self.nets[self.prototype])
            observed = wait_for(lambda: self.read('HandheldLight/Activated'),
                                lambda s: s['HandheldLight/Activated'] is active,
                                'HandheldLight native toggle had no readback; do not retry')
            # PointLight.Enabled is local to the client when netsync=false (standard flashlights).
            enabled = wait_for(lambda: native(self.client.call('vv.read', side='client',
                               path=f"/entity/{self.client.call('entity', entity=self.nets[self.prototype])['clientUid']}/PointLight/Enabled")),
                               lambda value: value is active, 'Actual client PointLight did not match toggle')
            confirmed_at = time.monotonic()
            self.save('light_' + ('on' if active else 'off'), {**observed, 'clientPointLightEnabled': enabled})
            if active:
                self.wait_use_delay(confirmed_at, 'light_cooldown_before_off')
        return ['native world activation on/off', 'HandheldLight.Activated true/false',
                'client PointLight.Enabled true/false'], 'handheld_light_toggle_only'

    def multiple_tool(self):
        entries = self.source['componentData']['MultipleTool']['entries']
        before = self.read('MultipleTool/CurrentEntry', 'Tool/Qualities')
        self.save('tool_before', before)
        index = before['MultipleTool/CurrentEntry']
        require(isinstance(index, int) and 0 <= index < len(entries) and len(entries) > 1,
                'MultipleTool runtime entry unavailable or outside source entries')
        for step in range(1, len(entries) + 1):
            expected = (index + step) % len(entries)
            self.input('ActivateItemInWorld', self.nets[self.prototype])
            state = wait_for(lambda: self.read('MultipleTool/CurrentEntry', 'Tool/Qualities'),
                             lambda s: s['MultipleTool/CurrentEntry'] == expected,
                             'MultipleTool did not cycle; do not repeat input')
            qualities = state['Tool/Qualities']
            require(isinstance(qualities, (list, set)) and set(map(str, qualities)) == set(entries[expected]['behavior']),
                    'Tool.Qualities does not reflect the selected mode; source defaults are not proof')
            confirmed_at = time.monotonic()
            self.save('tool_mode_' + str(step), state)
            if step < len(entries):
                self.wait_use_delay(confirmed_at, 'tool_cooldown_after_mode_' + str(step))
        return ['native mode input', 'CurrentEntry full cycle', 'Tool.Qualities for each mode',
                'original mode restored'], 'mode_switch_only'

    def storage(self):
        def window():
            return self.client.call('ui', filter='StorageWindow', limit=2000)

        def count(snapshot):
            return sum(c['type'] == 'StorageWindow' for c in snapshot['controls'])

        before = window()
        require(count(before) == 0, 'Fixture actor already has an open storage window')
        self.save('storage_ui_before', before)
        state = self.read('Storage/OpenOnActivate', 'Storage/ClickInsert')
        require(state == {'Storage/OpenOnActivate': True, 'Storage/ClickInsert': True},
                'Storage differs from the simple fixture contract')
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        opened = wait_for(window, lambda ui: count(ui) == 1, 'Storage window did not actually appear')
        self.save('storage_ui_open', opened)
        self.pickup('Crowbar')
        self.input('Use', self.nets[self.prototype])
        contents = wait_for(lambda: self.client.call('entity', entity=self.nets[self.prototype]),
                            lambda e: self.nets['Crowbar'] in e['containers'].get('storagebase', []),
                            'Crowbar not in storagebase after native insert')
        require(self.held() == [], 'Stored item still appears in actor hand')
        self.save('storage_contents', contents)
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        self.save('storage_ui_closed', wait_for(window, lambda ui: count(ui) == 0,
                                               'Storage window did not actually close'))
        return ['native open/close input', 'actual StorageWindow appeared/disappeared',
                'native pickup/insert', 'Crowbar in storagebase', 'actor hand empty'], 'storage_ui_and_insertion_only'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'bin/GmKnowledge/item-behavior-trials.jsonl')
    parser.add_argument('--inventory', type=Path, default=ROOT / 'bin/GmKnowledge/items-inventory.json')
    parser.add_argument('--family', action='append', choices=[*DEFAULTS, *EXTRA])
    parser.add_argument('--ids', nargs='+')
    parser.add_argument('--all-matched', action='store_true')
    args = parser.parse_args(argv)
    items = json.loads(args.inventory.read_text(encoding='utf-8-sig'))['items']
    families = list(dict.fromkeys(args.family or DEFAULTS))
    cases = choose_cases(families, items, args.ids, args.all_matched)
    with Journal(args.output) as journal:
        remaining = pending_cases(journal.previous, list(cases))
        if not remaining:
            print(json.dumps({'remaining': 0, 'message': 'All selected cases already completed or no eligible source candidates'}))
            return 0
        client = JournaledClient(args.process_id, journal)
        status = client.observe_session()
        require_test_context(status, client.session)
        # A prior failed case may have left the client controlling its fixture.
        # Running an unrelated case is allowed after the operator restores control.
        unresolved = {}
        for row in journal.previous:
            if row.get('event') == 'owned':
                unresolved[row.get('case')] = row
            if row.get('event') in ('result', 'reconciled'):
                unresolved.pop(row.get('case'), None)
        require(not any(str(status.get('actor')) == row.get('netEntities', {}).get('MobHuman')
                        for row in unresolved.values()),
                'Current actor is an unresolved old fixture; restore original actor before another family')
        journal.write('run', session=client.session, processId=args.process_id, server=status['server'],
                      selected=remaining, sourceCatalog=str(args.inventory),
                      warning='Timer cases may reach payload if the bridge stalls; payload is not tested')
        for case in remaining:
            family, prototype, source = cases[case]
            client.case = case
            receipt_start = len(client.receipts)
            journal.write('case_started', case=case, id=prototype, scenario=family, session=client.session)
            trial = Trial(client, family, prototype, source)
            try:
                trial.setup()
                checks, scope = (trial.timer() if family.startswith('timer-') else
                                 getattr(trial, family.replace('-', '_'))())
                trial.cleanup()
                result = journal.write('result', case=case, id=prototype, scenario=family, status='passed',
                                       verification='in_game', checks=checks, gameplayMechanics=scope,
                                       evidence=trial.evidence, receipts=client.receipts[receipt_start:],
                                       session=client.session, cleanupVerified=True)
                print(json.dumps({k: result[k] for k in ('case', 'status', 'gameplayMechanics')}, ensure_ascii=False), flush=True)
            except Exception as exc:
                journal.write('stopped', case=case, id=prototype, scenario=family, status='unknown',
                              error=str(exc), owned=trial.owned, netEntities=trial.nets,
                              originalActor=trial.original_actor, evidence=trial.evidence,
                              receipts=client.receipts[receipt_start:], cleanupVerified=False)
                print(json.dumps({'case': case, 'status': 'unknown', 'error': str(exc),
                                  'journal': str(args.output), 'action': 'Inspect receipts and fixtures; no automatic retry or cleanup'},
                                 ensure_ascii=False), file=sys.stderr)
                return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
