"""Read-only, bounded item lookup. No game connection or command execution."""
import argparse
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / 'bin/GmKnowledge'
IMPORTANT = ['TimerTrigger', 'TriggerOnUse', 'TriggerOnActivate', 'TriggerOnSpawn',
             'Explosive', 'ExplodeOnTrigger', 'DeleteOnTrigger', 'UseDelay', 'ItemToggle', 'HandheldLight',
             'Battery', 'PowerCell', 'PowerCellSlot', 'Storage', 'EntityStorage', 'Gun',
             'GasTank', 'AirTank', 'SolutionContainerManager', 'Injector', 'Healing',
             'MedicalPatch', 'ItemSlots', 'ContainerContainer', 'Item']
FIELDS = {
    'TimerTrigger': ['delay', 'keysIn', 'keyOut', 'delayOptions', 'nextTrigger'],
    'TriggerOnUse': ['keyOut'], 'TriggerOnActivate': ['keyOut', 'requireComplex'],
    'TriggerOnSpawn': ['keyOut'], 'Explosive': ['explosionType', 'maxIntensity', 'totalIntensity', 'intensitySlope'],
    'ExplodeOnTrigger': ['keysIn'], 'DeleteOnTrigger': ['keysIn'],
    'UseDelay': ['delay', 'delays'],
    'ItemToggle': ['onUse', 'onActivate', 'activated', 'verbToggleOn', 'verbToggleOff'],
    'HandheldLight': ['toggleOnInteract', 'wattage', 'turnOnBehaviourID', 'turnOffBehaviourID'],
    'Battery': ['maxCharge', 'startingCharge'], 'PowerCell': ['chargeLevel'],
    'PowerCellSlot': ['cellSlotId', 'fitsInCharger', 'examineContent'],
    'Storage': ['grid', 'maxItemSize', 'openOnActivate', 'clickInsert', 'quickInsert'],
    'EntityStorage': ['capacity', 'open', 'isCollidableWhenOpen'],
    'Gun': ['fireRate', 'selectedMode', 'availableModes', 'useKey', 'shotsPerBurst'],
    'GasTank': ['air', 'outputPressure', 'volume'], 'AirTank': ['air', 'outputPressure', 'volume'],
    'SolutionContainerManager': ['solutions'], 'Injector': ['solutionName', 'injectableSolution', 'activeModeProtoId'],
    'Healing': ['damage', 'bloodlossModifier', 'healingBeginSound', 'delay'],
    'MedicalPatch': ['solution', 'transferAmount', 'delay'],
    'Clothing': ['slots', 'quickEquip'], 'Welder': ['fuelSolution', 'fuelConsumption'],
    'Tool': ['qualities', 'useSound', 'speedModifier'], 'MultipleTool': ['currentEntry', 'entries'],
    'Item': ['size', 'shape'], 'ItemSlots': ['slots'],
}


def read_json(path):
    return Path(path).read_text(encoding='utf-8-sig')


def normalized(value):
    return str(value or '').casefold().replace('ё', 'е')


def compact(value, depth=0):
    """Bound nested configuration while making every omission visible."""
    if isinstance(value, str):
        return value if len(value) <= 320 else value[:320] + '… [truncated]'
    if isinstance(value, (list, dict)) and depth >= 3:
        return {'$summary': type(value).__name__, '$count': len(value)}
    if isinstance(value, list):
        result = [compact(entry, depth + 1) for entry in value[:4]]
        if len(value) > 4:
            result.append({'$omitted': len(value) - 4})
        return result
    if isinstance(value, dict):
        result = {key: compact(entry, depth + 1) for key, entry in list(value.items())[:8]}
        if len(value) > 8:
            result['$omittedFields'] = len(value) - 8
        return result
    return value


def read_records(path, wanted):
    """Ignore partial JSONL lines while another process appends live evidence."""
    records, invalid = {}, 0
    if not path or not Path(path).exists():
        return records, invalid
    with Path(path).open(encoding='utf-8-sig') as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                invalid += 1
                continue
            proto_id = row.get('id', row.get('prototypeId')) if isinstance(row, dict) else None
            if proto_id in wanted and ('status' in row or 'gameplayMechanics' in row):
                records.setdefault(proto_id, []).append((row, f'{path}:{line_number}'))
    return records, invalid


