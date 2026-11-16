"""Inspect/decode an actual received bitstream without scaling or rotation.

Reports a selected decoded frame, never an advertised/coded canvas as success.
Requires ffprobe and ffmpeg. Input must be a completed capture, not a growing file.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def run(command):
    return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout


def verify_capture(source, output, frame_index=0):
    if type(frame_index) is not int or frame_index < 0:
        raise ValueError('Frame index must be a nonnegative integer')
    source, output = Path(source).resolve(), Path(output).absolute()
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError('No received video: input is missing or empty')
    if output.exists():
        raise FileExistsError('Refusing to overwrite PNG output')
    info = json.loads(run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                          '-read_intervals', f'%+#{frame_index + 20}', '-show_streams', '-show_frames',
                          '-of', 'json', str(source)]))
    frames = info.get('frames', [])
    streams = info.get('streams', [])
    if not frames or not streams:
        raise ValueError('No decodable video frame; metadata alone is insufficient')
    if frame_index >= len(frames):
        raise ValueError(f'Frame {frame_index} is unavailable; only {len(frames)} frames decoded')
    selected, stream = frames[frame_index], streams[0]
    dimensions = selected['width'], selected['height']
    selection = ['-vf', f'select=eq(n\\,{frame_index})'] if frame_index else []
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='.homeview-decode-', dir=output.parent) as work:
        png = Path(work) / 'frame.png'
        run(['ffmpeg', '-v', 'error', '-nostdin', '-noautorotate', '-i', str(source),
             '-map', '0:v:0', *selection, '-frames:v', '1', '-c:v', 'png', '-pix_fmt', 'rgb24', str(png)])
        data = png.read_bytes()
        if data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
            raise ValueError('Decoder output is not a PNG')
        png_size = struct.unpack('>II', data[16:24])
        if png_size != dimensions:
            raise ValueError(f'Decoded frame {dimensions} differs from PNG {png_size}')
        # Same RGB conversion on both sides; proves PNG preserves decoded pixels.
        raw_args = ['-map', '0:v:0', '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']
        source_pixels = run(['ffmpeg', '-v', 'error', '-nostdin', '-noautorotate', '-i', str(source), *selection, *raw_args])
        png_pixels = run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(png), *raw_args])
        if len(source_pixels) != dimensions[0] * dimensions[1] * 3 or source_pixels != png_pixels:
            raise ValueError('PNG pixel round-trip differs from decoded RGB frame')
        # Exclusive creation also protects against races and symlink replacement.
        with output.open('xb') as destination:
            destination.write(data)
    report = {
        'codec': stream.get('codec_name'),
        'coded_size': [stream.get('coded_width'), stream.get('coded_height')],
        'selected_frame_index': frame_index, 'decoded_frame_size': list(dimensions),
        'png_size': list(png_size),
        'decoded_frame_is_1088_square': dimensions == (1088, 1088),
        'decoded_rgb_pixels_preserved': True,
        'rgb_sha256': hashlib.sha256(source_pixels).hexdigest(),
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'png': str(output),
    }
    if frame_index == 0:
        report['first_decoded_frame'] = list(dimensions)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frame-index', type=int, default=0, help='Zero-based decoded frame index; no scaling or enhancement')
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify_capture(args.source, args.output, args.frame_index), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Capture verification failed: {error}\n')
