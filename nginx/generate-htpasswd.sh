#!/bin/sh
# Generates /etc/nginx/.htpasswd from env vars at container startup.
# Runs automatically via nginx image's docker-entrypoint.d hook.
set -e

USER="${MLFLOW_ADMIN_USERNAME:-mlflow_admin}"
PASS="${MLFLOW_ADMIN_PASSWORD}"

if [ -z "$PASS" ]; then
  echo "ERROR: MLFLOW_ADMIN_PASSWORD not set — refusing to start"
  exit 1
fi

# openssl ships with nginx:alpine; -apr1 produces nginx-compatible APR1 hash
HASH=$(openssl passwd -apr1 "$PASS")
echo "${USER}:${HASH}" > /etc/nginx/.htpasswd
chmod 600 /etc/nginx/.htpasswd

echo "==> htpasswd generated for user: ${USER}"
