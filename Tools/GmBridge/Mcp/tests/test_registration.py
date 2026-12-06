from pathlib import Path
import sys
import tempfile
import tomllib
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from register import register


class RegistrationTests(unittest.TestCase):
    def test_existing_server_arguments_comments_and_settings_are_preserved(self):
        original = b'# preserve this comment\nmodel = "kept"\n\n[mcp_servers.node_repl]\ncommand = "node"\nargs = ["keep.js", "--flag"]\n'
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            config.write_bytes(original)
            result = register(config, 'W:/path with spaces/python.exe', 'W:/gm/server.py')
            after = config.read_bytes()
            self.assertTrue(after.startswith(original))
            parsed = tomllib.loads(after.decode('utf-8'))
            self.assertEqual(['keep.js', '--flag'], parsed['mcp_servers']['node_repl']['args'])
            self.assertEqual(original, Path(result['configBackup']).read_bytes())
            self.assertEqual('kept', parsed['model'])

    def test_registration_is_idempotent_without_rewriting_existing_config(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            register(config, 'python.exe', 'server.py')
            before = config.read_bytes()
            result = register(config, 'python.exe', 'server.py')
            self.assertTrue(result['alreadyPresent'])
            self.assertEqual(before, config.read_bytes())

    def test_variant_name_keeps_existing_goob_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            original = b'[mcp_servers.ss14-gm]\ncommand="goob"\nargs=[]\n'
            config.write_bytes(original)
            result = register(config, 'vanilla-python.exe', 'vanilla-server.py', 'ss14-gm-vanilla')
            self.assertEqual('ss14-gm-vanilla', result['name'])
            self.assertTrue(config.read_bytes().startswith(original))
            self.assertEqual('goob', tomllib.loads(config.read_text())['mcp_servers']['ss14-gm']['command'])

    def test_invalid_variant_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            with self.assertRaises(ValueError):
                register(config, 'python.exe', 'server.py', 'ss14-gm]\\ncommand="bad"')
            self.assertFalse(config.exists())

    def test_other_registration_with_same_name_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            original = b'[mcp_servers.ss14-gm]\ncommand="other"\nargs=[]\n'
            config.write_bytes(original)
            with self.assertRaises(ValueError):
                register(config, 'python.exe', 'server.py')
            self.assertEqual(original, config.read_bytes())

    def test_settings_save_during_staging_is_not_overwritten(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'config.toml'
            config.write_bytes(b'model="original"\n')
            write_bytes = Path.write_bytes
            def save_settings(path, contents):
                count = write_bytes(path, contents)
                if path.name.endswith('.tmp'):
                    write_bytes(config, b'model="concurrent"\n')
                return count
            with patch.object(Path, 'write_bytes', save_settings):
                with self.assertRaisesRegex(ValueError, 'changed'):
                    register(config, 'python.exe', 'server.py')
            self.assertEqual('concurrent', tomllib.loads(config.read_text())['model'])


if __name__ == '__main__':
    unittest.main()
