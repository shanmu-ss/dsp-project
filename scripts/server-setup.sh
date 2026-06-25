#!/usr/bin/env bash
# =============================================================================
# server-setup.sh — One-time DigitalOcean droplet setup
#
# Run this ONCE as root after creating the droplet.
# After this script, GitHub Actions handles all future deployments via SSH.
#
# Usage:
#   ssh root@<your-droplet-ip>
#   curl -fsSL https://raw.githubusercontent.com/shanmu-ss/dsp-project/main/scripts/server-setup.sh | bash
#
# Or copy and run manually:
#   chmod +x server-setup.sh && sudo bash server-setup.sh
# =============================================================================

set -euo pipefail

# ── Config ────────────────────────────────────────────────────────────────────
DEPLOY_USER="deploy"
APP_DIR="/opt/app/dsp-project"
REPO_URL="https://github.com/shanmu-ss/dsp-project.git"

echo "=============================================="
echo " DigitalOcean Droplet Setup — DSP Project"
echo "=============================================="

# ── 1. System update ──────────────────────────────────────────────────────────
echo ""
echo "[1/8] Updating system packages..."
apt-get update -qq && apt-get upgrade -y -qq

# ── 2. Install Docker ─────────────────────────────────────────────────────────
echo ""
echo "[2/8] Installing Docker..."
apt-get install -y -qq ca-certificates curl gnupg lsb-release

curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg

echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] \
  https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | \
  tee /etc/apt/sources.list.d/docker.list > /dev/null

apt-get update -qq
apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin

systemctl enable docker
systemctl start docker
echo "    Docker $(docker --version) installed."

# ── 3. Create deploy user ─────────────────────────────────────────────────────
echo ""
echo "[3/8] Creating deploy user '${DEPLOY_USER}'..."
id "${DEPLOY_USER}" &>/dev/null || useradd -m -s /bin/bash "${DEPLOY_USER}"
usermod -aG docker "${DEPLOY_USER}"

# ── 4. Set up SSH for deploy user ─────────────────────────────────────────────
echo ""
echo "[4/8] Configuring SSH for deploy user..."
DEPLOY_HOME="/home/${DEPLOY_USER}"
mkdir -p "${DEPLOY_HOME}/.ssh"
chmod 700 "${DEPLOY_HOME}/.ssh"

# Paste your GitHub Actions public key here during setup
# OR run after: ssh-copy-id -i ~/.ssh/id_ed25519_deploy.pub deploy@<droplet-ip>
echo ""
echo "  >>> ACTION REQUIRED: Add your GitHub Actions SSH public key"
echo "  Run on your LOCAL machine:"
echo "    ssh-keygen -t ed25519 -C 'github-actions-deploy' -f ~/.ssh/id_ed25519_deploy -N ''"
echo "    cat ~/.ssh/id_ed25519_deploy.pub"
echo "  Then paste the output into: ${DEPLOY_HOME}/.ssh/authorized_keys"
echo ""

touch "${DEPLOY_HOME}/.ssh/authorized_keys"
chmod 600 "${DEPLOY_HOME}/.ssh/authorized_keys"
chown -R "${DEPLOY_USER}:${DEPLOY_USER}" "${DEPLOY_HOME}/.ssh"

# ── 5. Create app directory ───────────────────────────────────────────────────
echo ""
echo "[5/8] Setting up app directory at ${APP_DIR}..."
mkdir -p "${APP_DIR}"
chown "${DEPLOY_USER}:${DEPLOY_USER}" "${APP_DIR}"

# Clone repo as deploy user
sudo -u "${DEPLOY_USER}" git clone "${REPO_URL}" "${APP_DIR}" 2>/dev/null || {
  echo "    Repo already cloned — skipping."
}

# ── 6. Create .env on server ──────────────────────────────────────────────────
echo ""
echo "[6/8] Creating .env template..."
ENV_FILE="${APP_DIR}/.env"

if [ ! -f "${ENV_FILE}" ]; then
  cat > "${ENV_FILE}" << 'ENVEOF'
# ── Database ──────────────────────────────────────────────────────────────────
DB_HOST=database
DB_NAME=predictions_db
DB_USER=postgres
DB_PASSWORD=CHANGE_ME_STRONG_PASSWORD
DB_PORT=5432

# ── API ───────────────────────────────────────────────────────────────────────
API_PORT=8000
STREAMLIT_PORT=8501

# ── MLflow ────────────────────────────────────────────────────────────────────
MLFLOW_PORT=5001
MLFLOW_TRACKING_URI=http://mlflow:5001

# ── Airflow ───────────────────────────────────────────────────────────────────
AIRFLOW__API__SECRET_KEY=CHANGE_ME_RANDOM_64_CHAR_STRING
AIRFLOW_ADMIN_PASSWORD=CHANGE_ME_ADMIN_PASSWORD

