# KPX PDF – Web-Editor

Dieses Repo baut den öffentlichen PDF-Editor «KPX PDF» für das Web. Grundlage ist PdfCraft
(Rust und egui, als WebAssembly im Browser, MIT OR Apache-2.0). Gezählt wird nur die Web-Ausgabe.

## Aufbau

| Pfad | Inhalt |
|---|---|
| `upstream.env` | Die festen Stände der drei Quellen (Version und Commit). |
| `patches/pdfcraft/*.patch` | Gezielte Änderungen am Editor, nummeriert und mit `git apply` auf `PDFCRAFT_REV` anwendbar. |
| `site/` | Die Website: Startseite, Datenschutz, Lizenzen und die 404-Seite. |
| `nginx.conf` | Die Vorlage für nginx: Kopfzeilen, Cache-Regeln und die Content-Security-Policy. |
| `Dockerfile` | Das Image: die Website, das Editor-Zip und die nginx-Vorlage mit den CSP-Hashes. |
| `marke/marke.env` | `MARKE_NAME` und `MARKE_URL`. |
| `marke/umbenennen.py` | Benennt den Anzeigenamen im Code und in `locales/*/pdfcraft.tsv` um, ergänzt die neuen Texte in Deutsch, Französisch und Italienisch, übernimmt `marke/texte-de.tsv` in den deutschen Katalog und prüft, dass keine Übersetzung ihren Schlüssel verliert. |
| `marke/texte-de.tsv` | Die deutschen Texte, die der Katalog von craft-i18n nicht hat: derselbe Aufbau wie die Kataloge, eine Zeile je Text. `umbenennen.py` nimmt sie in den deutschen Katalog der Arbeitskopie auf. |
| `marke/logo-svg.py` | Schreibt `marke/kpx-logo.png` pixelgenau nach SVG um. |
| `marke/kpx-logo*.svg`, `marke/favicon.ico` | Logo für den Info-Dialog und Favicon der Seite. |
| `build.sh` | Holt die Quellen, wendet Patches und Umbenennung an, baut und legt das Zip ab. |
| `dist/` | `kpx-pdf-editor-<version>-<BUILD_NR>.zip` und `SHA256SUMS`. |

Die Patches enthalten keine Umbenennung. Die Massenumbenennung macht allein `umbenennen.py`,
damit ein Update der Quellen nur die Patches betrifft.

## Exporte im Browser

`patches/pdfcraft/07-web-exporte.patch` repariert die Exporte im Browser. Der Dateidienst des
Browsers kennt kein Panel, das nach dem Ziel fragt, und beantwortet eine Speicher-Anfrage darum
mit «nicht verfügbar». Die Speicher-Anfrage beantwortet sich deshalb selbst: Sie nimmt den
vorgeschlagenen Dateinamen als Pfad, und die Fortsetzung läuft wie nach einer Auswahl, über
`process_picks`. Die Bytes schreibt sie über `host.files().write`, was im Browser einen Download
auslöst. Betroffen sind Word, PowerPoint, HTML, RTF, die Formulardaten, die optimierte Kopie, der
Bildbereich als PNG, die signierte Kopie und die Messwerte als CSV. Auf dem Desktop bleibt alles
unverändert.

## Deutsche Texte

Der Katalog von craft-i18n hat nicht für jeden Text der Oberfläche eine deutsche Zeile. Die
fehlenden Texte und die Zeilen, die dort gleichlautend englisch stehen, stehen in
`marke/texte-de.tsv`, im selben Format wie die Kataloge. `umbenennen.py` nimmt sie in den deutschen
Katalog der Arbeitskopie auf: Eine Zeile, die im Katalog fehlt, kommt dazu; eine Zeile, die
gleichlautend englisch ist, wird ersetzt; eine Zeile mit echter Übersetzung bleibt. Eigennamen,
Formate und Einheiten (PDF, OCR, RGB …) bleiben englisch, wie auch der Herkunfts-Hinweis
«Powered by PdfCraft».

## Bauen

```
./build.sh
```

Das Skript setzt `RUSTUP_HOME`, `CARGO_HOME` und `PATH` auf `.bau/rustup`, `.bau/cargo` und
`.bau/bin`, setzt `CRAFT_I18N_DIR` und `CRAFT_FONTS_DIR`, wendet die Patches an und baut mit
`packaging/web/package.sh`. Danach entpackt es das Ergebnis, legt das Favicon dazu und schreibt
`dist/kpx-pdf-editor-<version>-<BUILD_NR>.zip` samt `dist/SHA256SUMS`. Passt ein Patch nicht, nennt das
Skript ihn. Am Ende nennt es die Grösse der WebAssembly-Dateien, roh und gepackt.

