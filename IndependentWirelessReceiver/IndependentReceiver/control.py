"""Experimental reverse-screen activation using fresh, normal AirPlay PIN pairing.

Does not read system pairing credentials. Activation payload is experimental;
a successful command response alone does not establish native capture resolution.
"""
import argparse
import asyncio
import getpass
import json
import os
from pathlib import Path
import plistlib
import socket
import uuid

from pyatv import exceptions
from pyatv.auth.hap_channel import setup_channel
from pyatv.protocols.airplay.channels import EventChannel
from pyatv.support.rtsp import RtspSession
from pyatv.auth.hap_pairing import AuthenticationType, parse_credentials
from pyatv.protocols.airplay.auth import pair_setup, verify_connection
from pyatv.support.http import http_connect


# Keep in sync with receiver.cpp and NativeWirelessCapture.swift.
SUPPORTED_MODELS = {'HomeAccessory17,1', 'HomeAccessory17,2'}

CONTROL_ERRORS = (OSError, asyncio.TimeoutError, ValueError, RuntimeError,
                  exceptions.AuthenticationError, exceptions.PairingError,
                  exceptions.InvalidCredentialsError, exceptions.ProtocolError,
                  exceptions.InvalidResponseError, exceptions.ConnectionFailedError,
                  exceptions.ConnectionLostError, exceptions.BackOffError)


class NamedPairingConnection:
    """Supply the client name before newer devices present their PIN UI.

    Scoped compatibility adapter for pyatv 0.18.0; see upstream PR #2894.
    Does not alter global headers, authentication type, or pair verification.
    """
    def __init__(self, connection, name):
        self.connection = connection
        self.name = name

    async def post(self, path, **kwargs):
        if path in ('/pair-pin-start', '/pair-setup'):
            kwargs['headers'] = {**(kwargs.get('headers') or {}),
                                 'X-Apple-Client-Name': self.name}
        return await self.connection.post(path, **kwargs)


def validate_pin(pin):
    if not pin or not pin.isascii() or not pin.isdecimal():
        raise ValueError('PIN must contain ASCII digits')
    return pin  # Leading zeroes are part of the SRP password.


def activation(port, receiver_info=None):
    if not 1 <= port <= 65535:
        raise ValueError('Receiver port must be 1–65535')
    if not isinstance(receiver_info, dict):
        raise ValueError('Actual independent receiver metadata is required')
    fields = {'deviceID': 'deviceID', 'deviceName': 'name', 'deviceModel': 'model',
              'features': 'features', 'airPlayVersion': 'sourceVersion', 'publicKey': 'pk'}
    params = {target: receiver_info[source] for target, source in fields.items()}
    if not isinstance(params['publicKey'], bytes) or len(params['publicKey']) != 32:
        raise ValueError('Receiver must advertise its own 32-byte public key')
    # Native advertiser metadata stores the TXT pk field as a hex CFString,
    # unlike the binary pk value in RTSP /info (macOS 27.3 parser inspected).
    params['publicKey'] = params['publicKey'].hex()
    params.update(NetworkPort=port, IsValeria=True)
    # Native APAdvertiserInfo names differ from GET /info names. NetworkAddress
    # is added by the physical receiver from the authenticated connection peer.
    return {'type': 'APValeria', 'params': params}


async def read_receiver_info(port):
    connection = await asyncio.wait_for(http_connect('127.0.0.1', port), 5)
    try:
        response = await connection.send_and_receive(
            'GET', '/info', protocol='RTSP/1.0',
            headers={'CSeq': '1', 'User-Agent': 'AirPlay/320.20'})
        return plistlib.loads(response.body)
    finally:
        connection.close()


async def setup_control_session(connection, verifier, receiver_info):
    """Experimental control-only SETUP, following pinned pyatv AP2Session.

    The event channel uses keys derived from this fresh verified session. No
    remote-control data stream or media command is needed for this experiment.
    """
    # pyatv 0.18.0's HAP event channel unpacks an IPv4 socket pair and its
    # RTSP URI formatter does not bracket IPv6. Keep this optional path explicit.
    if ':' in connection.remote_ip:
        raise ValueError('Control-session experiment requires a freshly resolved IPv4 address')
    rtsp = RtspSession(connection)
    response = await rtsp.setup(body={
        'isRemoteControlOnly': True, 'timingProtocol': 'None',
        'sourceVersion': '550.10', 'osName': 'macOS', 'model': 'Mac',
        'deviceID': receiver_info['deviceID'], 'macAddress': receiver_info['deviceID'],
        'sessionUUID': str(uuid.uuid4()).upper(), 'name': 'HomeView Capture',
    })
    result = plistlib.loads(response.body)
    port = result.get('eventPort')
    if type(port) is not int or not 1 <= port <= 65535:
        raise RuntimeError('Control SETUP did not return a valid event port')
    transport, _ = await asyncio.wait_for(setup_channel(
        EventChannel, verifier, connection.remote_ip, port,
        'Events-Salt', 'Events-Read-Encryption-Key', 'Events-Write-Encryption-Key'), 8)
    try:
        await rtsp.record()
    except BaseException:
        transport.close()
        raise
    print('Experimental control SETUP, encrypted event channel, and RECORD completed.')
    return rtsp, transport


