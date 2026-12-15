"""Windows-only per-user settings. This directory never holds conversation text."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import os

STATE = Path(os.environ["LOCALAPPDATA"]) / "CodexRoundMonitor"
STATE.mkdir(exist_ok=True, parents=True)
PAIR = STATE / "pair.dpapi"
PENDING = STATE / "setup.dpapi"
PORT = 17432

class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

def protect(data, decrypt=False):
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buf, ctypes.c_void_p))
    dest = Blob()
    func = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))

def save(path, data):
    tmp = path.with_suffix(".pending")
    tmp.write_bytes(protect(data))
    tmp.replace(path)

def load(path):
    return protect(path.read_bytes(), True)

def pair_key():
    if not PAIR.exists():
        save(PAIR, os.urandom(32))
    return load(PAIR)