def family_matches(family, components):
    match = family.get('match', {})
    return (bool(match.get('all') or match.get('any') or match.get('requires'))
            and set(match.get('all', [])).issubset(components)
            and set(match.get('requires', [])).issubset(components)
            and (not match.get('any') or bool(set(match['any']) & components)))


def brief_native(native, item):
    result = []
    for entry in native[:4]:
        action = next((str(entry[key]) for key in ['route', 'input', 'command', 'ui'] if key in entry), '')
        if len(action) > 64:
            action = action[:64] + '… [details: --full]'
        if 'steps' in entry:
            text = ' '.join(entry['steps'])
            inputs = list(dict.fromkeys(re.findall(r'\b(?:ActivateItemInHand|ActivateItemInWorld|UseSecondary|Use|Drop|OpenBackpack|OpenBelt)\b', text)))
            if inputs:
                action += ' [' + ' → '.join(inputs) + ']'
            action += ' [steps: --full]'
        condition = str(entry.get('condition', ''))
        route = {'action': action, 'conditional': bool(condition or entry.get('steps'))}
        if condition:
            route['condition'] = condition[:180] + ('…' if len(condition) > 180 else '')
        route['mandatoryDetailsBeforeExecution'] = bool(entry.get('steps') or len(condition) > 180)
        if entry.get('route') == 'activate_on_floor':
            route['requiresPreparation'] = True
            route['preparation'] = 'Добавить TriggerOnActivate; согласовать KeyOut/TimerTrigger.KeysIn; проверить RequireComplex и неактивный таймер.'
        if 'Clothing.QuickEquip=true' in condition and item.get('componentData', {}).get('Clothing', {}).get('quickEquip') is False:
            route['notApplicableInSource'] = True
            route['condition'] += '; source QuickEquip=false ⇒ неприменим'
        result.append(route)
    return result


def source_details(item, family_catalog, full=False):
    components = set(item.get('effectiveComponents', []))
    matched = [family for family in family_catalog if family_matches(family, components)]
    action_priority = ['trigger.timer', 'weapon.gun', 'weapon.ammunition', 'chemistry.injector',
                       'medical.healing', 'tool.multiple', 'tool.welder', 'light.handheld',
                       'storage.grid', 'atmos.gas_tank', 'power.cell', 'instrument.midi',
                       'access.id', 'item.toggle', 'storage.entity', 'inventory.clothing']
    matched.sort(key=lambda family: (action_priority.index(family['id']) if family['id'] in action_priority else len(action_priority),
                                     -(len(family.get('match', {}).get('all', []))
                                      + len(family.get('match', {}).get('requires', []))), family['id']))
    relevant = set(FIELDS) & components
    names = sorted(relevant, key=lambda name: (IMPORTANT.index(name) if name in IMPORTANT else len(IMPORTANT), name))
    fields = {}
    omitted_fields = 0
    for name in names[:12]:
        values = {key: value for key, value in item.get('componentData', {}).get(name, {}).items() if key != 'type'}
        selected = {key: values[key] for key in FIELDS[name] if key in values}
        omitted_fields += len(values) - len(selected)
        fields[name] = compact(selected)
    if full:
        fields = item.get('componentData', {})
    routes = []
    for family in matched if full else matched[:3]:
        routes.append({'family': family['id'], 'level': 'source_only_family',
                       'catalogVerification': family.get('verification', 'unknown'),
                       'native': family.get('native', []) if full else brief_native(family.get('native', []), item),
                       'detailsOmitted': not full,
                       'routesOmitted': 0 if full else max(0, len(family.get('native', [])) - 4)})
        if full:
            routes[-1].update({key: family.get(key, []) for key in ('before', 'after', 'fixtures', 'contraindications', 'sources')})
    return {'level': 'source_only_composition', 'componentData': fields,
            'componentsOmitted': 0 if full else len(components) - len(fields),
            'fieldsOmitted': 0 if full else omitted_fields,
            'nativeActivation': routes, 'matchedFamiliesOmitted': 0 if full else max(0, len(matched) - 3),
            'runtimeFieldsVerified': False}


