"""Private JSON-lines bridge for the native Mac app; never reads system credentials.

Video is piped directly to FFmpeg. Only the latest unscaled PNG is retained.
stdout is structured UI events; receiver diagnostics/keys stay in a private run folder.
"""
import argparse
import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import socket
import struct
import sys
import tempfile
import uuid

import control

PACKAGE = Path(__file__).resolve().parent.parent
EVENTS = sys.stdout


def emit(kind, **values):
    print(json.dumps(dict(event=kind, **values)), file=EVENTS, flush=True)


async def read_png(reader):
    signature = await reader.readexactly(8)
    if signature != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Decoder returned invalid PNG framing')
    data = bytearray(signature)
    while True:
        header = await reader.readexactly(8)
        length, kind = struct.unpack('>I4s', header)
        if length > 64 * 1024 * 1024 or len(data) + length > 128 * 1024 * 1024:
            raise ValueError('Decoder frame exceeds size limit')
        data.extend(header)
        data.extend(await reader.readexactly(length + 4))
        if kind == b'IEND':
            if data[12:16] != b'IHDR':
                raise ValueError('Missing PNG dimensions')
            width, height = struct.unpack('>II', data[16:24])
            return bytes(data), width, height


async def ensure_credentials(host, port, credentials_path, pin_queue):
    if credentials_path.exists():
        credentials = control.parse_credentials(credentials_path.read_text().strip())
        if credentials.type not in (control.AuthenticationType.HAP, control.AuthenticationType.Legacy):
            raise ValueError('Fresh normal PIN pairing is required')
        return
    connection = await asyncio.wait_for(control.http_connect(host, port), 8)
    try:
        procedure = control.pair_setup(control.AuthenticationType.HAP,
            control.NamedPairingConnection(connection, 'HomeView Capture'))
        await asyncio.wait_for(procedure.start_pairing(), 15)
        emit('pairing_required', message='Enter the PIN displayed on HomeView.')
        pin = control.validate_pin(await asyncio.wait_for(pin_queue.get(), 180))
        credentials = await asyncio.wait_for(procedure.finish_pairing(str(uuid.uuid4()), pin, 'HomeView Capture'), 20)
        await asyncio.wait_for(control.verify_connection(credentials, connection), 15)
        with credentials_path.open('x') as output:
            os.chmod(credentials_path, 0o600)
            output.write(str(credentials))
        emit('status', message='HomeView pairing saved. Starting the receiver…')
    finally:
        connection.close()


