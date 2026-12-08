"""Auswertung von Webasto-Thermo-Test-Logs (WTT.LOG, UTF-16)."""

from __future__ import annotations

import re
from typing import Iterator, List, Tuple

from intelhex import IntelHex

from .protocol import ADDR_HEATER, CMD_READ_EEPROM, RESPONSE_FLAG, Frame, WBusError, decode_eeprom_reply

_LINE = re.compile(r"^\s*(Tx|Rx):\s*((?:[0-9A-Fa-f]{2}\s*)+)$")


def read_text(path: str) -> str:
    raw = open(path, "rb").read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("utf-8", errors="replace")


def raw_lines(text: str) -> Iterator[Tuple[str, bytes]]:
    """Liefert ("Tx"|"Rx", bytes) fuer jede Telegrammzeile, auch unvollstaendige."""
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            yield m.group(1), bytes.fromhex(m.group(2))


def frames(text: str) -> Iterator[Tuple[str, Frame]]:
    """Nur gueltige Telegramme (Laenge und Checksumme stimmen)."""
    for direction, raw in raw_lines(text):
        try:
            yield direction, Frame.parse(raw)
        except WBusError:
            continue


def eeprom_image(text: str, start: int = 0, end: int = 0xFFFF) -> IntelHex:
    """Sammelt alle EEPROM-Antworten (``4F 05 B2 ...``) im Bereich start..end."""
    image = IntelHex()
    for direction, f in frames(text):
        if direction != "Rx" or f.header != ADDR_HEATER or f.cmd != CMD_READ_EEPROM | RESPONSE_FLAG:
            continue
        if len(f.data) != 3:
            continue
        address = (f.data[0] << 8) | f.data[1]
        if start <= address <= end:
            image[address] = decode_eeprom_reply(f, address)
    return image


def missing(image: IntelHex, start: int, end: int) -> List[int]:
    present = set(image.addresses())
    return [a for a in range(start, end + 1) if a not in present]
