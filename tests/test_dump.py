import time

import pytest

from wbus_flasher import cli, eeprom, wtt_log
from wbus_flasher.protocol import WBusError, WBusNegativeResponse
from wbus_flasher.transport import WBus

from conftest import LOG, FakeSerial, heater_responder


def log_replay_responder(log_text):
    """Antwortet auf jede Anfrage genau so, wie das Heizgeraet im WTT-Log geantwortet hat."""
    table = {}
    lines = list(wtt_log.raw_lines(log_text))
    for (d1, tx), (d2, rx) in zip(lines, lines[1:]):
        if d1 == "Tx" and d2 == "Rx" and rx[:1] == b"\x4f":
            table.setdefault(tx, rx)
    return lambda raw: table.get(raw)


def test_log_matches_prn(log_text, prn_values):
    image = wtt_log.eeprom_image(log_text, eeprom.DEFAULT_START, eeprom.DEFAULT_END)
    assert sorted(prn_values) == list(range(0x00, 0xC8))
    assert eeprom.as_dict(image) == prn_values


def test_prn_output_byte_identical(log_text, prn_text):
    stamp = prn_text.splitlines()[1][2:]
    image = wtt_log.eeprom_image(log_text, 0, 0xC7)
    assert eeprom.to_prn(image, stamp) == prn_text


def test_prn_timestamp():
    t = time.strptime("2026-12-07 19:23:23", "%Y-%m-%d %H:%M:%S")
    assert eeprom.prn_timestamp(t) == "Mon Dec 07 19:23:23 2026"


@pytest.mark.parametrize("echo", [True, False])
def test_replay_log_over_fake_bus(log_text, prn_text, echo):
    """Live-Pfad komplett: Tool sendet, Bus antwortet mit den Bytes aus dem Log."""
    ser = FakeSerial(log_replay_responder(log_text), echo=echo)
    bus = WBus(ser, reply_timeout=0.2)
    bus.wakeup(break_time=0)
    image = eeprom.dump(bus)
    stamp = prn_text.splitlines()[1][2:]
    assert eeprom.to_prn(image, stamp) == prn_text
    assert len(ser.tx) == 200


def test_retry_after_lost_reply_and_noise(prn_values):
    ser = FakeSerial(heater_responder(prn_values, drop_once={0x10, 0x80}, noise=b"\x00"))
    bus = WBus(ser, reply_timeout=0.05)
    image = eeprom.dump(bus, keepalive_every=50)
    assert eeprom.as_dict(image) == prn_values
    assert sum(1 for t in ser.tx if t[2] == 0x56) == 3


def test_negative_response_aborts(prn_values):
    bus = WBus(FakeSerial(heater_responder({})), reply_timeout=0.05)
    with pytest.raises(WBusNegativeResponse):
        eeprom.dump(bus, 0, 0)


def test_gives_up_after_retries(prn_values):
    bus = WBus(FakeSerial(lambda raw: None), reply_timeout=0.02)
    with pytest.raises(WBusError, match="nicht lesbar"):
        eeprom.dump(bus, 0, 0, retries=2)


def test_cli_from_log_all_formats(tmp_path, prn_text, prn_values):
    prn, binf, hexf = tmp_path / "d.prn", tmp_path / "d.bin", tmp_path / "d.hex"
    assert cli.main(["--from-log", LOG, "-o", str(prn), "-o", str(binf), "-o", str(hexf)]) == 0
    assert prn.read_bytes().decode().splitlines()[3:] == prn_text.splitlines()[3:]
    assert binf.read_bytes() == bytes(prn_values[a] for a in range(200))
    from intelhex import IntelHex
    assert eeprom.as_dict(IntelHex(str(hexf))) == prn_values
