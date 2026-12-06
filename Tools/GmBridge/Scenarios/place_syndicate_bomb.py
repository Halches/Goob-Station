"""Place an ordinary SyndicateBomb at the current cursor and set its timer; no activation."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time
import uuid

from repair_room import GmClient


def place_bomb(client, seconds, *, expected_server, report_path=None):
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        raise ValueError('seconds must be a finite nonnegative number')
    started = time.perf_counter()
    report = {'invokedUtc': datetime.now(timezone.utc).isoformat(), 'seconds': seconds, 'requestedActivation': False}
    placement_mode = False
    try:
        status = client.observe_session()
        if status['server'] != expected_server:
            raise RuntimeError('Current server differs from the explicitly selected server')
        report.update(session=status['session'], account=status.get('launchAccount'))
        mouse = client.call('vv.read', side='client', path='/ioc/Robust.Client.Input.IInputManager/MouseScreenPosition')
        position = re.fullmatch(r'\(([-\d.]+), ([-\d.]+), W\d+\)', mouse)
        if not position:
            raise RuntimeError('Native cursor position is not recognized; no bomb was placed')
        report['cursorPixels'] = [float(position[1]), float(position[2])]
        before = {item['entity'] for item in client.call('entities', filter='SyndicateBomb', limit=2000)['items']}
        client.call('input', kind='key', key='F5', action='tap', holdMs=50)
        ui = client.call('ui', limit=2000)
        search = [item for item in ui['controls'] if item.get('name') == 'SearchBar']
        if len(search) != 1:
            raise RuntimeError('Expected one entity spawner search field; no bomb was placed')
        client.call('ui.act', snapshot=ui['snapshot'], id=search[0]['id'], action='setText', text='SyndicateBomb')
        ui = client.call('ui', limit=2000)
        buttons = [item for item in ui['controls'] if str(item.get('tooltip') or '').startswith('SyndicateBomb\n')]
        if len(buttons) != 1:
            raise RuntimeError('Expected one ordinary SyndicateBomb button; no bomb was placed')
        placement_mode = True  # Clear the local mode even if the click result becomes uncertain.
        client.call('ui.act', snapshot=ui['snapshot'], id=buttons[0]['id'], action='click')
        client.call('input', kind='pointer', x=report['cursorPixels'][0], y=report['cursorPixels'][1])
        time.sleep(.08)  # Let the native placement mode observe the restored cursor.
        client.call('input', kind='key', key='MouseLeft', action='tap', holdMs=80)
        client.call('input', kind='key', key='Escape', action='tap', holdMs=40)
        placement_mode = False
        deadline = time.monotonic() + 3
        while True:
            bombs = [item for item in client.call('entities', filter='SyndicateBomb', limit=2000)['items']
                     if item['entity'] not in before and item['prototype'] == 'SyndicateBomb']
            if bombs or time.monotonic() >= deadline:
                break
            time.sleep(.1)  # Observation only. Placement is never resent.
        if len(bombs) != 1:
            raise RuntimeError('Placement outcome is not uniquely confirmed; do not spawn another bomb automatically')
        report['bomb'] = bombs[0]
        server_uid = client.server_uid(bombs[0]['entity'])
        path = f'/entity/{server_uid}/TimerTrigger/Delay'
        client.call('vv.write', path=path, value=json.dumps(seconds, allow_nan=False))
        values = client.read_many([path, f'/entity/{server_uid}/Defusable/Activated'])
        report['verified'] = values
        if not math.isclose(float(values[path]), seconds, rel_tol=1e-9, abs_tol=1e-6) or values[f'/entity/{server_uid}/Defusable/Activated'] is not False:
            raise RuntimeError('Timer/activation state differs from the requested placement-only result')
        report['status'] = 'verified'
        report['activated'] = False
        return report
    except Exception as error:
        report.update(status='requires_reconciliation', error=str(error))
        raise
    finally:
        if placement_mode:
            try:
                client.call('input', kind='key', key='Escape', action='tap', holdMs=40)
            except Exception as cleanup_error:
                report['localPlacementCleanupError'] = str(cleanup_error)
        report['scriptSeconds'] = round(time.perf_counter() - started, 3)
        report['timingScope'] = 'script invocation only; excludes chat/model preparation'
        report['receipts'] = client.receipts
        if report_path:
            path = Path(report_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--process-id', type=int, required=True)
    parser.add_argument('--server', required=True, help='Expected native endpoint from fresh status, not an old entity/session ID.')
    parser.add_argument('--seconds', type=float, required=True)
    parser.add_argument('--report', type=Path, default=Path(__file__).resolve().parents[3] / '.artifacts/gm-actions' / ('bomb-' + uuid.uuid4().hex + '.json'))
    args = parser.parse_args()
    result = place_bomb(GmClient(args.process_id), args.seconds, expected_server=args.server, report_path=args.report)
    print(json.dumps(result | {'report': str(args.report)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
