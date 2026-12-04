"""Repositório persistente (PostgreSQL no RDS / docker compose; SQLite nos testes)."""

import os
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote_plus

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, create_engine, delete, insert, select, update

from app.models import SLA_HORAS, TRANSICOES, Status, Ticket, TicketCreate
from app.repository import TransicaoInvalida

metadata = MetaData()

tickets = Table(
    "tickets",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titulo", String(120), nullable=False),
    Column("descricao", String(2000), nullable=False),
    Column("solicitante", String(80), nullable=False),
    Column("prioridade", String(10), nullable=False),
    Column("status", String(20), nullable=False),
    Column("sla_horas", Integer, nullable=False),
    Column("criado_em", DateTime(timezone=True), nullable=False),
    Column("atualizado_em", DateTime(timezone=True)),
)


def database_url_from_env() -> Optional[str]:
    """DATABASE_URL tem prioridade; senão monta a URL a partir das variáveis injetadas pelo ECS."""
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    host = os.getenv("DB_HOST")
    if not host:
        return None
    user = os.getenv("DB_USER", "servicedesk")
    password = quote_plus(os.getenv("DB_PASSWORD", ""))
    name = os.getenv("DB_NAME", "servicedesk")
    port = os.getenv("DB_PORT", "5432")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"


class SqlTicketRepository:
    def __init__(self, url: str) -> None:
        self.engine = create_engine(url, pool_pre_ping=True)
        metadata.create_all(self.engine)

    @staticmethod
    def _to_ticket(row) -> Ticket:
        return Ticket(**row._mapping)

    def criar(self, dados: TicketCreate) -> Ticket:
        valores = dados.model_dump()
        valores["prioridade"] = dados.prioridade.value
        valores.update(
            status=Status.aberto.value, sla_horas=SLA_HORAS[dados.prioridade], criado_em=datetime.now(timezone.utc)
        )
        with self.engine.begin() as conn:
            row = conn.execute(insert(tickets).values(**valores).returning(*tickets.c)).one()
        return self._to_ticket(row)

    def listar(self, status: Optional[Status] = None) -> List[Ticket]:
        query = select(tickets).order_by(tickets.c.id)
        if status:
            query = query.where(tickets.c.status == status.value)
        with self.engine.connect() as conn:
            return [self._to_ticket(r) for r in conn.execute(query)]

    def obter(self, ticket_id: int) -> Optional[Ticket]:
        with self.engine.connect() as conn:
            row = conn.execute(select(tickets).where(tickets.c.id == ticket_id)).first()
        return self._to_ticket(row) if row else None

    def atualizar_status(self, ticket_id: int, novo: Status) -> Optional[Ticket]:
        with self.engine.begin() as conn:
            row = conn.execute(select(tickets).where(tickets.c.id == ticket_id).with_for_update()).first()
            if row is None:
                return None
            atual = Status(row.status)
            if novo not in TRANSICOES[atual]:
                raise TransicaoInvalida(f"Transição {atual.value} -> {novo.value} não permitida")
            row = conn.execute(
                update(tickets)
                .where(tickets.c.id == ticket_id)
                .values(status=novo.value, atualizado_em=datetime.now(timezone.utc))
                .returning(*tickets.c)
            ).one()
        return self._to_ticket(row)

    def remover(self, ticket_id: int) -> bool:
        with self.engine.begin() as conn:
            return conn.execute(delete(tickets).where(tickets.c.id == ticket_id)).rowcount > 0

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(select(1))
        return True

    def contar_por_status(self) -> dict:
        with self.engine.connect() as conn:
            rows = conn.execute(select(tickets.c.status))
            contagem: dict = {}
            for (s,) in rows:
                contagem[s] = contagem.get(s, 0) + 1
        return contagem
