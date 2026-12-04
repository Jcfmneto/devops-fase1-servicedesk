#!/usr/bin/env bash
# Rollback manual para uma revisão anterior da task definition.
#   ./scripts/rollback-ecs.sh <env>              # volta 1 revisão
#   ./scripts/rollback-ecs.sh <env> <revisão>    # volta para a revisão informada
set -euo pipefail
ENVIRONMENT="${1:?uso: rollback-ecs.sh <env> [revisão]}"
PROJECT="${PROJECT:-servicedesk}"
CLUSTER="${PROJECT}-${ENVIRONMENT}-cluster"
SERVICE="${PROJECT}-${ENVIRONMENT}-api"
FAMILY="${PROJECT}-${ENVIRONMENT}-api"

CURRENT=$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
  --query 'services[0].taskDefinition' --output text)
REV="${2:-$(( ${CURRENT##*:} - 1 ))}"
echo "==> $SERVICE: ${CURRENT##*/} -> $FAMILY:$REV"
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$FAMILY:$REV" >/dev/null
aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"
echo "==> Rollback concluído"
