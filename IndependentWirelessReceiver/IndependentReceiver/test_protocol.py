"""Integration check: actual RTSP metadata and ordinary PIN pairing, no real device."""
import asyncio, os, pathlib, plistlib, re, subprocess, tempfile
from control import activation
from pyatv.auth.hap_pairing import AuthenticationType
from pyatv.protocols.airplay.auth import pair_setup, pair_verify
from pyatv.support.http import http_connect
async def main():
    binary=os.environ.get('HOMEVIEW_RECEIVER_BINARY', str(pathlib.Path(__file__).resolve().parent.parent/'build/homeview-receiver'))
    with tempfile.TemporaryDirectory(prefix='homeview-receiver-test-') as state:
        log=pathlib.Path(state)/'test.log'
        with log.open('w') as output:
            proc=subprocess.Popen([binary,state,'45'],stdout=output,stderr=output)
            connection=None
            try:
                for _ in range(50):
                    match=re.search(r'LISTENING port=(\d+)',log.read_text())
                    if match: break
                    await asyncio.sleep(.1)
                assert match, 'receiver did not listen'
                connection=await http_connect('127.0.0.1',int(match[1]))
                original=connection.send_and_receive
                async def rtsp(method,uri,**kwargs):
                    kwargs['protocol']='RTSP/1.0'
                    if uri == '/pair-setup-pin': kwargs['content_type']='application/x-apple-binary-plist'
                    kwargs['headers']={**(kwargs.get('headers') or {}),'CSeq':'1'}
                    return await original(method,uri,**kwargs)
                connection.send_and_receive=rtsp
                info=plistlib.loads((await connection.get('/info')).body)
                assert info['name'] == 'HomeView Capture'
                display=info['displays'][0]
                assert (display['widthPixels'],display['heightPixels'])==(1088,1088)
                print('PASS: actual RTSP response advertises 1088x1088')
                payload=activation(int(match[1]),info)
                params=payload['params']
                assert params['deviceName']==info['name'] and params['deviceModel']==info['model']
                assert bytes.fromhex(params['publicKey'])==info['pk'] and len(params['publicKey'])==64
                assert 'name' not in params and 'model' not in params
                print('PASS: native activation fields use this receiver metadata and public key')
                pairing=pair_setup(AuthenticationType.Legacy,connection)
                await pairing.start_pairing()
                match=re.search(r'RECEIVER_PAIRING_PIN (\d+)',log.read_text())
                assert match, 'no PIN challenge'
                credentials=await pairing.finish_pairing('0123456789ABCDEF',match[1],'HomeView Receiver Test')
                await pair_verify(credentials,connection).verify_credentials()
                print('PASS: normal PIN setup and cryptographic pair verification')
            finally:
                if connection:connection.close()
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':asyncio.run(main())
