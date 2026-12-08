#!/usr/bin/env python3
"""Mechanische 1:1-Umcodierung eines PNG nach SVG (Rechteck-Pfade je Farbe).

Warum: der Info-Dialog des Editors (craft-libs, AboutImage) nimmt nur SVG-Bilder an und der
SVG-Parser laesst kein eingebettetes <image> zu. Damit das gelieferte Logo trotzdem im Dialog
steht, wird das PNG pixelgenau in Rechteck-Pfade umgeschrieben - kein Neuzeichnen, keine
Glättung, keine Farbänderung. Das Ergebnis wird gegen das Original geprueft (--pruefen).

Aufruf:
  python3 marke/logo-svg.py marke/kpx-logo.png marke/kpx-logo.svg
  python3 marke/logo-svg.py marke/kpx-logo.png marke/kpx-logo-dunkel.svg --platte
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib

# --------------------------------------------------------------------------- PNG lesen


def png_lesen(pfad: str) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """(Breite, Hoehe, RGBA-Pixel) eines 8-Bit-PNG ohne Interlacing."""
    with open(pfad, "rb") as f:
        daten = f.read()
    if daten[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{pfad}: kein PNG")
    pos, kopf, idat = 8, None, bytearray()
    while pos + 8 <= len(daten):
        laenge, art = struct.unpack(">I4s", daten[pos : pos + 8])
        inhalt = daten[pos + 8 : pos + 8 + laenge]
        if art == b"IHDR":
            kopf = struct.unpack(">IIBBBBB", inhalt[:13])
        elif art == b"IDAT":
            idat += inhalt
        elif art == b"IEND":
            break
        pos += 12 + laenge
    if kopf is None:
        raise SystemExit(f"{pfad}: kein IHDR")
    breite, hoehe, tiefe, farbtyp, _, _, interlaced = kopf
    if tiefe != 8 or interlaced != 0 or farbtyp not in (2, 6):
        raise SystemExit(f"{pfad}: nur 8 Bit, ohne Interlacing, RGB oder RGBA (gefunden: {tiefe} Bit, Typ {farbtyp}, interlaced {interlaced})")
    kanaele = 3 if farbtyp == 2 else 4
    roh = zlib.decompress(bytes(idat))
    schritt = breite * kanaele
    pixel: list[tuple[int, int, int, int]] = []
    vorher = bytearray(schritt)
    for y in range(hoehe):
        anfang = y * (schritt + 1)
        filterart = roh[anfang]
        zeile = bytearray(roh[anfang + 1 : anfang + 1 + schritt])
        if len(zeile) != schritt:
            raise SystemExit(f"{pfad}: Bilddaten zu kurz (Zeile {y})")
        for i in range(schritt):
            links = zeile[i - kanaele] if i >= kanaele else 0
            oben = vorher[i]
            obenlinks = vorher[i - kanaele] if i >= kanaele else 0
            if filterart == 0:
                wert = zeile[i]
            elif filterart == 1:
                wert = zeile[i] + links
            elif filterart == 2:
                wert = zeile[i] + oben
            elif filterart == 3:
                wert = zeile[i] + ((links + oben) >> 1)
            elif filterart == 4:
                p = links + oben - obenlinks
                pa, pb, pc = abs(p - links), abs(p - oben), abs(p - obenlinks)
                wert = zeile[i] + (links if pa <= pb and pa <= pc else oben if pb <= pc else obenlinks)
            else:
                raise SystemExit(f"{pfad}: unbekannter Filter {filterart}")
            zeile[i] = wert & 0xFF
        for x in range(breite):
            r, g, b = zeile[x * kanaele : x * kanaele + 3]
            a = zeile[x * kanaele + 3] if kanaele == 4 else 255
            pixel.append((r, g, b, a))
        vorher = zeile
    return breite, hoehe, pixel


# --------------------------------------------------------------------------- Rechtecke


def rechtecke(breite: int, hoehe: int, pixel: list[tuple[int, int, int, int]]) -> dict[tuple[int, int, int, int], list[tuple[int, int, int, int]]]:
    """Je Farbe die Rechtecke (x, y, b, h), die zusammen genau die Pixel ergeben."""
    laeufe: dict[tuple[int, int, int, int], dict[tuple[int, int], list[int]]] = {}
    for y in range(hoehe):
        x = 0
        while x < breite:
            farbe = pixel[y * breite + x]
            start = x
            while x < breite and pixel[y * breite + x] == farbe:
                x += 1
            if farbe[3] == 0:
                continue  # volldurchsichtige Pixel bleiben leer
            laeufe.setdefault(farbe, {}).setdefault((start, x - start), []).append(y)
    out: dict[tuple[int, int, int, int], list[tuple[int, int, int, int]]] = {}
    for farbe, spalten in laeufe.items():
        rects: list[tuple[int, int, int, int]] = []
        for (x, b), zeilen in spalten.items():
            zeilen.sort()
            anfang = vorher = zeilen[0]
            for y in zeilen[1:] + [None]:
                if y is not None and y == vorher + 1:
                    vorher = y
                    continue
                rects.append((x, anfang, b, vorher - anfang + 1))
                if y is not None:
                    anfang = vorher = y
        rects.sort(key=lambda r: (r[1], r[0]))
        out[farbe] = rects
    return out


def svg_schreiben(breite: int, hoehe: int, nach_farbe: dict, pfad: str, platte: bool) -> int:
    teile = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{breite}" height="{hoehe}" viewBox="0 0 {breite} {hoehe}">',
    ]
    if platte:
        teile.append(f'<rect width="{breite}" height="{hoehe}" rx="{max(4, hoehe // 12)}" fill="#ffffff"/>')
    for (r, g, b, a), rects in sorted(nach_farbe.items(), key=lambda kv: (kv[0][3], kv[0][:3])):
        d = "".join(f"M{x} {y}h{b}v{h}h{-b}z" for (x, y, b, h) in rects)
        alpha = "" if a == 255 else f' fill-opacity="{a / 255:.4f}"'
        teile.append(f'<path fill="#{r:02x}{g:02x}{b:02x}"{alpha} d="{d}"/>')
    teile.append("</svg>")
    text = "".join(teile)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(text)
    return len(text)


def pruefen(breite: int, hoehe: int, pixel: list[tuple[int, int, int, int]], nach_farbe: dict) -> int:
    """Zeichnet die Rechtecke selbst nach und vergleicht sie mit dem Original."""
    flaeche = [(0, 0, 0, 0)] * (breite * hoehe)
    for farbe, rects in nach_farbe.items():
        for (x, y, b, h) in rects:
            for yy in range(y, y + h):
                for xx in range(x, x + b):
                    flaeche[yy * breite + xx] = farbe
    falsch = 0
    for i, soll in enumerate(pixel):
        ist = flaeche[i]
        if soll[3] == 0 and ist[3] == 0:
            continue
        if soll != ist:
            falsch += 1
    return falsch


def main() -> int:
    p = argparse.ArgumentParser(description="PNG pixelgenau nach SVG (Rechteck-Pfade je Farbe)")
    p.add_argument("eingabe")
    p.add_argument("ausgabe")
    p.add_argument("--platte", action="store_true", help="weisse Platte hinter dem Logo (fuer dunkle Oberflaeche)")
    p.add_argument("--pruefen", action="store_true", help="Ergebnis gegen das Original pruefen")
    args = p.parse_args()

    breite, hoehe, pixel = png_lesen(args.eingabe)
    nach_farbe = rechtecke(breite, hoehe, pixel)
    anzahl = sum(len(r) for r in nach_farbe.values())
    groesse = svg_schreiben(breite, hoehe, nach_farbe, args.ausgabe, args.platte)
    print(f"{args.ausgabe}: {breite}x{hoehe}, {len(nach_farbe)} Farben, {anzahl} Rechtecke, {groesse} Bytes")
    if args.pruefen:
        falsch = pruefen(breite, hoehe, pixel, nach_farbe)
        print(f"Pruefung: {falsch} abweichende Pixel")
        if falsch:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
