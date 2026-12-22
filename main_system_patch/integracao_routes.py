"""MÓDULO ADITIVO PARA O GESTÃO DE LOTAÇÃO — Callback S2S do sistema externo.

Destino sugerido: backend/modules/pre_cadastro/integracao.py
Registro em backend/main.py:

    from modules.pre_cadastro.integracao import criar_blueprint as criar_integracao_bp
    app.register_blueprint(criar_integracao_bp(
        get_db_engine=get_db_engine, get_request_user=get_request_user,
        check_user_access=check_user_access, log_historico=log_historico,
        enviar_email=enviar_email_gmail_api,
    ))

Nenhuma rota ou tabela existente é alterada. A liberação de conta institucional
e acessos permanece sob responsabilidade exclusiva dos administradores.
"""
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import datetime
from functools import wraps

from flask import Blueprint, jsonify, request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from sqlalchemy import text

SHA64 = re.compile(r"^[a-f0-9]{64}$")
PERFIS_ADMIN = {"administrador", "master"}


def criar_blueprint(get_db_engine, get_request_user, check_user_access,
                    log_historico, enviar_email=None):
    bp = Blueprint("integracao_pre_cadastro", __name__)
    DB = os.environ.get("DB_NAME", "gestao_lotacoes")
    TBL_PRE = f"{DB}.pre_cadastro"
    TBL_DOC = f"{DB}.pre_cadastro_documento"
    TBL_COR = f"{DB}.pre_cadastro_correcao"
    TBL_ACESSOS = f"{DB}.acessos_sistema"
    TBL_NONCE = f"{DB}.s2s_nonce_integracao"
    ALLOWED_AUDIENCES = [a.strip() for a in os.environ.get(
        "S2S_ALLOWED_AUDIENCES", os.environ.get("MAIN_API_URL", "")).split(",") if a.strip()]
    ALLOWED_CALLERS = [c.strip().lower() for c in os.environ.get(
        "S2S_EXTERNAL_CALLERS", "").split(",") if c.strip()]
    DEV_MODE = os.environ.get("S2S_DEV_MODE", "").lower() == "true"
    DEV_SECRET = os.environ.get("S2S_DEV_SECRET", "")

    def exigir_externo(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            auth = request.headers.get("Authorization", "")
            ts = request.headers.get("X-Request-Timestamp", "")
            nonce = request.headers.get("X-Request-Nonce", "")
            try:
                if abs(time.time() - int(ts)) > 300 or not nonce or len(nonce) > 64:
                    return jsonify({"success": False, "message": "Requisição fora da janela temporal."}), 401
                with get_db_engine().begin() as conn:
                    try:
                        conn.execute(text(f"INSERT INTO {TBL_NONCE} (nonce) VALUES (:n)"), {"n": nonce})
                    except Exception:
                        return jsonify({"success": False, "message": "Nonce já utilizado."}), 401
                    if auth.startswith("Bearer "):
                        claims = id_token.verify_oauth2_token(
                            auth.split(" ", 1)[1], google_requests.Request(),
                            audience=ALLOWED_AUDIENCES or None)
                        caller = str(claims.get("email", "")).lower()
                        if ALLOWED_CALLERS and caller not in ALLOWED_CALLERS:
                            return jsonify({"success": False, "message": "Chamador não autorizado."}), 401
                    elif auth.startswith("HMAC ") and DEV_MODE and DEV_SECRET:
                        body = request.get_data(as_text=True)
                        msg = f"{ts}\n{nonce}\n{request.method.upper()}\n{request.path}\n{body}"
                        esperado = hmac.new(DEV_SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest()
                        if not hmac.compare_digest(auth.split(" ", 1)[1], esperado):
                            return jsonify({"success": False, "message": "Assinatura inválida."}), 401
                    else:
                        return jsonify({"success": False, "message": "Autenticação S2S inválida."}), 401
            except Exception:
                return jsonify({"success": False, "message": "Token S2S inválido."}), 401
            return f(*args, **kwargs)
        return wrapper

    def _buscar_pre(conn, codigo):
        return conn.execute(text(f"SELECT * FROM {TBL_PRE} WHERE codigo_externo = :c"),
                            {"c": codigo}).fetchone()

    @bp.post("/integracao/pre-cadastro/convite-enviado")
    @exigir_externo
    def convite_enviado():
        body = request.get_json(silent=True) or {}
        codigo = str(body.get("codigo") or "")
        with get_db_engine().begin() as conn:
            pc = _buscar_pre(conn, codigo)
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não localizado."}), 404
            conn.execute(text(f"""UPDATE {TBL_PRE} SET status=:st, data_convite=CURRENT_TIMESTAMP,
                updated_at=CURRENT_TIMESTAMP WHERE id=:id"""),
                {"st": body.get("status") or "AGUARDANDO_PRIMEIRO_ACESSO", "id": pc.id})
            log_historico(conn, "pre_cadastro", pc.id, "sistema_externo",
                          "CONVITE_ENVIADO", f"Validade até {body.get('expira_em')}")
        return jsonify({"success": True})

    @bp.post("/integracao/pre-cadastro/correcao")
    @exigir_externo
    def correcao_solicitada():
        body = request.get_json(silent=True) or {}
        codigo = str(body.get("codigo") or "")
        justificativa = str(body.get("justificativa") or "").strip()[:1000]
        if len(justificativa) < 10:
            return jsonify({"success": False, "message": "Justificativa inválida."}), 400
        with get_db_engine().begin() as conn:
            pc = _buscar_pre(conn, codigo)
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não localizado."}), 404
            conn.execute(text(f"""UPDATE {TBL_PRE} SET status='CORRECAO_SOLICITADA',
                correcao_pendente=1, updated_at=CURRENT_TIMESTAMP WHERE id=:id"""), {"id": pc.id})
            conn.execute(text(f"""INSERT INTO {TBL_COR} (pre_cadastro_id, justificativa)
                VALUES (:id, :j)"""), {"id": pc.id, "j": justificativa})
            log_historico(conn, "pre_cadastro", pc.id, pc.email_externo,
                          "CORRECAO_SOLICITADA", "Solicitação encaminhada ao RH")
        if enviar_email:
            destinatarios = [r[0] for r in get_db_engine().connect().execute(
                text(f"SELECT email FROM {TBL_ACESSOS} WHERE perfil IN ('rh','administrador','master')")
            ).fetchall()]
            for dest in destinatarios:
                enviar_email(dest, "[DATAPGE] Correção de pré-cadastro solicitada",
                             f"<p>O usuário {pc.nome} solicitou correção de dados.</p><p>{justificativa}</p>")
        return jsonify({"success": True})

    @bp.post("/integracao/pre-cadastro/status")
    @exigir_externo
    def status_externo():
        body = request.get_json(silent=True) or {}
        codigo = str(body.get("codigo") or "")
        status = str(body.get("status") or "")
        permitidos = {"AGUARDANDO_CONFERENCIA", "AGUARDANDO_ASSINATURA", "ASSINATURA_CONCLUIDA",
                      "DOCUMENTOS_ENCAMINHADOS"}
        if status not in permitidos:
            return jsonify({"success": False, "message": "Status não permitido."}), 400
        with get_db_engine().begin() as conn:
            pc = _buscar_pre(conn, codigo)
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não localizado."}), 404
            conn.execute(text(f"UPDATE {TBL_PRE} SET status=:s, updated_at=CURRENT_TIMESTAMP WHERE id=:id"),
                         {"s": status, "id": pc.id})
            log_historico(conn, "pre_cadastro", pc.id, "sistema_externo", f"STATUS_{status}", "")
        return jsonify({"success": True})

    @bp.post("/integracao/pre-cadastro/conclusao")
    @exigir_externo
    def conclusao():
        body = request.get_json(silent=True) or {}
        codigo = str(body.get("codigo") or "")
        documentos = body.get("documentos") or []
        if not documentos:
            return jsonify({"success": False, "message": "Nenhum documento recebido."}), 400
        for d in documentos:
            if not SHA64.fullmatch(str(d.get("sha256_documento") or "")):
                return jsonify({"success": False, "message": "Hash de documento inválido."}), 400

        with get_db_engine().begin() as conn:
            pc = _buscar_pre(conn, codigo)
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não localizado."}), 404
            for d in documentos:
                existente = conn.execute(text(f"""
                    SELECT id FROM {TBL_DOC} WHERE codigo_externo_documento=:u
                """), {"u": d.get("uuid_verificacao")}).fetchone()
                if existente:
                    continue  # idempotência
                conn.execute(text(f"""
                    INSERT INTO {TBL_DOC}
                    (pre_cadastro_id, codigo_externo_documento, codigo_modelo, titulo,
                     versao, modalidade, sha256_documento, gcs_path, receipt_json, assinada_em)
                    VALUES (:pid, :uuid, :codigo_modelo, :titulo, :versao, :modalidade,
                            :sha, :path, :receipt, :assinada_em)
                """), {
                    "pid": pc.id, "uuid": d.get("uuid_verificacao"),
                    "codigo_modelo": d.get("codigo_modelo"), "titulo": d.get("titulo"),
                    "versao": d.get("versao"), "modalidade": d.get("modalidade"),
                    "sha": d.get("sha256_documento"), "path": d.get("gcs_path"),
                    "receipt": json.dumps(d.get("receipt") or {}, ensure_ascii=False),
                    "assinada_em": d.get("assinada_em"),
                })
            conn.execute(text(f"""UPDATE {TBL_PRE} SET status='AGUARDANDO_ADMINISTRACAO',
                data_conclusao=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=:id"""),
                {"id": pc.id})
            log_historico(conn, "pre_cadastro", pc.id, "sistema_externo",
                          "DOCUMENTOS_RECEBIDOS_CONFERENCIA_ASSINATURA",
                          f"{len(documentos)} documento(s) com SHA-256 validado; aguardando administração")

        if enviar_email:
            with get_db_engine().connect() as conn:
                admins = [r[0] for r in conn.execute(text(
                    f"SELECT email FROM {TBL_ACESSOS} WHERE perfil IN ('administrador','master')"
                )).fetchall()]
            for dest in admins:
                enviar_email(dest, "[DATAPGE] Pré-cadastro concluído — aguardando administração",
                             f"<p>{pc.nome} concluiu a conferência de dados e a assinatura dos documentos "
                             f"obrigatórios ({len(documentos)} documento(s)).</p>"
                             "<p>Acesse o Painel Administrativo para consultar os documentos e prosseguir "
                             "com a criação da conta institucional e liberação de acessos.</p>")
        return jsonify({"success": True, "status": "AGUARDANDO_ADMINISTRACAO"})

    @bp.get("/admin/pre-cadastro")
    def consultar_admin():
        email = get_request_user()
        with get_db_engine().connect() as conn:
            if check_user_access(conn, email) not in PERFIS_ADMIN:
                return jsonify({"success": False, "message": "Acesso restrito à administração."}), 403
            rows = conn.execute(text(f"""
                SELECT p.*,
                       (SELECT COUNT(*) FROM {TBL_DOC} d WHERE d.pre_cadastro_id = p.id) AS qtd_documentos,
                       (SELECT COUNT(*) FROM {TBL_COR} c WHERE c.pre_cadastro_id = p.id AND c.status='ABERTA') AS qtd_correcoes_abertas
                FROM {TBL_PRE} p ORDER BY p.created_at DESC LIMIT 200
            """)).fetchall()
        return jsonify({"success": True, "data": [dict(r._mapping) for r in rows]}), 200

    @bp.get("/admin/pre-cadastro/<int:pid>")
    def detalhar_admin(pid):
        email = get_request_user()
        with get_db_engine().connect() as conn:
            if check_user_access(conn, email) not in PERFIS_ADMIN:
                return jsonify({"success": False, "message": "Acesso restrito à administração."}), 403
            pc = conn.execute(text(f"SELECT * FROM {TBL_PRE} WHERE id=:id"), {"id": pid}).fetchone()
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não encontrado."}), 404
            docs = conn.execute(text(f"SELECT * FROM {TBL_DOC} WHERE pre_cadastro_id=:id"), {"id": pid}).fetchall()
            cors = conn.execute(text(f"SELECT * FROM {TBL_COR} WHERE pre_cadastro_id=:id"), {"id": pid}).fetchall()
            hist = conn.execute(text(f"""
                SELECT acao, usuario_autor, detalhes, ip_address, data_registro
                FROM {DB}.historico_alteracoes
                WHERE tipo_entidade='pre_cadastro' AND entidade_id=:id
                ORDER BY data_registro DESC LIMIT 100
            """), {"id": pid}).fetchall()
        return jsonify({"success": True, "pre_cadastro": dict(pc._mapping),
                        "documentos": [dict(d._mapping) for d in docs],
                        "correcoes": [dict(c._mapping) for c in cors],
                        "auditoria": [dict(h._mapping) for h in hist]}), 200

    return bp
