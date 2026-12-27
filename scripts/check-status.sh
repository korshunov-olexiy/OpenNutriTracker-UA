#!/system/bin/sh
set -eu

echo "=== OpenNutriTracker UA — Project Status ==="
echo "Branch: $(git rev-parse --abbrev-ref HEAD)"
echo "Commit: $(git rev-parse --short HEAD) ($(git log -1 --pretty=%s))"
echo ""
echo "--- Recent GitHub Actions Runs ---"
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null || true)"
if [ -n "$REPO" ]; then
  gh run list --repo "$REPO" --limit 8
fi
echo ""
echo "--- docs/PROJECT_STATUS.md ---"
if [ -f docs/PROJECT_STATUS.md ]; then
  cat docs/PROJECT_STATUS.md
fi
