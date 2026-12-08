"""Kommandozeile: ``wbus-dump``."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import List, Optional

from . import eeprom, wtt_log
from .protocol import WBusError
from .transport import WBus


def _int(s: str) -> int:
    return int(s, 0)


def _progress(done: int, total: int) -> None:
    print("\r%3d/%d" % (done, total), end="" if done < total else "\n", file=sys.stderr, flush=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="wbus-dump",
        description="EEPROM eines Webasto-Heizgeraets ueber W-Bus auslesen (Ausgabe im WTT-PRN-Format).",
    )
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("-p", "--port", help="serieller Port des K-Line-Adapters, z.B. COM3 oder /dev/ttyUSB0")
    src.add_argument("--from-log", metavar="WTT.LOG", help="EEPROM-Werte offline aus einem WTT-Log holen")
    ap.add_argument("-o", "--output", action="append", default=[],
                    help="Zieldatei, Format nach Endung .prn/.bin/.hex (mehrfach moeglich). Ohne: PRN auf stdout")
    ap.add_argument("--start", type=_int, default=eeprom.DEFAULT_START, help="Startadresse (Std. 0x0000)")
    ap.add_argument("--end", type=_int, default=eeprom.DEFAULT_END, help="Endadresse inklusive (Std. 0x00C7)")
    ap.add_argument("--retries", type=int, default=3, help="Versuche je Adresse (Std. 3)")
    ap.add_argument("--keepalive", type=int, default=0, metavar="N",
                    help="alle N Lesezugriffe 'F4 03 56 01' senden (Std. aus)")
    ap.add_argument("--no-wakeup", action="store_true", help="keinen Break-Impuls vor dem ersten Telegramm")
    ap.add_argument("-v", "--verbose", action="store_true", help="Telegramme (Tx/Rx) auf stderr ausgeben")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(message)s", stream=sys.stderr)
    if args.start > args.end:
        ap.error("--start liegt hinter --end")

    try:
        if args.from_log:
            image = eeprom_image_from_log(args.from_log, args.start, args.end)
            if image is None:
                return 1
        else:
            with WBus.open(args.port) as bus:
                if not args.no_wakeup:
                    bus.wakeup()
                image = eeprom.dump(bus, args.start, args.end, args.keepalive, args.retries,
                                    progress=None if args.verbose else _progress)
    except (WBusError, OSError) as e:  # OSError deckt serial.SerialException ab
        print("Fehler: %s" % e, file=sys.stderr)
        return 2

    if not args.output:
        sys.stdout.write(eeprom.to_prn(image).replace("\r\n", "\n"))
    for path in args.output:
        fmt = eeprom.save(image, path)
        print("%d Bytes als %s nach %s geschrieben" % (len(image), fmt.upper(), path), file=sys.stderr)
    return 0


def eeprom_image_from_log(path: str, start: int, end: int):
    image = wtt_log.eeprom_image(wtt_log.read_text(path), start, end)
    if not len(image):
        print("Keine EEPROM-Antworten im Log gefunden.", file=sys.stderr)
        return None
    gaps = wtt_log.missing(image, start, end)
    if gaps:
        print("Warnung: %d Adressen fehlen im Log (erste: %04X)" % (len(gaps), gaps[0]), file=sys.stderr)
    return image


if __name__ == "__main__":
    sys.exit(main())
