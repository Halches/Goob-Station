"""Native door/access trials on the prepared isolated server12415.

Only own AirlockSecurityLocked/MobHuman/cards are used. Door state/bolts are
never assigned directly. Failed or unknown operations require reconciliation.
"""
import argparse
import json
from pathlib import Path
import sys
import time

from catalog_preflight import spawn_batch, require_test_context
from item_behavior_trials import Journal, JournaledClient, Trial, wait_for, require
from item_behavior_trials import pending_cases

ROOT = Path(__file__).resolve().parents[3]
CASES = ('open-close', 'access-matrix', 'bolts-closed', 'bolts-open', 'emergency',
         'vv-access', 'ui-access', 'access-groups', 'reader-disable')
CORE = ('Door/State', 'Airtight/AirBlocked', 'Physics/CanCollide')


def validate_frame(frame, expected):
    blocked = expected == 'Closed'
    if (frame.get('Door/State') != expected or frame.get('Airtight/AirBlocked') is not blocked
            or frame.get('Physics/CanCollide') is not blocked):
        raise ValueError('Door flag, airtight and physical collision do not agree')


def validate_access_reversal(before, after):
    if before != {'Security': True, 'Engineering': False} or after != {'Security': False, 'Engineering': True}:
        raise ValueError('Changing a field does not prove reversed real access decisions')


def validate_actor(actor, expected_cards):
    if set(actor.get('components', [])) & {'GhostComponent', 'BypassInteractionChecksComponent', 'AccessComponent'}:
        raise ValueError('Actor has ghost/bypass/own access; invalid normal access test')
    containers = actor.get('containers', {})
    hands = [str(e) for name, values in containers.items() if 'hand' in name.lower() for e in values]
    if sorted(hands) != sorted(map(str, expected_cards)) or containers.get('id', []):
        raise ValueError('Unexpected access source in hands or ID slot')


def access_groups(value):
    require(isinstance(value, list) and all(isinstance(g, (list, set)) for g in value),
            'Native access list serialization unavailable')
    return sorted(tuple(sorted(map(str, group))) for group in value)


def pending_door_cases(events, requested, session=None):
    if session is not None:
        case_sessions, scoped = {}, []
        for row in events:
            if row.get('event') == 'case_started':
                case_sessions[row.get('case')] = row.get('session')
            if case_sessions.get(row.get('case')) == session:
                scoped.append(row)
        events = scoped
    # Every scenario shares this small arena. A returned observer does not prove
    # that an earlier trial's door/cards were deleted.
    pending_cases(events, ['door-' + s + ':AirlockSecurityLocked' for s in CASES])
    return pending_cases(events, requested)


