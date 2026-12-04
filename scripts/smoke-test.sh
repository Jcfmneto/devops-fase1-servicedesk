#!/usr/bin/env bash
# Smoke/E2E test da API publicada. Uso: ./scripts/smoke-test.sh [BASE_URL]
# Usado pelo CI (build), pelo CD (staging) e pelo deploy no ECS (produção).
set -euo pipefail

BASE_URL="${1:-http://localhost:8000}"
TRIES="${SMOKE_TRIES:-30}"

ok()   { printf '  \033[32m✔\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✘\033[0m %s\n' "$1"; exit 1; }

expect_status() { # método rota status_esperado [json]
  local method=$1 path=$2 want=$3 body=${4:-}
  local args=(-s -o /tmp/smoke_body -w '%{http_code}' -X "$method" "$BASE_URL$path")
  [[ -n "$body" ]] && args+=(-H 'Content-Type: application/json' -d "$body")
  local got
  got=$(curl "${args[@]}")
  [[ "$got" == "$want" ]] || { cat /tmp/smoke_body; fail "$method $path -> $got (esperado $want)"; }
  ok "$method $path -> $got"
}

echo "Smoke test em $BASE_URL"
for i in $(seq 1 "$TRIES"); do
  if curl -fsS "$BASE_URL/ready" >/dev/null 2>&1; then break; fi
  [[ $i == "$TRIES" ]] && fail "API não ficou pronta em ${TRIES}s"
  sleep 1
done

expect_status GET /health 200
expect_status GET /ready 200
expect_status POST /tickets 201 '{"titulo":"Smoke test do pipeline","descricao":"Chamado criado automaticamente pelo deploy.","solicitante":"pipeline-cd","prioridade":"critica"}'
ID=$(python3 -c 'import json;print(json.load(open("/tmp/smoke_body"))["id"])')
SLA=$(python3 -c 'import json;print(json.load(open("/tmp/smoke_body"))["sla_horas"])')
if [[ "$SLA" == "4" ]]; then ok "SLA calculado para prioridade crítica = 4h"; else fail "SLA incorreto: $SLA"; fi
expect_status PATCH "/tickets/$ID/status" 200 '{"status":"em_atendimento"}'
expect_status PATCH "/tickets/$ID/status" 409 '{"status":"fechado"}'
expect_status GET "/tickets/$ID" 200
expect_status DELETE "/tickets/$ID" 204
expect_status GET "/tickets/$ID" 404
METRICS=$(curl -fsS "$BASE_URL/metrics")
if grep -q '^http_requests_total' <<<"$METRICS"; then ok "GET /metrics expõe métricas Prometheus"; else fail "/metrics sem métricas"; fi
echo "Smoke test OK"
