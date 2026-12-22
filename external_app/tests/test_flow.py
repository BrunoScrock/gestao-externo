"""Teste de fluxo completo: convite, correção, confirmação, OTP, aceite ≠ assinatura, conclusão."""
import json

from external_app import config, db, documents, signature
from external_app.tests.conftest import (
    CPF_VALIDO, csrf_headers, criar_pre_cadastro, primeiro_acesso,
    s2s_headers, token_csrf,
)
from sqlalchemy import select

IP = "192.0.2.15"
UA = "Mozilla/5.0 (Flow Teste)"


def _envio(client, metodo, caminho, corpo=None, csrf=None, ip=IP, ua=UA):
    headers = {}
    if csrf:
        headers.update(csrf_headers(csrf))
    return client.open(caminho, method=metodo, json=corpo, headers=headers,
                       environ_base={"REMOTE_ADDR": ip, "HTTP_USER_AGENT": ua})


def test_fluxo_completo_com_correcao_e_separacao_aceite_assinatura(env):
    app, client, caixa = env["app"], env["client"], env["caixa"]

    # 1. RH cria pré-cadastro no principal → externo gera token e envia convite
    payload, raw1, criado = criar_pre_cadastro(client, caixa)
    assert criado["status"] == "AGUARDANDO_PRIMEIRO_ACESSO"
    assert any(p.get("status") == "AGUARDANDO_PRIMEIRO_ACESSO" for p in caixa["enviados_outbox"])

    # 2. Primeiro acesso consome token e cria sessão
    assert primeiro_acesso(client, raw1, IP, UA).status_code == 200
    csrf = token_csrf(client, ip=IP, ua=UA)
    proc = client.get("/api/v1/processo", environ_base={"REMOTE_ADDR": IP, "HTTP_USER_AGENT": UA}).get_json()
    assert proc["pre_cadastro"]["nome"] == payload["nome"]
    assert proc["pre_cadastro"]["status"] == "AGUARDANDO_CONFERENCIA"
    assert proc["csrf_token"] == csrf

    # 3. Usuário solicita correção (pendência bloqueante)
    r = _envio(client, "POST", "/api/v1/processo/solicitar-correcao",
               {"justificativa": "Meu setor atual é DASTI, não CGTI."}, csrf)
    assert r.status_code == 200
    assert any("justificativa" in e for e in caixa["enviados_outbox"])
    assert client.get("/api/v1/processo", environ_base={"REMOTE_ADDR": IP, "HTTP_USER_AGENT": UA}).status_code == 401

    # 4. RH corrige no principal → token anterior invalidado, novo convite enviado
    correcao = {**payload, "setor_sigla": "DASTI", "setor_nome": "Divisão de Análise e Desenvolvimento",
                "resolvido_por": "rh@pge.pr.gov.br"}
    r = client.patch(f"/api/v1/integracao/pre-cadastro/{payload['codigo']}",
                     data=json.dumps(correcao, ensure_ascii=False),
                     headers=s2s_headers("PATCH", f"/api/v1/integracao/pre-cadastro/{payload['codigo']}", correcao))
    assert r.status_code == 200, r.get_data(as_text=True)
    raw2 = caixa["convites"][-1]["token"]
    assert raw2 != raw1
    assert primeiro_acesso(client, raw1, IP, UA).status_code == 400  # invalidado

    # 5. Novo primeiro acesso e confirmação dos dados
    assert primeiro_acesso(client, raw2, IP, UA).status_code == 200
    csrf = token_csrf(client, ip=IP, ua=UA)
    r = _envio(client, "POST", "/api/v1/processo/confirmar-dados", {"confirmar": True}, csrf)
    assert r.status_code == 200
    assert r.get_json()["status"] == "AGUARDANDO_ASSINATURA"

    # 6. Sem OTP: aceite e assinatura bloqueados
    assert _envio(client, "POST", "/api/v1/processo/aceitar-documento",
                  {"codigo_modelo": "TERMO_A", "aceite": True}, csrf).status_code == 403
    assert _envio(client, "POST", "/api/v1/processo/assinar-documento",
                  {"codigo_modelo": "TERMO_A"}, csrf).status_code == 403

    assert _envio(client, "POST", "/api/v1/processo/enviar-otp", {}, csrf).status_code == 200
    otp = caixa["otps"][-1]["codigo"]
    assert _envio(client, "POST", "/api/v1/processo/verificar-otp", {"codigo": "000000"}, csrf).status_code == 400
    assert _envio(client, "POST", "/api/v1/processo/verificar-otp", {"codigo": otp}, csrf).status_code == 200

    # 7. Aceite registrado ≠ assinatura
    r = _envio(client, "POST", "/api/v1/processo/aceitar-documento",
               {"codigo_modelo": "TERMO_A", "aceite": True}, csrf)
    assert r.status_code == 200
    with db.get_engine().connect() as conn:
        doc = conn.execute(select(db.documento_assinado).where(
            db.documento_assinado.c.codigo_modelo == "TERMO_A")).fetchone()
        eventos = [e.evento for e in conn.execute(select(db.evento_auditoria)).fetchall()]
    assert doc.aceite_registrado_em is not None
    assert doc.assinatura_status == "PENDENTE"
    assert "ACEITE_REGISTRADO_NAO_E_ASSINATURA" in eventos

    # 8. Provedor A_DEFINIR bloqueia assinatura sem simular validade jurídica
    config.Config.SIGNATURE_PROVIDER = "A_DEFINIR"
    r = _envio(client, "POST", "/api/v1/processo/assinar-documento", {"codigo_modelo": "TERMO_A"}, csrf)
    assert r.status_code == 503
    assert r.get_json()["code"] == "PROVEDOR_ASSINATURA"
    config.Config.SIGNATURE_PROVIDER = "ACEITE_QUALIFICADO"

    # 9. Assinatura dos dois documentos obrigatórios
    r = _envio(client, "POST", "/api/v1/processo/assinar-documento", {"codigo_modelo": "TERMO_A"}, csrf)
    assert r.status_code == 200 and r.get_json()["processo_concluido"] is False
    assert _envio(client, "POST", "/api/v1/processo/aceitar-documento",
                  {"codigo_modelo": "TERMO_B", "aceite": True}, csrf).status_code == 200
    r = _envio(client, "POST", "/api/v1/processo/assinar-documento", {"codigo_modelo": "TERMO_B"}, csrf)
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["processo_concluido"] is True
    assert r.get_json()["documentos_encaminhados"] is True

    # 10. Outbox entregou payload completo e idempotente ao principal
    payloads = [p for p in caixa["enviados_outbox"] if p.get("status") == "DOCUMENTOS_ENCAMINHADOS"]
    assert len(payloads) == 1
    entrega = payloads[0]
    assert entrega["codigo"] == payload["codigo"]
    assert entrega["setor_sigla"] == "DASTI"
    assert len(entrega["documentos"]) == 2
    assert all(len(d["sha256_documento"]) == 64 for d in entrega["documentos"])
    assert len(entrega["auditoria"]) >= 8

    # 11. Integridade do PDF e verificação pública sem expor CPF
    with db.get_engine().connect() as conn:
        doc_a = conn.execute(select(db.documento_assinado).where(
            db.documento_assinado.c.codigo_modelo == "TERMO_A")).fetchone()
    pdf = documents.ler_pdf(doc_a.gcs_path)
    assert pdf.startswith(b"%PDF")
    assert documents.sha256_bytes(pdf) == doc_a.sha256_documento
    ver = client.get(f"/verificar/{doc_a.uuid_verificacao}")
    assert ver.status_code == 200
    assert ver.get_json()["integridade_confirmada"] is True
    assert CPF_VALIDO not in ver.get_data(as_text=True)
    baixa = _envio(client, "GET", "/api/v1/processo/documento/TERMO_A")
    assert baixa.status_code == 200 and baixa.data.startswith(b"%PDF")
