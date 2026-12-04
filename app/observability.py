"""Logging estruturado (JSON) e métricas Prometheus."""

import json
import logging
import sys
import time
import uuid
from datetime import datetime, timezone

from prometheus_client import Counter, Gauge, Histogram
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

HTTP_REQUESTS = Counter("http_requests_total", "Total de requisições HTTP", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Latência das requisições HTTP",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
TICKETS_CRIADOS = Counter("tickets_criados_total", "Chamados abertos", ["prioridade"])
TICKETS_POR_STATUS = Gauge("tickets_por_status", "Chamados existentes por status", ["status"])


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        payload.update(getattr(record, "extra_fields", {}))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("servicedesk")
    logger.handlers[:] = [handler]
    logger.setLevel(level)
    logger.propagate = False
    return logger


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Gera um request_id, mede a latência e registra métricas + um log JSON por requisição."""

    def __init__(self, app, logger: logging.Logger):
        super().__init__(app)
        self.logger = logger

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        inicio = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        finally:
            duracao = time.perf_counter() - inicio
            route = request.scope.get("route")
            path = getattr(route, "path", "nao_mapeada")
            if path != "/metrics":
                HTTP_REQUESTS.labels(request.method, path, str(status_code)).inc()
                HTTP_LATENCY.labels(request.method, path).observe(duracao)
                self.logger.info(
                    "request",
                    extra={
                        "extra_fields": {
                            "request_id": request_id,
                            "method": request.method,
                            "path": path,
                            "status": status_code,
                            "duration_ms": round(duracao * 1000, 2),
                        }
                    },
                )
