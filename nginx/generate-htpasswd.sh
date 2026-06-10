#!/bin/sh
# Generates /etc/nginx/.htpasswd from env vars at container startup.
# Runs automatically via nginx image's docker-entrypoint.d hook.
set -e

# nginx:alpine doesn't ship with apache2-utils — install once (idempotent, cached)
if ! command -v htpasswd >/dev/null 2>&1; then
  apk add --no-cache apache2-utils >/dev/null
fi

USER="${MLFLOW_ADMIN_USERNAME:-mlflow_admin}"
PASS="${MLFLOW_ADMIN_PASSWORD}"

if [ -z "$PASS" ]; then
  echo "ERROR: MLFLOW_ADMIN_PASSWORD not set — refusing to start"
  exit 1
fi

# -bcB: read password from arg, create file, use bcrypt
htpasswd -bcB /etc/nginx/.htpasswd "$USER" "$PASS"
# Owner root rw, nginx group r — bcrypt hashes are safe to expose to the worker
chown root:nginx /etc/nginx/.htpasswd 2>/dev/null || chmod 644 /etc/nginx/.htpasswd
chmod 640 /etc/nginx/.htpasswd 2>/dev/null || true

echo "==> htpasswd generated for user: ${USER}"
