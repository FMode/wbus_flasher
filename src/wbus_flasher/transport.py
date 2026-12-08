"""W-Bus ueber einen K-Line-Adapter am COM-Port (pyserial).

Physik: 2400 Baud, 8E1, Eindraht. Der Adapter gibt jede eigene Sendung als
Echo auf Rx zurueck, dieses Echo wird verworfen. Vor dem ersten Telegramm
weckt ein Break-Impuls (~50 ms Low) das Heizgeraet.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from .protocol import ADDR_HEATER, ADDR_TESTER, Frame, WBusError

log = logging.getLogger(__name__)

BAUDRATE = 2400


class WBus:
    def __init__(self, ser, reply_timeout: float = 1.0):
        """``ser`` ist ein pyserial-kompatibles Objekt (read/write/break_condition)."""
        self.ser = ser
        self.reply_timeout = reply_timeout

    @classmethod
    def open(cls, port: str, **kw) -> "WBus":
        import serial

        ser = serial.Serial(
            port,
            BAUDRATE,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.1,
        )
        return cls(ser, **kw)

    def close(self) -> None:
        self.ser.close()

    def __enter__(self) -> "WBus":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def wakeup(self, break_time: float = 0.05) -> None:
        log.debug("Wakeup")
        self.ser.reset_input_buffer()
        self.ser.break_condition = True
        time.sleep(break_time)
        self.ser.break_condition = False
        time.sleep(break_time)
        self.ser.reset_input_buffer()

    def _read_exact(self, n: int, deadline: float) -> bytes:
        buf = b""
        while len(buf) < n:
            if time.monotonic() > deadline:
                raise WBusError("Timeout")
            buf += self.ser.read(n - len(buf))
        return buf

    def _read_raw_frame(self, deadline: float) -> bytes:
        while True:  # bis zu einem gueltigen Header synchronisieren
            head = self._read_exact(1, deadline)
            if head[0] in (ADDR_TESTER, ADDR_HEATER):
                break
            log.debug("Muellbyte verworfen: %02X", head[0])
        length = self._read_exact(1, deadline)
        return head + length + self._read_exact(length[0], deadline)

    def transact(self, frame: Frame, timeout: Optional[float] = None) -> Frame:
        """Sendet ein Telegramm und liefert die Antwort des Heizgeraets."""
        raw = frame.build()
        self.ser.reset_input_buffer()
        log.debug("Tx: %s", frame)
        self.ser.write(raw)
        self.ser.flush()
        deadline = time.monotonic() + (timeout if timeout is not None else self.reply_timeout)
        while True:
            rx = self._read_raw_frame(deadline)
            if rx == raw:
                continue  # Echo der eigenen Sendung
            reply = Frame.parse(rx)
            log.debug("Rx: %s", reply)
            if reply.header == ADDR_HEATER:
                return reply
