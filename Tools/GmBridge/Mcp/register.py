"""Append one stdio registration while preserving all existing Codex configuration bytes."""
import argparse
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tomllib
import uuid


def register(config, command, server, name='ss14-gm'):
    if not re.fullmatch(r'[a-z][a-z0-9-]*', name):
        raise ValueError('MCP server name must contain lowercase letters, digits or hyphens')
    config = Path(config)
    original = config.read_bytes() if config.exists() else b''
    before = tomllib.loads(original.decode('utf-8-sig'))
    args = ['-u', '-X', 'utf8', str(server)]
    existing = before.get('mcp_servers', {}).get(name)
    if existing is not None:
        if existing.get('command') != str(command) or existing.get('args') != args:
            raise ValueError(f'Another {name} registration already exists; it was not overwritten')
        return {'name': name, 'registered': True, 'alreadyPresent': True, 'configBackup': None}
    section = (f'\n[mcp_servers.{name}]\ncommand = ' + json.dumps(str(command), ensure_ascii=False) +
               '\nargs = [' + ', '.join(json.dumps(arg, ensure_ascii=False) for arg in args) + ']\n')
    candidate = original + (b'\n' if original and not original.endswith(b'\n') else b'') + section.encode('utf-8')
    parsed = tomllib.loads(candidate.decode('utf-8-sig'))
    reduced = copy.deepcopy(parsed)
    reduced['mcp_servers'].pop(name)
    if not reduced['mcp_servers'] and 'mcp_servers' not in before:
        reduced.pop('mcp_servers')
    if reduced != before:
        raise ValueError('Registration would change unrelated configuration; nothing was written')
    backup = None
    config.parent.mkdir(parents=True, exist_ok=True)
    if config.exists():
        folder = config.parent / 'config-backups'
        folder.mkdir(exist_ok=True)
        backup = folder / ('before-' + name + '-' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f') + '.toml')
        backup.write_bytes(original)
    temporary = config.with_name(config.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_bytes(candidate)
        # Compare after staging: a settings save during that write must survive.
        if (config.read_bytes() if config.exists() else b'') != original:
            raise ValueError('Configuration changed during registration; nothing was overwritten')
        os.replace(temporary, config)
    finally:
        temporary.unlink(missing_ok=True)
    return {'name': name, 'registered': True, 'alreadyPresent': False, 'configBackup': str(backup) if backup else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--command', required=True)
    parser.add_argument('--server', required=True)
    parser.add_argument('--name', default='ss14-gm')
    args = parser.parse_args()
    print(json.dumps(register(args.config, args.command, args.server, args.name), ensure_ascii=False))


if __name__ == '__main__':
    main()
