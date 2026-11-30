#!/usr/bin/env bash
# Gera dist/declividade_vetorial-<versão>.zip pronto para o repositório do QGIS.
set -euo pipefail
cd "$(dirname "$0")/.."
PLUGIN=declividade_vetorial
VERSION=$(grep -E '^version=' "$PLUGIN/metadata.txt" | cut -d= -f2)
if grep -qE 'OWNER|AUTHOR_NAME|AUTHOR_EMAIL' "$PLUGIN/metadata.txt" "$PLUGIN/algorithm.py"; then
  echo "ERRO: substitua OWNER/AUTHOR_NAME/AUTHOR_EMAIL antes de empacotar." >&2
  exit 1
fi
mkdir -p dist
OUT="dist/${PLUGIN}-${VERSION}.zip"
rm -f "$OUT"
# Sem __pycache__, .pyc, arquivos ocultos ou __MACOSX (rejeitados pelo site)
zip -r -X "$OUT" "$PLUGIN" -x '*/__pycache__/*' '*.pyc' '*/.*' '__MACOSX/*' >/dev/null
echo "$OUT"
