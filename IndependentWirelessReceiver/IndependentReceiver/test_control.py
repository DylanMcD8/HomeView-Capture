"""Regressions for PINs, credential preflight, and unscaled capture validation."""
import argparse
import asyncio
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
import control
from verify_capture import verify_capture


class ControlTests(unittest.TestCase):
    def test_leading_zero_pin_is_srp_password(self):
        # Exercise pyatv's real SRP constructor: decimal conversion changes the secret.
        from pyatv.protocols.airplay.srp import LegacySRPAuthHandler, new_credentials
        from srptools import SRPContext
        with patch('pyatv.protocols.airplay.srp.AtvSRPContext', wraps=SRPContext) as context:
            handler = LegacySRPAuthHandler(new_credentials())
            handler.initialize()
            handler.step1('test-client', control.validate_pin('0007'))
            self.assertEqual(context.call_args.args[1], '0007')

    def test_reject_invalid_pin(self):
        for pin in ('', '１２３４', '12 34', '-123'):
            with self.assertRaises(ValueError):
                control.validate_pin(pin)

    def test_existing_credentials_fail_before_network(self):
        with tempfile.TemporaryDirectory() as root:
            credentials = Path(root) / 'key.private'
            credentials.write_text('test-placeholder')
            args = argparse.Namespace(command='pair', credentials=str(credentials))
            with patch('control.http_connect') as connect:
                with self.assertRaises(FileExistsError):
                    asyncio.run(control.run(args))
                connect.assert_not_called()
            self.assertEqual(credentials.read_text(), 'test-placeholder')

    def test_port_limits(self):
        for port in (0, -1, 65536):
            with self.assertRaises(ValueError):
                control.activation(port)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class CaptureTests(unittest.TestCase):
    def test_visible_pixels_not_macroblock_padding(self):
        # Synthetic fixtures are local tests, never evidence of physical capture.
        with tempfile.TemporaryDirectory() as root:
            for size in (1080, 1088):
                source = Path(root) / f'synthetic-{size}.h264'
                output = source.with_suffix('.png')
                subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi',
                                '-i', f'testsrc2=size={size}x{size}:rate=1', '-frames:v', '1',
                                '-c:v', 'libx264', '-preset', 'ultrafast', '-f', 'h264', str(source)],
                               check=True, capture_output=True, timeout=30)
                report = verify_capture(source, output)
                self.assertEqual(report['png_size'], [size, size])
                self.assertEqual(report['decoded_frame_is_1088_square'], size == 1088)
                self.assertTrue(report['decoded_rgb_pixels_preserved'])
                with self.assertRaises(FileExistsError):
                    verify_capture(source, output)

    def test_selected_frame_is_correct_and_missing_frame_fails(self):
        # Two different synthetic frames expose off-by-one or ignored selection.
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / 'synthetic-colors.h264'
            pixels = bytes((255, 0, 0)) * (64 * 64) + bytes((0, 0, 255)) * (64 * 64)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
                            '-video_size', '64x64', '-framerate', '1', '-i', 'pipe:0',
                            '-frames:v', '2', '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p',
                            '-f', 'h264', str(source)], input=pixels, check=True, capture_output=True, timeout=30)
            for index in (0, 1):
                output = Path(root) / f'frame-{index}.png'
                report = verify_capture(source, output, index)
                self.assertEqual(report['selected_frame_index'], index)
                self.assertEqual(report['decoded_frame_size'], [64, 64])
                raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(output), '-frames:v', '1',
                                      '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'],
                                     check=True, capture_output=True, timeout=30).stdout
                red, green, blue = raw[:3]
                self.assertLess(green, 10)
                self.assertGreater(red if index == 0 else blue, 240)
                self.assertLess(blue if index == 0 else red, 10)
            for index in (-1, 2):
                output = Path(root) / f'invalid-{index}.png'
                with self.assertRaises(ValueError):
                    verify_capture(source, output, index)
                self.assertFalse(output.exists())

    def test_empty_capture_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / 'empty.h264'
            source.touch()
            with self.assertRaises(ValueError):
                verify_capture(source, source.with_suffix('.png'))


class CaptureLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_pin_preserves_zeroes_and_waits_for_complete_line(self):
        import capture, contextlib, io
        for show_pin in (False, True):
            with self.subTest(show_pin=show_pin), tempfile.TemporaryDirectory() as root:
                log = Path(root) / 'receiver.log'
                log.write_text('RECEIVER_PAIRING_PIN 00')
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    task = asyncio.create_task(capture.report_receiver_events(log, show_pin))
                    try:
                        await asyncio.sleep(0.25)
                        self.assertEqual(output.getvalue(), '')
                        with log.open('a') as f:
                            f.write('07\nRECEIVER_PAIRING_PIN 0007\nReceiver client pairing completed\nprivate key: must not be printed\n')
                        await asyncio.sleep(0.25)
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                self.assertIn('completed receiver-side PIN pairing', output.getvalue())
                self.assertEqual(output.getvalue().count('0007'), 1 if show_pin else 0)
                self.assertNotIn('private key:', output.getvalue())

    async def test_receiver_exit_cancels_control_connection(self):
        import capture
        from pyatv.protocols.airplay.srp import new_credentials
        real_binary = capture.PACKAGE / 'build/homeview-receiver'
        spawn = asyncio.create_subprocess_exec
        cancelled = asyncio.Event()
        async def short_receiver(*args, **kwargs):
            return await spawn(*args[:-1], '1', **kwargs)
        async def held_control(args):
            try:
                await asyncio.sleep(60)
            finally:
                cancelled.set()
        with tempfile.TemporaryDirectory() as root:
            package = Path(root)
            (package / 'build').mkdir()
            (package / 'build/homeview-receiver').symlink_to(real_binary)
            credentials = package / 'test.private'
            credentials.write_text(str(new_credentials()))
            args = argparse.Namespace(credentials=str(credentials), seconds=60,
                                      host='127.0.0.1', port=7000)
            with patch.object(capture, 'PACKAGE', package), patch.object(
                    capture.asyncio, 'create_subprocess_exec', short_receiver), patch.object(
                    control, 'run', held_control):
                result = await asyncio.wait_for(capture.capture(args), 5)
            self.assertEqual(result, 1)
            self.assertTrue(cancelled.is_set())
            self.assertIn('FINISHED videoPackets=0', next((package / 'captures').glob('*/receiver.log')).read_text())

    async def test_control_session_encrypted_events_and_cleanup(self):
        import plistlib
        from pyatv.auth.hap_session import HAPSession
        from pyatv.support.http import http_connect
        from types import SimpleNamespace
        # A real local RTSP peer and encrypted event socket exercise framing,
        # event responses, and cleanup when RECORD fails after opening a channel.
        for record_status in (200, 500):
            with self.subTest(record_status=record_status):
                closed = asyncio.get_running_loop().create_future()
                replied = asyncio.get_running_loop().create_future()
                requests = []
                async def events(reader, writer):
                    cipher = HAPSession()
                    cipher.enable(b'B' * 32, b'A' * 32)
                    try:
                        writer.write(cipher.encrypt(b'POST /event RTSP/1.0\r\nCSeq: 7\r\nContent-Length: 0\r\n\r\n'))
                        await writer.drain()
                        reply = b''
                        while b'\r\n\r\n' not in reply:
                            data = await reader.read(4096)
                            if not data:
                                break
                            reply += cipher.decrypt(data)
                        replied.set_result(reply)
                        await reader.read()
                    finally:
                        writer.close()
                        await writer.wait_closed()
                        closed.set_result(True)
                event_server = await asyncio.start_server(events, '127.0.0.1', 0)
                async def rtsp_peer(reader, writer):
                    try:
                        for method in ('SETUP', 'RECORD'):
                            header = (await reader.readuntil(b'\r\n\r\n')).decode()
                            fields = dict(line.split(': ', 1) for line in header.split('\r\n')[1:] if ': ' in line)
                            body = await reader.readexactly(int(fields.get('Content-Length', 0)))
                            requests.append((header.split()[0], body))
                            payload = plistlib.dumps({'eventPort': event_server.sockets[0].getsockname()[1]}, fmt=plistlib.FMT_BINARY) if method == 'SETUP' else b''
                            code = 200 if method == 'SETUP' else record_status
                            writer.write(f"RTSP/1.0 {code} Test\r\nCSeq: {fields['CSeq']}\r\nContent-Length: {len(payload)}\r\n\r\n".encode() + payload)
                            await writer.drain()
                    finally:
                        writer.close()
                        await writer.wait_closed()
                server = await asyncio.start_server(rtsp_peer, '127.0.0.1', 0)
                connection = await http_connect('127.0.0.1', server.sockets[0].getsockname()[1])
                transport = None
                verifier = SimpleNamespace(encryption_keys=lambda *args: (b'A' * 32, b'B' * 32))
                try:
                    if record_status == 200:
                        _, transport = await control.setup_control_session(connection, verifier, {'deviceID': '02:00:00:00:00:01'})
                        reply = await asyncio.wait_for(replied, 2)
                        self.assertIn(b'200 OK', reply)
                        self.assertIn(b'CSeq: 7', reply)
                        transport.close()
                    else:
                        with self.assertRaises(control.exceptions.HttpError):
                            await control.setup_control_session(connection, verifier, {'deviceID': '02:00:00:00:00:01'})
                    await asyncio.wait_for(closed, 2)
                    self.assertEqual([r[0] for r in requests], ['SETUP', 'RECORD'])
                    self.assertTrue(plistlib.loads(requests[0][1])['isRemoteControlOnly'])
                finally:
                    if transport:
                        transport.close()
                    connection.close()
                    server.close()
                    event_server.close()
                    await server.wait_closed()
                    await event_server.wait_closed()

    async def test_http403_probe_is_reachable_not_network_failure(self):
        import contextlib, io
        async def forbidden(reader, writer):
            await reader.readuntil(b'\r\n\r\n')
            writer.write(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        server = await asyncio.start_server(forbidden, '127.0.0.1', 0)
        try:
            args = argparse.Namespace(command='probe', credentials='unused.private',
                                      host='127.0.0.1', port=server.sockets[0].getsockname()[1])
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                await control.run(args)
            self.assertIn('reachable', output.getvalue())
            self.assertIn('HTTP 403', output.getvalue())
        finally:
            server.close()
            await server.wait_closed()

    async def test_client_name_only_on_pairing_requests_without_mutating_headers(self):
        from pyatv.protocols.airplay.auth.hap import _AIRPLAY_HEADERS
        from pyatv.support.http import http_connect
        captured = []
        async def receive(reader, writer):
            try:
                for _ in range(5):
                    request = (await reader.readuntil(b'\r\n\r\n')).decode()
                    captured.append(request)
                    writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n')
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
        server = await asyncio.start_server(receive, '127.0.0.1', 0)
        connection = await http_connect('127.0.0.1', server.sockets[0].getsockname()[1])
        original = dict(_AIRPLAY_HEADERS)
        adapter = control.NamedPairingConnection(connection, 'HomeView Capture Lab')
        try:
            for path in ('/pair-pin-start', '/pair-setup', '/pair-setup', '/pair-setup', '/pair-verify'):
                await adapter.post(path, headers=_AIRPLAY_HEADERS)
            self.assertEqual(_AIRPLAY_HEADERS, original)
            for request in captured[:4]:
                self.assertIn('X-Apple-Client-Name: HomeView Capture Lab', request)
            self.assertNotIn('X-Apple-Client-Name:', captured[4])
        finally:
            connection.close()
            server.close()
            await server.wait_closed()

    async def test_activation_failure_stops_real_receiver_and_reports_no_video(self):
        import capture
        from pyatv.protocols.airplay.srp import new_credentials
        real_binary = capture.PACKAGE / 'build/homeview-receiver'
        with tempfile.TemporaryDirectory() as root:
            package = Path(root)
            (package / 'build').mkdir()
            (package / 'build/homeview-receiver').symlink_to(real_binary)
            credentials = package / 'test.private'
            credentials.write_text(str(new_credentials()))
            args = argparse.Namespace(credentials=str(credentials), seconds=1,
                                      host='127.0.0.1', port=7000)
            with patch.object(capture, 'PACKAGE', package), patch.object(
                    control, 'run', AsyncMock(side_effect=RuntimeError('synthetic rejection'))):
                result = await capture.capture(args)
            self.assertEqual(result, 1)
            logs = list((package / 'captures').glob('*/receiver.log'))
            self.assertEqual(len(logs), 1)
            self.assertIn('FINISHED videoPackets=0', logs[0].read_text())
            self.assertFalse(list((package / 'captures').glob('*/*.png')))


if __name__ == '__main__':
    unittest.main()