async def run(args):
    os.umask(0o077)
    credentials_path = Path(args.credentials).expanduser()
    if args.command == 'pair' and credentials_path.exists():
        raise FileExistsError('Credentials already exist; choose a fresh --credentials path')
    if args.command == 'activate':
        credentials = parse_credentials(credentials_path.read_text().strip())
        if credentials.type not in (AuthenticationType.HAP, AuthenticationType.Legacy):
            raise ValueError('Activation requires credentials from normal PIN pairing')
    host = args.host
    if args.command == 'activate' and getattr(args, 'control_session', False):
        addresses = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
            host, args.port, family=socket.AF_INET, type=socket.SOCK_STREAM), 8)
        host = addresses[0][4][0]
        print(f'Control-session target freshly resolved to IPv4: {host}', flush=True)
    connection = await asyncio.wait_for(http_connect(host, args.port), 8)
    event_transport = None
    rtsp = None
    try:
        if args.command == 'probe':
            try:
                response = await connection.send_and_receive('GET', '/info', headers={'User-Agent': 'AirPlay/320.20'}, allow_error=True)
            except exceptions.AuthenticationError:
                # pyatv 0.18.0 raises on HTTP 403 even with allow_error=True.
                print('Physical device reachable: /info requires authentication (HTTP 403).')
                return
            print(f'Physical device reachable: HTTP {response.code}')
            if response.code == 200:
                info = plistlib.loads(response.body)
                print(json.dumps({k: info.get(k) for k in ('name', 'model', 'sourceVersion')}, indent=2))
            return
        if args.command == 'pair':
            procedure = pair_setup(AuthenticationType.HAP, NamedPairingConnection(connection, 'HomeView Capture'))
            await procedure.start_pairing()
            pin = await asyncio.to_thread(getpass.getpass, 'PIN shown on physical HomeView: ')
            pin = validate_pin(pin)
            credentials = await procedure.finish_pairing(str(uuid.uuid4()), pin, 'HomeView Capture')
            await asyncio.wait_for(verify_connection(credentials, connection), 15)
            # Refuse to overwrite existing credentials accidentally.
            with credentials_path.open('x') as output:
                os.chmod(credentials_path, 0o600)
                output.write(str(credentials))
            print(f'Fresh pairing saved privately to {credentials_path}')
            return
        verifier = await asyncio.wait_for(verify_connection(credentials, connection), 15)
        info_response = await connection.send_and_receive('GET', '/info', headers={'User-Agent': 'AirPlay/320.20'})
        info = plistlib.loads(info_response.body)
        if info.get('model') not in SUPPORTED_MODELS:
            raise ValueError('Authenticated target is not the physical HomeView model')
        print(f"Authenticated HomeView metadata: model={info['model']} canRecordScreenStream={info.get('canRecordScreenStream')}")
        print('Authenticated control connection verified; requesting experimental activation.')
        receiver_info = await read_receiver_info(args.receiver_port)
        payload = activation(args.receiver_port, receiver_info)
        command_protocol = getattr(args, 'command_protocol', 'HTTP/1.1')
        if getattr(args, 'control_session', False):
            rtsp, event_transport = await setup_control_session(connection, verifier, receiver_info)
            command_protocol = 'RTSP/1.0'
            response = await rtsp.exchange('POST', uri='/command', body=payload, allow_error=True)
        else:
            response = await connection.send_and_receive('POST', '/command', protocol=command_protocol,
                body=plistlib.dumps(payload, fmt=plistlib.FMT_BINARY),
                headers={'Content-Type': 'application/x-apple-binary-plist', 'User-Agent': 'AirPlay/320.20',
                         **({'CSeq': '1'} if command_protocol == 'RTSP/1.0' else {})}, allow_error=True)
        print(f'Experimental APValeria command: {command_protocol} {response.code}; this is not evidence of video or resolution.')
        if response.body:
            try:
                result = plistlib.loads(response.body)
                if isinstance(result, dict):
                    print('Response field names:', ', '.join(sorted(result)))
                    for key in ('status', 'errorCode'):
                        if isinstance(result.get(key), int):
                            print(f'{key}={result[key]}')
            except (ValueError, plistlib.InvalidFileException):
                print(f'Non-plist response body: {len(response.body)} bytes (not logged)')
        if response.code != 200:
            raise RuntimeError(f'Activation rejected: HTTP {response.code}')
        if response.code == 200:
            if rtsp:
                deadline = asyncio.get_running_loop().time() + args.seconds
                while asyncio.get_running_loop().time() < deadline:
                    await rtsp.feedback()
                    await asyncio.sleep(min(2, max(0, deadline - asyncio.get_running_loop().time())))
            else:
                await asyncio.sleep(args.seconds)
    finally:
        if event_transport:
            event_transport.close()
        connection.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['probe', 'pair', 'activate'])
    parser.add_argument('--host', required=True, help='Physical HomeView IP or hostname')
    parser.add_argument('--port', type=int, default=7000)
    parser.add_argument('--credentials', default='homeview-pairing.private')
    parser.add_argument('--control-session', action='store_true', help='Experimental control SETUP, event channel and RTSP command')
    parser.add_argument('--command-protocol', choices=['HTTP/1.1', 'RTSP/1.0'], default='HTTP/1.1')
    parser.add_argument('--receiver-port', type=int, default=0)
    parser.add_argument('--seconds', type=int, choices=range(1,301), default=60, metavar='1..300')
    args = parser.parse_args()
    if args.command == 'activate' and not 1 <= args.receiver_port <= 65535:
        parser.error('Receiver port must be 1–65535')
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        parser.exit(130, 'Pairing/capture cancelled.\n')
    except CONTROL_ERRORS as error:
        parser.exit(1, f'Operation failed: {error}\n' + ('Check Local Network access for the responsible parent app as well as Python. Run diagnose_network.py from this context and Terminal to compare; errno 65 alone does not identify the cause.\n' if getattr(error, 'errno', None) == 65 else ''))
