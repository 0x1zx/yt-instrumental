#!/usr/bin/env bash
# Download the UVR model into models/ (project root). Optional argument: a different model file name.
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL_NAME="${1:-UVR-MDX-NET-Inst_HQ_5.onnx}"
BASE_URL="https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models"
OUT_DIR="models"
OUT_FILE="$OUT_DIR/$MODEL_NAME"

mkdir -p "$OUT_DIR"

if [[ -s "$OUT_FILE" ]]; then
  echo "[OK] Model already exists: $OUT_FILE"
  exit 0
fi

echo "Downloading $MODEL_NAME to $OUT_DIR/ ..."
if ! curl -fL --retry 3 -# "$BASE_URL/$MODEL_NAME" -o "$OUT_FILE"; then
  echo "[ERROR] Failed to download $MODEL_NAME"
  rm -f "$OUT_FILE"
  exit 1
fi
echo "[OK] Saved $OUT_FILE"
