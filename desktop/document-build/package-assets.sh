#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DIST=$1
N="$ROOT/node_modules"
mkdir -p "$DIST"
cp "$N/tesseract.js/dist/worker.min.js" "$DIST/document-ocr-worker.js"
cp "$N/tesseract.js-core/tesseract-core-lstm.wasm.js" "$DIST/document-ocr-core.wasm.js"
for lang in eng rus tur; do
  cp "$N/@tesseract.js-data/$lang/4.0.0_best_int/$lang.traineddata.gz" "$DIST/$lang.traineddata.gz"
done
cp /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf "$DIST/document-form-font.ttf"
{
  printf 'VELIA local document tools — package versions and upstream sources\n'
  printf 'pdf-lib 1.17.1: https://github.com/Hopding/pdf-lib\n@pdf-lib/fontkit 1.1.1: https://github.com/Hopding/fontkit (fork of https://github.com/foliojs/fontkit)\nTesseract.js 6.0.1: https://github.com/naptha/tesseract.js\nTesseract.js Core: https://github.com/naptha/tesseract.js-core\nEnglish, Russian, Turkish traineddata packages 1.0.0 (4.0.0_best_int): https://github.com/naptha/tessdata\nDejaVu Sans: https://dejavu-fonts.github.io/\n'
  for file in "$ROOT"/notices/*.txt "$N"/pdf-lib/LICENSE.md "$N"/@pdf-lib/standard-fonts/LICENSE.md "$N"/@pdf-lib/upng/LICENSE "$N"/pako/LICENSE "$N"/tslib/LICENSE.txt "$N"/tesseract.js/LICENSE.md "$N"/tesseract.js/dist/worker.min.js.LICENSE.txt "$N"/tesseract.js-core/LICENSE "$N"/bmp-js/LICENSE "$N"/is-url/LICENSE-MIT "$N"/idb-keyval/LICENCE "$N"/regenerator-runtime/LICENSE "$N"/wasm-feature-detect/LICENSE "$N"/zlibjs/LICENSE /usr/share/doc/fonts-dejavu-core/copyright; do
    test -s "$file"
    printf '\n--- %s ---\n' "$(basename "$file")"
    cat "$file"
  done
} > "$DIST/document-tool-LICENSES.txt"
