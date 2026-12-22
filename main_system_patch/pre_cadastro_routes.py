"""MÓDULO ADITIVO PARA O GESTÃO DE LOTAÇÃO — Perfil RH e Pré-cadastro.

Destino sugerido: backend/modules/pre_cadastro/routes.py
Registro em backend/main.py (após `app.register_blueprint(termos_bp)`):

    from modules.pre_cadastro.routes import criar_blueprint as criar_pre_cadastro_bp
    app.register_blueprint(criar_pre_cadastro_bp(
        get_db_engine=get_db_engine,
        get_request_user=get_request_user,
        check_user_access=check_user_access,
        log_historico=log_historico,
        enviar_email=enviar_email_gmail_api,
    ))

Nenhuma função/rota existente do main.py é modificada.
"""
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from functools import wraps

from flask import Blueprint, jsonify, request
from sqlalchemy import text

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PERFIS_RH = {"rh", "administrador", "master"}
PERFIS_ADMIN = {"administrador", "master"}
STATUS_INICIAL = "PRE_CADASTRO_REALIZADO"


def validar_cpf_completo(valor):
    cpf = re.sub(r"\D", "", str(valor or ""))
    if len(cpf) != 11 or len(set(cpf)) == 1:
        return None
    for pos in (9, 10):
        soma = sum(int(cpf[i]) * (pos + 1 - i) for i in range(pos))
        resto = (soma * 10) % 11
        if (0 if resto == 10 else resto) != int(cpf[pos]):
            return None
    return cpf


def _id_token_para(audience: str):
    req = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
        f"?audience={urllib.parse.quote(audience, safe='')}",
        headers={"Metadata-Flavor": "Google"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.read().decode("utf-8")
    except Exception:
        return None


def _headers_s2s(method: str, path: str, body: str, external_url: str) -> dict:
    ts = str(int(time.time()))
    nonce = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json", "Accept": "application/json",
        "X-Request-Timestamp": ts, "X-Request-Nonce": nonce,
        "Idempotency-Key": str(uuid.uuid4()),
    }
    token = _id_token_para(external_url)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif os.environ.get("S2S_DEV_MODE", "").lower() == "true":
        secret = os.environ.get("S2S_DEV_SECRET", "")
        if secret:
            msg = f"{ts}\n{nonce}\n{method}\n{path}\n{body}"
            headers["Authorization"] = "HMAC " + hmac.new(
                secret.encode(), msg.encode(), hashlib.sha256).hexdigest()
    return headers


