#!/usr/bin/env bash
# Deploy blue/green simplificado no AWS ECS Fargate com rollback automático.
#
#   ./scripts/deploy-ecs.sh <dev|staging|prod> <image_uri>
#
# 1. Lê a task definition em uso e cria uma nova revisão apenas trocando a imagem
# 2. Atualiza o serviço (rolling update; o circuit breaker do ECS já desfaz falhas de start)
# 3. Espera o serviço estabilizar e roda o smoke test contra o ALB
# 4. Se algo falhar, volta para a revisão anterior
set -euo pipefail

ENVIRONMENT="${1:?uso: deploy-ecs.sh <env> <image_uri>}"
IMAGE_URI="${2:?informe a imagem (ex.: 123.dkr.ecr.us-east-1.amazonaws.com/servicedesk-prod-api:sha-abc)}"
PROJECT="${PROJECT:-servicedesk}"
AWS_REGION="${AWS_REGION:-us-east-1}"
CLUSTER="${PROJECT}-${ENVIRONMENT}-cluster"
SERVICE="${PROJECT}-${ENVIRONMENT}-api"
export AWS_REGION

command -v aws >/dev/null || { echo "aws cli não encontrado"; exit 1; }
command -v jq  >/dev/null || { echo "jq não encontrado"; exit 1; }

echo "==> Deploy de $IMAGE_URI em $CLUSTER/$SERVICE"
CURRENT_TD=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
  --query 'services[0].taskDefinition' --output text)
echo "    revisão atual: $CURRENT_TD"

NEW_TD_JSON=$(aws ecs describe-task-definition --task-definition "$CURRENT_TD" --query taskDefinition | jq \
  --arg IMG "$IMAGE_URI" --arg VER "${IMAGE_URI##*:}" '
  .containerDefinitions |= map(if .name == "api"
      then .image = $IMG | .environment = ((.environment // []) | map(select(.name != "APP_VERSION")) + [{name:"APP_VERSION", value:$VER}])
      else . end)
  | del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities, .registeredAt, .registeredBy)')

NEW_TD=$(aws ecs register-task-definition --cli-input-json "$NEW_TD_JSON" \
  --query 'taskDefinition.taskDefinitionArn' --output text)
echo "    nova revisão:  $NEW_TD"

rollback() {
  echo "!!! Falha no deploy - rollback para $CURRENT_TD"
  aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$CURRENT_TD" >/dev/null
  aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"
  echo "    rollback concluído"
  exit 1
}
trap rollback ERR

aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$NEW_TD" >/dev/null
echo "==> Aguardando o serviço estabilizar..."
aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"

ALB_DNS=$(aws elbv2 describe-load-balancers --names "${PROJECT}-${ENVIRONMENT}-alb" \
  --query 'LoadBalancers[0].DNSName' --output text)
SMOKE_TRIES=60 "$(dirname "$0")/smoke-test.sh" "http://$ALB_DNS"

trap - ERR
echo "==> Deploy concluído: http://$ALB_DNS (versão ${IMAGE_URI##*:})"
