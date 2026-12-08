import os

import pytest

from wbus_flasher import eeprom, wtt_log
from wbus_flasher.protocol import ADDR_HEATER, CMD_ERROR, Frame

DATA = os.path.join(os.path.dirname(__file__), "data")
LOG = os.path.join(DATA, "WTT.LOG")
PRN = os.path.join(DATA, "2.PRN")


@pytest.fixture
def log_text():
    return wtt_log.read_text(LOG)


@pytest.fixture
def prn_text():
    with open(PRN, "rb") as f:
        return f.read().decode("ascii")


@pytest.fixture
def prn_values(prn_text):
    return eeprom.as_dict(eeprom.from_prn(prn_text))


class FakeSerial:
    """pyserial-Ersatz fuer einen Eindraht-Bus mit Echo.

    ``responder(raw_request) -> bytes | None`` liefert die Antwort des Geraets.
    """

    def __init__(self, responder, echo=True):
        self.responder = responder
        self.echo = echo
        self.rx = bytearray()
        self.tx = []
        self.break_condition = False

    def reset_input_buffer(self):
        self.rx.clear()

    def flush(self):
        pass

    def close(self):
        pass

    def write(self, data):
        data = bytes(data)
        self.tx.append(data)
        if self.echo:
            self.rx += data
        reply = self.responder(data)
        if reply:
            self.rx += reply

    def read(self, n):
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out


def heater_responder(values, drop_once=(), noise=b""):
    """Simuliertes Heizgeraet mit EEPROM-Inhalt ``values``."""
    drop = set(drop_once)

    def respond(raw):
        req = Frame.parse(raw)
        if req.cmd == 0x32:
            addr = (req.data[0] << 8) | req.data[1]
            if addr in drop:
                drop.discard(addr)
                return None
            if addr not in values:
                return Frame(ADDR_HEATER, CMD_ERROR, bytes([0x32, 0x33])).build()
            return noise + Frame(ADDR_HEATER, 0xB2, req.data + bytes([values[addr]])).build()
        if req.cmd == 0x56:
            return Frame(ADDR_HEATER, 0xD6, b"\x01\x00").build()
        return Frame(ADDR_HEATER, CMD_ERROR, bytes([req.cmd, 0x11])).build()

    return respond
