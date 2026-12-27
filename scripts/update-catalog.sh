#!/system/bin/sh
set -eu

PROFILE="${PROFILE:-public}"
OUT_DIR="${OUT_DIR:-build/fooddb}"

echo "=== OpenNutriTracker UA — Local UAFoodDB Catalog Build (profile=${PROFILE}) ==="
python3 -m fooddb --help >/dev/null 2>&1 || {
  echo "[INFO] Installing tools/fooddb in editable mode..."
  python3 -m pip install --no-build-isolation -e tools/fooddb
}

python3 -m fooddb build --profile "$PROFILE" --output "$OUT_DIR"
python3 -m fooddb verify --db "${OUT_DIR}/uafooddb.sqlite"
python3 -m fooddb report --db "${OUT_DIR}/uafooddb.sqlite" --output "$OUT_DIR"
python3 -m fooddb benchmark --db "${OUT_DIR}/uafooddb.sqlite"
echo "[OK] Catalog built and verified in ${OUT_DIR}"
