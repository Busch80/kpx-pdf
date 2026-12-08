#!/usr/bin/env python3
"""Benennt den Anzeigenamen im Code und in den Übersetzungskatalogen um.

Der englische Text ist der Suchschlüssel der Übersetzung: Wird ein Text im Code umbenannt,
muss dieselbe Umbenennung in locales/*/pdfcraft.tsv in Schlüssel UND Übersetzung passieren,
sonst fällt die Übersetzung weg. Dieses Skript macht beides in einem Lauf und prüft danach,
dass keine Katalogzeile ihren Schlüssel im Code verloren hat.

Aufruf:
  python3 marke/umbenennen.py <pdfcraft-wurzel> <craft-i18n-wurzel> [--env marke/marke.env]
    [--texte marke/texte-de.tsv] [--nur-bericht]

Was umbenannt wird:
  - der Name «PdfCraft» in Zeichenketten der Crates, die der Web-Build nutzt (Sätze und die
    wenigen Einzelnamen, die sichtbar sind: Fenstertitel, APP_INFO.name, APP_NAME, About,
    Produzent-/Generatorfelder erzeugter Dateien),
  - der Name in Schlüssel und Übersetzung der Kataloge locales/*/pdfcraft.tsv,
  - die Basis der Links (MARKE_URL).

Was ergänzt wird:
  - die Zeilen, die die Patches neu einbringen (Startseite, Datenschutz, Lizenzen, der
    Herkunfts-Hinweis und der Satz zum Browser), in Deutsch, Französisch und Italienisch,
  - die Zeile, die die Umbenennung neu einbringt (der Hinweis auf der Startseite), und die
    Zeile eines Schlüssels aus craft-libs («Last Opened»).
    Fehlt eine Zeile im Katalog oder weicht ihr Text ab, setzt das Skript ihn neu,
  - die deutschen Texte aus marke/texte-de.tsv: die Texte, die der Katalog von craft-i18n
    nicht hat. Eine Zeile, die im Katalog fehlt, kommt dazu; eine Zeile, die gleichlautend
    englisch ist, wird ersetzt; eine Zeile mit echter Übersetzung bleibt.

Was nicht umbenannt wird:
  - Kommentare, Tests, build.rs, interne Kennungen (id "pdfcraft", Crate-Namen, Befehls-IDs,
    window.pdfcraft, Canvas-ID, localStorage-Schlüssel, Ordner- und Pfadnamen),
  - PDF-Schlüssel, an denen eigene Anmerkungen wiedererkannt werden (z. B. PdfCraftImageCrop,
    %PdfCraft, PdfCraftOCR, PdfCraftPrint),
  - Lizenz-, NOTICE- und ATTRIBUTION-Dateien,
  - der Hinweis «Basiert auf PdfCraft vom ArtCraft-Team» (bleibt als Text stehen),
  - der Herkunfts-Hinweis «Powered by PdfCraft» mit seinem Link (bleibt in allen Sprachen gleich).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------- Regeln

# Die Crates, die `cargo check -p pdfcraft-web` übersetzt (aus cargo metadata).
WEB_CRATES = [
    "crates/a11y",
    "crates/annot",
    "crates/audit",
    "crates/compare",
    "crates/content",
    "crates/cos",
    "crates/create",
    "crates/crypt",
    "crates/edit",
    "crates/engine",
    "crates/export",
    "crates/filters",
    "crates/fonts",
    "crates/forms",
    "crates/geom",
    "crates/js",
    "crates/measure",
    "crates/model",
    "crates/ocr",
    "crates/optimize",
    "crates/oracle",
    "crates/organize",
    "crates/platform",
    "crates/preflight",
    "crates/print",
    "crates/redact",
    "crates/render",
    "crates/sign",
    "crates/testkit",
    "crates/ui-egui",
    "crates/xfa",
    "crates/xfdf",
    "apps/pdfcraft-web",
]

# Dateien, in denen ein «PdfCraft» ohne Leerzeichen ein sichtbarer Name ist
# (Fenstertitel, APP_INFO.name, APP_NAME, About, Produzent und Generator erzeugter Dateien).
EINZELNAME_DATEIEN = {
    "crates/ui-egui/src/lib.rs",
    "crates/ui-egui/src/menus.rs",
    "crates/ui-egui/src/app.rs",
    "crates/ui-egui/src/dialogs/about.rs",
    "crates/create/src/lib.rs",
    "crates/export/src/as_docx.rs",
    "crates/export/src/as_rtf.rs",
    "crates/sign/src/pdf/signing.rs",
    "crates/print/src/spool.rs",
}

# Zeichenketten, die nie angefasst werden: interne Schlüssel, Pfade, Ordner, der Herkunfts-Hinweis.
NICHT_UMBENENNEN = [
    r"PdfCraftImageCrop",
    r"PdfCraftPrint",
    r"PdfCraftOCR",
    r"PdfCraftData",
    r"PdfCraft\.portable",
    r"PdfCraft\.app",
    r"PdfCraft\.AppDir",
    r"%PdfCraft",
    r"Library/",
    r"/Applications/",
    r"gnome-shell/",
    r"PdfCraftApproved",
    r"PdfCraftShowcase",
    r"PdfCraftTest",
    r"PdfCraftReviewer",
    r"storytold/pdfcraft/releases",
    r"storytold/pdfcraft#xfdf",
    r"Based on PdfCraft by the ArtCraft team",
    # Der Herkunfts-Hinweis nennt das Quellprojekt in jeder Sprache gleich.
    r"^Powered by PdfCraft$",
]
NICHT_UMBENENNEN_RE = re.compile("|".join(NICHT_UMBENENNEN))

# Zeichenketten, die nur in einer bestimmten Datei nie angefasst werden: die Adresse des
# Quellprojekts steht als Konstante in crates/engine/src/links.rs und sonst nirgends. Andere
# alte Adressen werden weiter ersetzt.
NICHT_UMBENENNEN_IN_DATEI = {
    "crates/engine/src/links.rs": [r"^https://github\.com/storytold/pdfcraft$"],
}

# Der Name als eigenständiges Wort: «PdfCraft» in «PdfCraft's» ja, «PdfCraftImageCrop» nein.
NAME_RE = re.compile(r"\bPdfCraft\b")

# Links: die alten Ziele und die im Patch stehende Basis weichen MARKE_URL.
ALTE_URLS = [
    "https://getartcraft.com/apps/pdfcraft",
    "https://getartcraft.com",
    "https://discord.gg/artcraft",
    "https://github.com/storytold/pdfcraft",
    "https://pdf.kpxit.ch",
]

# Zeilen für Schlüssel, die die Patches oder die Umbenennung neu einbringen, je Sprache. Idempotent:
# die Zeile fehlt im Katalog oder ihr Text weicht ab, und der Schlüssel steht im Code.
#
# Der Markenname steht in den Schlüsseln, die ihn enthalten: der Quelltext «Files you open in
# PdfCraft appear here» heisst nach der Umbenennung «Files you open in <Name> appear here».
def neue_zeilen(name: str) -> dict[str, dict[str, str]]:
    return {
        "de": {
            "Home page": "Startseite",
            "Privacy policy": "Datenschutz",
            "Licences": "Lizenzen",
            "Based on PdfCraft by the ArtCraft team, MIT OR Apache-2.0.": "Basiert auf PdfCraft vom ArtCraft-Team, MIT oder Apache-2.0.",
            "The editor runs in your browser. No account, and your files are never uploaded.": "Der Editor läuft in Ihrem Browser. Kein Konto nötig, Ihre Dateien werden nicht hochgeladen.",
            f"Files you open in {name} appear here": f"Dateien, die Sie in {name} öffnen, erscheinen hier",
            "Last Opened": "Zuletzt geöffnet",
        },
        "fr": {
            "Home page": "Page d'accueil",
            "Privacy policy": "Politique de confidentialité",
            "Licences": "Licences",
            "Based on PdfCraft by the ArtCraft team, MIT OR Apache-2.0.": "Basé sur PdfCraft de l'équipe ArtCraft, MIT ou Apache-2.0.",
            "The editor runs in your browser. No account, and your files are never uploaded.": "L'éditeur s'exécute dans votre navigateur. Aucun compte n'est nécessaire, vos fichiers ne sont pas téléversés.",
            f"Files you open in {name} appear here": f"Les fichiers que vous ouvrez dans {name} apparaissent ici",
            "Last Opened": "Ouvert en dernier",
        },
        "it": {
            "Home page": "Pagina iniziale",
            "Privacy policy": "Informativa sulla privacy",
            "Licences": "Licenze",
            "Based on PdfCraft by the ArtCraft team, MIT OR Apache-2.0.": "Basato su PdfCraft del team ArtCraft, MIT o Apache-2.0.",
            "The editor runs in your browser. No account, and your files are never uploaded.": "L'editor funziona nel browser. Non serve un account, i tuoi file non vengono caricati.",
            f"Files you open in {name} appear here": f"I file che apri in {name} compaiono qui",
            "Last Opened": "Ultima apertura",
        },
    }


# Schlüssel, die den alten Namen behalten (der Herkunfts-Hinweis).
GESCHUETZT = {"Based on PdfCraft by the ArtCraft team, MIT OR Apache-2.0."}

# Zeilen aus marke/texte-de.tsv, deren Übersetzung ersetzt werden darf, auch wenn der Katalog
# für den Schlüssel schon eine hat.
UEBERSCHREIBEN = {"An open-source PDF workbench — local, private, and scriptable."}

# Die deutschen Texte, die der Katalog von craft-i18n nicht hat: marke/texte-de.tsv.
TEXTE_DATEI = "texte-de.tsv"

# Schlüssel, die in craft-libs stehen und nicht in PdfCraft: «Last Opened» stammt aus
# crates/ui-shell/src/shell/words.rs. Die Prüfung «Schlüssel steht im Code» nimmt sie aus, damit
# ihre Zeile im Katalog entsteht und nicht als Fehler gemeldet wird.
AUSSERHALB_DES_CODES = {"Last Opened"}

TEST_DATEI_RE = re.compile(r"(^|/)(tests?)(/|$)|(^|/)[^/]*tests?\.rs$|_tests?\.rs$")
CFG_TEST_RE = re.compile(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]")
CHAR_RE = re.compile(r"'(\\u\{[0-9a-fA-F]+\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'\n])'")
RAW_RE = re.compile(r"(?:b|c)?r(#*)\"")


# --------------------------------------------------------------------------- Umbenennen


def umbenennen(text: str, name: str, url: str) -> str:
    """Der Name und die Linkbasis in einem Text."""
    basis = url.rstrip("/")
    for alt in ALTE_URLS:
        text = text.replace(alt, basis)
    return NAME_RE.sub(name, text)


def escape_aufloesen(text: str) -> str:
    """Die Katalog-Escapes \\n \\t \\\\ eines Schlüssels."""
    out = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in "nt\\":
            out.append({"n": "\n", "t": "\t", "\\": "\\"}[text[i + 1]])
            i += 2
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


# --------------------------------------------------------------------------- Rust-Leser


def zeichenketten(text: str) -> list[tuple[int, int, str, bool]]:
    """(Anfang, Ende, Inhalt, in_test) des Inhalts jeder Zeichenkette einer Rust-Datei.

    Kommentare, Zeichenliterale und Lifetimes werden übersprungen; ein `#[cfg(test)]`-Element
    markiert seinen Bereich, damit Tests unverändert bleiben.
    """
    out: list[tuple[int, int, str, bool]] = []
    test_tiefen: list[int] = []
    tiefe = 0
    cfg_test = False
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            offen, j = 1, i + 2
            while j < n and offen:
                if text.startswith("/*", j):
                    offen += 1
                    j += 2
                elif text.startswith("*/", j):
                    offen -= 1
                    j += 2
                else:
                    j += 1
            i = j
            continue
        if c == "'":
            m = CHAR_RE.match(text, i)
            i = m.end() if m else i + 1
            continue
        if c in "bcr":
            roh = RAW_RE.match(text, i)
            if roh and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")):
                hashes = roh.group(1)
                ende = text.find('"' + hashes, roh.end())
                if ende < 0:
                    break
                out.append((roh.end(), ende, text[roh.end() : ende], bool(test_tiefen)))
                i = ende + 1 + len(hashes)
                continue
        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    break
                j += 1
            out.append((i + 1, j, text[i + 1 : j], bool(test_tiefen)))
            i = j + 1
            continue
        m = CFG_TEST_RE.match(text, i)
        if m:
            cfg_test = True
            i = m.end()
            continue
        if c == "{":
            tiefe += 1
            if cfg_test:
                test_tiefen.append(tiefe)
                cfg_test = False
            i += 1
            continue
        if c == "}":
            if test_tiefen and test_tiefen[-1] == tiefe:
                test_tiefen.pop()
            tiefe -= 1
            i += 1
            continue
        if cfg_test and c == ";":
            cfg_test = False
        i += 1
    return out


def dateien(wurzel: Path) -> list[Path]:
    """Die Rust- und HTML-Dateien der Web-Crates ohne Testdateien und ohne build.rs."""
    out: list[Path] = []
    for rel in WEB_CRATES:
        basis = wurzel / rel
        if not basis.is_dir():
            raise SystemExit(f"{rel}: fehlt unter {wurzel}")
        for pfad in sorted(basis.rglob("*")):
            if not pfad.is_file() or pfad.suffix not in (".rs", ".html"):
                continue
            rel_pfad = pfad.relative_to(wurzel).as_posix()
            if TEST_DATEI_RE.search(rel_pfad) or pfad.name == "build.rs":
                continue
            out.append(pfad)
    return out


def rust_umbenennen(wurzel: Path, name: str, url: str, bericht: list[str], nur_bericht: bool) -> tuple[set[str], set[str]]:
    """Benennt in den Rust- und HTML-Dateien um. Liefert die Zeichenketten vorher und nachher."""
    vorher: set[str] = set()
    nachher: set[str] = set()
    for pfad in dateien(wurzel):
        rel = pfad.relative_to(wurzel).as_posix()
        text = pfad.read_text(encoding="utf-8")
        if pfad.suffix == ".html":
            neu = umbenennen(text, name, url)
            vorher.add(text)
            nachher.add(neu)
            if neu != text:
                bericht.append(f"  {rel}: HTML")
                if not nur_bericht:
                    pfad.write_text(neu, encoding="utf-8")
            continue
        ersetzungen: list[tuple[int, int, str]] = []
        for anfang, ende, inhalt, in_test in zeichenketten(text):
            vorher.add(inhalt)
            if in_test:
                nachher.add(inhalt)
                continue
            hat_name = bool(NAME_RE.search(inhalt))
            hat_url = any(alt in inhalt for alt in ALTE_URLS)
            if not hat_name and not hat_url:
                nachher.add(inhalt)
                continue
            if NICHT_UMBENENNEN_RE.search(inhalt):
                nachher.add(inhalt)
                continue
            if any(re.search(muster, inhalt) for muster in NICHT_UMBENENNEN_IN_DATEI.get(rel, ())):
                nachher.add(inhalt)
                continue
            if hat_name and not hat_url and " " not in inhalt and rel not in EINZELNAME_DATEIEN:
                nachher.add(inhalt)
                continue
            neu_inhalt = umbenennen(inhalt, name, url)
            if neu_inhalt == inhalt:
                nachher.add(inhalt)
                continue
            zeile = text.count("\n", 0, anfang) + 1
            bericht.append(f"  {rel}:{zeile}: {inhalt[:80]!r} -> {neu_inhalt[:80]!r}")
            ersetzungen.append((anfang, ende, neu_inhalt))
            nachher.add(neu_inhalt)
        neu = text
        for anfang, ende, neu_inhalt in reversed(ersetzungen):
            neu = neu[:anfang] + neu_inhalt + neu[ende:]
        if neu != text and not nur_bericht:
            pfad.write_text(neu, encoding="utf-8")
    return vorher, nachher


def im_code(schluessel: str, zeichenketten: set[str]) -> bool:
    """Ob der Schlüssel als Zeichenkette im Code steht (mit und ohne Katalog-Escapes)."""
    return schluessel in zeichenketten or escape_aufloesen(schluessel) in zeichenketten


def schluessel_im_code(schluessel: str, zeichenketten: set[str]) -> bool:
    """Ob der Schlüssel als Zeichenkette im Code steht oder ausgenommen ist."""
    return im_code(schluessel, zeichenketten) or schluessel in AUSSERHALB_DES_CODES


# --------------------------------------------------------------------------- Kataloge


def kataloge(i18n: Path) -> list[Path]:
    return sorted((i18n / "locales").glob("*/pdfcraft.tsv"))


def katalog_zeile(zeile: str) -> tuple[str, str, str] | None:
    """(Kontext, Quelltext, Übersetzung) einer Katalogzeile; None für Kommentar und Leerzeile."""
    if not zeile or zeile.startswith("#"):
        return None
    teile = zeile.split("\t")
    if len(teile) == 3:
        return teile[0], teile[1], teile[2]
    if len(teile) == 2:
        return "", teile[0], teile[1]
    return None


def texte_de(pfad: Path) -> list[tuple[str, str, str]]:
    """(Kontext, englischer Quelltext, Übersetzung) je Zeile der deutschen Texte."""
    if not pfad.is_file():
        return []
    out: list[tuple[str, str, str]] = []
    for nummer, zeile in enumerate(pfad.read_text(encoding="utf-8").split("\n"), 1):
        if not zeile or zeile.startswith("#"):
            continue
        teile = zeile.split("\t")
        if len(teile) != 3:
            raise SystemExit(f"{pfad}:{nummer}: {len(teile)} Spalten, erwartet 3")
        out.append((teile[0], teile[1], teile[2]))
    return out


def gemeinsamer_katalog(pfad: Path) -> dict[tuple[str, str], str]:
    """(Kontext, Quelltext) -> Übersetzung des gemeinsamen Katalogs."""
    out: dict[tuple[str, str], str] = {}
    if not pfad.is_file():
        return out
    for zeile in pfad.read_text(encoding="utf-8").split("\n"):
        teile = katalog_zeile(zeile)
        if teile:
            out[(teile[0], teile[1])] = teile[2]
    return out


def kataloge_umbenennen(
    i18n: Path,
    name: str,
    url: str,
    code_vorher: set[str],
    code_nachher: set[str],
    bericht: list[str],
    nur_bericht: bool,
    deutsche_texte: list[tuple[str, str, str]],
) -> dict:
    """Benennt Schlüssel und Übersetzungen und zählt die Schlüssel im Code."""
    zahlen = {"vorher": 0, "nachher": 0, "umbenannt": 0, "uebersetzt": 0, "neu": 0, "angepasst": 0, "texte": 0}
    verloren: list[str] = []
    gewuenschte = neue_zeilen(name)
    gemeinsam = gemeinsamer_katalog(i18n / "locales/de/common.tsv")
    for pfad in kataloge(i18n):
        sprache = pfad.parent.name
        gewuenscht = gewuenschte.get(sprache, {})
        texte = deutsche_texte if sprache == "de" else []
        text = pfad.read_text(encoding="utf-8")
        ausgabe: list[str] = []
        vorhanden: set[str] = set()
        for zeile in text.split("\n"):
            if not zeile or zeile.startswith("#"):
                ausgabe.append(zeile)
                continue
            teile = zeile.split("\t")
            if len(teile) not in (2, 3):
                ausgabe.append(zeile)
                continue
            context, quelle, uebersetzung = (teile[0], teile[1], teile[2]) if len(teile) == 3 else ("", teile[0], teile[1])
            vorhanden.add(quelle)
            vorher_da = schluessel_im_code(quelle, code_vorher)
            if vorher_da:
                zahlen["vorher"] += 1
            if quelle in GESCHUETZT:
                # Der Schlüssel behält den Namen; die Übersetzung folgt dem Wunsch der Sprache.
                neu_uebersetzung = gewuenscht.get(quelle, uebersetzung)
                if neu_uebersetzung != uebersetzung:
                    zahlen["angepasst"] += 1
                    bericht.append(f"  locales/{sprache}: {quelle!r} -> {neu_uebersetzung!r}")
                ausgabe.append("\t".join((context, quelle, neu_uebersetzung)) if len(teile) == 3 else "\t".join((quelle, neu_uebersetzung)))
                if vorher_da:
                    zahlen["nachher"] += 1
                continue
            neu_quelle = umbenennen(quelle, name, url)
            if neu_quelle != quelle and not (vorher_da and schluessel_im_code(neu_quelle, code_nachher)):
                # Der Schlüssel steht nicht im Code, oder der neue fehlt dort: nichts anfassen.
                ausgabe.append(zeile)
                if vorher_da and not schluessel_im_code(quelle, code_nachher):
                    verloren.append(f"{pfad.parent.name}: {quelle!r}")
                elif vorher_da:
                    zahlen["nachher"] += 1
                continue
            if neu_quelle != quelle:
                zahlen["umbenannt"] += 1
            neu_uebersetzung = umbenennen(uebersetzung, name, url) if vorher_da or neu_quelle != quelle else uebersetzung
            wunsch = gewuenscht.get(neu_quelle)
            if wunsch is not None:
                if wunsch != neu_uebersetzung:
                    neu_uebersetzung = wunsch
                    zahlen["angepasst"] += 1
                    bericht.append(f"  locales/{sprache}: {quelle!r} -> {neu_uebersetzung!r}")
            elif neu_uebersetzung != uebersetzung:
                zahlen["uebersetzt"] += 1
            ausgabe.append("\t".join((context, neu_quelle, neu_uebersetzung)) if len(teile) == 3 else "\t".join((neu_quelle, neu_uebersetzung)))
            if schluessel_im_code(neu_quelle, code_nachher):
                zahlen["nachher"] += 1
            elif vorher_da:
                verloren.append(f"{pfad.parent.name}: {quelle!r}")
        # Neue Zeilen vor der abschliessenden Leerzeile einfügen, damit die Datei mit einem
        # Zeilenumbruch endet.
        neu_zeilen = [
            (quelle, uebersetzung)
            for quelle, uebersetzung in gewuenscht.items()
            if quelle not in vorhanden and schluessel_im_code(quelle, code_nachher)
        ]
        # Die deutschen Texte aus marke/texte-de.tsv: eine Zeile, die im Katalog fehlt, kommt
        # dazu; eine Zeile, die gleichlautend englisch ist, wird ersetzt; eine echte
        # Übersetzung bleibt, ausser sie steht in UEBERSCHREIBEN.
        texte_zeilen: list[tuple[str, str, str]] = []
        for context, quelle, uebersetzung in texte:
            context = umbenennen(context, name, url)
            quelle = umbenennen(quelle, name, url)
            uebersetzung = umbenennen(uebersetzung, name, url)
            gefunden = None
            for i, zeile in enumerate(ausgabe):
                teile = katalog_zeile(zeile)
                if teile and teile[0] == context and teile[1] == quelle:
                    gefunden = (i, teile)
                    break
            if gefunden is None:
                # Der gemeinsame Katalog hat für den Schlüssel eine echte Übersetzung: die
                # bleibt, und die Zeile kommt nicht noch einmal in den eigenen Katalog.
                if (context, quelle) in gemeinsam and gemeinsam[(context, quelle)] != quelle:
                    bericht.append(f"  locales/{sprache}: {quelle!r} bleibt im gemeinsamen Katalog")
                    continue
                texte_zeilen.append((context, quelle, uebersetzung))
                zahlen["texte"] += 1
                bericht.append(f"  locales/{sprache}: neue Zeile {quelle!r}")
                continue
            i, (k_context, k_quelle, alt) = gefunden
            if alt != k_quelle and k_quelle not in UEBERSCHREIBEN:
                bericht.append(f"  locales/{sprache}: {quelle!r} behält seine Übersetzung")
                continue
            if alt == uebersetzung:
                continue
            ausgabe[i] = "\t".join((k_context, k_quelle, uebersetzung))
            zahlen["texte"] += 1
            bericht.append(f"  locales/{sprache}: {quelle!r} -> {uebersetzung!r}")
        if neu_zeilen or texte_zeilen:
            ende = len(ausgabe)
            while ende > 0 and ausgabe[ende - 1] == "":
                ende -= 1
            ausgabe[ende:ende] = [f"\t{quelle}\t{uebersetzung}" for quelle, uebersetzung in neu_zeilen]
            ausgabe[ende + len(neu_zeilen) : ende + len(neu_zeilen)] = [
                "\t".join((context, quelle, uebersetzung)) for context, quelle, uebersetzung in texte_zeilen
            ]
            zahlen["neu"] += len(neu_zeilen)
            for quelle, _ in neu_zeilen:
                bericht.append(f"  locales/{sprache}: neue Zeile {quelle!r}")
        neu_text = "\n".join(ausgabe)
        if neu_text != text and not nur_bericht:
            pfad.write_text(neu_text, encoding="utf-8")
    zahlen["verloren"] = verloren
    return zahlen


# --------------------------------------------------------------------------- Haupt


def env_lesen(pfad: Path) -> dict[str, str]:
    werte = {}
    for zeile in pfad.read_text(encoding="utf-8").split("\n"):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        schluessel, wert = zeile.split("=", 1)
        werte[schluessel.strip()] = wert.strip().strip('"').strip("'")
    return werte


def main() -> int:
    p = argparse.ArgumentParser(description="Anzeigename im Code und in den Katalogen umbenennen")
    p.add_argument("pdfcraft", help="Wurzel des pdfcraft-Klons")
    p.add_argument("i18n", help="Wurzel des craft-i18n-Klons")
    p.add_argument("--env", default=str(Path(__file__).with_name("marke.env")))
    p.add_argument("--texte", default=str(Path(__file__).with_name(TEXTE_DATEI)), help="die deutschen Texte")
    p.add_argument("--nur-bericht", action="store_true", help="nichts schreiben, nur auflisten")
    args = p.parse_args()

    werte = env_lesen(Path(args.env))
    name, url = werte.get("MARKE_NAME", ""), werte.get("MARKE_URL", "")
    if not name or not url:
        raise SystemExit(f"{args.env}: MARKE_NAME und MARKE_URL müssen gesetzt sein")
    pdfcraft, i18n = Path(args.pdfcraft), Path(args.i18n)
    if not (pdfcraft / "crates").is_dir() or not (i18n / "locales").is_dir():
        raise SystemExit("Pfade prüfen: pdfcraft-Wurzel und craft-i18n-Wurzel erwartet")

    bericht: list[str] = []
    code_vorher, code_nachher = rust_umbenennen(pdfcraft, name, url, bericht, args.nur_bericht)
    deutsche_texte = texte_de(Path(args.texte))
    zahlen = kataloge_umbenennen(i18n, name, url, code_vorher, code_nachher, bericht, args.nur_bericht, deutsche_texte)

    print(f"Marke: {name} ({url})")
    print(f"Code: {len(bericht)} Stellen")
    for zeile in bericht:
        print(zeile)
    print(
        f"Katalogzeilen mit Schlüssel im Code: vorher {zahlen['vorher']}, nachher {zahlen['nachher']} "
        f"(Schlüssel umbenannt {zahlen['umbenannt']}, Übersetzungen angepasst {zahlen['uebersetzt']}, "
        f"Texte gesetzt {zahlen['angepasst']}, neue Zeilen {zahlen['neu']}, "
        f"deutsche Texte gesetzt {zahlen['texte']})"
    )
    if zahlen["verloren"]:
        print("Verlorene Schlüssel:")
        for zeile in zahlen["verloren"]:
            print(f"  {zeile}")
        return 1
    print("Keine Katalogzeile hat ihren Schlüssel im Code verloren.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
