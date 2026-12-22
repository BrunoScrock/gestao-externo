"""Testes de segurança: tokens, hash, uso único, expiração, força bruta, sessão e S2S."""
import json
from datetime import timedelta

from external_app import config, db, security
from external_app.tests.conftest import (
    CPF_VALIDO, criar_pre_cadastro, primeiro_acesso, s2s_headers, token_csrf, csrf_headers,
)
from sqlalchemy import select, update


def test_validacao_cpf_e_formatos():
    assert security.cpf_valido(CPF_VALIDO)
    assert not security.cpf_valido("11111111111")
    assert not security.cpf_valido("52998224724")
    assert not security.cpf_valido("123")
    assert security.validar_email_externo("user@pge.pr.gov.br")[1] is not None
    assert security.validar_email_externo("user@exemplo.com")[0] == "user@exemplo.com"


def test_token_aleatorio_e_armazenado_apenas_hash(env):
    client, caixa = env["client"], env["caixa"]
    _, raw, _ = criar_pre_cadastro(client, caixa)
    assert len(raw) >= 40
    assert security.hash_sensivel(raw, "token") != raw
    with db.get_engine().connect() as conn:
        tokens = conn.execute(select(db.token_acesso)).fetchall()
    assert len(tokens) == 1
    assert tokens[0].token_hash == security.hash_sensivel(raw, "token")
    assert raw not in tokens[0].token_hash
    with db.get_engine().connect() as conn:
        logs = conn.execute(select(db.evento_auditoria)).fetchall()
    for log in logs:
        assert raw not in json.dumps(log.detalhes or "")


def test_token_uso_unico_e_erro_generico(env):
    client, caixa = env["client"], env["caixa"]
    _, raw, _ = criar_pre_cadastro(client, caixa)
    r1 = primeiro_acesso(client, raw)
    assert r1.status_code == 200
    assert r1.get_json()["redirect"] == "/processo"
    r2 = primeiro_acesso(client, raw)
    assert r2.status_code == 400
    assert r2.get_json()["message"] == security.MSG_TOKEN_GENERICA
    assert "Maria" not in r2.get_data(as_text=True)
    assert CPF_VALIDO not in r2.get_data(as_text=True)
    with db.get_engine().connect() as conn:
        tok = conn.execute(select(db.token_acesso)).fetchone()
        assert tok.consumido_em is not None
        eventos = [e.evento for e in conn.execute(select(db.evento_auditoria)).fetchall()]
    assert "TOKEN_REUTILIZADO" in eventos


def test_token_expirado_e_invalidado(env):
    client, caixa = env["client"], env["caixa"]
    _, raw, _ = criar_pre_cadastro(client, caixa)
    with db.get_engine().begin() as conn:
        conn.execute(update(db.token_acesso).values(expira_em=db.utcnow() - timedelta(minutes=1)))
    r = primeiro_acesso(client, raw)
    assert r.status_code == 400
    assert r.get_json()["message"] == security.MSG_TOKEN_GENERICA
    with db.get_engine().connect() as conn:
        assert conn.execute(select(db.token_acesso)).fetchone().motivo_invalidacao == "EXPIRADO"


def test_forca_bruta_invalida_token(env):
    client, caixa = env["client"], env["caixa"]
    _, raw, _ = criar_pre_cadastro(client, caixa)
    for _ in range(config.Config.TOKEN_MAX_TENTATIVAS):
        r = primeiro_acesso(client, "token-errado-que-tem-mais-de-32-caracteres-1234567890")
        assert r.status_code == 400
    with db.get_engine().connect() as conn:
        tent = conn.execute(select(db.controle_tentativas)).fetchall()
        assert any(t.bloqueado_ate is not None and "TOKEN_IP" in t.tipo for t in tent)
    # Mesmo o token correto deixa de ser aceito a partir do IP bloqueado
    assert primeiro_acesso(client, raw).status_code == 400


def test_sessao_vinculada_a_ip_e_csrf(env):
    client, caixa = env["client"], env["caixa"]
    _, raw, _ = criar_pre_cadastro(client, caixa)
    assert primeiro_acesso(client, raw, ip="198.51.100.1", ua="UA-A").status_code == 200
    csrf = token_csrf(client, ip="198.51.100.1", ua="UA-A")
    # IP divergente encerra sessão
    r = client.get("/api/v1/processo", environ_base={"REMOTE_ADDR": "198.51.100.99", "HTTP_USER_AGENT": "UA-A"})
    assert r.status_code == 401
    # Nova sessão: mutação sem CSRF é bloqueada
    assert primeiro_acesso(client, criar_pre_cadastro(client, caixa, cpf="39053344705")[1],
                           ip="198.51.100.2", ua="UA-A").status_code == 200
    csrf = token_csrf(client, ip="198.51.100.2", ua="UA-A")
    r = client.post("/api/v1/processo/confirmar-dados", json={"confirmar": True},
                    environ_base={"REMOTE_ADDR": "198.51.100.2", "HTTP_USER_AGENT": "UA-A"})
    assert r.status_code == 403
    assert r.get_json()["code"] == "CSRF_INVALIDO"
    r = client.post("/api/v1/processo/confirmar-dados", json={"confirmar": True},
                    headers=csrf_headers(csrf),
                    environ_base={"REMOTE_ADDR": "198.51.100.2", "HTTP_USER_AGENT": "UA-A"})
    assert r.status_code == 200


def test_s2s_anti_replay_timestamp_e_assinatura(env):
    client = env["client"]
    body = {"codigo": "1" * 36, "nome": "Teste", "cpf": CPF_VALIDO,
            "setor_sigla": "CGTI", "email_externo": "a@b.com", "criado_por": "rh@pge.pr.gov.br"}
    path = "/api/v1/integracao/pre-cadastro"
    headers = s2s_headers("POST", path, body)
    assert client.post(path, data=json.dumps(body), headers=headers).status_code == 201
    # Replay do mesmo nonce
    assert client.post(path, data=json.dumps(body), headers=headers).status_code == 401
    # Timestamp fora da janela
    velho = s2s_headers("POST", path, body, ts=1)
    assert client.post(path, data=json.dumps(body), headers=velho).status_code == 401
    # Assinatura adulterada
    adulterado = s2s_headers("POST", path, body)
    adulterado["Authorization"] = "HMAC " + ("0" * 64)
    assert client.post(path, data=json.dumps(body), headers=adulterado).status_code == 401
