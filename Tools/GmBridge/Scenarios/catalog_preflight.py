"""Resumable Item spawn/VV/delete checks through the native GM client only.

This proves GM operations, not every gameplay mechanic of an item. Only the
dedicated server 12415 is accepted. Ambiguous mutations are never retried.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import time
import uuid

from repair_room import GmClient, chunks


class DurableClient(GmClient):
    def __init__(self, process_id, journal):
        super().__init__(process_id)
        self.journal = journal

    def _exchange(self, request):
        if request.get('op') in self.MUTATIONS:
            self.journal.write(json.dumps({'event': 'request', 'request': request}) + '\n')
            self.journal.flush()
        return super()._exchange(request)


def require_test_context(status, session):
    if (status.get('server') != '127.0.0.1:12415' or status.get('session') != session
            or not status.get('connected') or not status.get('permitted') or status.get('paused')):
        raise ValueError('Dedicated test server/context required; no mutation was sent')


def server_items(rows, prototypes):
    return [r for r in rows if str(r.get('entity', '')).isdecimal() and r.get('prototype') in prototypes]


def completed_progress(previous):
    last_stop = max((i for i, r in enumerate(previous) if r.get('event') == 'stopped'), default=-1)
    last_resolution = max((i for i, r in enumerate(previous) if r.get('event') == 'reconciled'), default=-1)
    if last_stop > last_resolution:
        raise ValueError('Previous mutation stopped; reconcile saved receipts before retrying')
    completed = {r['id'] for r in previous if r.get('event') == 'result'}
    unresolved = {p for r in previous[last_resolution + 1:]
                  for p in (r.get('entities', {}) if r.get('event') == 'owned'
                            else r.get('prototypes', []) if r.get('event') == 'batch_started' else [])} - completed
    if unresolved:
        raise ValueError(f'Reconcile the previous owned batch before resuming: {sorted(unresolved)}')
    return completed


def parse_spawn_rows(rows, begin, end, prototypes):
    if len(rows) != 2 + 3 * len(prototypes) or rows[0] != begin or rows[-1] != end:
        raise ValueError('Incomplete spawn evidence; reconcile operations, never respawn blindly')
    result = {}
    for i, prototype in enumerate(prototypes):
        name, uid, count = rows[1 + 3*i:4 + 3*i]
        if name != prototype or not re.fullmatch(r'[1-9][0-9]*', uid) or count != '1' or uid in result.values():
            raise ValueError('Ambiguous spawn evidence; reconcile operations before continuing')
        result[prototype] = uid
    return result


def marked_command(client, body, begin, end):
    require_test_context(client.call('status'), client.session)
    receipt = client.call('console', command=f's "{begin}" ??; {body}; s "{end}"', remote=True)
    cursor, rows, started = receipt['after'], [], False
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        delta = client.call('wait', after=cursor, timeoutMs=100)
        if delta.get('resyncRequired'):
            raise ValueError('Journal truncated; mutation outcome requires reconciliation')
        for event in delta.get('events', []):
            if event['kind'] == 'context':
                raise ValueError('Context changed during native command')
            if event['kind'] != 'console' or event['data'].get('local'):
                continue
            line = event['data'].get('text', '')
            if line == begin:
                if started:
                    raise ValueError('Duplicate start marker')
                started = True
            if started:
                rows.append(line)
            if started and line == end:
                require_test_context(client.call('status'), client.session)
                return rows
        cursor = delta['cursor']
    raise ValueError('Native command output incomplete; do not resend mutation')


def spawn_batch(client, prototypes):
    if not prototypes or len(prototypes) != len(set(prototypes)) or any(
            not re.fullmatch(r'[A-Za-z0-9_]+', p) for p in prototypes):
        raise ValueError('Invalid/duplicate prototype ID')
    token = uuid.uuid4().hex
    begin, end = 'GM_BEGIN_' + token, 'GM_END_' + token
    body = '; '.join(f's "{p}" ??; self spawn:on {p} do "i $ID" count ??' for p in prototypes)
    return parse_spawn_rows(marked_command(client, body, begin, end), begin, end, prototypes)


def delete_owned(client, owned):
    if not owned or any(not re.fullmatch(r'[1-9][0-9]*', uid) for uid in owned.values()):
        raise ValueError('Deletion requires explicit owned server UIDs')
    token = uuid.uuid4().hex
    marked_command(client, '; '.join(f'ent {uid} delete' for uid in owned.values()),
                   'GM_DELETE_' + token, 'GM_DELETED_' + token)
    paths = [f'/entity/{uid}/MetaData/NetEntity' for uid in owned.values()]
    remaining = client.read_many(paths)
    if any(remaining[p] is not None for p in paths):
        raise ValueError('Owned fixture deletion did not read back')


def check_batch(client, prototypes, journal):
    start = time.monotonic()
    journal.write(json.dumps({'event': 'batch_started', 'prototypes': prototypes, 'session': client.session}) + '\n')
    journal.flush()
    owned = spawn_batch(client, prototypes)
    journal.write(json.dumps({'event': 'owned', 'session': client.session, 'entities': owned}) + '\n')
    journal.flush()
    fields = ('MetaData/NetEntity', 'MetaData/EntityPrototype/ID', 'Item/Size')
    paths = [f'/entity/{uid}/{field}' for uid in owned.values() for field in fields]
    before = client.read_many(paths)
    changes, restores, individual = [], [], {}
    for prototype, uid in owned.items():
        prefix = f'/entity/{uid}/'
        if before[prefix + fields[1]] != prototype or before[prefix + fields[0]] is None or before[prefix + fields[2]] is None:
            individual[prototype] = {field: before[prefix + field] for field in fields}
            continue
        size = str(before[prefix + fields[2]])
        changes.append({'path': prefix + 'Item/Size', 'value': 'Tiny' if size != 'Tiny' else 'Small'})
        restores.append({'path': prefix + 'Item/Size', 'value': size})
    require_test_context(client.call('status'), client.session)
    if changes:
        client.call('vv.writeMany', items=changes)
    changed = client.read_many([r['path'] for r in changes]) if changes else {}
    if any(str(changed[r['path']]) != r['value'] for r in changes):
        raise ValueError('Item size edit did not read back; preserve owned fixtures')
    if restores:
        client.call('vv.writeMany', items=restores)
    restored = client.read_many([r['path'] for r in restores]) if restores else {}
    if any(str(restored[r['path']]) != r['value'] for r in restores):
        raise ValueError('Item size restore did not read back')
    live_paths = {p: f'/entity/{uid}/MetaData/NetEntity' for p, uid in owned.items()}
    live = client.read_many(list(live_paths.values()))
    alive = {p: uid for p, uid in owned.items() if live[live_paths[p]] is not None}
    if alive:
        delete_owned(client, alive)
    elapsed = round(time.monotonic() - start, 3)
    for prototype in prototypes:
        if prototype in individual:
            journal.write(json.dumps({'event': 'result', 'id': prototype, 'status': 'requires_individual_scenario',
                                      'observed': individual[prototype], 'reason': 'Spawned entity replaced/removed or Item unavailable after initialization',
                                      'gameplayMechanics': 'not_tested', 'batchSeconds': elapsed}) + '\n')
            continue
        journal.write(json.dumps({'event': 'result', 'id': prototype, 'status': 'gm_operations_verified',
                                  'checks': ['spawn', 'server_identity', 'Item.Size.edit', 'Item.Size.restore', 'delete'],
                                  'gameplayMechanics': 'not_tested', 'batchSeconds': elapsed}) + '\n')
    journal.flush()
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--inventory', type=Path, default=Path('bin/GmKnowledge/items-inventory.json'))
    parser.add_argument('--output', type=Path, default=Path('bin/GmKnowledge/item-preflight.jsonl'))
    parser.add_argument('--batch-size', type=int, default=24, choices=range(1, 65))
    parser.add_argument('--limit', type=int)
    parser.add_argument('--ids', nargs='*')
    args = parser.parse_args()
    items = json.loads(args.inventory.read_text(encoding='utf-8-sig'))['items']
    ids = [r['id'] for r in items if r.get('runtimeAvailable') and not r.get('abstract')]
    if args.ids:
        if set(args.ids) - set(ids):
            raise ValueError('Explicit ID outside runtime Item inventory')
        ids = args.ids
    args.output.parent.mkdir(parents=True, exist_ok=True)
    previous = [json.loads(line) for line in args.output.read_text(encoding='utf-8').splitlines()] if args.output.exists() else []
    completed = completed_progress(previous)
    remaining = [p for p in ids if p not in completed]
    if args.limit is not None:
        remaining = remaining[:args.limit]
    with args.output.open('a', encoding='utf-8') as journal:
        client = DurableClient(args.process_id, journal)
        status = client.observe_session()
        require_test_context(status, client.session)
        for batch in chunks(remaining, args.batch_size):
            try:
                elapsed = check_batch(client, batch, journal)
                completed.update(batch)
                print(json.dumps({'processed': len(completed), 'total': len(ids), 'batchSeconds': elapsed}), flush=True)
            except Exception as exc:
                journal.write(json.dumps({'event': 'stopped', 'batch': batch, 'error': str(exc),
                                          'receipts': client.receipts[-10:]}) + '\n')
                journal.flush()
                raise
    print(json.dumps({'checked': len(completed), 'requested': len(ids), 'remaining': len(set(ids)-completed)}))


if __name__ == '__main__':
    main()
