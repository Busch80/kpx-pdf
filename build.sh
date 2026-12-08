#!/usr/bin/env bash
# KPX PDF: holt die Quellen auf die festen Stände aus upstream.env, wendet die Patches und die
# Umbenennung an, baut den Web-Editor und legt das Ergebnis als Zip mit Prüfsumme ab.
#
# Aufruf:  ./build.sh
#
# Schalter (Umgebungsvariablen):
#   BUILD_NR=7        Nummer im Dateinamen des Zips (Vorgabe 1)
#   OHNE_SIMD=1       baut ohne +simd128
#   NUR_QUELLE=1      holt die Quellen, wendet Patches und Umbenennung an, baut aber nicht
#   CARGO_BUILD_JOBS  parallele Jobs (Vorgabe 16)
#   SPRACHEN="de fr it en"  Sprachen im Paket; "alle" lässt alle Sprachordner stehen
#   ZUSATZSCHRIFTEN=0       Zusatzschriften weglassen (Vorgabe 0; 1 = mit craft-fonts)
#   CARGO_PROFILE_RELEASE_OPT_LEVEL  Optimierung des Release-Profils (Vorgabe s)
#   CARGO_PROFILE_RELEASE_LTO         Link-Zeit des Release-Profils (Vorgabe fat)
#   CARGO_PROFILE_RELEASE_STRIP       Strippen des Release-Profils (Vorgabe debuginfo)
#
# Werkzeuge liegen in .bau/rustup, .bau/cargo und .bau/bin; nichts wird systemweit installiert.
set -euo pipefail

WURZEL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$WURZEL"

fehler() {
  echo "Fehler: $*" >&2
  exit 1
}

# --- Werkzeuge ---------------------------------------------------------------
export RUSTUP_HOME="$WURZEL/.bau/rustup"
export CARGO_HOME="$WURZEL/.bau/cargo"
export PATH="$WURZEL/.bau/bin:$WURZEL/.bau/cargo/bin:$PATH"
export CARGO_INCREMENTAL=0
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-16}"
export CARGO_TARGET_DIR="$WURZEL/.bau/target"

for werkzeug in git cargo trunk python3 zip; do
  command -v "$werkzeug" >/dev/null || fehler "$werkzeug nicht gefunden (PATH: $PATH)"
done

# --- Feste Stände ------------------------------------------------------------
[ -f upstream.env ] || fehler "upstream.env fehlt"
set -a
# shellcheck source=upstream.env
. ./upstream.env
set +a
: "${PDFCRAFT_VERSION:?upstream.env: PDFCRAFT_VERSION fehlt}"
: "${PDFCRAFT_REV:?upstream.env: PDFCRAFT_REV fehlt}"
: "${CRAFT_I18N_REV:?upstream.env: CRAFT_I18N_REV fehlt}"
: "${CRAFT_FONTS_REV:?upstream.env: CRAFT_FONTS_REV fehlt}"

QUELLE="$WURZEL/.bau/quelle"
PFAD="$QUELLE/pdfcraft"
mkdir -p "$QUELLE"

# --- Quellen holen -----------------------------------------------------------
# Jeder Lauf setzt den Klon frisch auf den festen Commit zurück; .bau/target bleibt erhalten.
hole() {
  local name="$1" rev="$2" url="$3"
  local ziel="$QUELLE/$name"
  local lokal="$WURZEL/.bau/$name"

  if [ ! -d "$ziel/.git" ]; then
    if [ -d "$lokal/.git" ]; then
      git clone --quiet "$lokal" "$ziel" || fehler "$name: Klon aus $lokal fehlgeschlagen"
    else
      git clone --quiet "$url" "$ziel" || fehler "$name: Klon aus $url fehlgeschlagen"
    fi
  fi

  local geholt=0
  for herkunft in "$lokal" "$url"; do
    [ -e "$herkunft" ] || continue
    if git -C "$ziel" fetch --quiet --force "$herkunft" '+refs/heads/*:refs/remotes/origin/*' '+refs/tags/*:refs/tags/*' 2>/dev/null &&
      git -C "$ziel" cat-file -e "$rev^{commit}" 2>/dev/null; then
      geholt=1
      break
    fi
  done
  [ "$geholt" = 1 ] || fehler "$name: Commit $rev weder im lokalen Klon noch unter $url gefunden"

  git -C "$ziel" checkout --quiet --detach "$rev" || fehler "$name: Checkout von $rev fehlgeschlagen"
  git -C "$ziel" reset --quiet --hard "$rev"
  git -C "$ziel" clean -qfdx
  [ "$(git -C "$ziel" rev-parse HEAD)" = "$rev" ] || fehler "$name: HEAD ist nicht $rev"
  echo "Quelle $name auf $rev"
}

