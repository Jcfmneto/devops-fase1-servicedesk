#!/usr/bin/env bash
# Deploy da aplicação em contêineres com Docker Compose (local ou ambiente de staging do CD).
#
#   ./scripts/deploy-local.sh                      # build local da imagem
#   IMAGE=ghcr.io/jcfmneto/devops-fase1-servicedesk:sha-abc1234 ./scripts/deploy-local.sh
#   MONITORING=1 ./scripts/deploy-local.sh         # sobe também Prometheus + Grafana
#   ./scripts/deploy-local.sh down                 # derruba o ambiente
set -euo pipefail
cd "$(dirname "$0")/.."

PROFILE_ARGS=()
[[ "${MONITORING:-0}" == "1" ]] && PROFILE_ARGS=(--profile monitoring)

if [[ "${1:-}" == "down" ]]; then
  docker compose --profile monitoring down -v
  exit 0
fi

export APP_VERSION="${APP_VERSION:-$(git rev-parse --short HEAD 2>/dev/null || echo local)}"
export GIT_SHA="${GIT_SHA:-$(git rev-parse HEAD 2>/dev/null || echo local)}"

if [[ -n "${IMAGE:-}" ]]; then
  echo "==> Usando imagem publicada: $IMAGE"
  docker compose pull api
else
  echo "==> Build da imagem local (versão $APP_VERSION)"
  docker compose build api
fi

echo "==> Subindo contêineres"
docker compose "${PROFILE_ARGS[@]}" up -d --wait --wait-timeout 120

echo "==> Status"
docker compose "${PROFILE_ARGS[@]}" ps

./scripts/smoke-test.sh "http://localhost:${API_PORT:-8000}"

echo
echo "API:        http://localhost:${API_PORT:-8000}/docs"
if [[ "${MONITORING:-0}" == "1" ]]; then
  echo "Prometheus: http://localhost:9090"
  echo "Grafana:    http://localhost:3000  (dashboard 'Service Desk API')"
fi
