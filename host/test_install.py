"""Test the USB installer's embedded MicroPython scripts without a board."""
from contextlib import contextmanager, redirect_stdout
import binascii
import gc
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from device import identify
import install


class FakeBoard:
    def __init__(self, folder):
        self.folder = folder
        self.nvs = {}
        self.fingerprint = identify(b"012345abcdef", folder / "board.sha256", True)

    def set_blob(self, name, value):
        self.nvs[name] = value

    def get_blob(self, name, dest):
        src = self.nvs[name]
        dest[:len(src)] = src
        return len(src)

    def erase_key(self, name):
        del self.nvs[name]

    def commit(self):
        pass

    def transfer(self, name, data):
        (self.folder / name).write_bytes(data)

    def run(self, code):
        esp32 = types.SimpleNamespace(NVS=lambda name: self)
        modules = {"esp32": esp32, "network": types.ModuleType("network"),
                   "deflate": types.ModuleType("deflate"), "monitor": types.ModuleType("monitor")}
        with patch.dict(sys.modules, modules):
            # MicroPython's LittleFS rename replaces an existing destination.
            # On Windows the corresponding operation is os.replace.
            vfs = types.SimpleNamespace(listdir=os.listdir, rename=os.replace, remove=os.remove)
            exec(code, {"binascii": binascii, "gc": gc, "os": vfs})


class PairingTest(unittest.TestCase):
    def test_pairing_stays_on_selected_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "board.sha256"
            with self.assertRaises(RuntimeError):
                identify(b"010203040506", record)
            record.write_text(identify(b"010203040506", record, True), encoding="ascii")
            identify(b"010203040506", record)
            with self.assertRaises(RuntimeError):
                identify(b"010203040507", record, True)

    def test_install_and_restore(self):
        for original in (None, b"print('Orbit test')"):
            with self.subTest(original=bool(original)), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                board = FakeBoard(root)
                startup = root / "main.py"
                if original:
                    startup.write_bytes(original)
                pending = root / "pending"
                pending.touch()

                @contextmanager
                def device(*args, **kwargs):
                    cwd = os.getcwd()
                    try:
                        os.chdir(root)
                        yield board
                    finally:
                        os.chdir(cwd)

                with patch.multiple(install, Device=device, PENDING=pending, BOARD=root / "board.sha256",
                                    identity=lambda: b"demo", pair_key=lambda: bytes(32),
                                    load=lambda _: json.dumps(["sample-network", "dummy-input"])), \
                        redirect_stdout(io.StringIO()):
                    with patch.object(sys, "argv", ["install", "--host", "192.0.2.1", "--port", "COM5"]):
                        install.main()
                        install.main()
                    self.assertIn(b"monitor.run()", startup.read_bytes())
                    self.assertIn("setup", board.nvs)
                    self.assertFalse(pending.exists())
                    with patch.object(sys, "argv", ["install", "--restore", "--port", "COM5"]):
                        install.main()
                    self.assertEqual(startup.read_bytes() if startup.exists() else None, original)
                    self.assertNotIn("setup", board.nvs)
