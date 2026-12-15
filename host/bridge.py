"""Private LAN task display. Each board session negotiates TLS and a USB-provisioned key."""
import hmac
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import socket
import socketserver
import ssl
import threading
import time
from identity import local_address, server_context
from private import STATE, PORT, pair_key
from protocol import image_wire, read_bytes
from source import Source
from view import View

INFO = STATE / "status.json"
LOG = logging.getLogger("monitor")
PREFIX = b'CX-RND-1'
ACTIONS = ('poll', 'tap', 'next', 'prev')
STATUS_FRAME = {"list":1,"detail":2,"error":3}

def status(**fields):
    tmp = INFO.with_suffix('.new')
    tmp.write_text(json.dumps(dict(pid=os.getpid(),updated=int(time.time()),**fields)),encoding='utf-8')
    tmp.replace(INFO)

def discovery():
    sock=socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(('', PORT))
        while True:
            try:
                data,peer=sock.recvfrom(80)
                if local_address(peer[0]) and data.startswith(PREFIX) and len(data)==24:
                    sock.sendto(b'CX-HOST1'+data[8:],peer)
            except (ConnectionResetError, ConnectionRefusedError):
                # Windows can report ICMP from a board which has already closed UDP.
                continue
    except OSError as e:
        LOG.warning("LAN discovery stopped (%s)", type(e).__name__)
    finally:
        sock.close()

class ScreenHandler(socketserver.BaseRequestHandler):
    def handle(self):
        if not local_address(self.client_address[0]):
            return
        self.request.settimeout(6)
        self.request.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        active=False
        try:
            with self.server.context.wrap_socket(self.request,server_side=True) as client:
                if not hmac.compare_digest(read_bytes(client,32),self.server.key):
                    return
                if not self.server.session.acquire(blocking=False):
                    return
                active=True
                client.settimeout(10)
                view=View(self.server.source)
                last_status=0
                frames=requests=0
                LOG.info("Paired display connected")
                while True:
                    raw=read_bytes(client,3)
                    op,x,y=raw
                    if op>=len(ACTIONS) or x>=240 or y>=240:
                        return
                    action=ACTIONS[op]
                    frame=view.handle(action,x,y)
                    if frame is not None:
                        frames+=1
                    wire=image_wire(frame) if frame is not None else b'\0\0'
                    client.sendall(bytes((STATUS_FRAME[view.screen],min(view.running,255)))+wire)
                    requests+=1
                    now=time.monotonic()
                    if frame is not None or op or now-last_status>=5:
                        status(connected=True,running=view.running,screen=view.screen,
                               page=view.page,frames=frames,requests=requests)
                        last_status=now
                    if op or requests==1:
                        LOG.info("Display %s -> %s page %d, running=%d, bytes=%d",
                                 action,view.screen,view.page+1,view.running,len(wire))
        except (EOFError, OSError, ssl.SSLError) as e:
            if active:
                LOG.info("Display disconnected (%s)",type(e).__name__)
        except Exception as e:
            LOG.error("Cannot serve display: %s",type(e).__name__)
        finally:
            if active:
                try:
                    status(connected=False)
                finally:
                    self.server.session.release()

class ScreenServer(socketserver.ThreadingTCPServer):
    daemon_threads=True
    def __init__(self,source):
        self.context=server_context()
        self.key=pair_key()
        self.source=source
        self.session=threading.Lock()
        super().__init__(('', PORT), ScreenHandler)

def main():
    LOG.setLevel(logging.INFO)
    logfile=RotatingFileHandler(STATE/'monitor.log', maxBytes=160000,backupCount=1,encoding='utf-8')
    logfile.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
    LOG.addHandler(logfile)
    with ScreenServer(Source(STATE)) as server:
        threading.Thread(target=discovery,daemon=True).start()
        status(connected=False)
        LOG.info("Started on port %d",PORT)
        server.serve_forever()

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        LOG.error("Start failed: %s",type(e).__name__)
        raise