def criar_blueprint(get_db_engine, get_request_user, check_user_access,
                    log_historico, enviar_email=None):
    bp = Blueprint("pre_cadastro_rh", __name__)
    DB = os.environ.get("DB_NAME", "gestao_lotacoes")
    TBL_PRE = f"{DB}.pre_cadastro"
    TBL_DOC = f"{DB}.pre_cadastro_documento"
    TBL_COR = f"{DB}.pre_cadastro_correcao"
    TBL_SETOR = f"{DB}.setor"
    TBL_HIST = f"{DB}.historico_alteracoes"
    EXTERNAL_URL = os.environ.get("EXTERNAL_APP_URL", "http://localhost:8081").rstrip("/")

    def require_rh(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            email = get_request_user()
            with get_db_engine().connect() as conn:
                perfil = check_user_access(conn, email)
            if perfil not in PERFIS_RH:
                return jsonify({"success": False,
                                "message": "Acesso restrito ao perfil RH ou Administração."}), 403
            return f(*args, **kwargs)
        return wrapper

    def chamar_externo(method: str, path: str, payload: dict):
        body = json.dumps(payload, ensure_ascii=False) if payload is not None else ""
        req = urllib.request.Request(
            EXTERNAL_URL + path, data=body.encode("utf-8") if body else None,
            headers=_headers_s2s(method, path, body, EXTERNAL_URL), method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8")), resp.status
        except urllib.error.HTTPError as exc:
            try:
                return json.loads(exc.read().decode("utf-8")), exc.code
            except Exception:
                return {"success": False, "message": "Erro na comunicação com o sistema externo."}, exc.code
        except Exception:
            return {"success": False, "message": "Sistema externo indisponível."}, 502

    def _validar_payload(conn, body):
        nome = re.sub(r"\s+", " ", str(body.get("nome") or "")).strip()
        if len(nome) < 3 or len(nome) > 255:
            return None, "Informe o nome completo."
        cpf = validar_cpf_completo(body.get("cpf"))
        if not cpf:
            return None, "CPF inválido."
        sigla = str(body.get("setor_sigla") or "").strip().upper()
        setor = conn.execute(
            text(f"SELECT id, sigla, nome FROM {TBL_SETOR} WHERE UPPER(sigla) = :s AND status = 'ativo'"),
            {"s": sigla},
        ).fetchone()
        if setor is None:
            return None, "Setor de lotação não localizado ou inativo."
        email = str(body.get("email_externo") or "").strip().lower()
        if not EMAIL_RE.fullmatch(email) or len(email) > 255 or email.endswith("@pge.pr.gov.br"):
            return None, "Informe um e-mail externo (pessoal) válido."
        return {"nome": nome, "cpf": cpf, "setor_id": setor.id,
                "setor_sigla": setor.sigla, "setor_nome": setor.nome,
                "email_externo": email}, None

    def _duplicado(conn, cpf, ignorar_id=None):
        for tabela in (f"{DB}.procurador", f"{DB}.servidor", TBL_PRE):
            sql = f"SELECT 1 FROM {tabela} WHERE cpf = :cpf"
            params = {"cpf": cpf}
            if tabela == TBL_PRE:
                sql += " AND status NOT IN ('PROCESSO_FINALIZADO')"
                if ignorar_id:
                    sql += " AND id != :id"
                    params["id"] = ignorar_id
            elif ignorar_id:
                pass
            if conn.execute(text(sql + " LIMIT 1"), params).fetchone():
                return True
        return False

    @bp.get("/pre-cadastro")
    @require_rh
    def listar_pre_cadastros():
        pagina = max(1, request.args.get("page", 1, type=int))
        per_page = min(100, max(1, request.args.get("per_page", 20, type=int)))
        status = request.args.get("status", "").strip()
        busca = request.args.get("busca", "").strip()
        where = ["1=1"]
        params = {"limite": per_page, "offset": (pagina - 1) * per_page}
        if status:
            where.append("p.status = :status")
            params["status"] = status
        if busca:
            where.append("(p.nome LIKE :b OR p.email_externo LIKE :b OR p.cpf LIKE :b)")
            params["b"] = f"%{busca}%"
        clausula = " AND ".join(where)
        with get_db_engine().connect() as conn:
            total = conn.execute(text(f"SELECT COUNT(*) FROM {TBL_PRE} p WHERE {clausula}"), params).scalar()
            rows = conn.execute(text(f"""
                SELECT p.*, s.nome AS setor_nome_catalogo
                FROM {TBL_PRE} p LEFT JOIN {TBL_SETOR} s ON s.id = p.setor_id
                WHERE {clausula} ORDER BY p.created_at DESC LIMIT :limite OFFSET :offset
            """), params).fetchall()
        return jsonify({"success": True, "total": total, "page": pagina,
                        "per_page": per_page,
                        "data": [dict(r._mapping) for r in rows]}), 200

    @bp.post("/pre-cadastro")
    @require_rh
    def criar_pre_cadastro():
        autor = get_request_user()
        body = request.get_json(silent=True) or {}
        with get_db_engine().connect() as conn:
            dados, erro = _validar_payload(conn, body)
            if erro:
                return jsonify({"success": False, "message": erro}), 400
            if _duplicado(conn, dados["cpf"]):
                return jsonify({"success": False,
                                "message": "Já existe cadastro ou pré-cadastro ativo para este CPF."}), 409

        codigo = str(uuid.uuid4())
        resp_externo, status_http = chamar_externo("POST", "/api/v1/integracao/pre-cadastro", {
            "codigo": codigo, **dados, "criado_por": autor,
        })
        if status_http >= 400 or not resp_externo.get("success"):
            return jsonify({"success": False,
                            "message": resp_externo.get("message", "Falha ao gerar convite.")}), 502

        with get_db_engine().begin() as conn:
            conn.execute(text(f"""
                INSERT INTO {TBL_PRE}
                (codigo_externo, nome, cpf, setor_id, setor_sigla, email_externo,
                 status, criado_por, data_convite)
                VALUES (:codigo, :nome, :cpf, :setor_id, :setor_sigla, :email_externo,
                        :status, :criado_por, CURRENT_TIMESTAMP)
            """), {
                "codigo": codigo, "nome": dados["nome"], "cpf": dados["cpf"],
                "setor_id": dados["setor_id"], "setor_sigla": dados["setor_sigla"],
                "email_externo": dados["email_externo"], "status": "AGUARDANDO_PRIMEIRO_ACESSO",
                "criado_por": autor,
            })
            pid = conn.execute(text(f"SELECT id FROM {TBL_PRE} WHERE codigo_externo = :c"),
                               {"c": codigo}).scalar()
            log_historico(conn, "pre_cadastro", pid, autor,
                          "PRE_CADASTRO_RH_REALIZADO",
                          f"Convite enviado para {dados['email_externo']}; setor {dados['setor_sigla']}")
        return jsonify({"success": True, "id": pid, "codigo": codigo,
                        "status": "AGUARDANDO_PRIMEIRO_ACESSO",
                        "message": "Pré-cadastro concluído e convite enviado ao e-mail externo."}), 201

    @bp.post("/pre-cadastro/<int:pid>/corrigir")
    @require_rh
    def corrigir_pre_cadastro(pid):
        autor = get_request_user()
        body = request.get_json(silent=True) or {}
        with get_db_engine().connect() as conn:
            atual = conn.execute(text(f"SELECT * FROM {TBL_PRE} WHERE id = :id"), {"id": pid}).fetchone()
            if atual is None:
                return jsonify({"success": False, "message": "Pré-cadastro não encontrado."}), 404
            dados, erro = _validar_payload(conn, body)
            if erro:
                return jsonify({"success": False, "message": erro}), 400
            if _duplicado(conn, dados["cpf"], ignorar_id=pid):
                return jsonify({"success": False, "message": "CPF já vinculado a outro cadastro."}), 409

        resp, status_http = chamar_externo("PATCH",
            f"/api/v1/integracao/pre-cadastro/{atual.codigo_externo}",
            {**dados, "resolvido_por": autor, "resposta": str(body.get("resposta") or "Correção pelo RH")})
        if status_http >= 400 or not resp.get("success"):
            return jsonify({"success": False,
                            "message": resp.get("message", "Falha ao corrigir no sistema externo.")}), 502

        with get_db_engine().begin() as conn:
            conn.execute(text(f"""
                UPDATE {TBL_PRE} SET nome=:nome, cpf=:cpf, setor_id=:setor_id,
                setor_sigla=:setor_sigla, email_externo=:email, correcao_pendente=0,
                status='AGUARDANDO_PRIMEIRO_ACESSO', data_convite=CURRENT_TIMESTAMP,
                updated_at=CURRENT_TIMESTAMP WHERE id=:id
            """), {**dados, "id": pid})
            log_historico(conn, "pre_cadastro", pid, autor, "PRE_CADASTRO_CORRIGIDO",
                          "Dados corrigidos e novo convite emitido")
        return jsonify({"success": True, "message": "Dados corrigidos e novo convite enviado."}), 200

    @bp.post("/pre-cadastro/<int:pid>/reemitir-token")
    @require_rh
    def reemitir_token(pid):
        autor = get_request_user()
        with get_db_engine().connect() as conn:
            atual = conn.execute(text(f"SELECT * FROM {TBL_PRE} WHERE id = :id"), {"id": pid}).fetchone()
        if atual is None:
            return jsonify({"success": False, "message": "Pré-cadastro não encontrado."}), 404
        resp, status_http = chamar_externo("POST",
            f"/api/v1/integracao/pre-cadastro/{atual.codigo_externo}/reemitir-token",
            {"autorizado_por": autor})
        if status_http >= 400 or not resp.get("success"):
            return jsonify({"success": False, "message": resp.get("message", "Falha ao reemitir convite.")}), 502
        with get_db_engine().begin() as conn:
            conn.execute(text(f"""UPDATE {TBL_PRE} SET status='AGUARDANDO_PRIMEIRO_ACESSO',
                data_convite=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=:id"""), {"id": pid})
            log_historico(conn, "pre_cadastro", pid, autor, "CONVITE_REEMITIDO", "Chave anterior invalidada")
        return jsonify({"success": True, "message": "Novo convite enviado; chave anterior invalidada."}), 200

    @bp.get("/pre-cadastro/<int:pid>")
    @require_rh
    def detalhar_pre_cadastro(pid):
        with get_db_engine().connect() as conn:
            pc = conn.execute(text(f"SELECT * FROM {TBL_PRE} WHERE id = :id"), {"id": pid}).fetchone()
            if pc is None:
                return jsonify({"success": False, "message": "Pré-cadastro não encontrado."}), 404
            docs = conn.execute(text(f"SELECT * FROM {TBL_DOC} WHERE pre_cadastro_id = :id ORDER BY id"),
                                {"id": pid}).fetchall()
            cors = conn.execute(text(f"SELECT * FROM {TBL_COR} WHERE pre_cadastro_id = :id ORDER BY id"),
                                {"id": pid}).fetchall()
            hist = conn.execute(text(f"""
                SELECT acao, usuario_autor, detalhes, ip_address, data_registro
                FROM {TBL_HIST} WHERE tipo_entidade='pre_cadastro' AND entidade_id=:id
                ORDER BY data_registro DESC LIMIT 50
            """), {"id": pid}).fetchall()
        return jsonify({"success": True, "pre_cadastro": dict(pc._mapping),
                        "documentos": [dict(d._mapping) for d in docs],
                        "correcoes": [dict(c._mapping) for c in cors],
                        "auditoria": [dict(h._mapping) for h in hist]}), 200

    return bp
