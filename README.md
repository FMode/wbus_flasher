# wbus_flasher

EEPROM-Dump für Webasto-Heizgeräte über W-Bus, mit einem K-Line-Adapter am COM-Port.
Die Ausgabe entspricht dem PRN-Format von Webasto Thermo Test (WTT).

## Installation

```sh
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e .[test]
```

Benötigt Python 3.8 oder neuer sowie `pyserial`, `construct` und `intelhex`.

## Benutzung

```sh
# EEPROM 0x0000..0x00C7 lesen und als PRN speichern
wbus-dump -p COM3 -o dump.prn

# zusätzlich als BIN und Intel-HEX, mit Telegramm-Log
wbus-dump -p /dev/ttyUSB0 -o dump.prn -o dump.bin -o dump.hex -v

# offline: Werte aus einem WTT-Log extrahieren
wbus-dump --from-log WTT.LOG -o dump.prn
```

Weitere Optionen: `--start`/`--end` (Adressbereich, inklusive), `--retries`,
`--keepalive N` (alle N Zugriffe `F4 03 56 01` senden), `--no-wakeup`.
Ohne Installation geht es auch mit `python -m wbus_flasher …` aus `src/`.

## Protokoll

Abgeleitet aus `tests/data/WTT.LOG`, verifiziert gegen `tests/data/2.PRN`.

| | |
|---|---|
| Physik | 2400 Baud, 8E1, Eindraht (K-Line). Eigene Sendung kommt als Echo zurück und wird verworfen. |
| Wakeup | Break-Impuls (~50 ms) vor dem ersten Telegramm |
| Telegramm | `Header Länge Befehl Daten… Checksumme` |
| Header | `F4` Tester → Heizgerät, `4F` Heizgerät → Tester |
| Länge | Bytes nach dem Längenbyte, inklusive Checksumme |
| Checksumme | XOR über alle vorherigen Bytes |
| Antwort | Befehl \| 0x80; Fehler: `4F 04 7F <Befehl> <Code> <Chk>` |
| EEPROM lesen | Tx `F4 04 32 <AdrHi> <AdrLo> <Chk>` → Rx `4F 05 B2 <AdrHi> <AdrLo> <Wert> <Chk>` |

## Tests

```sh
pytest
```

Die Tests spielen das WTT-Log über einen simulierten Bus (mit und ohne Echo) ab
und prüfen, dass die erzeugte PRN-Datei byte-identisch zu `2.PRN` ist.
Außerdem werden alle 1400 gültigen Telegramme des Logs geparst und neu gebaut
sowie Timeouts, Störbytes, Wiederholungen und Fehlerantworten geprüft.

## Aufbau

- `protocol.py`: Telegramme mit `construct`, Checksumme, Fehlerantworten
- `transport.py`: pyserial, Wakeup, Echo-Filter, Synchronisation auf den Header
- `eeprom.py`: Auslesen mit Wiederholung, PRN/BIN/HEX-Ausgabe
- `wtt_log.py`: Auswertung von WTT-Logs (UTF-16)
- `cli.py`: Kommandozeile `wbus-dump`
