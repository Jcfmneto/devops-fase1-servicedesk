import logging
import os
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.models import Status, StatusUpdate, Ticket, TicketCreate
from app.observability import (
    TICKETS_CRIADOS,
    TICKETS_POR_STATUS,
    RequestLoggingMiddleware,
    configure_logging,
)
from app.repository import TicketRepository, TransicaoInvalida
from app.sql_repository import SqlTicketRepository, database_url_from_env

APP_VERSION = os.getenv("APP_VERSION", "0.2.0")
APP_ENV = os.getenv("APP_ENV", "local")

logger = configure_logging(os.getenv("LOG_LEVEL", "INFO"))


def build_repository():
    url = database_url_from_env()
    if url:
        logger.info("repositorio", extra={"extra_fields": {"tipo": "sql"}})
        return SqlTicketRepository(url)
    logger.info("repositorio", extra={"extra_fields": {"tipo": "memoria"}})
    return TicketRepository()


app = FastAPI(
    title="Service Desk API",
    version=APP_VERSION,
    description="API de chamados de suporte de TI - projeto DevOps na Prática",
)
app.add_middleware(RequestLoggingMiddleware, logger=logger)
repo = build_repository()


@app.get("/health")
def health() -> dict:
    """Liveness: o processo está de pé (usado pelo ALB e pelo HEALTHCHECK do contêiner)."""
    return {"status": "ok", "version": APP_VERSION, "env": APP_ENV}


@app.get("/ready")
def ready(response: Response) -> dict:
    """Readiness: dependências (banco) acessíveis. Usado pelos scripts de deploy."""
    try:
        if hasattr(repo, "ping"):
            repo.ping()
        return {"status": "ready", "database": "sql" if hasattr(repo, "ping") else "memoria"}
    except Exception:  # noqa: BLE001 - qualquer falha de dependência => não pronto
        logging.getLogger("servicedesk").exception("readiness falhou")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    contagem = repo.contar_por_status() if hasattr(repo, "contar_por_status") else {}
    if not contagem:
        for t in repo.listar():
            contagem[t.status.value] = contagem.get(t.status.value, 0) + 1
    for s in Status:
        TICKETS_POR_STATUS.labels(s.value).set(contagem.get(s.value, 0))
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/tickets", response_model=Ticket, status_code=status.HTTP_201_CREATED)
def criar_ticket(dados: TicketCreate) -> Ticket:
    ticket = repo.criar(dados)
    TICKETS_CRIADOS.labels(ticket.prioridade.value).inc()
    return ticket


@app.get("/tickets", response_model=List[Ticket])
def listar_tickets(status: Optional[Status] = None) -> List[Ticket]:
    return repo.listar(status)


@app.get("/tickets/{ticket_id}", response_model=Ticket)
def obter_ticket(ticket_id: int) -> Ticket:
    ticket = repo.obter(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    return ticket


@app.patch("/tickets/{ticket_id}/status", response_model=Ticket)
def atualizar_status(ticket_id: int, body: StatusUpdate) -> Ticket:
    try:
        ticket = repo.atualizar_status(ticket_id, body.status)
    except TransicaoInvalida as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if ticket is None:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    return ticket


@app.delete("/tickets/{ticket_id}", status_code=status.HTTP_204_NO_CONTENT)
def remover_ticket(ticket_id: int) -> Response:
    if not repo.remover(ticket_id):
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
