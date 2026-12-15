"""USB maintenance for the paired Orbit board. Keep application output private."""
import hashlib
import time
import serial
from serial.tools import list_ports
from esptool.reset import HardReset
from private import STATE

BOARD = STATE / "board.sha256"


def identify(uid, board_file, pairing=False):
    """Remember the selected C3 locally, without distributing a device serial."""
    if len(uid) != 12 or any(c not in b"0123456789abcdef" for c in uid.lower()):
        raise RuntimeError("Invalid ESP32-C3 identifier")
    fingerprint = hashlib.sha256(uid.lower()).hexdigest()
    if board_file.exists():
        if board_file.read_text(encoding="ascii").strip() != fingerprint:
            raise RuntimeError("This computer is paired with another display")
    elif not pairing:
        raise RuntimeError("Run wifi.ps1 with the display's port to pair it first")
    return fingerprint

class Device:
    def __init__(self, port, *, pairing=False):
        port = port.upper()
        self.pairing = pairing
        info = next((i for i in list_ports.comports() if i.device == port), None)
        if not info or (info.vid, info.pid) != (0x303A,0x1001):
            raise RuntimeError("Expected USB Serial/JTAG device is not present")
        self.link = serial.Serial(baudrate=115200,timeout=.15,write_timeout=3)
        self.link.port=port
        self.link.dtr=self.link.rts=False

    def __enter__(self):
        self.link.open()
        try:
            self.link.write(b'\r\x03\x03')
            time.sleep(.25)
            self.link.reset_input_buffer()
            self.link.write(b'\r\x01')
            time.sleep(.4)
            if b'raw REPL' not in self.link.read_all():
                raise RuntimeError("MicroPython console is unavailable")
            self.link.write(b'\x04')
            time.sleep(.65)
            if b'raw REPL' not in self.link.read_all():
                raise RuntimeError("MicroPython did not reset")
            uid=self.run("import machine,binascii,os,gc;assert 'ESP32C3' in os.uname().machine;print(binascii.hexlify(machine.unique_id()).decode())").strip()
            self.fingerprint = identify(uid, BOARD, self.pairing)
            return self
        except Exception:
            try:
                HardReset(self.link, True)()
            finally:
                self.link.close()
            raise

    def __exit__(self,*args):
        try:
            HardReset(self.link,True)()
        finally:
            self.link.close()

    def run(self,src,timeout=6):
        payload=src.encode()+b'\x04'
        for i in range(0,len(payload),256):
            self.link.write(payload[i:i+256])
            if len(payload)>256: time.sleep(.007)
        end=time.monotonic()+timeout
        out=bytearray()
        while time.monotonic()<end:
            out.extend(self.link.read(max(1,self.link.in_waiting)))
            if out.endswith(b'\x04>') and out.count(b'\x04')>=2:
                break
        if not out.startswith(b'OK') or not out.endswith(b'\x04>'):
            raise RuntimeError("Device command timed out or lost sync")
        stdout,err=bytes(out[2:-2]).split(b'\x04',1)
        if err:
            category=err.splitlines()[-1].split(b':')[0][:35]
            raise RuntimeError("Board command failed: "+category.decode(errors='ignore'))
        return stdout

    def transfer(self,name,data):
        self.run("f=open('stage.tmp','wb')")
        for i in range(0,len(data),1050):
            self.run("f.write(binascii.unhexlify('%s'))"%data[i:i+1050].hex())
        result=self.run("""f.close()
import hashlib
def checksum(fname):
    h=hashlib.sha256()
    with open(fname,'rb') as stream:
        while True:
            data=stream.read(1024)
            if not data: break
            h.update(data)
    return binascii.hexlify(h.digest()).decode()
print(checksum('stage.tmp'))""")
        if result.strip().decode() != hashlib.sha256(data).hexdigest():
            raise RuntimeError("Device file did not verify")
        self.run("os.rename('stage.tmp',%r);gc.collect()" % name)
