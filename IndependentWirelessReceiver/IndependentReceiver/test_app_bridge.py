"""Offline app-bridge checks; synthetic fixtures never count as physical evidence."""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from app_bridge import read_png
from verify_capture import verify_capture


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_truncated_and_invalid_png_fails(self):
        for data in (b'wrongPNG', b'\x89PNG\r\n\x1a\n'):
            reader = asyncio.StreamReader()
            reader.feed_data(data); reader.feed_eof()
            with self.assertRaises((ValueError, asyncio.IncompleteReadError)):
                await read_png(reader)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    async def test_warmup_frame_pixels_and_subprocess_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'synthetic.h264'
            pixels = bytes((255, 0, 0)) * (64 * 64 * 6) + bytes((0, 0, 255)) * (64 * 64 * 6)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
                '-video_size', '64x64', '-framerate', '30', '-i', 'pipe:0', '-frames:v', '12',
                '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p', '-f', 'h264', str(source)],
                input=pixels, capture_output=True, check=True, timeout=30)
            expected = Path(folder) / 'selected.png'
            verify_capture(source, expected, 6)
            process = await asyncio.create_subprocess_exec(sys.executable,
                str(Path(__file__).with_name('app_bridge.py')), '--replay', str(source),
                '--warmup-frames', '6', '--limit-frames', '1', '--data-dir', str(Path(folder) / 'state'), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            events = []
            try:
                async def collect():
                    while line := await process.stdout.readline(): events.append(json.loads(line))
                    return await process.wait()
                self.assertEqual(await asyncio.wait_for(collect(), 20), 0)
                previews = [e for e in events if e['event'] == 'preview']
                self.assertEqual(len(previews), 1)
                self.assertEqual(previews[0]['source_frame_index'], 0)
                frames = [e for e in events if e['event'] == 'frame']
                self.assertEqual(frames[0]['source_frame_index'], 6)
                self.assertEqual(len(frames), 1)
                self.assertEqual((frames[0]['width'], frames[0]['height']), (64, 64))
                self.assertEqual(Path(frames[0]['path']).read_bytes(), expected.read_bytes())
                self.assertEqual(events[-1]['event'], 'stopped')
            finally:
                process.stdin.close()
                if process.returncode is None:
                    process.kill(); await process.wait()

if __name__ == '__main__':
    unittest.main()