# ── Grafana ───────────────────────────────────────────────────────────────────
GRAFANA_ADMIN_PASSWORD=CHANGE_ME_GRAFANA_PASSWORD

# ── Teams Webhooks ────────────────────────────────────────────────────────────
TEAMS_AIRFLOW_DATA_QUALITY_ALERT=https://prod-XX.westeurope.logic.azure.com:443/workflows/...
TEAMS_CICD_WEBHOOK_URL=https://prod-XX.westeurope.logic.azure.com:443/workflows/...

# ── GHCR Image Registry ───────────────────────────────────────────────────────
GHCR_REGISTRY=ghcr.io/shanmu-ss/dsp-project

# ── App Version (managed by CD pipeline — do not edit manually) ───────────────
APP_VERSION=latest

# ── Server (for Grafana root URL) ─────────────────────────────────────────────
DO_HOST=YOUR_DROPLET_IP
ENVEOF

  chmod 600 "${ENV_FILE}"
  chown "${DEPLOY_USER}:${DEPLOY_USER}" "${ENV_FILE}"
  echo "    .env created at ${ENV_FILE} — FILL IN ALL CHANGE_ME VALUES before starting."
else
  echo "    .env already exists — skipping."
fi

# ── 7. Configure firewall (UFW) ───────────────────────────────────────────────
echo ""
echo "[7/8] Configuring UFW firewall..."
apt-get install -y -qq ufw

ufw default deny incoming
ufw default allow outgoing

ufw allow 22/tcp    comment 'SSH'
ufw allow 80/tcp    comment 'HTTP (Caddy → redirects to HTTPS)'
ufw allow 443/tcp   comment 'HTTPS (Caddy public reverse proxy)'
ufw allow 443/udp   comment 'HTTP/3 QUIC'
# Internal-only ports (now proxied through Caddy via *.shanmu.me)
# Keep open during initial setup so you can test directly. Close later.
ufw allow 8000/tcp  comment 'FastAPI API'
ufw allow 8501/tcp  comment 'Streamlit UI'
ufw allow 3000/tcp  comment 'Grafana'
ufw allow 5001/tcp  comment 'MLflow (nginx basic-auth)'
ufw allow 8080/tcp  comment 'Airflow'
ufw allow 8088/tcp  comment 'GX Data Docs'
ufw allow 5432/tcp  comment 'PostgreSQL'

ufw --force enable
echo "    Firewall configured."
echo "    All ports open — services secured by application-level auth."
echo ""
echo "    SECURITY REMINDER:"
echo "    PostgreSQL (5432) is publicly exposed."
echo "    Ensure DB_PASSWORD in .env is at least 20 random characters."

# ── 8. Initial data setup (run once after .env is filled) ────────────────────
echo ""
echo "[8/8] Setup complete!"
echo ""
echo "=============================================="
echo " NEXT STEPS (manual — do these in order)"
echo "=============================================="
echo ""
echo "  1. Add GitHub Actions SSH public key to:"
echo "     ${DEPLOY_HOME}/.ssh/authorized_keys"
echo ""
echo "  2. Fill in ALL values in ${ENV_FILE}"
echo "     (DB_PASSWORD, AIRFLOW__API__SECRET_KEY, webhooks, etc.)"
echo ""
echo "  3. Add GitHub Secrets to your repo:"
echo "     DO_HOST             = $(curl -s ifconfig.me 2>/dev/null || echo 'YOUR_IP')"
echo "     DO_USER             = ${DEPLOY_USER}"
echo "     DO_SSH_PRIVATE_KEY  = <content of ~/.ssh/id_ed25519_deploy>"
echo "     DO_APP_DIR          = ${APP_DIR}"
echo "     DO_API_PORT         = 8000"
echo ""
echo "  4. First-time stack startup (run as deploy user):"
echo "     sudo -u ${DEPLOY_USER} bash"
echo "     cd ${APP_DIR}"
echo "     docker compose -f docker-compose-prod.yml up -d"
echo ""
echo "  5. Generate initial test data (run once):"
echo "     docker compose -f docker-compose-prod.yml run --rm \\"
echo "       -v \${PWD}/api/data:/app/data \\"
echo "       api python /app/data/split_data.py \\"
echo "       --input /app/data/goalscorers.csv \\"
echo "       --output-dir /app/data/raw_data \\"
echo "       --n-files 200"
echo ""
echo "  6. Train and register initial model:"
echo "     docker compose -f docker-compose-prod.yml exec api \\"
echo "       python -m app.ml.train"
echo ""
echo "  After step 3, all future deployments are fully automated via GitHub Actions."
echo ""
