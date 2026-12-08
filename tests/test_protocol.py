import pytest

from wbus_flasher import wtt_log
from wbus_flasher.protocol import (Frame, WBusError, WBusNegativeResponse, decode_eeprom_reply,
                                   eeprom_read_request, keepalive_request)


def test_build_matches_log_examples():
    assert eeprom_read_request(0x00).build() == bytes.fromhex("F4 04 32 00 00 C2")
    assert eeprom_read_request(0x0307).build() == bytes.fromhex("F4 04 32 03 07 C6")
    assert keepalive_request().build() == bytes.fromhex("F4 03 56 01 A0")


def test_roundtrip_every_valid_log_frame(log_text):
    """Jedes vollstaendige Telegramm im Log wird geparst und byte-identisch neu gebaut."""
    good = bad = 0
    for _, raw in wtt_log.raw_lines(log_text):
        try:
            f = Frame.parse(raw)
        except WBusError:
            bad += 1
            continue
        assert f.build() == raw
        good += 1
    assert good == 1400
    assert bad == 5  # Echo-Reste und Timeouts waehrend des Wakeups


def test_all_eeprom_requests_in_log_are_reproduced(log_text):
    txs = [raw for d, raw in wtt_log.raw_lines(log_text) if d == "Tx" and raw[:4] == bytes.fromhex("F4043200")]
    assert [eeprom_read_request(a).build() for a in range(200)] == txs


def test_bad_checksum():
    with pytest.raises(WBusError, match="Checksumme"):
        Frame.parse(bytes.fromhex("4F 05 B2 00 00 09 F2"))


def test_bad_length():
    with pytest.raises(WBusError, match="Telegrammlaenge"):
        Frame.parse(bytes.fromhex("4F 0B D0"))


def test_negative_response():
    with pytest.raises(WBusNegativeResponse) as e:
        decode_eeprom_reply(Frame.parse(bytes.fromhex("4F 04 7F 60 11 45")), 0)
    assert (e.value.cmd, e.value.code) == (0x60, 0x11)


def test_wrong_address_in_reply():
    with pytest.raises(WBusError, match="Adresse"):
        decode_eeprom_reply(Frame.parse(bytes.fromhex("4F 05 B2 00 01 01 F8")), 0)
