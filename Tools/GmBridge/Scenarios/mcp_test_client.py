"""Synchronous test adapter. Every game request crosses the official MCP SDK.

Only an explicitly selected, connected, isolated loopback client is accepted.
Mutation IDs are durably logged before transport and are never retried.
"""
import asyncio
from concurrent.futures import Future
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

from mcp import Client
from mcp.client.stdio import StdioServerParameters
from repair_room import GmClient

ROOT = Path(__file__).resolve().parents[3]


def owned_midi_snapshot(path):
    path = Path(path).resolve()
    artifacts = (ROOT / '.artifacts').resolve()
    if not path.is_relative_to(artifacts) or path.suffix.lower() not in ('.mid', '.midi') or not path.is_file():
        raise ValueError('Only an existing MIDI fixture in this worktree artifacts is allowed')
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('MIDI fixture exceeds the one MiB test limit')
    data = path.read_bytes()
    if len(data) < 14 or data[:4] != b'MThd':
        raise ValueError('Fixture has no standard MIDI header')
    return {'path': str(path), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def require_loopback(server):
    match = re.fullmatch(r'127\.0\.0\.1:([0-9]{1,5})', server or '')
    if not match or not 1 <= int(match[1]) <= 65535:
        raise ValueError('Only our explicit 127.0.0.1 test endpoint is allowed')
    return server


def action_result(response):
    receipt = response.get('native', {})
    if receipt.get('status') not in ('dispatched', 'verified'):
        raise RuntimeError('Reconcile the saved operation ID: ' + json.dumps(response))
    return receipt.get('result')


def require_fixture_owner(owners,expected_pid):
    if not isinstance(expected_pid,int) or expected_pid<=0 or set(owners)!={expected_pid}:
        raise ValueError('The marked test process does not own this loopback game port')


def verify_fixture_owner(port,expected_pid):
    if not isinstance(port,int) or not 1<=port<=65535:
        raise ValueError('Invalid fixture port')
    # UDP belongs to the game process; HttpListener TCP may belong to HTTP.sys.
    script=(f"@(Get-NetUDPEndpoint -LocalAddress '127.0.0.1' -LocalPort {port} "
            "-ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess) | ConvertTo-Json -Compress")
    data=subprocess.check_output(['pwsh','-NoLogo','-NoProfile','-Command',script],
        timeout=10,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    owners=json.loads(data.strip() or '[]')
    require_fixture_owner(owners if isinstance(owners,list) else [owners],expected_pid)


def unpack(reply):
    data = reply.model_dump(by_alias=True, exclude_none=True)
    if data.get('isError'):
        raise RuntimeError(json.dumps(data, ensure_ascii=False))
    return data.get('structuredContent') or json.loads(next(
        item['text'] for item in data['content'] if item['type'] == 'text'))


class McpTestClient(GmClient):
    TEST_MUTATIONS={'console','placement','vv.write','vv.writeMany','input','ui.act'}
    def __init__(self, process_id, server, journal, timeout=45):
        super().__init__(process_id, timeout)
        self.expected_server = require_loopback(server)
        port = int(server.split(':')[1])
        marker = ROOT / f'bin/GmTest/{port}/server-process.json'
        metadata=json.loads(marker.read_text(encoding='utf-8-sig')) if marker.is_file() else {}
        if metadata.get('port') != port or metadata.get('serverAutomation') is not False:
            raise ValueError('A dedicated test server marker is required')
        verify_fixture_owner(port,metadata.get('processId'))
        self.journal, self.case, self.halted = journal, 'fixture', False
        self.ready = Future()
        self.thread = threading.Thread(target=lambda: asyncio.run(self._serve()), daemon=True)
        self.thread.start()
        self.ready.result(timeout=timeout)

    async def _serve(self):
        self.loop, self.queue = asyncio.get_running_loop(), asyncio.Queue()
        try:
            params = StdioServerParameters(command=sys.executable,
                args=['-u', '-X', 'utf8', str(ROOT / 'Tools/GmBridge/Mcp/server.py')])
            async with Client(params, read_timeout_seconds=self.timeout) as client:
                self.ready.set_result(True)
                while True:
                    job = await self.queue.get()
                    if job is None:
                        break
                    name, arguments, result = job
                    try:
                        result.set_result(unpack(await client.call_tool(name, arguments)))
                    except Exception as error:
                        result.set_exception(error)
        except BaseException as error:
            if not self.ready.done():
                self.ready.set_exception(error)
            else:
                self.journal.write('mcp_transport_stopped', error=str(error))

    def tool(self, name, arguments):
        self.calls += 1
        arguments = dict(arguments, process_id=self.process_id)
        self.journal.write('mcp_request', case=self.case, tool=name, arguments=arguments)
        result = Future()
        self.loop.call_soon_threadsafe(self.queue.put_nowait, (name, arguments, result))
        data = result.result(timeout=self.timeout + 5)
        self.journal.write('mcp_response', case=self.case, tool=name, value=data)
        return data

    def call(self, op, **fields):
        midi_reply = False
        if op == 'files.reply' and (authorization := getattr(self, '_owned_midi_reply', None)):
            midi_reply = fields == authorization[0] and owned_midi_snapshot(fields['path'])['sha256'] == authorization[1]
        if op in self.MUTATIONS and op not in self.TEST_MUTATIONS and not midi_reply:
            raise ValueError('This isolated scenario adapter forbids connection/resource changes')
        if op=='console' and fields.get('remote') is not True:
            raise ValueError('Only explicitly remote server console is allowed in isolated trials')
        if op == 'status':
            value = self.tool('gm_status', {})
            if not value.get('connected') or value.get('server') != self.expected_server:
                raise RuntimeError('Selected client is not connected to our isolated test server')
            return value
        if op not in self.MUTATIONS:
            if op=='operation':
                return self.tool('gm_operation',{'operation_id':fields['operationId']})['native']
            if not self.session:
                raise RuntimeError('Observe the pinned session before reading fixture state')
            result=self.tool('gm_batch', {'expected_server':self.expected_server,'session':self.session,
                'steps':[{'operation':op,'arguments':fields}]})
            if not result.get('ok') or len(result.get('steps',[]))!=1:
                raise RuntimeError('Context guarded observation failed: '+json.dumps(result))
            return result['steps'][0]
        if self.halted:
            raise RuntimeError('A previous mutation is unresolved; inspect its original operation ID')
        if not self.session:
            raise RuntimeError('An explicitly observed session is required')
        operation_id = uuid.uuid4().hex
        record = {'operationId': operation_id, 'op': op, 'status': 'unknown'}
        self.receipts.append(record)
        self.halted=True
        result = self.tool('gm_action', {'operation': op, 'arguments': fields,
            'operation_id': operation_id, 'expected_server': self.expected_server,
            'session': self.session, 'wait_ms': 1000})
        deadline = time.monotonic() + self.timeout
        while result.get('native', {}).get('status') in ('pending', 'running'):
            if time.monotonic() > deadline:
                raise RuntimeError('Uncertain action; inspect operation ' + operation_id)
            time.sleep(.05)
            result = self.tool('gm_operation', {'operation_id': operation_id})
        record['status'] = result.get('native', {}).get('status', 'unknown')
        value=action_result(result)
        self.halted=False
        return value

    def reply_owned_midi(self, path):
        """Select only a pinned test MIDI in the current native MIDI-open dialog."""
        fixture = owned_midi_snapshot(path)
        dialogs = self.call('files')
        if (not isinstance(dialogs, list) or len(dialogs) != 1
                or dialogs[0].get('kind') != 'open' or dialogs[0].get('filters') != 'mid,midi'):
            raise ValueError('Exactly one current native MIDI-open dialog is required')
        fields = {'id': dialogs[0]['id'], 'path': fixture['path']}
        self._owned_midi_reply = (fields.copy(), fixture['sha256'])
        try:
            return {'fixture': fixture, 'reply': self.call('files.reply', **fields)}
        finally:
            self._owned_midi_reply = None

    def close(self):
        self.loop.call_soon_threadsafe(self.queue.put_nowait, None)
        self.thread.join(timeout=10)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
