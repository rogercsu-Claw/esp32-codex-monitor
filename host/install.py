"""Install on the known Orbit board. Pairing and Wi-Fi provisioning stay on USB."""
from pathlib import Path
import argparse
import json
import socket
from private import PENDING, load, pair_key
from device import BOARD, Device
from identity import identity
from protocol import image_wire
from display import render_message

ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",required=True)
    p.add_argument("--host")
    p.add_argument("--restore",action="store_true")
    args=p.parse_args()
    provision = PENDING.exists() and not args.restore
    with Device(args.port, pairing=provision) as dev:
        if args.restore:
            dev.run("""if 'orbit-original.py' in os.listdir():
 with open('orbit-original.py','rb') as src,open('stage.tmp','wb') as dest:
  dest.write(src.read())
 os.rename('stage.tmp','main.py')
else:
 assert 'empty-original.flag' in os.listdir()
 if 'main.py' in os.listdir():
  with open('main.py','rb') as f: assert b'monitor.run()' in f.read()
  os.remove('main.py')
import esp32
try:
 n=esp32.NVS('cxround')
 n.erase_key('setup')
 n.commit()
except OSError:pass""")
            BOARD.unlink(missing_ok=True)
            print('Original startup state restored')
            return
        if provision:
            values=json.loads(load(PENDING))
            if not args.host:
                raise ValueError("Supply the computer LAN address with --host")
            socket.inet_aton(args.host)
            values.extend([args.host,pair_key().hex()])
        else:
            dev.run("import esp32; n=esp32.NVS('cxround'); n.get_blob('setup',bytearray(600))")
        dev.run("""import deflate, network, ssl, esp32
files=os.listdir()
if 'orbit-original.py' not in files and 'empty-original.flag' not in files:
 if 'main.py' in files:
  with open('main.py','rb') as f: original=f.read()
  assert b'Orbit' in original
  with open('orbit.tmp','wb') as f: f.write(original)
  with open('orbit.tmp','rb') as f: assert f.read()==original
  os.rename('orbit.tmp','orbit-original.py')
  del original
 else:
  assert 'monitor.py' not in files
  with open('empty-original.flag','wb') as f: f.write(b'1')
gc.collect()""")
        print('Original startup state retained',flush=True)
        for file,title,body in [
            ('joining','正在连接','正在通过 Wi-Fi 同步电脑任务'),
            ('offline','连接中断','正在重新连接电脑。请确认电脑和圆屏在同一局域网。'),
            ('nowifi','Wi-Fi 未连接','正在重试，请检查无线网络。')]:
            dev.transfer(file+'.z',image_wire(render_message(title,body))[2:])
        dev.transfer('monitor.der',identity())
        dev.transfer('monitor.py',(ROOT/'device/monitor.py').read_bytes())
        if provision:
            setup=json.dumps(values,separators=(',',':'),ensure_ascii=False).encode()
            dev.run("""import esp32
n=esp32.NVS('cxround')
b=binascii.unhexlify('%s')
n.set_blob('setup',b)
n.commit()
buf=bytearray(600)
l=n.get_blob('setup',buf)
assert buf[:l]==b
del buf,b"""%setup.hex())
        dev.run("import monitor;print('module ready')")
        dev.transfer('main.py',(ROOT/'device/main.py').read_bytes())
        if provision:
            BOARD.write_text(dev.fingerprint, encoding="ascii")
            PENDING.unlink(missing_ok=True)
        print('Installation verified. Restarting display.',flush=True)
if __name__=='__main__':
    main()
