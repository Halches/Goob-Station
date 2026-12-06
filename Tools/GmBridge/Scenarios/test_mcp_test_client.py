from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import mcp_test_client
from mcp_test_client import require_loopback, action_result, McpTestClient, require_fixture_owner, owned_midi_snapshot


class FakeTransport(McpTestClient):
    def __init__(self,fail=False):
        self.session='fixture-session';self.expected_server='127.0.0.1:12418'
        self.requests=[];self.receipts=[];self.fail=fail;self.halted=False
        self.timeout=.01
    def tool(self,name,arguments):
        self.requests.append((name,arguments))
        if name=='gm_action':
            if self.fail:raise TimeoutError('Unknown after dispatch')
            return {'native':{'status':'dispatched','result':{'sent':True}}}
        if name=='gm_batch':return {'ok':True,'steps':[{'entity':'1'}]}
        return {'result':{'entity':'1'}}


class TestMcpFixture(unittest.TestCase):
    def test_arbitrary_file_reply_remains_forbidden(self):
        client=FakeTransport()
        with self.assertRaises(ValueError):client.call('files.reply',id='dialog',path='C:/private.mid')
        self.assertEqual([],client.requests)

    def test_owned_midi_snapshot_rejects_outside_non_midi_and_malformed_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);artifacts=root/'.artifacts';artifacts.mkdir()
            valid=artifacts/'tone.mid';valid.write_bytes(b'MThd'+bytes(10))
            outside=root/'outside.mid';outside.write_bytes(valid.read_bytes())
            text=artifacts/'tone.txt';text.write_bytes(valid.read_bytes())
            malformed=artifacts/'bad.mid';malformed.write_bytes(b'not MIDI')
            with patch.object(mcp_test_client,'ROOT',root):
                self.assertEqual(str(valid.resolve()),owned_midi_snapshot(valid)['path'])
                for path in (outside,text,malformed):
                    with self.subTest(path=path),self.assertRaises(ValueError):owned_midi_snapshot(path)

    def test_changed_midi_cannot_use_an_old_file_authorization(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);artifacts=root/'.artifacts';artifacts.mkdir()
            path=artifacts/'tone.mid';path.write_bytes(b'MThd'+bytes(10))
            with patch.object(mcp_test_client,'ROOT',root):
                snapshot=owned_midi_snapshot(path);client=FakeTransport()
                fields={'id':'dialog','path':snapshot['path']}
                client._owned_midi_reply=(fields,snapshot['sha256'])
                path.write_bytes(b'MThd'+bytes(11))
                with self.assertRaises(ValueError):client.call('files.reply',**fields)
                self.assertEqual([],client.requests)

    def test_midi_helper_matches_pending_open_dialog_and_pins_normal_context(self):
        class MidiTransport(FakeTransport):
            def tool(self,name,args):
                if name=='gm_batch' and args['steps'][0]['operation']=='files':
                    self.requests.append((name,args))
                    return {'ok':True,'steps':[[{'id':'current-dialog','kind':'open','filters':'mid,midi'}]]}
                return super().tool(name,args)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);artifacts=root/'.artifacts';artifacts.mkdir()
            path=artifacts/'tone.mid';path.write_bytes(b'MThd'+bytes(10))
            with patch.object(mcp_test_client,'ROOT',root):
                client=MidiTransport();result=client.reply_owned_midi(path)
                self.assertEqual(str(path.resolve()),result['fixture']['path'])
                name,args=client.requests[-1]
                self.assertEqual('gm_action',name)
                self.assertEqual('files.reply',args['operation'])
                self.assertEqual('current-dialog',args['arguments']['id'])
                self.assertEqual('fixture-session',args['session'])
                self.assertEqual('127.0.0.1:12418',args['expected_server'])
                self.assertIsNone(client._owned_midi_reply)

    def test_midi_helper_rejects_save_unrelated_or_multiple_dialogs(self):
        class DialogTransport(FakeTransport):
            def tool(self,name,args):
                self.requests.append((name,args))
                return {'ok':True,'steps':[self.dialogs]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);artifacts=root/'.artifacts';artifacts.mkdir()
            path=artifacts/'tone.mid';path.write_bytes(b'MThd'+bytes(10))
            with patch.object(mcp_test_client,'ROOT',root):
                for dialogs in ([],[{'id':'x','kind':'save','filters':'mid,midi'}],
                                [{'id':'x','kind':'open','filters':'yml'}],
                                [{'id':'a','kind':'open','filters':'mid,midi'},
                                 {'id':'b','kind':'open','filters':'mid,midi'}]):
                    client=DialogTransport();client.dialogs=dialogs
                    with self.subTest(dialogs=dialogs),self.assertRaises(ValueError):
                        client.reply_owned_midi(path)
                    self.assertEqual(['gm_batch'],[name for name,_ in client.requests])
                    self.assertFalse(getattr(client,'_owned_midi_reply',None))

    def test_uncertain_midi_selection_revokes_authorization_and_halts_writes(self):
        class UncertainMidiTransport(FakeTransport):
            def tool(self,name,args):
                if name=='gm_batch':
                    return {'ok':True,'steps':[[{'id':'x','kind':'open','filters':'mid,midi'}]]}
                return super().tool(name,args)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);artifacts=root/'.artifacts';artifacts.mkdir()
            path=artifacts/'tone.mid';path.write_bytes(b'MThd'+bytes(10))
            with patch.object(mcp_test_client,'ROOT',root):
                client=UncertainMidiTransport(fail=True)
                with self.assertRaises(TimeoutError):client.reply_owned_midi(path)
                self.assertIsNone(client._owned_midi_reply)
                self.assertTrue(client.halted)
                with self.assertRaises(RuntimeError):client.call('input',kind='key',key='A')
                self.assertEqual(1,len(client.receipts))
                self.assertEqual(1,len(client.requests))

    def test_stale_marker_cannot_match_another_listener(self):
        require_fixture_owner([1234],1234)
        for owners in ([],[5678],[1234,5678]):
            with self.subTest(owners=owners),self.assertRaises(ValueError):
                require_fixture_owner(owners,1234)
    def test_connection_is_forbidden_before_any_transport(self):
        client=FakeTransport()
        with self.assertRaises(ValueError):
            client.call('connection',action='connect',server='ss14s://game1.station14.ru/void/server')
        self.assertEqual(client.requests,[])

    def test_client_console_cannot_change_connection(self):
        client=FakeTransport()
        with self.assertRaises(ValueError):client.call('console',command='gmconnect example.test',remote=False)
        self.assertEqual(client.requests,[])

    def test_reads_pin_the_same_server_and_session(self):
        client=FakeTransport();self.assertEqual(client.call('entity'),{'entity':'1'})
        name,args=client.requests[0]
        self.assertEqual(name,'gm_batch')
        self.assertEqual(args['session'],'fixture-session')
        self.assertEqual(args['expected_server'],'127.0.0.1:12418')

    def test_unknown_mutation_halts_further_writes(self):
        client=FakeTransport(fail=True)
        with self.assertRaises(TimeoutError):client.call('console',command='test',remote=True)
        with self.assertRaises(RuntimeError):client.call('console',command='test',remote=True)
        self.assertEqual(len(client.requests),1)
        self.assertEqual(len(client.receipts),1)

    def test_only_dedicated_loopback_endpoint(self):
        self.assertEqual(require_loopback('127.0.0.1:12418'), '127.0.0.1:12418')
        for endpoint in ('185.97.255.20:4003', 'game1.station14.ru',
                         '127.0.0.1:12418.evil', '127.0.0.1:0', 'localhost:12418'):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                require_loopback(endpoint)

    def test_pending_and_failed_receipts_cannot_be_world_success(self):
        for state in ('pending', 'running', 'failed', 'unknown'):
            with self.subTest(state=state), self.assertRaises(RuntimeError):
                action_result({'native': {'status': state, 'result': {'x': 1}}})
        self.assertEqual(action_result({'native': {'status': 'dispatched', 'result': {'x': 1}}}), {'x': 1})


if __name__ == '__main__':
    unittest.main()
