#!/usr/bin/env bash
# Démarre une instance jetable (données temporaires), crée un administrateur de test
# et exécute les parcours navigateur. N'utilise jamais la base réelle.
set -euo pipefail
cd "$(dirname "$0")/.."
WORK="$(mktemp -d)"
PORT="${E2E_PORT:-8599}"
export DATA_DIR="$WORK/data" GENERATED_DIR="$WORK/generated" APP_ENV=development
export E2E_BASE_URL="http://localhost:$PORT" E2E_ADMIN_EMAIL="e2e-admin@example.org"
export E2E_ADMIN_PASSWORD="E2e!$(python -c 'import secrets;print(secrets.token_urlsafe(12))')"
python -m scripts.db_upgrade >/dev/null
BOOTSTRAP_ADMIN_PASSWORD="$E2E_ADMIN_PASSWORD" python -m scripts.bootstrap_admin --email "$E2E_ADMIN_EMAIL" --name "Admin E2E" >/dev/null
uvicorn asgi:app --port "$PORT" > "$WORK/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; rm -rf "$WORK"' EXIT
for _ in $(seq 1 40); do curl -sf "$E2E_BASE_URL/_stcore/health" >/dev/null && break; sleep 0.5; done
export E2E_QR_VIDEO="$WORK/camera.y4m"
python -m pytest -q tests/e2e "$@"