async def run(args):
    os.umask(0o077)
    ffmpeg = args.ffmpeg or shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('FFmpeg is missing. Install the project dependencies before using Native Wi-Fi.')
    data_root = Path(args.data_dir).expanduser().resolve()
    data_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(data_root, 0o700)
    device_key = hashlib.sha256(args.host.rstrip('.').lower().encode()).hexdigest()[:24]
    credentials_path = data_root / ('pairing-' + device_key + '.private')
    receiver_path = args.receiver or str(PACKAGE / 'build/homeview-receiver')
    root = data_root / 'sessions'
    root.mkdir(mode=0o700, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix='session-', dir=root))
    emit('session', directory=str(state))
    stop = asyncio.Event()
    pin_queue = asyncio.Queue()
    children, tasks = [], []
    descriptors = []
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async def commands():
        reader = asyncio.StreamReader(limit=8192)
        protocol = asyncio.StreamReaderProtocol(reader)
        transport, _ = await loop.connect_read_pipe(lambda: protocol, sys.stdin)
        try:
            while line := await reader.readline():
                request = json.loads(line)
                if request.get('stop'):
                    stop.set()
                    return
                if isinstance(request.get('pin'), str):
                    await pin_queue.put(request['pin'])
            stop.set()  # Parent app closed or quit.
        finally:
            transport.close()

    async def frames(decoder):
        sequence = 0
        ready_frames = 0
        while True:
            try:
                data, width, height = await read_png(decoder.stdout)
            except asyncio.IncompleteReadError:
                if not stop.is_set():
                    emit('status', message='Video stream ended. Reconnect to resume.')
                return
            sequence += 1
            temporary = state / 'latest.tmp.png'
            temporary.write_bytes(data)
            temporary.replace(state / 'latest.png')
            source_index = (sequence - 1) * 6
            ready = source_index >= args.warmup_frames
            emit('frame' if ready else 'preview', path=str(state / 'latest.png'), width=width, height=height, sequence=sequence, source_frame_index=source_index)
            if ready:
                ready_frames += 1
            if args.limit_frames and ready_frames >= args.limit_frames:
                return

    async def session():
        host = args.host
        if not args.replay:
            addresses = await asyncio.wait_for(loop.getaddrinfo(host, args.port, family=socket.AF_INET, type=socket.SOCK_STREAM), 8)
            host = addresses[0][4][0]
            await ensure_credentials(host, args.port, credentials_path, pin_queue)
            video_read, video_write = os.pipe()
            descriptors.extend([video_read, video_write])
            decoder_input = os.fdopen(video_read, 'rb', buffering=0)
            descriptors.remove(video_read)
            decoder = await asyncio.create_subprocess_exec(
                ffmpeg, '-v', 'error', '-nostdin', '-probesize', '1048576', '-analyzeduration', '0',
                '-noautorotate', '-i', 'pipe:0', '-map', '0:v:0', '-an',
                '-vf', 'select=not(mod(n\\,6))',
                '-fps_mode', 'vfr', '-c:v', 'png', '-pix_fmt', 'rgb24', '-f', 'image2pipe', 'pipe:1',
                stdin=decoder_input, stdout=asyncio.subprocess.PIPE, stderr=log)
            decoder_input.close()
            children.append(decoder)
            receiver = await asyncio.create_subprocess_exec(
                str(receiver_path), str(state), '0', '--video-fd', str(video_write),
                pass_fds=(video_write,), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            children.append(receiver)
            os.close(video_write)
            descriptors.remove(video_write)
            ready = loop.create_future()

            async def receiver_events():
                while raw := await receiver.stdout.readline():
                    log.write(raw); log.flush()
                    line = raw.decode(errors='replace').strip()
                    match = re.fullmatch(r'RECEIVER_PAIRING_PIN ([0-9]{4})', line)
                    if match:
                        emit('receiver_pin', pin=match[1], message='Enter this code on HomeView.')
                    elif line == 'Receiver client pairing completed':
                        emit('status', message='Paired. Waiting for clear video frames…')
                    elif line.startswith('STREAM_HEADER_METADATA'):
                        emit('warming', message='Video received. Letting the image settle…')
                    elif line.startswith('CAPTURE_ERROR'):
                        raise RuntimeError('Receiver could not deliver video; see the private session log.')
                    match = re.search(r'LISTENING port=(\d+)', line)
                    if match and not ready.done():
                        ready.set_result(int(match[1]))
                if not ready.done():
                    ready.set_exception(RuntimeError('Receiver exited before listening'))
                return

            events_task = asyncio.create_task(receiver_events()); tasks.append(events_task)
            port = await asyncio.wait_for(ready, 10)
            request = argparse.Namespace(command='activate', host=host, port=args.port,
                credentials=str(credentials_path), receiver_port=port,
                seconds=86400, control_session=True, command_protocol='RTSP/1.0')
            async def activate():
                with contextlib.redirect_stdout(text_log):
                    await control.run(request)
            activation = asyncio.create_task(activate()); tasks.append(activation)
            frame_task = asyncio.create_task(frames(decoder)); tasks.append(frame_task)
            done, _ = await asyncio.wait((activation, events_task, frame_task), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
        else:
            decoder = await asyncio.create_subprocess_exec(
                ffmpeg, '-v', 'error', '-nostdin', '-noautorotate', '-i', str(Path(args.replay).resolve()),
                '-map', '0:v:0', '-an', '-vf', 'select=not(mod(n\\,6))',
                '-fps_mode', 'vfr', '-c:v', 'png', '-pix_fmt', 'rgb24', '-f', 'image2pipe', 'pipe:1',
                stdout=asyncio.subprocess.PIPE, stderr=log)
            children.append(decoder)
            await frames(decoder)

    with (state / 'receiver.log').open('xb') as log, (state / 'control.log').open('x') as text_log:
        try:
            command_task = asyncio.create_task(commands()); tasks.append(command_task)
            session_task = asyncio.create_task(session()); tasks.append(session_task)
            stop_task = asyncio.create_task(stop.wait()); tasks.append(stop_task)
            done, _ = await asyncio.wait((command_task, session_task, stop_task), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
        except Exception:
            import traceback
            traceback.print_exc(file=text_log)
            raise
        finally:
            stop.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for descriptor in descriptors:
                os.close(descriptor)
            for child in reversed(children):
                if child.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        child.terminate()
            async def reap(child):
                async def drain():
                    if child.stdout:
                        while await child.stdout.read(65536):
                            pass
                try:
                    await asyncio.wait_for(asyncio.gather(child.wait(), drain()), 5)
                except asyncio.TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        child.kill()
                    await asyncio.wait_for(asyncio.gather(child.wait(), drain()), 3)
            await asyncio.gather(*(reap(child) for child in reversed(children)))
    emit('stopped')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', default=str(Path.home() / 'Library/Application Support/HomeView Capture'))
    parser.add_argument('--receiver', help='Bundled receiver executable')
    parser.add_argument('--ffmpeg', help='Bundled decoder executable')
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--host', default='Living-Room-HomeView.local')
    parser.add_argument('--port', type=int, default=7000)
    parser.add_argument('--warmup-frames', type=int, default=300)
    parser.add_argument('--replay', help='Offline verification only: decode an existing real bitstream')
    parser.add_argument('--limit-frames', type=int, default=0)
    args = parser.parse_args()
    try:
        if args.self_test:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from srptools import SRPContext
            key = Ed25519PrivateKey.generate()
            key.public_key().verify(key.sign(b'HomeView self-test'), b'HomeView self-test')
            assert control.validate_pin('0355') == '0355'
            emit('self_test', ok=True)
        else:
            asyncio.run(run(args))
    except Exception as error:
        message = str(error) or type(error).__name__
        if getattr(error, 'errno', None) == 65:
            message = 'Allow HomeView Capture in System Settings → Privacy & Security → Local Network, then reconnect.'
        emit('error', message=message)
        raise SystemExit(1)
