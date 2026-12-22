"""Simulação end-to-end local, sem service accounts, sem Gmail e sem Cloud SQL.

Uso:
    python scripts/simular_fluxo_local.py                    # modalidade A_DEFINIR (bloqueia assinatura)
    python scripts/simular_fluxo_local.py --assinatura-simulada  # simula fluxo completo com ACEITE_QUALIFICADO

Gera arquivos locais ignorados pelo git: dev_externo_sim.db, dev_mailbox_sim.jsonl, storage_sim/.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def _carregar_env():
    caminho = RAIZ / ".env"
    if not caminho.is_file():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"'))


def _s2s_headers(method, path, body, secret):
    body_str = json.dumps(body, ensure_ascii=False)
    ts = str(int(time.time()))
    nonce = str(uuid.uuid4())
    msg = f"{ts}\n{nonce}\n{method.upper()}\n{path}\n{body_str}"
    ass = hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "Authorization": f"HMAC {ass}",
            "X-Request-Timestamp": ts, "X-Request-Nonce": nonce,
            "Idempotency-Key": str(uuid.uuid4())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assinatura-simulada", action="store_true",
                        help="Habilita ACEITE_QUALIFICADO apenas nesta simulação local")
    args = parser.parse_args()

    _carregar_env()
    from external_app import config, db, documents, integration, notifications
    from external_app.app import create_app
    from external_app.db import documento_modelo, utcnow

    segredo = os.environ.get("S2S_DEV_SECRET", "segredo-local-simulacao")
    mailbox = RAIZ / "dev_mailbox_sim.jsonl"
    if mailbox.exists():
        mailbox.unlink()

    cfg = config.Config
    cfg.APP_ENV = "desenvolvimento"
    cfg.DATABASE_URL = f"sqlite:///{RAIZ / 'dev_externo_sim.db'}"
    cfg.SECRET_KEY = os.environ.get("SECRET_KEY", "chave-local-simulacao")
    cfg.TOKEN_PEPPER = os.environ.get("TOKEN_PEPPER", "pepper-local-simulacao")
    cfg.S2S_DEV_MODE = True
    cfg.S2S_DEV_SECRET = segredo
    cfg.DEV_MAILBOX = True
    cfg.DEV_MAILBOX_FILE = str(mailbox)
    cfg.GMAIL_TOKEN_JSON = ""
    cfg.GCS_BUCKET = ""
    cfg.STORAGE_DIR = str(RAIZ / "storage_sim")
    cfg.COOKIE_SECURE = False
    cfg.SIGNATURE_PROVIDER = "ACEITE_QUALIFICADO" if args.assinatura_simulada else "A_DEFINIR"
    cfg.SIGNATURE_ALLOW_INTERNAL = args.assinatura_simulada
    db.get_engine.cache_clear()

    db_arquivo = RAIZ / "dev_externo_sim.db"
    if db_arquivo.exists():
        db_arquivo.unlink()
    app = create_app(cfg)
    app.config["RATELIMIT_ENABLED"] = False
    db.create_all(db.get_engine())

    entregas = []

    def fake_enviar_pendentes(limite=20):
        with db.get_engine().begin() as conn:
            itens = conn.execute(db.integracao_outbox.select().where(
                db.integracao_outbox.c.status.in_(["PENDENTE", "ERRO"]))).fetchall()
            for i in itens:
                entregas.append(json.loads(i.payload))
                conn.execute(db.integracao_outbox.update().where(
                    db.integracao_outbox.c.id == i.id).values(
                        status="ENVIADO", enviado_em=utcnow(), tentativas=1))
        return {"enviados": len(itens), "erros": 0}

    integration.enviar_pendentes = fake_enviar_pendentes
    integration.disparar_envio_assincrono = lambda: fake_enviar_pendentes()

    # Modelos versionados de demonstração
    objetos = [
        ("DECLARACAO_VERACIDADE_DADOS", "Declaração de Veracidade dos Dados"),
        ("TERMO_CONFIDENCIALIDADE", "Termo de Confidencialidade e Proteção de Dados"),
        ("TERMO_SEGURANCA_INFORMACAO", "Termo de Aceite das Políticas de Segurança da Informação"),
    ]
    with db.get_engine().begin() as conn:
        for codigo, titulo in objetos:
            html = f"<p>Texto de demonstração do documento {titulo}. Substituir pelo texto oficial aprovado pela PGE/PR.</p>"
            conn.execute(documento_modelo.insert().values(
                codigo=codigo, titulo=titulo, versao="1.0", conteudo_html=html,
                sha256_conteudo=documents.sha256_conteudo(html),
                modalidade_exigida=cfg.SIGNATURE_PROVIDER, obrigatorio=True,
                ativo=True, criado_em=utcnow()))

    client = app.test_client()
    IP, UA = "127.0.0.1", "Simulacao-Local/1.0"
    envio = {"REMOTE_ADDR": IP, "HTTP_USER_AGENT": UA}
    payload = {
        "codigo": str(uuid.uuid4()), "nome": "Maria Aparecida da Silva",
        "cpf": "52998224725", "setor_sigla": "CGTI",
        "setor_nome": "Coordenadoria de Gestão Estratégica e TI",
        "email_externo": "maria.pessoal@exemplo.com", "criado_por": "rh@pge.pr.gov.br",
    }
    path = "/api/v1/integracao/pre-cadastro"

    print("\n=== SIMULAÇÃO LOCAL DO FLUXO (sem service accounts) ===")
    r = client.post(path, data=json.dumps(payload, ensure_ascii=False),
                    headers=_s2s_headers("POST", path, payload, segredo))
    assert r.status_code == 201, r.get_data(as_text=True)
    print("1. RH: pré-cadastro criado e convite enviado ->", r.get_json()["status"])

    def ultimo_registro(tipo, campo):
        linhas = [json.loads(l) for l in mailbox.read_text(encoding="utf-8").splitlines() if l.strip()]
        return [x[campo] for x in linhas if x.get("tipo") == tipo and campo in x][-1]

    raw_token = ultimo_registro("EMAIL", "token")
    print("2. Usuário: chave lida da caixa local (dev_mailbox_sim.jsonl) e validada")
    r = client.post("/api/v1/acesso/validar-token", json={"token": raw_token}, environ_base=envio)
    assert r.status_code == 200, r.get_data(as_text=True)

    r = client.get("/api/v1/processo", environ_base=envio)
    proc = r.get_json()
    csrf = {"X-CSRF-Token": proc["csrf_token"]}
    print("3. Usuário: conferência de dados ->", proc["pre_cadastro"]["status"])
    r = client.post("/api/v1/processo/confirmar-dados", json={"confirmar": True},
                    headers=csrf, environ_base=envio)
    assert r.status_code == 200, r.get_data(as_text=True)

    r = client.post("/api/v1/processo/enviar-otp", json={}, headers=csrf, environ_base=envio)
    assert r.status_code == 200, r.get_data(as_text=True)
    otp = ultimo_registro("EMAIL", "codigo")
    r = client.post("/api/v1/processo/verificar-otp", json={"codigo": otp},
                    headers=csrf, environ_base=envio)
    assert r.status_code == 200, r.get_data(as_text=True)
    print("4. Usuário: identidade confirmada via OTP da caixa local")

    for doc in proc["documentos"]:
        cod = doc["codigo_modelo"]
        r = client.post("/api/v1/processo/aceitar-documento",
                        json={"codigo_modelo": cod, "aceite": True}, headers=csrf, environ_base=envio)
        assert r.status_code == 200, r.get_data(as_text=True)
        r = client.post("/api/v1/processo/assinar-documento",
                        json={"codigo_modelo": cod}, headers=csrf, environ_base=envio)
        if cfg.SIGNATURE_PROVIDER == "A_DEFINIR":
            assert r.status_code == 503
            print(f"5. Documento {cod}: aceite registrado; assinatura BLOQUEADA (503) conforme "
                  "A_DEFINIR — aguardando homologação PGE/PR")
        else:
            assert r.status_code == 200, r.get_data(as_text=True)
            print(f"5. Documento {cod}: assinatura simulada concluída")

    entrega = [e for e in entregas if e.get("status") == "DOCUMENTOS_ENCAMINHADOS"]
    print("\n=== RESULTADO ===")
    if entrega:
        print("Payload entregue ao Gestão de Lotação (simulado):",
              json.dumps({"codigo": entrega[0]["codigo"], "status": entrega[0]["status"],
                          "documentos": len(entrega[0]["documentos"])}, ensure_ascii=False))
        print("PDFs assinados em:", cfg.STORAGE_DIR)
    else:
        print("Nenhum documento encaminhado: modalidade A_DEFINIR bloqueia a assinatura "
              "(comportamento seguro e esperado).")
        print("Para testar o fluxo completo localmente: python scripts/simular_fluxo_local.py --assinatura-simulada")
    print("Outbox/auditoria: banco", cfg.DATABASE_URL)
    print("=================================\n")


if __name__ == "__main__":
    main()
