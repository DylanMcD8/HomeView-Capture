"""Read-only diagnosis of the current process's HomeView network access.

No permission resets, credential access, proxying, or system changes. The optional
macOS responsibility lookup is diagnostic-only and may be unavailable on other
OS versions. Run this from the failing app context and Terminal for comparison.
"""
import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor


def process_identity():
    result = {'python': sys.executable, 'base_python': getattr(sys, '_base_executable', None)}
    if sys.platform == 'darwin':
        try:
            library = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
            lookup = library.responsibility_get_pid_responsible_for_pid
            lookup.argtypes = [ctypes.c_int]
            lookup.restype = ctypes.c_int
            responsible = lookup(os.getpid())
            if responsible > 0:
                result['responsible_pid'] = responsible
                result['responsible_process'] = subprocess.check_output(
                    ['/bin/ps', '-p', str(responsible), '-o', 'comm='],
                    text=True, timeout=3).strip()
        except (AttributeError, OSError, subprocess.SubprocessError):
            result['responsible_process'] = 'unavailable'
    return result


def probe(entry):
    family, kind, protocol, _, address = entry
    started = time.monotonic()
    result = {'address': list(address)}
    with socket.socket(family, kind, protocol) as connection:
        connection.settimeout(3)
        try:
            connection.connect(address)
            result['connected'] = True
        except OSError as error:
            result.update(connected=False, errno=error.errno, error=str(error))
    result['elapsed_seconds'] = round(time.monotonic() - started, 3)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', required=True)
    parser.add_argument('--port', type=int, default=7000)
    args = parser.parse_args()
    report = process_identity()
    try:
        addresses = list(dict.fromkeys(socket.getaddrinfo(args.host, args.port, type=socket.SOCK_STREAM)))
        with ThreadPoolExecutor(max_workers=8) as pool:
            report['connections'] = list(pool.map(probe, addresses))
    except OSError as error:
        report['resolution_error'] = str(error)
    print(json.dumps(report, indent=2))
