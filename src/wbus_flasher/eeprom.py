"""EEPROM auslesen und im WTT-PRN-, BIN- oder Intel-HEX-Format speichern."""

from __future__ import annotations

import logging
import time
from typing import Callable, Dict, Optional

from intelhex import IntelHex

from .protocol import WBusError, WBusNegativeResponse, decode_eeprom_reply, eeprom_read_request, keepalive_request
from .transport import WBus

log = logging.getLogger(__name__)

DEFAULT_START = 0x0000
DEFAULT_END = 0x00C7  # inklusive, 200 Bytes wie im WTT-Dump

PRN_RULE = ";" + "*" * 73
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def read_byte(bus: WBus, address: int, retries: int = 3) -> int:
    last: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            return decode_eeprom_reply(bus.transact(eeprom_read_request(address)), address)
        except WBusNegativeResponse:
            raise
        except WBusError as e:
            last = e
            log.warning("Adresse %04X, Versuch %d/%d: %s", address, attempt, retries, e)
            time.sleep(0.1)
    raise WBusError("Adresse %04X nicht lesbar: %s" % (address, last))


def dump(
    bus: WBus,
    start: int = DEFAULT_START,
    end: int = DEFAULT_END,
    keepalive_every: int = 0,
    retries: int = 3,
    progress: Optional[Callable[[int, int], None]] = None,
) -> IntelHex:
    """Liest ``start``..``end`` (inklusive) und liefert ein IntelHex-Abbild."""
    image = IntelHex()
    total = end - start + 1
    for i, address in enumerate(range(start, end + 1)):
        if keepalive_every and i and i % keepalive_every == 0:
            try:
                bus.transact(keepalive_request())
            except WBusError as e:
                log.warning("Keepalive: %s", e)
        image[address] = read_byte(bus, address, retries)
        if progress:
            progress(i + 1, total)
    return image


# --------------------------------------------------------------------------
# PRN-Format von Webasto Thermo Test
# --------------------------------------------------------------------------

def prn_timestamp(t: Optional[time.struct_time] = None) -> str:
    """``Mon Dec 07 19:23:23 2026``, unabhaengig von der System-Locale."""
    t = t or time.localtime()
    return "%s %s %02d %02d:%02d:%02d %d" % (
        _DAYS[t.tm_wday], _MONTHS[t.tm_mon - 1], t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec, t.tm_year)


def to_prn(image: IntelHex, stamp: Optional[str] = None) -> str:
    lines = [PRN_RULE, "; " + (stamp or prn_timestamp()), PRN_RULE]
    for address in image.addresses():
        v = image[address]
        lines.append("%04X\t%02X\t%d" % (address, v, v))
    lines.append(PRN_RULE)
    return "\r\n".join(lines) + "\r\n"


def from_prn(text: str) -> IntelHex:
    image = IntelHex()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        addr, hexval, decval = line.split("\t")
        if int(hexval, 16) != int(decval):
            raise ValueError("PRN-Zeile inkonsistent: %r" % line)
        image[int(addr, 16)] = int(hexval, 16)
    return image


def as_dict(image: IntelHex) -> Dict[int, int]:
    return {a: image[a] for a in image.addresses()}


def save(image: IntelHex, path: str, fmt: Optional[str] = None) -> str:
    """Speichert nach Endung oder ``fmt``: prn, bin oder hex."""
    fmt = (fmt or path.rsplit(".", 1)[-1]).lower()
    if fmt == "prn":
        with open(path, "w", newline="") as f:
            f.write(to_prn(image))
    elif fmt == "bin":
        image.tobinfile(path)
    elif fmt == "hex":
        image.write_hex_file(path)
    else:
        raise ValueError("Unbekanntes Format %r (prn, bin, hex)" % fmt)
    return fmt
