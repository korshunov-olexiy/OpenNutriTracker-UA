#!/system/bin/sh
set -eu

echo "=== OpenNutriTracker UA — Termux Environment Doctor ==="
echo "Date (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "PWD: $(pwd -P)"
echo "HOME: ${HOME:-unset}"
echo "PREFIX: ${PREFIX:-unset}"
echo ""

echo "--- Required Tools ---"
for cmd in git gh python3 curl jq unzip sha256sum; do
  if command -v "$cmd" >/dev/null 2>&1; then
    printf '[OK] %s -> %s\n' "$cmd" "$(command -v "$cmd")"
  else
    printf '[WARN] %s -> MISSING\n' "$cmd"
  fi
done

echo ""
echo "--- Versions ---"
git --version 2>&1 || true
gh --version 2>&1 | head -n 2 || true
python3 --version 2>&1 || true
python3 -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x)'); print('[OK] Python sqlite3', sqlite3.sqlite_version, '(FTS5 enabled)')" 2>&1 || echo "[ERROR] Python sqlite3 FTS5 unavailable"

echo ""
echo "--- GitHub CLI Auth ---"
gh auth status --hostname github.com 2>&1 || true

echo ""
echo "--- Git Repository Status ---"
if [ -d .git ]; then
  echo "Branch: $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
  echo "HEAD: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  git remote -v 2>&1 || true
  git status --short 2>&1 || true
else
  echo "[WARN] Not inside a Git working tree."
fi

echo ""
echo "--- Disk Space ---"
df -h "$HOME" /sdcard 2>&1 || df -h 2>&1 || true

echo ""
echo "--- Network Check ---"
if curl -fsSI --max-time 8 https://api.github.com >/dev/null 2>&1; then
  echo "[OK] GitHub API reachable."
else
  echo "[WARN] GitHub API unreachable."
fi