Schalter:

| Variable | Wirkung |
|---|---|
| `BUILD_NR=7` | Nummer im Dateinamen des Zips (Vorgabe 1). |
| `OHNE_SIMD=1` | Baut ohne `+simd128`. |
| `NUR_QUELLE=1` | Holt die Quellen, wendet Patches und Umbenennung an, baut nicht. |
| `CARGO_BUILD_JOBS=8` | Parallele Jobs (Vorgabe 16). |
| `SPRACHEN="de fr it en"` | Sprachen im Paket. Alle Ordner unter `.bau/quelle/craft-i18n/locales`, die nicht auf der Liste stehen, entfernt das Skript nach der Umbenennung. `SPRACHEN=alle` lässt alle Sprachen stehen. |
| `ZUSATZSCHRIFTEN=0` | Lässt die Zusatzschriften aus `craft-fonts` weg; `CRAFT_FONTS_DIR` zeigt dann auf den leeren, nicht vorhandenen Ordner `.bau/keine-schriften`. `ZUSATZSCHRIFTEN=1` baut mit den Zusatzschriften. |
| `CARGO_PROFILE_RELEASE_OPT_LEVEL=s` | Optimierung des Release-Profils (Vorgabe `s`). |
| `CARGO_PROFILE_RELEASE_LTO=fat` | Link-Zeit des Release-Profils (Vorgabe `fat`). |
| `CARGO_PROFILE_RELEASE_STRIP=debuginfo` | Strippen des Release-Profils (Vorgabe `debuginfo`). |

Die Vorgaben der letzten drei sorgen für ein kleines Paket: wenig Optimierung und volle
Link-Zeit beim WebAssembly. `debuginfo` schneidet die Debug-Informationen ab, die Symbole bleiben.
`true` würde auch den Abschnitt `target_features` aus der .wasm entfernen, und wasm-opt lehnt
danach SIMD und Bulk-Memory ab («error validating input»).

Prüfen ohne Release-Build:

```
export RUSTUP_HOME=$PWD/.bau/rustup CARGO_HOME=$PWD/.bau/cargo \
       PATH=$PWD/.bau/bin:$PWD/.bau/cargo/bin:$PATH CARGO_INCREMENTAL=0 \
       CARGO_BUILD_JOBS=8 CARGO_TARGET_DIR=$PWD/.bau/target
cd .bau/quelle/pdfcraft
timeout 3000 cargo check -p pdfcraft-web --target wasm32-unknown-unknown
```

## Aktualisieren

1. In `upstream.env` `PDFCRAFT_VERSION` und `PDFCRAFT_REV` auf den neuen Stand setzen, dazu
   `CRAFT_I18N_REV` und `CRAFT_FONTS_REV`.
2. `NUR_QUELLE=1 ./build.sh` laufen lassen. Passt ein Patch nicht, nennt das Skript ihn.
3. Den Patch anpassen und Schritt 2 wiederholen, bis alle Patches greifen.
4. `cargo check` wie oben, dann `./build.sh`.

## Marke ändern

`MARKE_NAME` und `MARKE_URL` stehen in `marke/marke.env`. `umbenennen.py` speist beide in Code
und Kataloge ein. Die Links im Hilfe-Menü (Startseite, Datenschutz, Lizenzen) stehen als
Konstanten in `crates/engine/src/links.rs` und folgen `MARKE_URL`.

Das Logo `marke/kpx-logo.png` wird von `marke/logo-svg.py` nach SVG umgeschrieben, weil der
Info-Dialog des Frameworks nur SVG-Bilder annimmt. Die Umcodierung ist pixelgenau und wird
gegen das Original geprüft:

```
python3 marke/logo-svg.py marke/kpx-logo.png marke/kpx-logo.svg --pruefen
python3 marke/logo-svg.py marke/kpx-logo.png marke/kpx-logo-dunkel.svg --platte --pruefen
```

Die dunkle Variante setzt dasselbe Bild auf eine weisse Platte, damit es im dunklen Dialog lesbar
bleibt.

## Lizenz

Der Editor steht unter MIT OR Apache-2.0. `LICENSE-*`, `NOTICE` und `ATTRIBUTION.md` bleiben
unverändert. Der Info-Dialog nennt PdfCraft und das ArtCraft-Team als Text.

Der Hinweis «Powered by PdfCraft» mit dem Link auf [PdfCraft](https://github.com/storytold/pdfcraft)
steht im Fuss der Website, im Hilfe-Menü, im Info-Dialog und unter dem Datenschutz-Hinweis auf der
Startseite des Editors. Er bleibt in allen Sprachen gleich, und `umbenennen.py` fasst ihn nicht an.
