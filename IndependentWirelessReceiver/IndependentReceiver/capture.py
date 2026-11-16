"""Run one bounded, authenticated physical reverse-screen capture experiment.

Fresh normal PIN pairing via control.py pair is required first. The APValeria
payload and any secondary receiver-side pairing remain experimental.
"""
import argparse
import asyncio
from datetime import datetime
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile

import control
from verify_capture import verify_capture

PACKAGE = Path(__file__).resolve().parent.parent


async def report_receiver_events(log, show_pin):
    """Report complete new log lines promptly, without exposing keys or headers."""
    seen_pins = set()
    pending = ''
    with log.open() as source:
        while True:
            pending += source.read()
            while '\n' in pending:
                line, pending = pending.split('\n', 1)
                match = re.fullmatch(r'RECEIVER_PAIRING_PIN ([0-9]{4})', line)
                if match and match[1] not in seen_pins:
                    seen_pins.add(match[1])
                    if show_pin:
                        print(f'Enter receiver PIN {match[1]} on physical HomeView (keep this code private).', flush=True)
                    else:
                        print('HomeView requested the receiver PIN; see private receiver.log or run with --show-pin.', flush=True)
                elif line == 'Receiver client pairing completed':
                    print('HomeView completed receiver-side PIN pairing.', flush=True)
                elif line.startswith('STREAM_HEADER_METADATA'):
                    print('Physical video stream header received; decoded resolution still requires verification.', flush=True)
            await asyncio.sleep(0.2)


async def capture(args):
    os.umask(0o077)
    credentials = Path(args.credentials).expanduser().resolve()
    if not credentials.is_file():
        raise ValueError('Pair normally with control.py pair before capturing')
    # Validate credentials before opening a receiver or sending any commands.
    parsed = control.parse_credentials(credentials.read_text().strip())
    if parsed.type not in (control.AuthenticationType.HAP, control.AuthenticationType.Legacy):
        raise ValueError('Normal PIN-paired credentials are required')
    root = PACKAGE / 'captures'
    root.mkdir(mode=0o700, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y%m%d-%H%M%S-'), dir=root))
    log = state / 'receiver.log'
    print(f'Private experiment directory: {state}', flush=True)
    binary = PACKAGE / 'build/homeview-receiver'
    failure = None
    control_task = event_task = receiver_task = None
    with log.open('xb') as output:
        receiver = await asyncio.create_subprocess_exec(
            str(binary), str(state), str(args.seconds + 30),
            stdout=output, stderr=subprocess.STDOUT)
        try:
            match = None
            for _ in range(100):
                match = re.search(r'LISTENING port=(\d+)', log.read_text(errors='replace'))
                if match:
                    break
                if receiver.returncode is not None:
                    raise RuntimeError('Receiver exited before listening; see private log')
                await asyncio.sleep(0.1)
            if not match:
                raise TimeoutError('Receiver did not listen within ten seconds')
            print('Receiver is listening and advertises 1088x1088; awaiting source evidence.', flush=True)
            request = argparse.Namespace(command='activate', host=args.host, port=args.port,
                                         credentials=str(credentials), receiver_port=int(match[1]),
                                         seconds=args.seconds, control_session=getattr(args, 'control_session', False), command_protocol=getattr(args, 'command_protocol', 'HTTP/1.1'))
            event_task = asyncio.create_task(report_receiver_events(log, getattr(args, 'show_pin', False)))
            control_task = asyncio.create_task(control.run(request))
            receiver_task = asyncio.create_task(receiver.wait())
            done, _ = await asyncio.wait((control_task, receiver_task), return_when=asyncio.FIRST_COMPLETED)
            if control_task in done:
                await control_task
            elif receiver.returncode:
                raise RuntimeError(f'Receiver exited with status {receiver.returncode}')
        except Exception as error:
            failure = error
        finally:
            for task in (control_task, event_task, receiver_task):
                if task:
                    task.cancel()
            await asyncio.gather(*(t for t in (control_task, event_task, receiver_task) if t), return_exceptions=True)
            if receiver.returncode is None:
                try:
                    receiver.send_signal(signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(receiver.wait(), 5)
                except asyncio.TimeoutError:
                    receiver.kill()
                    await receiver.wait()
    log_text = log.read_text(errors='replace')
    if 'RECEIVER_PAIRING_PIN' in log_text and 'Receiver client pairing completed' not in log_text:
        print('Receiver-side PIN pairing did not finish; no automatic PIN relay is implemented.')
    if failure:
        print(f'Activation failed ({type(failure).__name__}): {failure}')
    streams = [p for p in state.glob('received.*') if p.stat().st_size]
    if not streams:
        print('NO_VIDEO: no received bitstream. No physical resolution or PNG result.')
        return 1
    if receiver.returncode or 'CAPTURE_ERROR' in log_text:
        raise RuntimeError('Receiver reported a capture error; incomplete stream retained for diagnosis')
    for stream in streams:
        report = verify_capture(stream, stream.with_suffix('.png'), getattr(args, 'frame_index', 300))
        import json
        report_file = stream.with_suffix('.report.json')
        with report_file.open('x') as output:
            json.dump(report, output, indent=2)
        print(json.dumps(report, indent=2))
    return 1 if failure else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', required=True, help='Use freshly discovered physical HomeView hostname/address')
    parser.add_argument('--frame-index', type=int, default=300, help='Zero-based screenshot frame (default: 300, skips startup; use 0 for first frame)')
    parser.add_argument('--show-pin', action='store_true', help='Display the temporary receiver PIN for entry on HomeView')
    parser.add_argument('--control-session', action='store_true', help='Experimental control SETUP and event channel')
    parser.add_argument('--command-protocol', choices=['HTTP/1.1', 'RTSP/1.0'], default='HTTP/1.1')
    parser.add_argument('--port', type=int, default=7000)
    parser.add_argument('--credentials', default=str(PACKAGE / 'homeview-pairing.private'))
    parser.add_argument('--seconds', type=int, choices=range(1, 241), default=240, metavar='1..240')
    args = parser.parse_args()
    if args.frame_index < 0:
        parser.error('--frame-index must be nonnegative')
    try:
        raise SystemExit(asyncio.run(capture(args)))
    except (*control.CONTROL_ERRORS, subprocess.SubprocessError) as error:
        parser.exit(1, f'Capture failed: {error}\n')
