"""W-Bus Telegramme (abgeleitet aus einem Webasto-Thermo-Test-Log).

Aufbau:  <Header> <Laenge> <Befehl> <Daten...> <Checksumme>

* Header ``F4`` = Tester -> Heizgeraet, ``4F`` = Heizgeraet -> Tester
* Laenge = Anzahl Bytes nach dem Laengenbyte, inklusive Checksumme
* Checksumme = XOR ueber alle vorherigen Bytes
* Antwortbefehl = Anfragebefehl | 0x80, Fehler: ``4F 04 7F <Befehl> <Code> <Chk>``
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import reduce

from construct import Bytes, Checksum, ChecksumError, ConstructError, Int8ub, Int16ub, RawCopy, Rebuild, Struct, len_, this

ADDR_TESTER = 0xF4
ADDR_HEATER = 0x4F

CMD_READ_EEPROM = 0x32
CMD_KEEPALIVE = 0x56
CMD_ERROR = 0x7F
RESPONSE_FLAG = 0x80


class WBusError(Exception):
    """Protokoll- oder Kommunikationsfehler."""


class WBusNegativeResponse(WBusError):
    """Heizgeraet hat mit ``7F <Befehl> <Code>`` geantwortet."""

    def __init__(self, cmd: int, code: int):
        super().__init__("Heizgeraet lehnt Befehl %02X ab (Code %02X)" % (cmd, code))
        self.cmd = cmd
        self.code = code


def xor_checksum(data: bytes) -> int:
    return reduce(lambda a, b: a ^ b, data, 0)


_Body = Struct(
    "header" / Int8ub,
    "length" / Rebuild(Int8ub, len_(this.data) + 2),
    "cmd" / Int8ub,
    "data" / Bytes(this.length - 2),
)

Telegram = Struct(
    "body" / RawCopy(_Body),
    "checksum" / Checksum(Int8ub, xor_checksum, this.body.data),
)

EepromReadRequest = Struct("address" / Int16ub)
EepromReadReply = Struct("address" / Int16ub, "value" / Int8ub)
ErrorReply = Struct("cmd" / Int8ub, "code" / Int8ub)


@dataclass(frozen=True)
class Frame:
    header: int
    cmd: int
    data: bytes = b""

    def build(self) -> bytes:
        return Telegram.build({"body": {"value": {"header": self.header, "cmd": self.cmd, "data": self.data}}})

    @classmethod
    def parse(cls, raw: bytes) -> "Frame":
        if len(raw) < 4 or raw[1] != len(raw) - 2:
            raise WBusError("Ungueltige Telegrammlaenge: %s" % raw.hex(" ").upper())
        try:
            t = Telegram.parse(raw)
        except ChecksumError:
            raise WBusError("Checksummenfehler: %s" % raw.hex(" ").upper()) from None
        except ConstructError as e:
            raise WBusError("Telegramm nicht lesbar (%s): %s" % (e, raw.hex(" ").upper())) from None
        b = t.body.value
        return cls(b.header, b.cmd, bytes(b.data))

    def __str__(self) -> str:
        return self.build().hex(" ").upper()


def request(cmd: int, data: bytes = b"") -> Frame:
    return Frame(ADDR_TESTER, cmd, data)


def eeprom_read_request(address: int) -> Frame:
    return request(CMD_READ_EEPROM, EepromReadRequest.build({"address": address}))


def keepalive_request() -> Frame:
    return request(CMD_KEEPALIVE, b"\x01")


def check_reply(reply: Frame, cmd: int) -> bytes:
    """Prueft Header und Befehl einer Antwort und liefert deren Daten."""
    if reply.header != ADDR_HEATER:
        raise WBusError("Unerwarteter Header %02X" % reply.header)
    if reply.cmd == CMD_ERROR:
        err = ErrorReply.parse(reply.data)
        raise WBusNegativeResponse(err.cmd, err.code)
    if reply.cmd != cmd | RESPONSE_FLAG:
        raise WBusError("Antwort %02X auf Befehl %02X" % (reply.cmd, cmd))
    return reply.data


def decode_eeprom_reply(reply: Frame, address: int) -> int:
    data = check_reply(reply, CMD_READ_EEPROM)
    if len(data) != EepromReadReply.sizeof():
        raise WBusError("EEPROM-Antwort hat falsche Laenge: %s" % reply)
    r = EepromReadReply.parse(data)
    if r.address != address:
        raise WBusError("Antwort fuer Adresse %04X statt %04X" % (r.address, address))
    return r.value