hole pdfcraft "$PDFCRAFT_REV" "https://github.com/storytold/pdfcraft"
hole craft-i18n "$CRAFT_I18N_REV" "https://github.com/storytold/craft-i18n"
hole craft-fonts "$CRAFT_FONTS_REV" "https://github.com/storytold/craft-fonts"

# --- Patches -----------------------------------------------------------------
shopt -s nullglob
patches=(patches/pdfcraft/*.patch)
shopt -u nullglob
[ "${#patches[@]}" -gt 0 ] || fehler "keine Patches in patches/pdfcraft"
for patch in "${patches[@]}"; do
  git -C "$PFAD" apply --check "$WURZEL/$patch" ||
    fehler "Patch $(basename "$patch") passt nicht auf $PDFCRAFT_REV (Stand: $(git -C "$PFAD" rev-parse --short HEAD))"
  git -C "$PFAD" apply "$WURZEL/$patch" || fehler "Patch $(basename "$patch") liess sich nicht anwenden"
  echo "Patch $(basename "$patch") angewandt"
done

# --- Marke -------------------------------------------------------------------
# Das Logo und seine SVG-Umcodierung (marke/logo-svg.py) liegen im Quellbaum unter assets/kpx/.
mkdir -p "$PFAD/assets/kpx"
for datei in kpx-logo.png kpx-logo.svg kpx-logo-dunkel.svg; do
  [ -f "marke/$datei" ] || fehler "marke/$datei fehlt"
  cp "marke/$datei" "$PFAD/assets/kpx/$datei"
done

python3 marke/umbenennen.py "$PFAD" "$QUELLE/craft-i18n" || fehler "marke/umbenennen.py fehlgeschlagen"

# --- Sprachen ----------------------------------------------------------------
# Nach der Umbenennung bleiben nur die gewünschten Sprachordner in der Arbeitskopie unter
# .bau/quelle/craft-i18n/locales. Der Klon selbst wird beim nächsten Lauf zurückgesetzt.
SPRACHEN="${SPRACHEN:-de fr it en}"
LOCALES="$QUELLE/craft-i18n/locales"
if [ "$SPRACHEN" = "alle" ]; then
  echo "Sprachen: alle"
else
  for ordner in "$LOCALES"/*/; do
    [ -d "$ordner" ] || continue
    case "$ordner" in
      "$QUELLE"/*) ;;
      *) fehler "Sprachordner ausserhalb von $QUELLE: $ordner" ;;
    esac
    sprache="$(basename "$ordner")"
    case " $SPRACHEN " in
      *" $sprache "*) ;;
      *) rm -rf "$ordner"; echo "Sprache entfernt: $sprache" ;;
    esac
  done
  echo "Sprachen: $SPRACHEN"
fi

# --- Bauen -------------------------------------------------------------------
export CRAFT_I18N_DIR="$QUELLE/craft-i18n"
if [ "${ZUSATZSCHRIFTEN:-0}" = "1" ]; then
  export CRAFT_FONTS_DIR="$QUELLE/craft-fonts"
  echo "Zusatzschriften: ja"
else
  # Leerer, nicht vorhandener Ordner: die Zusatzschriften aus craft-fonts fehlen im Paket.
  export CRAFT_FONTS_DIR="$WURZEL/.bau/keine-schriften"
  echo "Zusatzschriften: nein"
fi

# Kleinere Pakete: wenig Optimierung und volle Link-Zeit beim WebAssembly.
export CARGO_PROFILE_RELEASE_OPT_LEVEL="${CARGO_PROFILE_RELEASE_OPT_LEVEL:-s}"
export CARGO_PROFILE_RELEASE_LTO="${CARGO_PROFILE_RELEASE_LTO:-fat}"
# `debuginfo` statt `true`: `true` entfernt den Abschnitt `target_features` aus der .wasm. Danach
# lehnt wasm-opt SIMD und Bulk-Memory ab («error validating input»).
export CARGO_PROFILE_RELEASE_STRIP="${CARGO_PROFILE_RELEASE_STRIP:-debuginfo}"

if [ "${OHNE_SIMD:-}" = "1" ]; then
  # Cargo hängt den Wert an die rustflags aus .cargo/config.toml an; das letzte -C target-feature
  # gilt, also bleibt simd128 aus. Der Host-Build (xtask, OCR-Worker) bleibt unverändert.
  export CARGO_TARGET_WASM32_UNKNOWN_UNKNOWN_RUSTFLAGS="-C target-feature=-simd128"
  echo "SIMD: aus"
fi

if [ "${NUR_QUELLE:-}" = "1" ]; then
  echo "Quellen bereit: $PFAD (nicht gebaut)"
  exit 0
fi

PAKET="$WURZEL/.bau/paket"
mkdir -p "$PAKET"
rm -f "$PAKET"/pdfcraft-web-*.zip
(cd "$PFAD" && DIST="$PAKET" bash packaging/web/package.sh) || fehler "packaging/web/package.sh fehlgeschlagen"

# --- Ergebnis entpacken, abschliessen, ablegen --------------------------------
VERSION="$PDFCRAFT_VERSION"
BUILD_NR="${BUILD_NR:-1}"
NAME="kpx-pdf-editor-$VERSION-$BUILD_NR"

zip_quelle="$(ls -1 "$PAKET"/pdfcraft-web-*.zip 2>/dev/null | head -1 || true)"
[ -n "$zip_quelle" ] || fehler "kein Zip in $PAKET"

AUS="$WURZEL/.bau/auspacken"
rm -rf "$AUS"
mkdir -p "$AUS"
python3 -m zipfile -e "$zip_quelle" "$AUS" || fehler "Zip liess sich nicht entpacken"

site="$(find "$AUS" -mindepth 1 -maxdepth 1 -type d | head -1)"
[ -n "$site" ] || fehler "das Zip enthaelt kein Verzeichnis"
mv "$site" "$AUS/$NAME"

# Favicon aus marke/favicon.ico; der Verweis steht in index.html.
cp marke/favicon.ico "$AUS/$NAME/favicon.ico" || fehler "marke/favicon.ico fehlt"
python3 - "$AUS/$NAME/index.html" <<'PY' || fehler "index.html liess sich nicht anpassen"
import sys
from pathlib import Path

pfad = Path(sys.argv[1])
text = pfad.read_text(encoding="utf-8")
verweis = '<link rel="icon" href="favicon.ico">'
if verweis not in text:
    if "</head>" not in text:
        raise SystemExit("kein </head> in index.html")
    text = text.replace("</head>", f"    {verweis}\n  </head>", 1)
    pfad.write_text(text, encoding="utf-8")
PY

# Das README des Upstreams nennt ArtCraft und sein Logo; Lizenzen, NOTICE und ATTRIBUTION bleiben.
rm -f "$AUS/$NAME/README.md"

mkdir -p dist
rm -f "dist/$NAME.zip"
(cd "$AUS" && zip -qr9 "$WURZEL/dist/$NAME.zip" "$NAME") || fehler "Zip liess sich nicht schreiben"
(cd dist && sha256sum kpx-pdf-editor-*.zip >SHA256SUMS)

echo "fertig: dist/$NAME.zip"
ls -lh "dist/$NAME.zip"
cat dist/SHA256SUMS

# --- Grössen der WebAssembly-Dateien -----------------------------------------
GROESSEN="$WURZEL/.bau/groessen.txt"
find "$AUS/$NAME" -type f -name '*.wasm' | while IFS= read -r datei; do
  printf '%s\t%s\n' "$(wc -c < "$datei" | tr -d '[:space:]')" "${datei#"$AUS/$NAME/"}"
done | sort -rn > "$GROESSEN"
if [ -s "$GROESSEN" ]; then
  echo "WebAssembly (roh / gzip -9):"
  while IFS=$'\t' read -r groesse pfad; do
    [ -n "$groesse" ] || continue
    kompakt="$(gzip -9 -c "$AUS/$NAME/$pfad" | wc -c | tr -d '[:space:]')"
    printf '  %-44s %7.1f MB -> %6.1f MB\n' "$pfad" \
      "$(awk -v b="$groesse" 'BEGIN { printf "%.1f", b / 1048576 }')" \
      "$(awk -v b="$kompakt" 'BEGIN { printf "%.1f", b / 1048576 }')"
  done < "$GROESSEN"
fi
rm -f "$GROESSEN"
