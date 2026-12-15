"""Orbit Pad2 wireless Codex screen, MicroPython 1.25, ESP32-C3."""
import binascii
import deflate
import esp32
import gc
import io
import json
import network
import os
import socket
import ssl
from machine import Pin, SPI, I2C
from time import ticks_add, ticks_diff, ticks_ms, sleep_ms

PORT = 17432
bl = Pin(3, Pin.OUT, value=0)
cs = Pin(10, Pin.OUT, value=1)
dc = Pin(2, Pin.OUT)
spi = SPI(1, baudrate=40000000, sck=Pin(6), mosi=Pin(7), miso=None)
rst = Pin(1, Pin.OUT, value=0)
bus = I2C(0, sda=Pin(4), scl=Pin(5), freq=100000)
band = bytearray(240*2*8)

def cmd(n, data=None):
    cs(0)
    dc(0)
    spi.write(bytes([n]))
    dc(1)
    if data:
        spi.write(data)
    cs(1)

def init_panel():
    cmd(1)
    sleep_ms(150)
    # GC9A01 panel sequence used by this Orbit Pad2.
    seq = binascii.unhexlify("ef00eb0114fe00ef00eb01148401408501ff8601ff8701ff88010a8901218a01008b01808c01018d01018e01ff8f01ffb6020020900408080808bd0106bc0100ff03600104c30113c40113c90122be0111e102100edf03210c02f00645090808262af10643707236376ff20645090808262af30643707236376fed021b0bae0177cd016370090707040e0f09070803e80134620c180d71ed7070180f71ef7070630c181171f17070181371f3707064072829f101f10007660a3c00cd67454510000000670a003c0000000154103298740710858000004e0098023e073601083a015521001100")
    i = 0
    while i < len(seq):
        n = i+2+seq[i+1]
        cmd(seq[i],seq[i+2:n])
        i = n
    sleep_ms(130)
    cmd(41)
    cmd(42, b'\0\0\0\xef')
    sleep_ms(20)
    rst(1)
    sleep_ms(130)
    if 21 in bus.scan():
        bus.writeto_mem(21,254,b'\xff')
        print('MONITOR touch OK')
    else:
        print('MONITOR touch unavailable')

def draw(stream):
    decoder = deflate.DeflateIO(stream,deflate.ZLIB,12)
    for y in range(0,240,8):
        if decoder.readinto(band)!=len(band):
            raise ValueError('short frame')
        cmd(43,bytes([0,y,0,y+7]))
        cmd(44)
        cs(0)
        spi.write(band)
        cs(1)
    decoder.close()
    bl(1)

def message(name):
    gc.collect()
    with open(name+'.z','rb') as f:
        draw(f)

def config():
    settings=esp32.NVS('cxround')
    buf=bytearray(600)
    n=settings.get_blob('setup',buf)
    values=json.loads(bytes(buf[:n]))
    return values[0],values[1],values[2],binascii.unhexlify(values[3])

def discover():
    udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    try:
        udp.settimeout(1)
        token=os.urandom(16)
        udp.sendto(b'CX-RND-1'+token,('255.255.255.255',PORT))
        data,peer=udp.recvfrom(32)
        if data==b'CX-HOST1'+token:
            return peer[0]
    except OSError:
        pass
    finally:
        udp.close()

def connect(ip,key):
    gc.collect()
    s=socket.socket()
    try:
        s.settimeout(4)
        s.connect((ip,PORT))
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode=ssl.CERT_REQUIRED
        with open('monitor.der','rb') as f:
            ctx.load_verify_locations(cadata=f.read())
        s=ctx.wrap_socket(s,server_hostname='orbit.local')
        s.write(key)
        return s
    except BaseException:
        s.close()
        raise

def receive(sock,n):
    buf=bytearray(n)
    view=memoryview(buf)
    pos=0
    while pos<n:
        k=sock.readinto(view[pos:])
        if not k:
            raise OSError('connection closed')
        pos+=k
    return buf

def request(sock,action,x=0,y=0):
    sock.write(bytes((action,x,y)))
    header=receive(sock,4)
    n=header[2]*256+header[3]
    if n:
        gc.collect()
        if n>46000:
            raise ValueError('frame limit')
        packed=receive(sock,n)
        draw(io.BytesIO(packed))
        print('MONITOR frame',header[0],'running',header[1],'bytes',n)
    return header[0]

def session(sock):
    request(sock,0)
    print('MONITOR online')
    due=ticks_add(ticks_ms(),1900)
    held=False
    failures=0
    while True:
        now=ticks_ms()
        try:
            p=bus.readfrom_mem(21,2,5)
            failures=0
        except OSError:
            failures+=1
            if failures==8:
                rst(0)
                sleep_ms(20)
                rst(1)
                sleep_ms(150)
                try:
                    bus.writeto_mem(21,254,b'\xff')
                except OSError:
                    pass
                held=False
                failures=0
            p=None
        if p is not None:
            if p[0]&15:
                x=((p[1]&15)<<8)|p[2]
                y=((p[3]&15)<<8)|p[4]
                if x<240 and y<240:
                    if not held:
                        start_x,start_y=x,y
                    end_x,end_y=x,y
                    held=True
            elif held:
                dx,dy=end_x-start_x,end_y-start_y
                held=False
                if abs(dx)>36 and abs(dx)>abs(dy):
                    request(sock,2 if dx<0 else 3)
                elif abs(dx)<25 and abs(dy)<25:
                    request(sock,1,start_x,start_y)
                due=ticks_add(ticks_ms(),1900)
        if ticks_diff(now,due)>=0 and (not held or ticks_diff(now,due)>2100):
            request(sock,0)
            due=ticks_add(ticks_ms(),1900)
        sleep_ms(15)

def run():
    init_panel()
    message('joining')
    ssid,pwd,ip,key=config()
    w=network.WLAN(network.STA_IF)
    w.active(True)
    w.config(pm=network.WLAN.PM_NONE)
    failed=0
    while True:
        sock=None
        try:
            if not w.isconnected():
                if failed>=2:
                    choices=sorted([ap for ap in w.scan() if ap[0]==ssid.encode()],
                                   key=lambda ap:-ap[3])
                else:
                    choices=[]
                if choices:
                    w.connect(ssid,pwd,bssid=choices[((failed//2)-1)%len(choices)][1])
                else:
                    w.connect(ssid,pwd)
                for _ in range(50):
                    if w.isconnected():
                        break
                    sleep_ms(200)
                if not w.isconnected():
                    raise OSError('wifi')
            print('MONITOR wifi ready')
            if failed:
                ip=discover() or ip
            sock=connect(ip,key)
            failed=0
            session(sock)
        except Exception as e:
            print('MONITOR retry',type(e).__name__,getattr(e,'errno',None))
            failed+=1
        finally:
            if sock:
                sock.close()
        gc.collect()
        message('offline' if w.isconnected() else 'nowifi')
        if failed%2==0:
            try:
                w.disconnect()
            except OSError:
                pass
        sleep_ms(min(4500,900*failed))
