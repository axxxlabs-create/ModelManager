#!/usr/bin/env bash
set -euo pipefail
umask 077
DB="${IMAGESPIDER_DB:-$HOME/.imagespider/imagespider.sqlite3}"
OUTDIR="${IMAGESPIDER_BACKUP_DIR:-$HOME/.imagespider/backups}"
mkdir -p "$OUTDIR"
chmod 700 "$OUTDIR" 2>/dev/null || true
[ -f "$DB" ] || { echo "Database not found: $DB" >&2; exit 1; }
STAMP="$(date +%Y%m%d-%H%M%S)"
DEST="$OUTDIR/imagespider-$STAMP.sqlite3"
if command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "$DB" ".timeout 30000" ".backup '$DEST'"
else
  echo 'sqlite3 CLI unavailable; using Python sqlite3 online backup API.'
  python - "$DB" "$DEST" <<'PY'
import sqlite3,sys
src=sqlite3.connect(sys.argv[1],timeout=30)
dst=sqlite3.connect(sys.argv[2])
try: src.backup(dst)
finally: dst.close(); src.close()
PY
fi
python - "$DEST" <<'PY'
import sqlite3,sys
c=sqlite3.connect(sys.argv[1]); result=c.execute('PRAGMA quick_check').fetchone()[0]; c.close()
if result != 'ok': raise SystemExit('Backup quick_check failed: '+str(result))
print('Backup verified:',sys.argv[1])
PY

# Preserve the session-signing key with the database backup when present.
DATA_DIR="${IMAGESPIDER_DATA_DIR:-$(dirname "$DB")}"
SECRET="$DATA_DIR/cms_session_secret"
if [ -f "$SECRET" ] && [ ! -L "$SECRET" ]; then
  cp "$SECRET" "$OUTDIR/cms-session-secret-$STAMP"
  chmod 600 "$OUTDIR/cms-session-secret-$STAMP" 2>/dev/null || true
  echo "Session key backup created: $OUTDIR/cms-session-secret-$STAMP"
fi
