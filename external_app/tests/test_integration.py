"""Testes dos contratos S2S, validações, duplicidade, reemissão e reprocessamento."""
import json
import uuid

from external_app import db, integration
from external_app.tests.conftest import CPF_VALIDO, criar_pre_cadastro, primeiro_acesso, s2s_headers
from sqlalchemy import select


def _post(client, path, body, method="POST"):
    return client.open(path, method=method, data=json.dumps(body, ensure_ascii=False),
                       headers=s2s_headers(method, path, body))


def test_validacoes_de_entrada_s2s(env):
    client = env["client"]
    base = {"codigo": str(uuid.uuid4()), "nome": "João da Silva", "cpf": CPF_VALIDO,
            "setor_sigla": "CGTI", "email_externo": "joao@exemplo.com",
            "criado_por": "rh@pge.pr.gov.br"}
    casos = [
        {**base, "cpf": "11111111111"},
        {**base, "cpf": "52998224724"},
        {**base, "nome": "A"},
        {**base, "email_externo": "joao@pge.pr.gov.br"},
        {**base, "email_externo": "invalido"},
        {**base, "setor_sigla": ""},
        {**base, "criado_por": ""},
    ]
    for caso in casos:
        r = _post(client, "/api/v1/integracao/pre-cadastro", caso)
        assert r.status_code == 400, caso


def test_duplicidade_cpf_e_idempotencia_por_codigo(env):
    client, caixa = env["client"], env["caixa"]
    payload, raw, r1 = criar_pre_cadastro(client, caixa)
    # Mesmo código e mesmo CPF: idempotente, sem novo convite
    r2 = _post(client, "/api/v1/integracao/pre-cadastro", payload)
    assert r2.status_code == 200 and r2.get_json()["ja_existia"] is True
    assert len(caixa["convites"]) == 1
    # Outro código com mesmo CPF: duplicidade bloqueada
    r3 = _post(client, "/api/v1/integracao/pre-cadastro", {**payload, "codigo": str(uuid.uuid4())})
    assert r3.status_code == 409 and r3.get_json()["code"] == "CPF_DUPLICADO"


def test_reemissao_invalida_token_e_sessao(env):
    client, caixa = env["client"], env["caixa"]
    payload, raw1, _ = criar_pre_cadastro(client, caixa)
    assert primeiro_acesso(client, raw1).status_code == 200
    r = _post(client, f"/api/v1/integracao/pre-cadastro/{payload['codigo']}/reemitir-token",
              {"autorizado_por": "rh@pge.pr.gov.br"})
    assert r.status_code == 200
    raw2 = caixa["convites"][-1]["token"]
    assert primeiro_acesso(client, raw1).status_code == 400
    assert primeiro_acesso(client, raw2).status_code == 200
    with db.get_engine().connect() as conn:
        motivos = [t.motivo_invalidacao for t in conn.execute(select(db.token_acesso)).fetchall()]
        assert "REEMISSAO_AUTORIZADA" in motivos


def test_reprocessamento_outbox_idempotente(env):
    client, caixa = env["client"], env["caixa"]
    payload, _, _ = criar_pre_cadastro(client, caixa)
    with db.get_engine().begin() as conn:
        conn.execute(db.integracao_outbox.update().values(status="ERRO", tentativas=1))
    r = _post(client, "/api/v1/integracao/reprocessar", {})
    assert r.status_code == 200
    assert r.get_json()["enviados"] >= 1
    with db.get_engine().connect() as conn:
        itens = conn.execute(select(db.integracao_outbox)).fetchall()
    assert all(i.status == "ENVIADO" for i in itens)
    # Reprocessar novamente não duplica envios
    antes = len(caixa["enviados_outbox"])
    assert _post(client, "/api/v1/integracao/reprocessar", {}).status_code == 200
    assert len(caixa["enviados_outbox"]) == antes


def test_status_final_sincronizado_pelo_principal(env):
    client, caixa = env["client"], env["caixa"]
    payload, _, _ = criar_pre_cadastro(client, caixa)
    r = _post(client, f"/api/v1/integracao/pre-cadastro/{payload['codigo']}/status",
              {"status": "AGUARDANDO_ADMINISTRACAO", "ator": "admin@pge.pr.gov.br"})
    assert r.status_code == 200
    with db.get_engine().connect() as conn:
        pc = conn.execute(select(db.pre_cadastro)).fetchone()
        assert pc.status == "AGUARDANDO_ADMINISTRACAO"
    # Reemissão não é permitida após encaminhamento à administração
    r = _post(client, f"/api/v1/integracao/pre-cadastro/{payload['codigo']}/reemitir-token",
              {"autorizado_por": "rh@pge.pr.gov.br"})
    assert r.status_code == 409
