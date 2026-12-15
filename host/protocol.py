"""Transport independent screen encoding. Up to 20 scanlines per compressed block."""
from struct import pack
import zlib

def image_wire(image):
    if image.size != (240,240):
        raise ValueError("A round frame must be 240 by 240")
    rgb = image.convert("RGB").tobytes()
    frame = bytearray(240*240*2)
    frame[0::2] = bytes((r & 248) | (g >> 5) for r,g in zip(rgb[::3],rgb[1::3]))
    frame[1::2] = bytes(((g & 28) << 3) | (b >> 3) for g,b in zip(rgb[1::3],rgb[2::3]))
    compressor = zlib.compressobj(4, zlib.DEFLATED, 12)
    payload = compressor.compress(frame) + compressor.flush()
    if len(payload)>46000:
        raise ValueError("Unexpectedly large screen")
    return pack(">H",len(payload)) + payload

def read_bytes(sock, count):
    data=bytearray()
    while len(data)<count:
        chunk=sock.recv(count-len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)
