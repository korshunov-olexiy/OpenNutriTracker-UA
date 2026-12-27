#!/system/bin/sh
set -eu

WORKFLOW="${WORKFLOW:-ua-android-apk.yml}"
BUILD_TYPE="${BUILD_TYPE:-debug}"
TARGET_ABI="${TARGET_ABI:-arm64}"
OUT_DIR="${OUT_DIR:-$HOME/projects/OpenNutriTracker-UA/build/downloaded-apk}"
COPY_TO_DOWNLOAD="${COPY_TO_DOWNLOAD:-1}"
DOWNLOAD_DIR="${DOWNLOAD_DIR:-/sdcard/Download/projects/OpenNutriTrecker/apk}"

echo "=== OpenNutriTracker UA — GitHub Actions Build ==="

# 1. Check gh auth
gh auth status --hostname github.com >/dev/null 2>&1 || {
  echo "[ERROR] gh is not authenticated. Run: gh auth login" >&2
  exit 1
}

# 2. Check Git working tree
if [ ! -d .git ]; then
  echo "[ERROR] Must run from the Git repository root." >&2
  exit 1
fi
if [ -n "$(git status --porcelain)" ]; then
  echo "[WARN] Working tree has uncommitted changes; GitHub Actions builds the pushed commit only."
fi

# 3. Determine current branch & HEAD SHA
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
LOCAL_SHA="$(git rev-parse HEAD)"
echo "[INFO] Branch: $BRANCH"
echo "[INFO] Local HEAD: $LOCAL_SHA"

# 4. Verify commit exists on GitHub
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
echo "[INFO] Repository: $REPO"
REMOTE_SHA="$(gh api "repos/${REPO}/commits/${BRANCH}" --jq .sha 2>/dev/null || true)"
if [ "$REMOTE_SHA" != "$LOCAL_SHA" ]; then
  echo "[ERROR] Remote branch '${BRANCH}' is at '${REMOTE_SHA:-none}', but local HEAD is '${LOCAL_SHA}'." >&2
  echo "        Push your branch first: git push -u origin ${BRANCH}" >&2
  exit 1
fi
echo "[OK] Commit ${LOCAL_SHA} verified on GitHub."

# 5. Trigger workflow
TRIGGER_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "[INFO] Dispatching ${WORKFLOW} (build_type=${BUILD_TYPE}, target_abi=${TARGET_ABI}) on ${BRANCH}..."
gh workflow run "$WORKFLOW" \
  --repo "$REPO" \
  --ref "$BRANCH" \
  -f "build_type=${BUILD_TYPE}" \
  -f "target_abi=${TARGET_ABI}"

# 6. Reliably resolve the exact run ID matching commit SHA & created >= trigger time
RUN_ID=""
ATTEMPT=0
while [ "$ATTEMPT" -lt 24 ]; do
  sleep 3
  RUN_ID="$(gh run list \
    --repo "$REPO" \
    --workflow "$WORKFLOW" \
    --branch "$BRANCH" \
    --event workflow_dispatch \
    --limit 10 \
    --json databaseId,headSha,createdAt \
    --jq ".[] | select(.headSha == \"${LOCAL_SHA}\" and .createdAt >= \"${TRIGGER_TIME}\") | .databaseId" \
    | head -n 1 || true)"
  if [ -n "$RUN_ID" ]; then
    break
  fi
  ATTEMPT=$((ATTEMPT + 1))
done

if [ -z "$RUN_ID" ]; then
  echo "[ERROR] Could not locate triggered workflow run for commit ${LOCAL_SHA}." >&2
  exit 1
fi

echo "[OK] Matched workflow run ID: $RUN_ID"
echo "[INFO] URL: https://github.com/${REPO}/actions/runs/${RUN_ID}"

# 7. Watch completion
if ! gh run watch "$RUN_ID" --repo "$REPO" --exit-status; then
  echo "[ERROR] Workflow run ${RUN_ID} failed. Showing failed logs:" >&2
  gh run view "$RUN_ID" --repo "$REPO" --log-failed || true
  exit 1
fi

# 8. Download artifact tied to exact commit SHA
ARTIFACT_NAME="opennutritracker-ua-apk-${BUILD_TYPE}-${LOCAL_SHA}"
RUN_OUT="${OUT_DIR}/run-${RUN_ID}-${LOCAL_SHA}"
mkdir -p "$RUN_OUT"
echo "[INFO] Downloading artifact '${ARTIFACT_NAME}' to ${RUN_OUT}..."
gh run download "$RUN_ID" --repo "$REPO" --name "$ARTIFACT_NAME" --dir "$RUN_OUT"

# 9. Verify SHA-256
APK_PATH="$(find "$RUN_OUT" -maxdepth 2 -name '*.apk' | head -n 1)"
SHA_PATH="${APK_PATH}.sha256"
if [ -z "$APK_PATH" ] || [ ! -f "$APK_PATH" ]; then
  echo "[ERROR] Downloaded APK not found in ${RUN_OUT}." >&2
  exit 1
fi
if [ -f "$SHA_PATH" ]; then
  (cd "$(dirname "$APK_PATH")" && sha256sum -c "$(basename "$SHA_PATH")")
else
  echo "[WARN] .sha256 file missing; computing checksum directly:"
  sha256sum "$APK_PATH"
fi

echo "[OK] Verified APK: $APK_PATH"

if [ "$COPY_TO_DOWNLOAD" = "1" ] && [ -d "/sdcard/Download" ]; then
  mkdir -p "$DOWNLOAD_DIR"
  cp "$APK_PATH" "$DOWNLOAD_DIR/"
  [ -f "$SHA_PATH" ] && cp "$SHA_PATH" "$DOWNLOAD_DIR/"
  echo "[OK] Copied APK to Android Download folder: ${DOWNLOAD_DIR}/$(basename "$APK_PATH")"
fi
