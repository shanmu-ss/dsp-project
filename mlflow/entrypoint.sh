#!/bin/sh
# MLflow startup — writes auth.ini from env vars then starts the server
set -e

mkdir -p /etc/mlflow

cat > /etc/mlflow/auth.ini << EOF
[mlflow]
default_permission = READ
database_uri = postgresql://${DB_USER}:${DB_PASSWORD}@database:5432/mlflow_db
admin_username = ${MLFLOW_ADMIN_USERNAME}
admin_password = ${MLFLOW_ADMIN_PASSWORD}
EOF

exec mlflow server \
  --backend-store-uri "postgresql://${DB_USER}:${DB_PASSWORD}@database:5432/mlflow_db" \
  --artifacts-destination /mlflow/artifacts \
  --host 0.0.0.0 \
  --port 5001 \
  --allowed-hosts '*' \
  --app-name basic-auth
