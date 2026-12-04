import pytest
from fastapi.testclient import TestClient

from app import main
from app.models import Priority, Status, TicketCreate
from app.repository import TransicaoInvalida
from app.sql_repository import SqlTicketRepository, database_url_from_env


@pytest.fixture
def sql_repo(tmp_path):
    return SqlTicketRepository(f"sqlite:///{tmp_path / 'test.db'}")


def _novo(prioridade=Priority.critica):
    return TicketCreate(
        titulo="Servidor fora do ar",
        descricao="O servidor de arquivos caiu.",
        solicitante="Equipe TI",
        prioridade=prioridade,
    )


def test_sql_criar_persiste_e_calcula_sla(sql_repo):
    t = sql_repo.criar(_novo())
    assert t.id == 1 and t.sla_horas == 4 and t.status == Status.aberto
    assert sql_repo.obter(1).titulo == "Servidor fora do ar"


def test_sql_fluxo_e_transicao_invalida(sql_repo):
    t = sql_repo.criar(_novo(Priority.baixa))
    assert sql_repo.atualizar_status(t.id, Status.em_atendimento).status == Status.em_atendimento
    with pytest.raises(TransicaoInvalida):
        sql_repo.atualizar_status(t.id, Status.fechado)
    assert sql_repo.atualizar_status(999, Status.fechado) is None


def test_sql_listar_filtrar_remover_e_contar(sql_repo):
    a = sql_repo.criar(_novo())
    b = sql_repo.criar(_novo())
    sql_repo.atualizar_status(b.id, Status.em_atendimento)
    assert [t.id for t in sql_repo.listar(Status.em_atendimento)] == [b.id]
    assert sql_repo.contar_por_status() == {"aberto": 1, "em_atendimento": 1}
    assert sql_repo.remover(a.id) and not sql_repo.remover(a.id)
    assert sql_repo.ping()


def test_database_url_from_env(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DB_HOST", raising=False)
    assert database_url_from_env() is None
    monkeypatch.setenv("DB_HOST", "db.local")
    monkeypatch.setenv("DB_PASSWORD", "s3nh@/x")
    assert database_url_from_env() == "postgresql+psycopg://servicedesk:s3nh%40%2Fx@db.local:5432/servicedesk"
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    assert database_url_from_env() == "sqlite://"


def test_api_com_banco_sql(sql_repo, payload):
    main.repo = sql_repo
    client = TestClient(main.app)
    t = client.post("/tickets", json=payload).json()
    assert client.get(f"/tickets/{t['id']}").status_code == 200
    assert client.get("/ready").json() == {"status": "ready", "database": "sql"}
