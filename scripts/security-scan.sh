#!/usr/bin/env bash
# Mesmas verificações de segurança do pipeline, para rodar localmente antes do push.
#   ./scripts/security-scan.sh [imagem]
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE="${1:-servicedesk-api:local}"
TRIVY="aquasec/trivy:0.77.0"

echo "==> SAST (bandit)";            bandit -q -r app -ll
echo "==> Dependências (pip-audit)"; pip-audit -r requirements.txt --progress-spinner off
echo "==> Segredos (gitleaks)"
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" zricethezav/gitleaks:v8.30.1 detect --source /repo --no-banner
echo "==> IaC + Dockerfile (trivy config)"
docker run --rm -v "$PWD:/src" "$TRIVY" config --severity HIGH,CRITICAL --exit-code 0 /src
echo "==> Imagem (trivy image)"
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock "$TRIVY" image \
  --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE"
