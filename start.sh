#!/usr/bin/env bash
# 321Theater service launcher.
# Reads the configured port from the database so that changing the port
# in Settings takes effect on the next service restart — no need to
# edit the systemd unit or re-run install.sh.

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${APP_DIR}/venv"
# Read app_port from app_settings in PostgreSQL (connection from .env), fall back to 5400
PORT=$(cd "${APP_DIR}" && "${VENV}/bin/python" -c \
    'import db_adapter; print(db_adapter.read_app_port())' 2>/dev/null || echo "5400")

echo "[321theater] Starting on port ${PORT}"

# gunicorn.conf.py loads the app once and forks the workers from it.
exec "${VENV}/bin/gunicorn" \
    --config "${APP_DIR}/gunicorn.conf.py" \
    --workers 4 \
    --threads 4 \
    --bind "0.0.0.0:${PORT}" \
    --timeout 120 \
    --access-logfile - \
    --chdir "${APP_DIR}" \
    app:app
