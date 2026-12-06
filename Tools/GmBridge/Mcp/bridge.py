"""Domain adapter for the reference-based SS14 MCP server; no game startup or new rights."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[3]
for folder in (ROOT / 'Tools/GmBridge/Knowledge', ROOT / 'Tools/GmBridge/Scenarios'):
    sys.path.insert(0, str(folder))
from lookup import lookup
from repair_room import GmClient

READS = frozenset('status capabilities commands completions players entities entity prototypes vv.open vv.data vv.close vv.read vv.readMany vv.list map.read ui bindings files observe wait operation operations screenshot'.split())
WRITES = frozenset('console vv.write vv.writeMany vv.invoke vv.modify placement ui.act input files.reply prototype.load resources.upload connection'.split())
RESERVED = frozenset({'op', 'session', 'operationId'})


class BridgeError(RuntimeError):
    pass


class NativeTransport:
    def __call__(self, process_id, request):
        # Opening a nonexistent client's pipe should not consume a long tool timeout.
        import win32pipe
        import pywintypes
        try:
            win32pipe.WaitNamedPipe(rf'\\.\pipe\SS14.Gm.{process_id}', 50)
        except pywintypes.error as error:
            if error.winerror in (2, 3):
                raise BridgeError(f'GM client API {process_id} is unavailable (closed or still starting). Wait for startup or select a client; MCP will not reconnect automatically.') from error
        return GmClient(process_id, timeout=30)._exchange(request)


class PinnedClient(GmClient):
    def __init__(self, process_id, transport, expected_server, expected_session):
        super().__init__(process_id)
        self.transport = transport
        self.expected_server = expected_server
        self.expected_session = expected_session

    def _exchange(self, request):
        return self.transport(self.process_id, request)

    def observe_session(self):
        status = super().observe_session()
        if status['server'] != self.expected_server or status['session'] != self.expected_session:
            raise BridgeError('Recipe context changed. Observe the new session and select targets again.')
        return status


class GmBridge:
    def __init__(self, root=ROOT, session_file=None, journal_dir=None, transport=None):
        self.root = Path(root).resolve()
        self.session_file = Path(session_file or self.root / 'bin/GmClient/gm-session.json')
        self.journal_dir = Path(journal_dir or self.root / '.artifacts/gm-mcp/operations')
        self.transport = transport or NativeTransport()

    def pid(self, process_id=None):
        if process_id is None:
            try:
                process_id = json.loads(self.session_file.read_text(encoding='utf-8-sig'))['processId']
            except (OSError, ValueError, KeyError) as error:
                raise BridgeError('No selected GM client. Launch a prepared client or supply its process_id.') from error
        if isinstance(process_id, bool) or not isinstance(process_id, int) or not 0 < process_id < 2**31:
            raise BridgeError('process_id must be a positive Windows PID')
        return process_id

    def search(self, queries, kind='', limit=3):
        if not isinstance(queries, list) or not 1 <= len(queries) <= 8 or any(not isinstance(q, str) or not q.strip() for q in queries):
            raise BridgeError('Supply1–8 nonempty search queries')
        return [lookup(query, self.root / 'bin/GmKnowledge/gm.sqlite3',
                       recipes_path=self.root / 'Tools/GmBridge/Knowledge/recipes.json', kind=kind, limit=limit) for query in queries]

    def status(self, process_id=None):
        return self.transport(self.pid(process_id), {'op': 'status'})

    @staticmethod
    def validate(operation, arguments, write=False):
        allowed = WRITES if write else READS
        if operation not in allowed:
            raise BridgeError(f'Unsupported {"action" if write else "observation"}: {operation}. Read native capabilities/API.')
        if not isinstance(arguments, dict) or (RESERVED if write else {'op'}) & arguments.keys():
            raise BridgeError('Arguments must be an object without reserved envelope fields')
        try:
            json.dumps(arguments, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise BridgeError('Arguments must be finite JSON values') from error

    def observe(self, operation, arguments=None, process_id=None):
        arguments = {} if arguments is None else arguments
        self.validate(operation, arguments)
        return self.transport(self.pid(process_id), {'op': operation, **arguments})

    def _path(self, pid, operation_id):
        if not isinstance(operation_id, str) or not operation_id.strip() or len(operation_id.encode('utf-16-le')) // 2 > 128:
            raise BridgeError('Supply a stable unique operation_id (up to128 UTF-16 code units, matching native API)')
        key = hashlib.sha256(f'{pid}\0{operation_id}'.encode()).hexdigest()
        return self.journal_dir / (key + '.json')

    @staticmethod
    def _save(path, record):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        temporary.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2), encoding='utf-8')
        os.replace(temporary, path)

    @contextmanager
    def _lock(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_suffix('.lock')
        stream = lock.open('a+b')
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b'\0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            stream.close()
            raise BridgeError('This operation is already in progress. Query gm_operation; do not choose another ID to retry it.') from error
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            stream.close()  # OS locks also release on process death. The stable lock inode remains.

    @staticmethod
    def _state(native):
        status = native.get('status') if isinstance(native, dict) else None
        if status in ('pending', 'running'):
            return 'pending'
        if status in ('failed', 'denied', 'cancelled'):
            return 'failed'
        if status == 'unknown':
            return 'unknown'
        return 'completed'

    @staticmethod
    def _context(status, expected_server, session):
        if not session or status.get('session') != session or status.get('server') != expected_server:
            raise BridgeError('Wrong server or stale session. Read status and select targets again before submitting a new action.')

    def _run(self, pid, operation_id, payload, expected_server, session, runner, kind='native', details=None):
        path = self._path(pid, operation_id)
        fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        with self._lock(path):
            if path.exists():
                previous = json.loads(path.read_text(encoding='utf-8'))
                if previous['fingerprint'] != fingerprint:
                    raise BridgeError('operation_id already belongs to different parameters/context')
                if previous['state'] in ('completed', 'failed'):
                    return previous | {'replayed': True}
                raise BridgeError(f'operation_id={operation_id} is {previous["state"]}. Reconcile with gm_operation before continuing; no action was resent.')
            status = self.status(pid)
            self._context(status, expected_server, session)
            if kind == 'control' and not status.get('controlSessionGuard'):
                raise BridgeError('This client lacks the native control session guard; use an updated GM client')
            record = {'operationId': operation_id, 'processId': pid, 'kind': kind,
                      'fingerprint': fingerprint, 'state': 'prepared', 'session': session,
                      'expectedServer': expected_server, 'createdUtc': datetime.now(timezone.utc).isoformat(),
                      'verification': 'Native receipt only; inspect the actual effect. Recipe reports state their own checks.'}
            if details:
                record['details'] = details
            self._save(path, record)  # Durable before the first possible effect.
            try:
                native = runner(path)
                record.update(state=self._state(native), native=native)
                if kind == 'recipe':
                    record['state'] = 'completed' if native.get('status') == 'verified' else 'unknown'
                self._save(path, record)
                return record
            except Exception as error:
                record.update(state='unknown', error=str(error))
                self._save(path, record)
                raise BridgeError(f'operation_id={operation_id}: outcome requires reconciliation with gm_operation. {error}') from error

    def action(self, operation, arguments, *, expected_server, session, operation_id, process_id=None, wait_ms=3000):
        self.validate(operation, arguments, write=True)
        if not isinstance(wait_ms, int) or not 0 <= wait_ms <= 30000:
            raise BridgeError('wait_ms must be0–30000')
        pid = self.pid(process_id)
        request = {'op': operation, **arguments, 'session': session, 'operationId': operation_id}
        payload = {'request': request, 'expectedServer': expected_server}

        def run(_path):
            result = self.transport(pid, request)
            deadline, pause = time.monotonic() + wait_ms / 1000, .02
            while self._state(result) == 'pending' and time.monotonic() < deadline:
                time.sleep(min(pause, max(0, deadline - time.monotonic())))
                result = self.transport(pid, {'op': 'operation', 'operationId': operation_id})
                pause = min(.25, pause * 1.5)
            return result
        return self._run(pid, operation_id, payload, expected_server, session, run)

    def control(self, action, *, expected_server, session, operation_id, target_operation_id=None, process_id=None):
        if action not in ('pause', 'stop', 'resume', 'cancel'):
            raise BridgeError('Control action must be pause, stop, resume or cancel')
        pid = self.pid(process_id)
        if action == 'cancel':
            self._path(pid, target_operation_id)
        elif target_operation_id is not None:
            raise BridgeError('target_operation_id is used only for cancel')
        request = {'op': 'control', 'action': action, 'session': session,
                   'operationId': target_operation_id if action == 'cancel' else operation_id}
        return self._run(pid, operation_id, {'request': request, 'expectedServer': expected_server},
                         expected_server, session, lambda _: self.transport(pid, request), kind='control',
                         details={'action': action, 'targetOperationId': target_operation_id})

    def operation(self, operation_id, process_id=None):
        pid = self.pid(process_id)
        path = self._path(pid, operation_id)
        if not path.exists():
            return {'operationId': operation_id, 'processId': pid, 'native': self.transport(pid, {'op': 'operation', 'operationId': operation_id})}
        record = json.loads(path.read_text(encoding='utf-8'))
        if record['state'] in ('completed', 'failed'):
            return record
        if record['kind'] == 'recipe':
            report = path.with_suffix('.recipe.json')
            if report.exists():
                record['native'] = json.loads(report.read_text(encoding='utf-8'))
                if record['native'].get('status') == 'verified':
                    record['state'] = 'completed'
                    self._save(path, record)
            return record
        if record['kind'] == 'control':
            try:
                record['observedStatus'] = self.status(pid)
                target = record.get('details', {}).get('targetOperationId')
                if target:
                    record['observedTargetOperation'] = self.transport(pid, {'op': 'operation', 'operationId': target})
            except Exception as error:
                record['reconciliationError'] = str(error)
            return record
        try:
            record['native'] = self.transport(pid, {'op': 'operation', 'operationId': operation_id})
            record['state'] = self._state(record['native'])
            self._save(path, record)
        except Exception as error:
            record['reconciliationError'] = str(error)
        return record

    def batch(self, steps, *, expected_server, session, process_id=None):
        if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
            raise BridgeError('A batch needs1–32 explicit native steps')
        ids = set()
        for step in steps:
            if not isinstance(step, dict) or not {'operation', 'arguments'} <= step.keys():
                raise BridgeError('Each step needs operation and arguments')
            write = step['operation'] in WRITES
            self.validate(step['operation'], step['arguments'], write=write)
            if write:
                self._path(self.pid(process_id), step.get('operation_id'))
                if step['operation_id'] in ids:
                    raise BridgeError('Batch mutation operation IDs must be unique')
                ids.add(step['operation_id'])
        pid = self.pid(process_id)
        self._context(self.status(pid), expected_server, session)
        results, deadline = [], time.monotonic() + 20
        for index, step in enumerate(steps):
            if time.monotonic() >= deadline:
                return {'ok': False, 'steps': results, 'failedIndex': index, 'error': 'Batch time budget reached; later steps were not sent'}
            try:
                if step['operation'] in WRITES:
                    result = self.action(step['operation'], step['arguments'], process_id=pid,
                                         expected_server=expected_server, session=session, operation_id=step['operation_id'],
                                         wait_ms=min(3000, max(0, int((deadline - time.monotonic()) * 1000))))
                else:
                    self._context(self.status(pid), expected_server, session)
                    result = self.observe(step['operation'], step['arguments'], pid)
                    self._context(self.status(pid), expected_server, session)
                results.append(result)
                if isinstance(result, dict) and result.get('state') in ('failed', 'unknown', 'pending'):
                    return {'ok': False, 'steps': results, 'failedIndex': index, 'error': 'Step not completed successfully; later steps were not sent'}
            except Exception as error:
                return {'ok': False, 'steps': results, 'failedIndex': index, 'error': str(error)}
        return {'ok': True, 'steps': results}

    def recipe(self, recipe_id, parameters, *, expected_server, session, operation_id, process_id=None):
        if recipe_id != 'spawn.syndicate_bomb.timer':
            raise BridgeError('No executable registered for this recipe. Use its procedure with generic native observation/action/batch tools.')
        if not isinstance(parameters, dict) or set(parameters) != {'seconds'}:
            raise BridgeError('This executor accepts seconds only; it does not activate countdown')
        seconds = parameters['seconds']
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
            raise BridgeError('seconds must be a finite nonnegative number')
        from place_syndicate_bomb import place_bomb
        pid = self.pid(process_id)
        payload = {'recipe': recipe_id, 'parameters': parameters, 'expectedServer': expected_server, 'session': session}

        def run(path):
            client = PinnedClient(pid, self.transport, expected_server, session)
            return place_bomb(client, parameters['seconds'], expected_server=expected_server,
                              report_path=path.with_suffix('.recipe.json'))
        return self._run(pid, operation_id, payload, expected_server, session, run, kind='recipe')
