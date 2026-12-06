import json
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import Client
from mcp.client.stdio import StdioServerParameters

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import GmBridge
from server import create_server
from test_bridge import NativeFixture, ROOT


def data(result):
    value = result.model_dump(by_alias=True, exclude_none=True)
    if 'structuredContent' in value:
        return value['structuredContent']
    return json.loads(next(x['text'] for x in value['content'] if x['type'] == 'text'))


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folder = Path(self.temp.name)
        selection = folder / 'session.json'
        selection.write_text(json.dumps({'processId': 42}), encoding='utf-8')
        self.native = NativeFixture()
        self.bridge = GmBridge(ROOT, selection, folder / 'journal', self.native)

    async def test_tools_schema_search_and_error_through_actual_sdk_client(self):
        async with Client(create_server(self.bridge)) as client:
            tools = (await client.list_tools()).model_dump(by_alias=True)['tools']
            names = {tool['name'] for tool in tools}
            self.assertEqual({'gm_search', 'gm_status', 'gm_observe', 'gm_action', 'gm_batch', 'gm_operation', 'gm_run_recipe', 'gm_control'}, names)
            action = next(tool for tool in tools if tool['name'] == 'gm_action')
            self.assertTrue({'session', 'expected_server', 'operation_id'} <= set(action['inputSchema']['required']))
            found = data(await client.call_tool('gm_search', {'queries': ['бомба синдиката на 20 секунд']}))
            self.assertEqual(20, found['results'][0]['parameters']['seconds'])
            bad = await client.call_tool('gm_observe', {'operation': 'console', 'arguments': {'command': 'bad'}})
            self.assertTrue(bad.model_dump(by_alias=True)['isError'])
        self.assertEqual([], self.native.calls)

    async def test_native_status_and_action_preserve_operation_id(self):
        async with Client(create_server(self.bridge)) as client:
            status = data(await client.call_tool('gm_status', {}))
            args = {'operation': 'console', 'arguments': {'command': 'fixture'}, 'session': status['session'],
                    'expected_server': status['server'], 'operation_id': 'protocol-once'}
            a = data(await client.call_tool('gm_action', args))
            b = data(await client.call_tool('gm_action', args))
            self.assertEqual(a['native'], b['native'])
            self.assertTrue(b['replayed'])
            resource = await client.read_resource('ss14gm://api')
            self.assertIn('GM API', resource.model_dump(by_alias=True)['contents'][0]['text'])
        self.assertEqual(1, sum(x['op'] == 'console' for x in self.native.calls))

    async def test_stdio_subprocess_lists_tools_and_searches_without_game(self):
        params = StdioServerParameters(command=sys.executable,
            args=['-u', str(Path(__file__).resolve().parents[1] / 'server.py'), '--session-file', str(Path(self.temp.name) / 'no-game.json')])
        async with Client(params) as client:
            found = data(await client.call_tool('gm_search', {'queries': ['spawn.syndicate_bomb.timer']}))
            self.assertEqual('spawn.syndicate_bomb.timer', found['results'][0]['results'][0]['key'])
            unavailable = await client.call_tool('gm_status', {})
            self.assertTrue(unavailable.model_dump(by_alias=True)['isError'])

    async def test_legacy_stdio_client_can_use_the_same_server(self):
        params = StdioServerParameters(command=sys.executable,
            args=['-u', str(Path(__file__).resolve().parents[1] / 'server.py'), '--session-file', str(Path(self.temp.name) / 'no-game.json')])
        async with Client(params, mode='legacy') as client:
            result = data(await client.call_tool('gm_search', {'queries': ['spawn.syndicate_bomb.timer']}))
            self.assertEqual('spawn.syndicate_bomb.timer', result['results'][0]['results'][0]['key'])


if __name__ == '__main__':
    unittest.main()