def evidence_details(proto_id, preflight, behaviors, full=False):
    core = preflight.get(proto_id, [])
    row, record = core[-1] if core else ({}, None)
    checks = row.get('checks', [])
    gm = {'status': row.get('status', 'not_recorded'),
          'checks': checks if isinstance(checks, list) and len(checks) <= 12 else compact(checks),
          'record': record, 'scope': 'gm_operations_only'}
    if row.get('reason'):
        gm['reason'] = compact(row['reason'])
    trials_by_scenario = {}
    for trial, location in behaviors.get(proto_id, []):
        scenario = trial.get('scenario', trial.get('scenarioId', trial.get('action', 'unspecified')))
        trial_view = {key: value if full else compact(value) for key, value in trial.items()
                      if key in {'status', 'gameplayMechanics', 'scenario', 'scenarioId', 'action', 'checks', 'evidence', 'reason', 'session', 'sourceRevision'}}
        if 'evidence' in trial and not full:
            trial_view.pop('evidence', None)
            trial_view['evidenceOmitted'] = True
        trials_by_scenario[str(scenario)] = trial_view | {'record': location, 'scope': 'exact_item_and_scenario_only'}
    trials = list(trials_by_scenario.values())
    return {'gmOperations': gm,
            'gameplayMechanics': {'preflightStatus': row.get('gameplayMechanics', 'not_tested'),
                                 'trials': trials[-3:], 'scenariosOmitted': max(0, len(trials) - 3),
                                 'scope': 'exact_item_and_scenario_only'}}


def query_items(query, inventory, family_document, evidence_path=None, behaviors_path=None,
                runtime_document=None, limit=3, full=False):
    terms = re.findall(r'\w+', normalized(query))
    if not terms:
        return {'query': query, 'matched': 0, 'limit': limit, 'results': []}
    ranked = []
    for item in inventory.get('items', []):
        proto_id = normalized(item['id'])
        exact = proto_id == normalized(query).strip()
        name = normalized(item.get('name'))
        haystack = ' '.join([proto_id, name, normalized(item.get('suffix')), normalized(item.get('declaredName'))])
        if exact or all(term in haystack for term in terms):
            ranked.append(((0 if exact else 1, 0 if normalized(query) in name else 1, proto_id), item))
    ranked.sort(key=lambda pair: pair[0])
    selected = [item for _, item in ranked[:max(1, min(limit, 20))]]
    wanted = {item['id'] for item in selected}
    preflight, bad_core = read_records(evidence_path, wanted)
    behaviors, bad_behavior = read_records(behaviors_path, wanted)
    runtime_ids = set(runtime_document.get('ids', runtime_document.get('entityIds', []))) if runtime_document is not None else None
    results = []
    for item in selected:
        available = item['id'] in runtime_ids if runtime_ids is not None else item.get('runtimeAvailable')
        results.append({'id': item['id'], 'name': item.get('name', ''), 'suffix': item.get('suffix'),
                        'source': item.get('source'), 'runtime_available': available,
                        'runtimeAvailabilitySource': 'runtime_snapshot' if runtime_ids is not None else 'inventory_snapshot',
                        'sourceOnly': source_details(item, family_document.get('families', []), full),
                        'evidence': evidence_details(item['id'], preflight, behaviors, full)})
    return {'query': query, 'matched': len(ranked), 'limit': max(1, min(limit, 20)), 'results': results,
            'ignoredMalformedEvidenceLines': bad_core, 'ignoredMalformedBehaviorLines': bad_behavior}


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query', nargs='+', help='Exact prototype ID or Russian/ID search words')
    parser.add_argument('--limit', type=int, default=3, choices=range(1, 21), metavar='1..20')
    parser.add_argument('--database', '--inventory', dest='inventory', type=Path, default=DATA / 'items-inventory.json', help='Inventory JSON, not a SQLite database')
    local_families = Path(__file__).with_name('item-action-families.json')
    parser.add_argument('--families', type=Path, default=local_families if local_families.exists() else DATA / 'item-action-families.json')
    parser.add_argument('--evidence', type=Path, default=DATA / 'item-preflight.jsonl')
    parser.add_argument('--behaviors', type=Path, default=DATA / 'item-behavior-trials.jsonl')
    parser.add_argument('--runtime', type=Path, help='Optional newer ID snapshot; overrides cached inventory membership')
    parser.add_argument('--full', action='store_true', help='Detailed component data and native routes for selected items; never dumps the complete inventory or raw YAML')
    args = parser.parse_args()
    try:
        result = query_items(' '.join(args.query), json.loads(read_json(args.inventory)),
                             json.loads(read_json(args.families)), args.evidence, args.behaviors,
                             json.loads(read_json(args.runtime)) if args.runtime else None, args.limit, args.full)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2 if args.full else None,
                     separators=None if args.full else (',', ':')))


if __name__ == '__main__':
    main()
