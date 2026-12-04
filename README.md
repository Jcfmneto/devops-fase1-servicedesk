# Service Desk API: DevOps na Prática

API REST de chamados de suporte de TI usada como base para o projeto da disciplina
**DevOps na Prática** (PUCRS Online).

| Fase | Escopo |
|---|---|
| **1. Configuração e automação inicial** | Pipeline de CI (GitHub Actions), testes automatizados, Infraestrutura como Código (Terraform/AWS) |
| **2. Entrega contínua, monitoramento e segurança** | Pipeline de CD, containers com Docker/Compose, scripts de deploy (local e ECS), métricas e logs, segurança no pipeline (DevSecOps) |

## Arquitetura do fluxo DevOps

```
 feature/* ──PR──▶ develop ──PR──▶ main
                                   │
            ┌──────────────── CI (ci.yml) ────────────────┐
            │ lint (ruff + shellcheck)                     │
            │ testes (pytest 3.12/3.13, cobertura ≥ 80%)   │
            │ segurança (bandit, pip-audit, gitleaks)      │
            │ terraform (fmt, validate, trivy config)      │
            │ build + trivy image + integração c/ Postgres │
            └──────────────────────┬───────────────────────┘
                                   │ sucesso na main
            ┌──────────────── CD (cd.yml) ────────────────┐
            │ publish: imagem versionada no GHCR           │
            │          (sha-xxxxxxx, SBOM, proveniência)   │
            │ deploy-staging: compose + smoke/E2E + métricas│
            │ deploy-production: aprovação manual ▶ tag     │
            │   "production" ▶ ECS Fargate (via OIDC)       │
            └──────────────────────────────────────────────┘
```

## Estrutura

```
app/                  API FastAPI (repositório em memória ou PostgreSQL, métricas, logs JSON)
tests/                pytest: unidade, API, persistência SQL e observabilidade
scripts/              deploy-local.sh, deploy-ecs.sh, rollback-ecs.sh, smoke-test.sh, security-scan.sh
monitoring/           Prometheus (scrape + regras de alerta) e Grafana (datasource + dashboard)
infra/terraform/      VPC, ALB, ECS Fargate, ECR, RDS, Secrets Manager, CloudWatch (alarmes/dashboard), OIDC do GitHub
.github/workflows/    ci.yml (integração contínua) e cd.yml (entrega contínua)
Dockerfile            Imagem multi-stage, usuário sem privilégios, healthcheck
docker-compose.yml    API + PostgreSQL (+ Prometheus e Grafana no perfil "monitoring")
```

## Executar

```bash
# desenvolvimento
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov                                   # 27 testes, cobertura de 99%

# deploy completo em contêineres (build + compose + smoke test)
./scripts/deploy-local.sh
MONITORING=1 ./scripts/deploy-local.sh         # + Prometheus (9090) e Grafana (3000)
IMAGE=ghcr.io/jcfmneto/devops-fase1-servicedesk:latest ./scripts/deploy-local.sh   # imagem publicada
./scripts/deploy-local.sh down                 # derruba tudo

# verificações de segurança iguais às do pipeline
./scripts/security-scan.sh
```

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Liveness (ALB, HEALTHCHECK do contêiner) |
| GET | `/ready` | Readiness: verifica o banco (503 se indisponível) |
| GET | `/metrics` | Métricas Prometheus (requisições, latência, chamados por status) |
| POST | `/tickets` | Abre um chamado (SLA calculado pela prioridade) |
| GET | `/tickets?status=` | Lista chamados, com filtro opcional |
| GET | `/tickets/{id}` | Detalha um chamado |
| PATCH | `/tickets/{id}/status` | Altera o status (respeita as transições permitidas) |
| DELETE | `/tickets/{id}` | Remove um chamado |

## Entrega contínua (CD)

1. **publish**: build com Buildx, push para o GitHub Container Registry com a tag imutável `sha-<commit>` + `latest`, SBOM e atestado de proveniência, e scan Trivy da imagem publicada.
2. **deploy-staging**: o environment `staging` sobe a imagem publicada com PostgreSQL e Prometheus, roda o smoke/E2E test (`scripts/smoke-test.sh`), confere se o Prometheus está coletando métricas e guarda os logs JSON como artefato.
3. **deploy-production**: o environment `production` (com revisores obrigatórios) promove a mesma imagem para a tag `production`. Se a variável `AWS_DEPLOY_ROLE_ARN` estiver definida, assume a role via OIDC (sem chaves fixas), copia a imagem para o ECR e executa `scripts/deploy-ecs.sh`, que registra uma nova revisão da task definition, espera o serviço estabilizar, roda o smoke test no ALB e **faz rollback automático** em caso de falha.

### Habilitar o deploy na AWS

```bash
cd infra/terraform
terraform init && terraform apply -var environment=prod -var alert_email=voce@exemplo.com
terraform output github_deploy_role_arn       # copiar para a variável AWS_DEPLOY_ROLE_ARN
```

No GitHub, em Settings › Environments › production, adicione o revisor obrigatório e a variável `AWS_DEPLOY_ROLE_ARN`.

## Monitoramento e logs

- **Logs estruturados em JSON** com `request_id`, rota, status e duração (CloudWatch Logs no ECS; um *metric filter* transforma logs `ERROR` em métrica).
- **Métricas Prometheus** em `/metrics` e dashboard Grafana provisionado automaticamente.
- **Alertas**: Prometheus (API fora, 5xx > 5%, p95 > 500 ms, fila de chamados) e CloudWatch (5xx no ALB, p95, tarefas sem saúde, CPU/memória do ECS, espaço no RDS) com notificação por SNS/e-mail.

## Segurança (DevSecOps)

| Etapa | Ferramenta |
|---|---|
| SAST | bandit |
| Dependências | pip-audit |
| Segredos no histórico | gitleaks |
| IaC e Dockerfile | trivy config |
| Imagem do contêiner | trivy image (falha em HIGH/CRITICAL com correção disponível) |
| Runtime | usuário não-root, filesystem somente leitura, `cap_drop: ALL`, `no-new-privileges` |
| Nuvem | OIDC sem chaves de acesso fixas, segredos no Secrets Manager, banco e containers em sub-redes privadas |