class DoorTrial(Trial):
    def __init__(self, client, scenario, fixture):
        super().__init__(client, 'door-' + scenario, 'AirlockSecurityLocked', {})
        self.scenario, self.fixture = scenario, fixture
        self.board_uid, self.board_net = None, None

    def setup(self):
        require(self.is_ghost(self.client.call('entity')), 'Start from dedicated test observer')
        require(self.client.call('entity')['map'] == str(self.fixture['mapId']), 'Prepared door test map required')
        grid_uid = self.client.server_uid(str(self.fixture['grid']))
        gravity = self.fields(grid_uid, 'Gravity/Enabled', 'Gravity/Inherent')
        require(all(value is True for value in gravity.values()), 'Prepared arena requires inherent gravity')
        self.save('arena_gravity', gravity)
        super().setup()
        require(self.fields(self.actor_uid, 'GravityAffected/Weightless')['GravityAffected/Weightless'] is False,
                'Walking trial actor must have gravity')
        self.move_actor(2.5)
        self.client.call('vv.writeMany', items=[
            {'path': f'/entity/{self.owned[self.prototype]}/ApcPowerReceiver/NeedsPower', 'value': 'false'},
            {'path': f'/entity/{self.owned[self.prototype]}/ApcPowerReceiver/PowerDisabled', 'value': 'false'}])
        power = wait_for(lambda: self.read('ApcPowerReceiver/Powered', 'Airlock/Powered', 'DoorBolt/Powered'),
                         lambda s: all(v is True for v in s.values()), 'Native PowerChanged did not power door/bolts')
        self.save('power_preparation', power)
        board = self.client.call('entity', entity=self.nets[self.prototype])['containers'].get('board', [])
        require(len(board) == 1 and str(board[0]).isdecimal(), 'Unique transmitted door board required')
        self.board_net = str(board[0]); self.board_uid = self.client.server_uid(self.board_net)
        reader = self.fields(self.board_uid, 'AccessReader/AccessLists', 'AccessReader/Enabled',
                             'AccessReader/DenyTags', 'AccessReader/AccessKeys')
        require(access_groups(reader['AccessReader/AccessLists']) == [('Security',)] and
                reader['AccessReader/Enabled'] is True, 'Stock Security board contract differs')
        require(not reader['AccessReader/DenyTags'] and not reader['AccessReader/AccessKeys'],
                'Unexpected alternative/deny access rules')
        self.save('reader_board', {'net': self.board_net, 'serverUid': self.board_uid, **reader,
                                  **self.read('AccessReader/ContainerAccessProvider')})
        self.original_access = reader['AccessReader/AccessLists']
        self.add_fixtures(['SecurityIDCard', 'EngineeringIDCard'])
        self.cards([])
        self.wait_frame('Closed')
        require(self.read('DoorBolt/BoltsDown', 'Airlock/EmergencyAccess') ==
                {'DoorBolt/BoltsDown': False, 'Airlock/EmergencyAccess': False}, 'Door starts with a bypass/blocker')

    def add_fixtures(self, prototypes):
        for proto in prototypes:
            if proto in self.owned:
                continue
            owned = spawn_batch(self.client, [proto]); self.owned.update(owned)
            identity = self.fields(owned[proto], 'MetaData/NetEntity', 'MetaData/EntityPrototype/ID')
            require(identity['MetaData/EntityPrototype/ID'] == proto, 'Own fixture identity mismatch')
            self.nets[proto] = str(identity['MetaData/NetEntity'])
            self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                      netEntities=self.nets, originalActor=self.original_actor)
        time.sleep(.08)

    def move_actor(self, x):
        self.client.call('vv.write', path=f'/entity/{self.actor_uid}/Transform/WorldPosition', value=f'{x},4.5')
        return wait_for(lambda: self.position(self.client.call('entity', entity=self.actor)),
                        lambda p: abs(p['worldX'] - x) < .05 and abs(p['worldY'] - 4.5) < .05,
                        'Actor position preparation did not read back')

    def cards(self, prototypes):
        # Both hands contribute access. Drop anything from both before selecting.
        for _ in range(2):
            if self.held():
                self.input('Drop')
                wait_for(self.held, lambda h: not h, 'Native drop did not empty active hand')
            old = self.hand; self.input('SwapHands')
            self.hand = wait_for(lambda: self.fields(self.actor_uid, 'Hands/ActiveHandId')['Hands/ActiveHandId'],
                                 lambda h: h != old, 'Native hand swap not observed')
        for i, proto in enumerate(prototypes):
            if i:
                old = self.hand; self.input('SwapHands')
                self.hand = wait_for(lambda: self.fields(self.actor_uid, 'Hands/ActiveHandId')['Hands/ActiveHandId'],
                                     lambda h: h != old, 'Native hand swap not observed')
            self.pickup(proto)
        validate_actor(self.client.call('entity', entity=self.actor), [self.nets[p] for p in prototypes])
        self.save('selected_cards_' + ('+'.join(prototypes) or 'none'), list(prototypes))

    def frame(self):
        return self.read(*CORE, 'DoorBolt/BoltsDown', 'Airlock/EmergencyAccess')

    def wait_frame(self, state):
        def matches(frame):
            try: validate_frame(frame, state); return True
            except ValueError: return False
        return wait_for(self.frame, matches, 'Door state/collision/airtight did not settle to ' + state)

    def activate(self, expected):
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        return self.wait_frame(expected)

    def denied(self, label):
        self.wait_frame('Closed')
        require(self.read('Airlock/Powered', 'DoorBolt/BoltsDown', 'Airlock/EmergencyAccess') ==
                {'Airlock/Powered': True, 'DoorBolt/BoltsDown': False, 'Airlock/EmergencyAccess': False},
                'Power/bolts/emergency confounds access denial')
        self.input('ActivateItemInWorld', self.nets[self.prototype])
        states, seen_deny = [], False
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            f = self.frame(); state = f['Door/State']; states.append(state)
            require(state not in ('Opening', 'Open'), 'Door unexpectedly granted access')
            seen_deny |= state == 'Denying'
            if seen_deny and state == 'Closed':
                validate_frame(f, 'Closed'); self.save(label, {'states': states, 'frame': f}); return False
            time.sleep(.015)
        raise ValueError('No native Denying→Closed response; closed flag alone is insufficient')

    def allowed(self, label):
        opened = self.activate('Open'); self.save(label, opened)
        self.activate('Closed')
        return True

    def matrix(self, engineering=False, label='matrix'):
        self.cards([]); self.denied(label + '_none')
        self.cards(['SecurityIDCard'])
        sec = self.denied(label + '_Security') if engineering else self.allowed(label + '_Security')
        self.cards(['EngineeringIDCard'])
        eng = self.allowed(label + '_Engineering') if engineering else self.denied(label + '_Engineering')
        result = {'Security': sec, 'Engineering': eng}; self.save(label, result); return result

    def verb(self, text):
        self.command(f'invokeverb {self.actor} {self.nets[self.prototype]} "{text}"')

    def walk_east(self):
        self.client.call('input', kind='key', key='D', action='down', holdMs=1200)
        time.sleep(.85)
        self.client.call('input', kind='key', key='D', action='up')
        time.sleep(.12)
        return self.position(self.client.call('entity', entity=self.actor))

    def set_access(self, groups):
        self.client.call('vv.write', path=f'/entity/{self.board_uid}/AccessReader/AccessLists', value=json.dumps(groups))
        return wait_for(lambda: self.fields(self.board_uid, 'AccessReader/AccessLists')['AccessReader/AccessLists'],
                        lambda v: access_groups(v) == access_groups(groups), 'Board access write not read back')

    def ui_access(self, engineering):
        self.cards([]); self.add_fixtures(['AccessConfiguratorUniversal']); self.pickup('AccessConfiguratorUniversal')
        self.input('Use', self.nets[self.prototype])
        wait_for(lambda: self.client.call('ui', filter='AccessOverriderWindow'),
                 lambda u: any(c['type'] == 'AccessOverriderWindow' for c in u['controls']), 'Configurator UI did not open')
        targets = [('Инженерный', 'Engineering'), ('Служба безопасности', 'Security')]
        if not engineering: targets.reverse()
        intermediate = [['Security'], ['Engineering']]
        final = [['Engineering']] if engineering else [['Security']]
        for (label, access), expected in zip(targets, (intermediate, final)):
            ui = self.client.call('ui')
            buttons = [c for c in ui['controls'] if c['type'] == 'Button' and c.get('text') == label and not c['disabled']]
            require(len(buttons) == 1, 'Unique enabled access button unavailable: ' + label)
            self.client.call('ui.act', snapshot=ui['snapshot'], id=buttons[0]['id'], action='click')
            updated = wait_for(lambda: self.fields(self.board_uid, 'AccessReader/AccessLists')['AccessReader/AccessLists'],
                               lambda v: access_groups(v) == access_groups(expected), 'Configurator did not update real board')
            self.save('ui_' + access, updated)
        self.client.call('input', kind='key', key='Escape')
        wait_for(lambda: self.client.call('ui', filter='AccessOverriderWindow'),
                 lambda u: not any(c['type'] == 'AccessOverriderWindow' for c in u['controls']), 'Configurator UI did not close')
        self.cards([])  # Drop the universal editor before any permission assertion.

    def execute(self):
        s = self.scenario
        if s == 'open-close':
            self.cards(['SecurityIDCard']); self.save('opened', self.activate('Open')); self.save('closed', self.activate('Closed'))
        elif s == 'access-matrix':
            require(self.matrix() == {'Security': True, 'Engineering': False}, 'Stock access matrix differs')
        elif s in ('bolts-closed', 'bolts-open'):
            self.cards(['SecurityIDCard'])
            if s == 'bolts-open': self.activate('Open')
            self.verb('Заболтировать')
            wait_for(lambda: self.read('DoorBolt/BoltsDown'), lambda r: r['DoorBolt/BoltsDown'] is True, 'Native bolt verb did not deploy bolts')
            if s == 'bolts-closed':
                self.input('ActivateItemInWorld', self.nets[self.prototype]); time.sleep(.7); self.wait_frame('Closed')
                blocked = self.save('bolted_blocked_walk', self.walk_east()); require(blocked['worldX'] < 3.7, 'Bolted closed door allowed passage')
                self.move_actor(2.5)
            else:
                self.input('ActivateItemInWorld', self.nets[self.prototype]); time.sleep(.8); self.save('bolted_open', self.wait_frame('Open'))
            self.verb('Разболтировать')
            wait_for(lambda: self.read('DoorBolt/BoltsDown'), lambda r: r['DoorBolt/BoltsDown'] is False, 'Native unbolt did not raise bolts')
            if s == 'bolts-closed':
                self.activate('Open'); crossed = self.save('unbolted_passage', self.walk_east()); require(crossed['worldX'] > 5.2, 'Open unbolted doorway did not allow passage'); self.move_actor(2.5)
            self.activate('Closed')
        elif s == 'emergency':
            self.cards([]); self.denied('initial_no_card'); self.verb('Включить аварийный доступ')
            wait_for(lambda: self.read('Airlock/EmergencyAccess'), lambda r: r['Airlock/EmergencyAccess'] is True, 'Emergency verb did not enable')
            self.allowed('emergency_no_card'); self.verb('Выключить аварийный доступ')
            wait_for(lambda: self.read('Airlock/EmergencyAccess'), lambda r: r['Airlock/EmergencyAccess'] is False, 'Emergency verb did not disable')
            self.denied('restored_no_card')
        elif s in ('vv-access', 'ui-access'):
            before = self.matrix(label='before')
            self.ui_access(True) if s == 'ui-access' else self.set_access([['Engineering']])
            after = self.matrix(engineering=True, label='after'); validate_access_reversal(before, after)
            self.ui_access(False) if s == 'ui-access' else self.set_access([['Security']])
            require(self.matrix(label='restored') == before, 'Original permission matrix did not restore')
        elif s == 'access-groups':
            self.set_access([['Security'], ['Engineering']]); self.cards(['SecurityIDCard']); self.allowed('OR_security')
            self.cards(['EngineeringIDCard']); self.allowed('OR_engineering'); self.cards([]); self.denied('OR_no_card')
            self.set_access([['Security', 'Engineering']]); self.cards(['SecurityIDCard']); self.denied('AND_security')
            self.cards(['EngineeringIDCard']); self.denied('AND_engineering'); self.cards(['SecurityIDCard','EngineeringIDCard']); self.allowed('AND_both_hands')
            self.set_access([['Security']]); self.cards(['SecurityIDCard']); self.allowed('restored_security')
        elif s == 'reader-disable':
            self.cards([]); self.denied('enabled_no_card'); path=f'/entity/{self.board_uid}/AccessReader/Enabled'
            self.client.call('vv.write', path=path, value='false'); require(self.fields(self.board_uid,'AccessReader/Enabled')['AccessReader/Enabled'] is False, 'Reader disable not read back')
            self.allowed('disabled_no_card'); self.client.call('vv.write', path=path, value='true'); require(self.fields(self.board_uid,'AccessReader/Enabled')['AccessReader/Enabled'] is True, 'Reader re-enable not read back')
            self.denied('reenabled_no_card')
        return ['native actor input and state observations', 'Door.State+airtight+collision coherent',
                'normal MobHuman without access bypass', 'only explicit held cards', 'scenario-specific effects verified'], 'door_' + s.replace('-', '_') + '_only'


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--process-id',type=int,required=True)
    parser.add_argument('--scenario',action='append',choices=CASES); parser.add_argument('--output',type=Path,default=ROOT/'bin/GmKnowledge/door-access-trials.jsonl')
    parser.add_argument('--fixture',type=Path,default=ROOT/'bin/GmTest/12415/door-fixture.json'); args=parser.parse_args()
    fixture=json.loads(args.fixture.read_text(encoding='utf-8-sig'))
    with Journal(args.output) as journal:
        client=JournaledClient(args.process_id,journal); status=client.observe_session(); require_test_context(status,client.session)
        require(client.session==fixture['session'], 'Stale fixture session')
        cases={f'door-{s}:AirlockSecurityLocked':s for s in args.scenario or CASES}
        for case in pending_door_cases(journal.previous,list(cases),client.session):
            scenario=cases[case]; client.case=case; journal.write('case_started',case=case,id='AirlockSecurityLocked',scenario='door-'+scenario,session=client.session)
            trial=DoorTrial(client,scenario,fixture)
            try:
                trial.setup(); checks,scope=trial.execute(); trial.cleanup()
                journal.write('result',case=case,id=trial.prototype,scenario='door-'+scenario,status='passed',verification='in_game',checks=checks,
                              gameplayMechanics=scope,evidence=trial.evidence,session=client.session,cleanupVerified=True)
                print(json.dumps({'case':case,'status':'passed'}),flush=True)
            except Exception as exc:
                journal.write('stopped',case=case,id=trial.prototype,scenario='door-'+scenario,status='unknown',error=str(exc),owned=trial.owned,
                              netEntities=trial.nets,originalActor=trial.original_actor,evidence=trial.evidence,cleanupVerified=False)
                print(json.dumps({'case':case,'status':'unknown','error':str(exc)}),file=sys.stderr); return 2
    return 0


if __name__=='__main__':
    sys.exit(main())
