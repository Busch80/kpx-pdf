ARG ALPINE_VERSION=3.24
ARG NGINX_VERSION=1.30.6-alpine
ARG EDITOR_URL=https://github.com/Busch80/kpx-pdf/releases/download/v0.23.2-2/kpx-pdf-editor-0.23.2-2.zip
ARG EDITOR_SHA256=4d4604e71b27078c0cb7d353d955084923a509227e0140f88f9d7f353e568d51

FROM alpine:${ALPINE_VERSION} AS bau
ARG EDITOR_URL
ARG EDITOR_SHA256
RUN apk add --no-cache openssl unzip
WORKDIR /arbeit
COPY site /arbeit/site
COPY nginx.conf /arbeit/nginx.conf.vorlage
RUN set -eu; \
    if [ -z "${EDITOR_URL}" ]; then \
        echo "FEHLER: EDITOR_URL ist nicht gesetzt." >&2; \
        exit 1; \
    fi; \
    case "${EDITOR_URL}" in \
        https://*) ;; \
        *) echo "FEHLER: EDITOR_URL muss mit https:// beginnen." >&2; exit 1 ;; \
    esac; \
    EDITOR_SHA256=$(printf '%s' "${EDITOR_SHA256}" | tr 'A-F' 'a-f'); \
    if ! printf '%s' "${EDITOR_SHA256}" | grep -Eq '^[0-9a-f]{64}$'; then \
        echo "FEHLER: EDITOR_SHA256 ist nicht gesetzt (erwartet: 64 hexadezimale Zeichen)." >&2; \
        exit 1; \
    fi; \
    wget -q -O editor.zip "${EDITOR_URL}"; \
    printf '%s  editor.zip\n' "${EDITOR_SHA256}" | sha256sum -c -; \
    mkdir entpackt; \
    unzip -q editor.zip -d entpackt; \
    OBERORDNER=$(find entpackt -mindepth 1 -maxdepth 1 -type d); \
    ANZAHL=$(printf '%s\n' "${OBERORDNER}" | grep -c . || true); \
    if [ "${ANZAHL}" -ne 1 ]; then \
        echo "FEHLER: Das Archiv enthält ${ANZAHL} Oberordner (erwartet: 1)." >&2; \
        exit 1; \
    fi; \
    mkdir editor; \
    cp -a "${OBERORDNER}/." editor/; \
    if [ ! -f editor/index.html ]; then \
        echo "FEHLER: editor/index.html fehlt im Archiv." >&2; \
        exit 1; \
    fi; \
    ANZAHL_SKRIPTE=$(grep -o '<script type="module">' editor/index.html | grep -c . || true); \
    if [ "${ANZAHL_SKRIPTE}" -lt 1 ]; then \
        echo "FEHLER: Kein Inline-Modulskript in editor/index.html gefunden." >&2; \
        exit 1; \
    fi; \
    HASHES=""; \
    : > hash-liste.txt; \
    i=1; \
    while [ "${i}" -le "${ANZAHL_SKRIPTE}" ]; do \
        awk -v ziel="${i}" 'BEGIN { TAG = "<script type=\"module\">"; ENDE = "</script>"; treffer = 0; aktiv = 0 } { rest = $0; while (1) { if (aktiv) { q = index(rest, ENDE); if (q > 0) { printf "%s", substr(rest, 1, q - 1); exit } printf "%s\n", rest; next } p = index(rest, TAG); if (p == 0) break; treffer++; rest = substr(rest, p + length(TAG)); q = index(rest, ENDE); if (treffer == ziel) { aktiv = 1; if (q > 0) { printf "%s", substr(rest, 1, q - 1); exit } printf "%s\n", rest; next } if (q > 0) { rest = substr(rest, q + length(ENDE)); continue } break } }' editor/index.html > "skript-${i}.txt"; \
        HASH=$(openssl dgst -sha256 -binary "skript-${i}.txt" | base64 | tr -d '\n'); \
        if [ -z "${HASH}" ]; then \
            echo "FEHLER: Hash für Inline-Modulskript ${i} konnte nicht berechnet werden." >&2; \
            exit 1; \
        fi; \
        HASHES="${HASHES:+${HASHES} }'sha256-${HASH}'"; \
        printf '%s\n' "${HASH}" >> hash-liste.txt; \
        i=$((i + 1)); \
    done; \
    sed "s|__CSP_SCRIPT_HASH__|${HASHES}|g" nginx.conf.vorlage > nginx.conf; \
    if grep -q '__CSP_SCRIPT_HASH__' nginx.conf; then \
        echo "FEHLER: CSP-Platzhalter wurde nicht ersetzt." >&2; \
        exit 1; \
    fi; \
    while IFS= read -r HASH; do \
        TREFFER=$(grep -c "'sha256-${HASH}'" nginx.conf || true); \
        if [ "${TREFFER}" -ne 1 ]; then \
            echo "FEHLER: CSP-Hash steht ${TREFFER}-mal in nginx.conf (erwartet: 1): ${HASH}" >&2; \
            exit 1; \
        fi; \
    done < hash-liste.txt; \
    ANZAHL_CSP=$(grep -o "'sha256-[^']*'" nginx.conf | wc -l); \
    if [ "${ANZAHL_CSP}" -ne "${ANZAHL_SKRIPTE}" ]; then \
        echo "FEHLER: nginx.conf enthält ${ANZAHL_CSP} CSP-Hashes, erwartet ${ANZAHL_SKRIPTE}." >&2; \
        exit 1; \
    fi; \
    find editor site -type f \( -name '*.wasm' -o -name '*.js' -o -name '*.html' -o -name '*.css' -o -name '*.onnx' \) -print | while IFS= read -r datei; do \
        gzip -9 -c "${datei}" > "${datei}.gz"; \
    done

FROM nginxinc/nginx-unprivileged:${NGINX_VERSION}
COPY --from=bau /arbeit/site/ /srv/kpx/
COPY --from=bau /arbeit/editor/ /srv/kpx/editor/
COPY --from=bau /arbeit/nginx.conf /etc/nginx/nginx.conf
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
