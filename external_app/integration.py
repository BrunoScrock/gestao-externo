"""Cliente S2S e padrão Outbox para entrega idempotente e reprocessável ao principal."""
import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from sqlalchemy import select, update

from . import config
from .db import get_engine, integracao_outbox, utcnow
from .security import client_ip, registrar_tentativa

logger = logging.getLogger(__name__)


class OutboxError(Exception):
    pass


def _id_token_para(audience: str) -> str | None:
    """Obtém Google OIDC ID token com audience do serviço de destino (Cloud Run)."""
    req = urllib.request.Request(
        f"http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity?audience={urllib.parse.quote(audience, safe='')}",
        headers={"Metadata-Flavor": "Google"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.read().decode("utf-8")
    except Exception:
        return None


def _assinatura_hmac_dev(timestamp: str, nonce: str, method: str, path: str, body: str) -> str:
    mensagem = f"{timestamp}\n{nonce}\n{method}\n{path}\n{body}"
    return hmac.new(config.Config.S2S_DEV_SECRET.encode(), mensagem.encode(), hashlib.sha256).hexdigest()


def montar_headers_s2s(method: str, path: str, body: str, idempotency_key: str,
                       audience: str = "") -> dict:
    ts = str(int(time.time()))
    nonce = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Request-Timestamp": ts,
        "X-Request-Nonce": nonce,
        "Idempotency-Key": idempotency_key,
    }
    token = _id_token_para(audience or config.Config.MAIN_API_URL)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif config.Config.S2S_DEV_MODE and config.Config.S2S_DEV_SECRET:
        headers["Authorization"] = f"HMAC {_assinatura_hmac_dev(ts, nonce, method, path, body)}"
    return headers


def enfileirar(conn, pre_cadastro_id: int, tipo_evento: str, endpoint: str,
               payload: dict, idempotency_key: str) -> bool:
    """Insere evento no outbox. Retorna False se já enfileirado (idempotência)."""
    try:
        conn.execute(integracao_outbox.insert().values(
            pre_cadastro_id=pre_cadastro_id,
            tipo_evento=tipo_evento,
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            payload=json.dumps(payload, ensure_ascii=False, sort_keys=True),
            status="PENDENTE",
            criado_em=utcnow(),
        ))
        return True
    except Exception:
        return False


def _enviar_item(conn, item: dict) -> bool:
    url = config.Config.MAIN_API_URL.rstrip("/") + item["endpoint"]
    body = item["payload"]
    headers = montar_headers_s2s("POST", item["endpoint"], body, item["idempotency_key"])
    req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            if 200 <= resp.status < 300:
                conn.execute(
                    update(integracao_outbox)
                    .where(integracao_outbox.c.id == item["id"])
                    .values(status="ENVIADO", enviado_em=utcnow(), tentativas=item["tentativas"] + 1,
                            ultimo_erro=None)
                )
                return True
            raise OutboxError(f"HTTP {resp.status}")
    except (urllib.error.URLError, TimeoutError, OutboxError) as exc:
        erro = type(exc).__name__
        logger.warning("Outbox %s (evento=%s, tentativa=%s) falhou: %s",
                       item["id"], item["tipo_evento"], item["tentativas"] + 1, erro)
        conn.execute(
            update(integracao_outbox)
            .where(integracao_outbox.c.id == item["id"])
            .values(status="ERRO", tentativas=item["tentativas"] + 1, ultimo_erro=erro[:500])
        )
        registrar_tentativa(conn, client_ip(), "OUTBOX", 200, 300, 0)
        return False


def enviar_pendentes(limite: int = 20) -> dict:
    """Processa itens PENDENTE ou ERRO (reprocessamento seguro e idempotente)."""
    engine = get_engine()
    enviados = 0
    erros = 0
    with engine.begin() as conn:
        itens = conn.execute(
            select(integracao_outbox)
            .where(integracao_outbox.c.status.in_(["PENDENTE", "ERRO"]))
            .order_by(integracao_outbox.c.id)
            .limit(limite)
        ).fetchall()
        for row in itens:
            if _enviar_item(conn, dict(row._mapping)):
                enviados += 1
            else:
                erros += 1
    return {"enviados": enviados, "erros": erros}


def disparar_envio_assincrono() -> None:
    """Tenta entrega imediata sem travar a resposta ao usuário; falhas ficam no outbox."""
    try:
        enviar_pendentes(limite=5)
    except Exception as exc:
        logger.warning("Falha ao acionar envio do outbox: %s", type(exc).__name__)
