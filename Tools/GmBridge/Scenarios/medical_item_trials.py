"""Medical item trials through native GM input on stock 127.0.0.1:12415.

Only a prepared, breathable isolated test room is supported. Syringe cases use
stock bottled Water, an empty Beaker and a disposable controlled MobHuman.
VV dose configuration is preparation; transfer and mode changes use normal input.
Each mutation is sent once. Failure retains fixtures and requires reconciliation
in the JSONL journal before that case can run again; see item_behavior_trials.
Passing results are written only after observed effects and verified cleanup.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

from catalog_preflight import spawn_batch, require_test_context
from item_behavior_trials import (Journal, JournaledClient, Trial, pending_cases,
                                  require, wait_for)
from repair_room import RepairError


ROOT = Path(__file__).resolve().parents[3]
FAMILIES = {'syringe-transfer': 'Syringe', 'syringe-autofill': 'Syringe',
            'topical-burn': 'Ointment', 'topical-blunt': 'Brutepack'}
EPSILON = .002


def number(value, label):
    require(isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value), 'Unavailable/nonfinite medical field: ' + label)
    return float(value)


def assert_transfer(source_before, target_before, source_after, target_after, dose):
    """Volume alone cannot prove that the expected reagent was transferred."""
    dose = number(dose, 'dose')
    require(dose > 0, 'Transfer dose must be positive')
    snapshots = (source_before, target_before, source_after, target_after)
    for snapshot in snapshots:
        volume = number(snapshot['volume'], 'volume')
        amounts = [number(v, 'reagent quantity') for v in snapshot['contents'].values()]
        require(volume >= 0 and all(v >= 0 for v in amounts)
                and abs(sum(amounts) - volume) <= EPSILON,
                'Solution volume does not equal its reagent quantities')
    require(abs(source_before['volume'] - source_after['volume'] - dose) <= EPSILON
            and abs(target_after['volume'] - target_before['volume'] - dose) <= EPSILON,
            'Source/target volume changes do not equal the intended dose')
    reagents = set().union(*(s['contents'] for s in snapshots))
    for reagent in reagents:
        lost = source_before['contents'].get(reagent, 0) - source_after['contents'].get(reagent, 0)
        gained = target_after['contents'].get(reagent, 0) - target_before['contents'].get(reagent, 0)
        require(lost >= -EPSILON and abs(lost - gained) <= EPSILON,
                'Reagent transfer is not conserved: ' + reagent)


def assert_healing(before, after):
    for state in (before, after):
        for field in ('damage', 'woundSeverity', 'stack'):
            require(number(state[field], field) >= 0, 'Negative medical result: ' + field)
    require(before['damage'] > EPSILON and before['woundSeverity'] > EPSILON,
            'Fixture must have real damage and a real wound before treatment')
    require(after['damage'] < before['damage'] - EPSILON
            and after['woundSeverity'] < before['woundSeverity'] - EPSILON,
            'Medicine consumption alone does not prove wound healing')
    require(before['stack'] - after['stack'] == 1,
            'Expected exactly one consumed topical item')


class MedicalTrial(Trial):
    def add_fixtures(self, prototypes):
        owned = spawn_batch(self.client, prototypes)
        # Persist ownership before any later read can fail.
        self.owned.update(owned)
        self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                  netEntities=self.nets, originalActor=self.original_actor)
        for prototype, uid in owned.items():
            fields = self.fields(uid, 'MetaData/NetEntity', 'MetaData/EntityPrototype/ID')
            net = str(fields['MetaData/NetEntity'])
            require(net.isdecimal() and fields['MetaData/EntityPrototype/ID'] == prototype,
                    'Medical fixture identity mismatch: ' + prototype)
            self.nets[prototype] = net
            wait_for(lambda: self.client.call('entities', filter=prototype, limit=2000),
                     lambda rows: any(str(r['entity']) == net for r in rows['items']),
                     'Medical fixture was not transmitted; never respawn automatically')
        self.client.journal.write('owned', case=self.client.case, entities=self.owned,
                                  netEntities=self.nets, originalActor=self.original_actor)

    def solution_uid(self, prototype, solution_name):
        container_uid = self.owned[prototype]
        field = 'solution@' + solution_name
        snapshot = self.client.call('entity', entity=self.nets[prototype])
        children = snapshot['containers'].get(field, [])
        require(len(children) == 1, 'Expected one transmitted solution in ' + field)
        uid = self.client.server_uid(children[0])
        require(uid.isdecimal() and int(uid) > 0, 'Solution entity was not resolved: ' + solution_name)
        actual = self.fields(uid, 'Solution/Solution/Name')['Solution/Solution/Name']
        require(actual == solution_name, 'Solution entity name differs from its container')
        self.save('solution_identity_' + prototype, {'serverUid': uid, 'name': actual,
                                                    'containerUid': container_uid, 'containerField': field})
        return uid

    def solution(self, uid):
        base = 'Solution/Solution/'
        state = self.fields(uid, base + 'Volume', base + 'MaxVolume', base + 'Contents')
        rows = state[base + 'Contents']
        require(isinstance(rows, list) and len(rows) <= 32,
                'Native solution Contents is not a bounded serialized list')
        contents = {}
        for row in rows:
            require(isinstance(row, dict), 'Native solution reagent is not a serialized mapping')
            reagent = row.get('ReagentId')
            amount = number(row.get('Quantity'), 'reagent quantity')
            require(isinstance(reagent, str) and reagent, 'Reagent identity is unavailable')
            contents[reagent] = contents.get(reagent, 0) + amount
        result = {'serverUid': uid, 'volume': number(state[base + 'Volume'], 'volume'),
                  'maxVolume': number(state[base + 'MaxVolume'], 'maxVolume'), 'contents': contents}
        require(abs(sum(contents.values()) - result['volume']) <= EPSILON,
                'Solution readback has inconsistent Volume and Contents')
        return result

    def syringe(self):
        self.add_fixtures(['DrinkWaterBottleFull', 'Beaker'])
        fields = self.save('injector_contract', self.read('Injector/ActiveModeProtoId',
                         'Injector/CurrentTransferAmount', 'Injector/IgnoreClosed', 'Injector/SolutionName'))
        require(fields['Injector/ActiveModeProtoId'] == 'SyringeDrawMode'
                and fields['Injector/IgnoreClosed'] is True
                and fields['Injector/SolutionName'] == 'injector',
                'Syringe must start in draw mode and ignore the bottle closure')
        syringe = self.solution_uid('Syringe', 'injector')
        bottle = self.solution_uid('DrinkWaterBottleFull', 'drink')
        beaker = self.solution_uid('Beaker', 'beaker')
        dose = 5 if self.family == 'syringe-transfer' else 15
        self.client.call('vv.write', path=f'/entity/{self.owned[self.prototype]}/Injector/CurrentTransferAmount',
                         value=str(dose))
        require(self.read('Injector/CurrentTransferAmount')['Injector/CurrentTransferAmount'] == dose,
                'Prepared syringe dose did not read back')
        before = self.save('solutions_before', {'bottle': self.solution(bottle),
                          'syringe': self.solution(syringe), 'beaker': self.solution(beaker)})
        require(before['bottle']['contents'] == {'Water': 30.0}
                and before['syringe']['volume'] == before['beaker']['volume'] == 0
                and before['syringe']['maxVolume'] == 15,
                'Expected stock pure Water and empty syringe/beaker fixtures')
        self.pickup()
        self.input('Use', self.nets['DrinkWaterBottleFull'])
        drawn = wait_for(lambda: {'bottle': self.solution(bottle), 'syringe': self.solution(syringe)},
                         lambda s: abs(s['syringe']['volume'] - dose) <= EPSILON,
                         'Native draw did not transfer the dose; do not repeat', timeout=8)
        assert_transfer(before['bottle'], before['syringe'], drawn['bottle'], drawn['syringe'], dose)
        self.save('solutions_after_draw', drawn)
        if dose < 15:
            require(self.read('Injector/ActiveModeProtoId')['Injector/ActiveModeProtoId'] == 'SyringeDrawMode',
                    'Partial draw must retain draw mode')
            self.wait_use_delay(time.monotonic(), 'cooldown_before_mode_switch')
            self.input('ActivateItemInHand')
        mode = wait_for(lambda: self.read('Injector/ActiveModeProtoId'),
                        lambda s: s['Injector/ActiveModeProtoId'] == 'SyringeInjectMode',
                        'Native/automatic switch to inject mode was not observed; do not repeat')
        self.save('inject_mode', {'fields': mode, 'route': 'native_in_hand' if dose < 15 else 'automatic_when_full'})
        self.wait_use_delay(time.monotonic(), 'cooldown_before_inject')
        self.input('Use', self.nets['Beaker'])
        after = wait_for(lambda: {'syringe': self.solution(syringe), 'beaker': self.solution(beaker)},
                         lambda s: s['syringe']['volume'] == 0 and abs(s['beaker']['volume'] - dose) <= EPSILON,
                         'Native injection did not transfer the dose; do not repeat', timeout=8)
        assert_transfer(drawn['syringe'], before['beaker'], after['syringe'], after['beaker'], dose)
        self.save('solutions_after_inject', after)
        reset = wait_for(lambda: self.read('Injector/ActiveModeProtoId'),
                         lambda s: s['Injector/ActiveModeProtoId'] == 'SyringeDrawMode',
                         'Empty syringe did not automatically return to draw mode')
        self.save('empty_syringe_mode', reset)
        return (['native pickup', 'bottle IgnoreClosed readback', 'native Water draw',
                 'source and destination Volume + reagent conservation',
                 'native in-hand mode switch' if dose < 15 else 'automatic inject mode when full',
                 'native beaker injection', 'automatic draw mode when empty'],
                'syringe_container_draw_and_inject_only')

    def wound_state(self, uid, damage_type):
        fields = self.fields(uid, f'Damageable/Damage/DamageDict[{damage_type}]',
                             'Woundable/WoundableIntegrity')
        part = self.client.call('entity', entity=self.part_net)
        ids = part['containers'].get('Wounds')
        require(isinstance(ids, list) and len(ids) <= 16,
                'Transmitted Wounds container unavailable/outside bounded trial')
        wounds = []
        for value in ids:
            wound_uid = self.client.server_uid(value)
            data = self.fields(wound_uid, 'Wound/HoldingWoundable', 'Wound/DamageType',
                               'Wound/WoundSeverityPoint', 'Wound/IsScar', 'Wound/CanBeHealed')
            require(str(data['Wound/HoldingWoundable']) in (uid, self.part_net),
                    'Wound belongs to a different body part')
            wounds.append({'serverUid': wound_uid, **data})
        severity = sum(number(w['Wound/WoundSeverityPoint'], 'wound severity') for w in wounds
                       if w['Wound/DamageType'] == damage_type and w['Wound/IsScar'] is False)
        return {'damage': number(fields[f'Damageable/Damage/DamageDict[{damage_type}]'], damage_type),
                'woundSeverity': severity, 'wounds': wounds,
                'integrity': fields['Woundable/WoundableIntegrity'],
                'stack': self.read('Stack/Count')['Stack/Count']}

    def disable_fixture_regeneration(self, chest_uid):
        """Suspend both independent passive healers on owned fixture entities."""
        # MobHuman inherits PassiveDamage's -0.07 Heat/Brute each second. It
        # bypasses Woundable.HealAbility, so stopping the wound job alone leaves
        # a real confound. Empty AllowedStates makes its state loop do no work;
        # null would enter the unconditional-damage branch and still regenerate.
        paths = [f'/entity/{self.actor_uid}/PassiveDamage/AllowedStates',
                 f'/entity/{chest_uid}/Woundable/HealAbility']
        before = self.client.read_many(paths)
        self.client.call('vv.writeMany', items=[{'path': paths[0], 'value': '[]'},
                                                {'path': paths[1], 'value': '0'}])
        after = self.client.read_many(paths)
        require(after[paths[0]] == [] and after[paths[1]] == 0,
                'Fixture PassiveDamage and wound regeneration suspension did not read back')
        self.save('passive_healing_suspended', {'before': before, 'after': after,
                  'scope': 'owned mannequin PassiveDamage; owned chest wound HealAbility',
                  'reason': 'independent passive healers must not confound topical treatment'})

    def topical(self):
        # A five-point chest wound is below the medicine's one-use healing budget.
        # This tests an ordinary light wound, not fractures, surgery or all traumas.
        damage_type = 'Heat' if self.family == 'topical-burn' else 'Blunt'
        roots = self.client.call('entity', entity=self.actor)['containers'].get('body_root_part', [])
        require(len(roots) == 1, 'Owned human must contain one transmitted root body part')
        self.part_net = str(roots[0])
        root = self.client.server_uid(self.part_net)
        identity = self.fields(root, 'MetaData/NetEntity', 'BodyPart/PartType', 'BodyPart/Body')
        require(str(identity['BodyPart/Body']) in (self.actor_uid, self.actor)
                and identity['BodyPart/PartType'] == 'Chest'
                and str(identity['MetaData/NetEntity']) == self.part_net,
                'Expected a chest attached to the owned MobHuman')
        self.save('treatment_part', {'serverUid': root, **identity})
        self.input('TargetChest')
        self.save('target_chest', wait_for(lambda: self.fields(self.actor_uid, 'Targeting/Target'),
                                         lambda s: s['Targeting/Target'] == 'Chest',
                                         'Native targeting did not select chest'))
        contract = self.save('topical_contract', self.read(f'Healing/Damage/DamageDict[{damage_type}]',
                                                         'Healing/Delay', 'Stack/Count'))
        require(number(contract[f'Healing/Damage/DamageDict[{damage_type}]'], 'healing amount') <= -5
                and number(contract['Healing/Delay'], 'healing delay') > 0
                and contract['Stack/Count'] >= 2,
                'Topical lacks the ordinary one-dose treatment contract')
        self.disable_fixture_regeneration(root)
        pristine = self.save('topical_pristine', self.wound_state(root, damage_type))
        require(pristine['damage'] == pristine['woundSeverity'] == 0,
                'Fresh fixture already has damage/wounds of the tested type')
        self.command(f'damage {damage_type} 5 true {identity["MetaData/NetEntity"]}')
        damaged = wait_for(lambda: self.wound_state(root, damage_type),
                           lambda s: s['damage'] >= 4.9 and s['woundSeverity'] >= 4.9,
                           'Preparation did not create real damage and a wound; do not repeat damage', timeout=8)
        self.save('topical_damaged', damaged)
        self.pickup()
        before = self.save('topical_before_use', self.wound_state(root, damage_type))
        require(abs(before['damage'] - damaged['damage']) <= EPSILON
                and abs(before['woundSeverity'] - damaged['woundSeverity']) <= EPSILON,
                'Damage/wound changed before native treatment')
        self.input('ActivateItemInHand')
        after = wait_for(lambda: self.wound_state(root, damage_type),
                         lambda s: s['stack'] < before['stack']
                         and s['damage'] < before['damage'] - EPSILON
                         and s['woundSeverity'] < before['woundSeverity'] - EPSILON,
                         'Native topical DoAfter did not reduce wound+damage and consume an item; do not repeat',
                         timeout=15)
        assert_healing(before, after)
        self.save('topical_after_use', after)
        require(after['damage'] <= EPSILON and after['woundSeverity'] <= EPSILON,
                'Five-point fixture wound did not fully heal in one application')
        # Let automatic repeat logic run once; no second input is sent.
        time.sleep(min(5, max(1, contract['Healing/Delay'] * 2 + .1)))
        settled = self.save('topical_settled', self.wound_state(root, damage_type))
        require(settled['stack'] == after['stack']
                and settled['damage'] <= EPSILON and settled['woundSeverity'] <= EPSILON,
                'Native topical continued consuming items or wound/damage returned')
        return (['owned attached chest identity', 'native TargetChest', 'normal damage command fixture',
                 'real wound severity and damage before use', 'passive healing disabled on fixture',
                 'native in-hand treatment DoAfter', 'chest damage and wound severity reached zero',
                 'exactly one item consumed', 'no extra consumption after completed treatment'],
                f'topical_light_chest_{damage_type.lower()}_wound_only')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'bin/GmKnowledge/medical-item-trials.jsonl')
    parser.add_argument('--family', action='append', choices=list(FAMILIES))
    args = parser.parse_args(argv)
    families = list(dict.fromkeys(args.family or FAMILIES))
    cases = {f'{family}:{FAMILIES[family]}': family for family in families}
    with Journal(args.output) as journal:
        remaining = pending_cases(journal.previous, list(cases))
        if not remaining:
            print(json.dumps({'remaining': 0}))
            return 0
        client = JournaledClient(args.process_id, journal)
        status = client.observe_session()
        require_test_context(status, client.session)
        unresolved = {}
        for row in journal.previous:
            if row.get('event') == 'owned':
                unresolved[row.get('case')] = row
            if row.get('event') in ('result', 'reconciled'):
                unresolved.pop(row.get('case'), None)
        require(not any(str(status.get('actor')) == str(row.get('netEntities', {}).get('MobHuman'))
                        for row in unresolved.values()),
                'Current actor is an unresolved fixture; restore it before another case')
        journal.write('run', session=client.session, processId=args.process_id,
                      server=status['server'], selected=remaining, scope='medical_item_native_input')
        for case in remaining:
            family, prototype = cases[case], FAMILIES[cases[case]]
            client.case = case
            start = len(client.receipts)
            journal.write('case_started', case=case, id=prototype, scenario=family, session=client.session)
            trial = MedicalTrial(client, family, prototype, {})
            try:
                trial.setup()
                checks, scope = trial.syringe() if family.startswith('syringe-') else trial.topical()
                trial.cleanup()
                result = journal.write('result', case=case, id=prototype, scenario=family,
                                       status='passed', verification='in_game', checks=checks,
                                       gameplayMechanics=scope, evidence=trial.evidence,
                                       receipts=client.receipts[start:], session=client.session,
                                       cleanupVerified=True)
                print(json.dumps({k: result[k] for k in ('case', 'status', 'gameplayMechanics')},
                                 ensure_ascii=False), flush=True)
            except Exception as exc:
                journal.write('stopped', case=case, id=prototype, scenario=family, status='unknown',
                              error=str(exc), owned=trial.owned, netEntities=trial.nets,
                              originalActor=trial.original_actor, evidence=trial.evidence,
                              receipts=client.receipts[start:], cleanupVerified=False)
                print(json.dumps({'case': case, 'status': 'unknown', 'error': str(exc),
                                  'journal': str(args.output), 'action': 'Inspect receipts and fixtures; no automatic retry or cleanup'},
                                 ensure_ascii=False), file=sys.stderr)
                return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
