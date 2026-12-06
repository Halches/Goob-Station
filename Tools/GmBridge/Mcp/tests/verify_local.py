"""Explicitly invoked MCP/game verification. Refuses anything except our isolated loopback fixture."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time
import uuid

from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parents[4]


def unpack(result):
    payload = result.model_dump(by_alias=True, exclude_none=True)
    if payload.get('isError'):
        raise RuntimeError(json.dumps(payload, ensure_ascii=False))
    if 'structuredContent' in payload:
        return payload['structuredContent']
    return json.loads(next(x['text'] for x in payload['content'] if x['type'] == 'text'))


async def verify(process_id, port, report_path):
    fixture = ROOT / f'bin/GmTest/{port}/server-process.json'
    if not fixture.is_file() or json.loads(fixture.read_text(encoding='utf-8-sig')).get('port') != port:
        raise RuntimeError('Start our dedicated isolated GM test server first')
    expected = f'127.0.0.1:{port}'
    report = {'scope': 'isolated loopback game only', 'server': expected, 'processId': process_id,
              'checks': [], 'calls': []}
    report_path.parent.mkdir(parents=True, exist_ok=True)

    def save():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    params = StdioServerParameters(command=sys.executable,
        args=['-u', '-X', 'utf8', str(Path(__file__).resolve().parents[1] / 'server.py'),
              '--journal-dir', str(report_path.parent / 'local-operations')])
    async with Client(params, read_timeout_seconds=45) as client:
        async def call(name, args):
            args = args | ({'process_id': process_id} if name != 'gm_search' else {})
            entry = {'tool': name, 'arguments': args}
            report['calls'].append(entry)
            save()
            response = await client.call_tool(name, args)
            entry['response'] = response.model_dump(by_alias=True, exclude_none=True)
            save()
            return unpack(response)

        async def status():
            value = await call('gm_status', {})
            if not value['connected'] or value['server'] != expected or not value['permitted']:
                raise RuntimeError('Fixture client must be connected and permitted at the isolated endpoint')
            return value

        async def observe(op, **arguments):
            return (await call('gm_observe', {'operation': op, 'arguments': arguments}))['result']

        async def action(op, arguments, current, operation_id=None):
            return await call('gm_action', {'operation': op, 'arguments': arguments,
                'expected_server': expected, 'session': current['session'],
                'operation_id': operation_id or uuid.uuid4().hex})

        async def entities(proto):
            return [item for item in (await observe('entities', filter=proto, limit=2000))['items'] if item['prototype'] == proto]

        async def wait_for(check, failure):
            deadline = time.monotonic() + 5
            while True:
                value = await check()
                if value:
                    return value
                if time.monotonic() > deadline:
                    raise RuntimeError(failure)
                await asyncio.sleep(.1)

        current = await status()
        if not current.get('actor') or not current.get('controlSessionGuard'):
            raise RuntimeError('Fixture requires an attached entity and the updated native control guard')
        report['initialStatus'] = current
        found = await call('gm_search', {'queries': ['поставь бомбу синдиката на 20 секунд на мой курсор'], 'limit': 1})
        assert found['results'][0]['parameters']['seconds'] == 20
        report['checks'].append('search-through-stdio')

        owned = []
        try:
            before = {item['entity'] for item in await entities('Crowbar')}
            operation_id = uuid.uuid4().hex
            spawn_args = {'remote': True, 'command': 'self spawn:on Crowbar'}
            first = await action('console', spawn_args, current, operation_id)
            replay = await action('console', spawn_args, current, operation_id)
            assert replay['replayed'] and first['native'] == replay['native']

            async def spawned():
                return [item for item in await entities('Crowbar') if item['entity'] not in before]
            added = await wait_for(spawned, 'No Crowbar created through native Toolshed')
            assert len(added) == 1, added
            owned.append(added[0]['entity'])
            detail = await observe('entity', entity=owned[0])
            assert detail['prototype'] == 'Crowbar'
            report['checks'].append('native-toolshed-spawn-and-readback-without-duplicate')

            await action('input', {'kind': 'pointer', 'x': 400, 'y': 300}, current)
            recipe_args = {'recipe_id': 'spawn.syndicate_bomb.timer', 'parameters': {'seconds': 20},
                           'expected_server': expected, 'session': current['session'], 'operation_id': uuid.uuid4().hex}
            recipe = await call('gm_run_recipe', recipe_args)
            result = recipe['native']
            assert recipe['state'] == 'completed' and result['status'] == 'verified' and result['seconds'] == 20 and result['activated'] is False
            owned.append(result['bomb']['entity'])
            count = len(await entities('SyndicateBomb'))
            replay = await call('gm_run_recipe', recipe_args)
            assert replay['replayed'] and replay['native']['bomb']['entity'] == result['bomb']['entity']
            assert len(await entities('SyndicateBomb')) == count
            report['bomb'] = result
            report['checks'].append('parameterized-bomb20-timer-readback-no-countdown-no-duplicate')

            batch = await call('gm_batch', {'expected_server': expected, 'session': current['session'],
                'steps': [{'operation': 'entity', 'arguments': {'entity': entity}} for entity in owned]})
            assert batch['ok'] and len(batch['steps']) == 2
            report['checks'].append('generic-native-observation-batch')

            # Direct raw request verifies the guard in the rebuilt native handler itself,
            # independently of the MCP preflight's rejection of a stale token.
            sys.path.insert(0, str(ROOT / 'Tools/GmBridge/Scenarios'))
            from repair_room import GmClient
            raw = GmClient(process_id, timeout=5)
            native_rejected = False
            try:
                raw._exchange({'op': 'control', 'action': 'pause', 'session': 'stale-native-session'})
            except Exception:
                native_rejected = True
            assert native_rejected and not (await status())['paused']
            report['checks'].append('native-dispatch-rejects-stale-control-session')

            await call('gm_control', {'action': 'pause', 'expected_server': expected,
                                     'session': current['session'], 'operation_id': uuid.uuid4().hex})
            paused = await status()
            assert paused['paused'] and paused['session'] != current['session']
            stale = await client.call_tool('gm_action', {'operation': 'console', 'arguments': spawn_args,
                'expected_server': expected, 'session': current['session'], 'operation_id': uuid.uuid4().hex, 'process_id': process_id})
            assert stale.model_dump(by_alias=True).get('isError')
            await call('gm_control', {'action': 'resume', 'expected_server': expected,
                                     'session': paused['session'], 'operation_id': uuid.uuid4().hex})
            current = await status()
            assert not current['paused']
            report['checks'].append('pause-stale-action-refusal-resume')
            report['passed'] = True
        finally:
            current = await status()
            if current['paused']:
                await call('gm_control', {'action': 'resume', 'expected_server': expected,
                                         'session': current['session'], 'operation_id': uuid.uuid4().hex})
                current = await status()
            for entity in owned:
                await observe('entity', entity=entity)
                await action('console', {'remote': True, 'command': 'delete ' + entity}, current)
            report['cleanedEntities'] = owned
            save()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--report', type=Path, default=ROOT / '.artifacts/gm-mcp/local-verification.json')
    args = parser.parse_args()
    report = asyncio.run(verify(args.process_id, args.port, args.report))
    print(json.dumps({'passed': report.get('passed'), 'checks': report['checks'], 'report': str(args.report)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
