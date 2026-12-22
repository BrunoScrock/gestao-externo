"""Fixtures de teste: SQLite em memória, Gmail/outbox simulados e S2S HMAC de desenvolvimento."""
import hashlib
import hmac
import json
import re
import time
import uuid
from datetime import timedelta

import pytest

from external_app import config, db, documents, integration, notifications
from external_app.app import create_app
from external_app.db import documento_modelo, utcnow
from external_app.security import hash_sensivel


@pytest.fixture()
def env(monkeypatch, tmp_path):
    cfg = config.Config
    monkey = {
        "APP_ENV": "teste",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'ext.db'}",
        "TOKEN_PEPPER": "pepper-de-teste",
        "SECRET_KEY": "chave-de-teste",
        "S2S_DEV_MODE": "true",
        "S2S_DEV_SECRET": "segredo-s2s-teste",
        "SIGNATURE_PROVIDER": "ACEITE_QUALIFICADO",
        "SIGNATURE_ALLOW_INTERNAL": "true",
        "EXTERNAL_URL": "http://externo.test",
        "MAIN_API_URL": "http://principal.test",
        "STORAGE_DIR": str(tmp_path / "storage"),
        "GCS_BUCKET": "",
        "GMAIL_TOKEN_JSON": "",
        "TOKEN_TTL_MINUTES": 1440,
        "TOKEN_MAX_TENTATIVAS": 5,
        "TOKEN_IP_MAX_TENTATIVAS": 5,
        "COOKIE_SECURE": False,
        "SESSION_BIND_IP": True,
    }
    for k, v in monkey.items():
        monkeypatch.setattr(cfg, k, v)
    db.get_engine.cache_clear()
    app = create_app(cfg)
    app.config["RATELIMIT_ENABLED"] = False
    app.config["TESTING"] = True
    db.create_all(db.get_engine())

    caixa = {"convites": [], "otps": [], "correcoes": [], "enviados_outbox": []}

    def fake_convite(email, nome, raw_token, expira):
        caixa["convites"].append({"email": email, "nome": nome, "token": raw_token, "expira": expira})
        return True

    def fake_otp(email, codigo):
        caixa["otps"].append({"email": email, "codigo": codigo})
        return True

    def fake_correcao(email, nome, justificativa):
        caixa["correcoes"].append({"email": email, "justificativa": justificativa})
        return True

    def fake_enviar_pendentes(limite=20):
        engine = db.get_engine()
        with engine.begin() as conn:
            rows = conn.execute(db.integracao_outbox.select().where(
                db.integracao_outbox.c.status.in_(["PENDENTE", "ERRO"]))).fetchall()
            for r in rows:
                caixa["enviados_outbox"].append(json.loads(r.payload))
                conn.execute(db.integracao_outbox.update().where(
                    db.integracao_outbox.c.id == r.id).values(
                        status="ENVIADO", enviado_em=utcnow(), tentativas=1))
        return {"enviados": len(rows), "erros": 0}

    monkeypatch.setattr(notifications, "enviar_convite", fake_convite)
    monkeypatch.setattr(notifications, "enviar_otp", fake_otp)
    monkeypatch.setattr(notifications, "enviar_notificacao_correcao", fake_correcao)
    monkeypatch.setattr(integration, "enviar_pendentes", fake_enviar_pendentes)
    monkeypatch.setattr(integration, "disparar_envio_assincrono", lambda: fake_enviar_pendentes())

    # Modelos versionados de teste (modalidade compatível com o provedor ativo)
    with db.get_engine().begin() as conn:
        for codigo, titulo in (
            ("TERMO_A", "Termo de Veracidade dos Dados (teste)"),
            ("TERMO_B", "Termo de Confidencialidade (teste)"),
        ):
            html = f"<p>Conteúdo integral do documento {codigo} para conferência e assinatura.</p>"
            conn.execute(documento_modelo.insert().values(
                codigo=codigo, titulo=titulo, versao="1.0", conteudo_html=html,
                sha256_conteudo=documents.sha256_conteudo(html),
                modalidade_exigida="ACEITE_QUALIFICADO", obrigatorio=True,
                ativo=True, criado_em=utcnow(),
            ))

    return {"app": app, "client": app.test_client(), "caixa": caixa}


def s2s_headers(method, path, body=None, ts=None, nonce=None, idem=None):
    body_str = json.dumps(body, ensure_ascii=False) if body is not None else ""
    ts = str(int(ts or time.time()))
    nonce = nonce or str(uuid.uuid4())
    msg = f"{ts}\n{nonce}\n{method.upper()}\n{path}\n{body_str}"
    assinatura = hmac.new(b"segredo-s2s-teste", msg.encode(), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "Authorization": f"HMAC {assinatura}",
        "X-Request-Timestamp": ts,
        "X-Request-Nonce": nonce,
        "Idempotency-Key": idem or str(uuid.uuid4()),
    }


CPF_VALIDO = "52998224725"


def criar_pre_cadastro(client, caixa, **overrides):
    payload = {
        "codigo": str(uuid.uuid4()),
        "nome": "Maria Aparecida da Silva",
        "cpf": CPF_VALIDO,
        "setor_sigla": "CGTI",
        "setor_nome": "Coordenadoria de Gestão Estratégica e TI",
        "email_externo": "maria.pessoal@exemplo.com",
        "criado_por": "rh@pge.pr.gov.br",
    }
    payload.update(overrides)
    resp = client.post("/api/v1/integracao/pre-cadastro",
                       data=json.dumps(payload, ensure_ascii=False),
                       headers=s2s_headers("POST", "/api/v1/integracao/pre-cadastro", payload))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return payload, caixa["convites"][-1]["token"], resp.get_json()


def primeiro_acesso(client, token, ip="203.0.113.10", ua="Mozilla/5.0 Teste"):
    return client.post("/api/v1/acesso/validar-token",
                       json={"token": token}, environ_base={"REMOTE_ADDR": ip, "HTTP_USER_AGENT": ua})


def token_csrf(client, ip="127.0.0.1", ua="Mozilla/5.0 Teste"):
    r = client.get("/api/v1/processo", environ_base={"REMOTE_ADDR": ip, "HTTP_USER_AGENT": ua})
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()["csrf_token"]


def csrf_headers(csrf):
    return {"X-CSRF-Token": csrf}
