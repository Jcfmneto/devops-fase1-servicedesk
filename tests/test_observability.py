from app import main


def test_metrics_expoe_contadores(client, payload):
    client.post("/tickets", json=payload)
    client.get("/tickets")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="POST",route="/tickets",status="201"}' in body
    assert "http_request_duration_seconds_bucket" in body
    assert 'tickets_por_status{status="aberto"} 1.0' in body
    assert 'tickets_criados_total{prioridade="alta"}' in body


def test_request_id_propagado(client):
    r = client.get("/health", headers={"x-request-id": "abc123"})
    assert r.headers["x-request-id"] == "abc123"
    assert client.get("/health").headers["x-request-id"]


def test_ready_em_memoria(client):
    assert client.get("/ready").json() == {"status": "ready", "database": "memoria"}


def test_ready_retorna_503_quando_banco_cai(client):
    class BancoFora:
        def ping(self):
            raise ConnectionError("db down")

    main.repo = BancoFora()
    assert client.get("/ready").status_code == 503


def test_log_json(client):
    import io
    import json
    import logging

    from app.observability import JsonFormatter

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("servicedesk")
    logger.addHandler(handler)
    try:
        client.get("/health")
    finally:
        logger.removeHandler(handler)
    registro = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert registro["msg"] == "request" and registro["path"] == "/health" and registro["status"] == 200
    assert registro["request_id"] and registro["duration_ms"] >= 0
