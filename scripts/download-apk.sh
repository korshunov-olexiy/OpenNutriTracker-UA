#!/system/bin/sh
set -eu

if [ "$#" -lt 1 ]; then
  echo "Usage: sh scripts/download-apk.sh <RUN_ID> [OUT_DIR]" >&2
  exit 1
fi

RUN_ID="$1"
OUT_DIR="${2:-$HOME/projects/OpenNutriTracker-UA/build/downloaded-apk/run-${RUN_ID}}"
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"

mkdir -p "$OUT_DIR"
echo "[INFO] Downloading artifacts from ${REPO} run ${RUN_ID} -> ${OUT_DIR}"
gh run download "$RUN_ID" --repo "$REPO" --dir "$OUT_DIR"

APK_PATH="$(find "$OUT_DIR" -maxdepth 3 -name '*.apk' | head -n 1)"
if [ -z "$APK_PATH" ]; then
  echo "[ERROR] No APK found in downloaded artifacts." >&2
  exit 1
fi

if [ -f "${APK_PATH}.sha256" ]; then
  (cd "$(dirname "$APK_PATH")" && sha256sum -c "$(basename "${APK_PATH}.sha256")")
else
  sha256sum "$APK_PATH"
fi

echo "[OK] APK ready at: $APK_PATH"
