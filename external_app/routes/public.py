"""Rotas do fluxo público de primeiro acesso e assinatura."""
import json
import logging
from datetime import timedelta

from flask import Blueprint, Response, g, jsonify, make_response, render_template, request
from sqlalchemy import delete, select, update

from .. import config, documents, integration, notifications, signature, state
from ..db import (
    documento_assinado, documento_modelo, evento_auditoria, get_engine,
    integracao_outbox, otp_acesso, pre_cadastro, registrar_evento,
    sessao as tabela_sessao, solicitacao_correcao, token_acesso, utcnow,
)
from ..security import (
    COOKIE_NAME, MSG_TOKEN_GENERICA, carregar_sessao, client_ip, criar_sessao,
    encerrar_sessao, exigir_sessao, gerar_codigo_otp, hash_sensivel,
    igual_seguro, registrar_tentativa, chave_bloqueada, user_agent, validar_email_externo,
)
from ..state import (
    AGUARDANDO_ASSINATURA, AGUARDANDO_CONFERENCIA, AGUARDANDO_PRIMEIRO_ACESSO,
    ACESSO_REALIZADO, ASSINATURA_CONCLUIDA, CONVITE_ENVIADO,
    CORRECAO_SOLICITADA, DOCUMENTOS_ENCAMINHADOS, TransicaoInvalida, mudar_status,
)

logger = logging.getLogger(__name__)
bp = Blueprint("public", __name__)


def _erro(status: int, mensagem: str, codigo: str = None):
    body = {"success": False, "message": mensagem}
    if codigo:
        body["code"] = codigo
    return jsonify(body), status


def _enfileirar_status(conn, codigo: str, status: str, pre_cadastro_id: int):
    integration.enfileirar(
        conn, pre_cadastro_id, "STATUS", "/integracao/pre-cadastro/status",
        {"codigo": codigo, "status": status}, f"status:{codigo}:{status}",
    )


@bp.get("/")
def tela_inicial():
    return render_template("acesso.html", instituicao=config.Config.INSTITUICAO,
                           app_name=config.Config.APP_NAME,
                           token=request.args.get("token", ""))


@bp.get("/processo")
def tela_processo():
    return render_template("processo.html", instituicao=config.Config.INSTITUICAO,
                           app_name=config.Config.APP_NAME)


@bp.post("/api/v1/acesso/validar-token")
def validar_token():
    body = request.get_json(silent=True) or {}
    raw_token = str(body.get("token") or "").strip()
    ip, ua = client_ip(), user_agent()

    with get_engine().begin() as conn:
        if chave_bloqueada(conn, ip, "TOKEN_IP"):
            registrar_evento(conn, ator_tipo="USUARIO", evento="ACESSO_BLOQUEADO_IP",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")
        if registrar_tentativa(conn, ip, "TOKEN_IP", config.Config.TOKEN_IP_MAX_TENTATIVAS,
                               900, config.Config.TOKEN_LOCKOUT_MINUTES):
            conn.execute(
                update(token_acesso)
                .where(token_acesso.c.ip_criacao == ip, token_acesso.c.invalidado_em.is_(None))
                .values(invalidado_em=utcnow(), motivo_invalidacao="FORCA_BRUTA_IP")
            )
            registrar_evento(conn, ator_tipo="SISTEMA", evento="TOKEN_INVALIDADO_FORCA_BRUTA_IP",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        if not raw_token or len(raw_token) < 32:
            registrar_evento(conn, ator_tipo="USUARIO", evento="TOKEN_INVALIDO",
                             resultado="FALHA", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        token_hash = hash_sensivel(raw_token, "token")
        if registrar_tentativa(conn, token_hash, "TOKEN_HASH",
                               config.Config.TOKEN_MAX_TENTATIVAS, 3600,
                               config.Config.TOKEN_LOCKOUT_MINUTES):
            conn.execute(
                update(token_acesso)
                .where(token_acesso.c.token_hash == token_hash, token_acesso.c.invalidado_em.is_(None))
                .values(invalidado_em=utcnow(), motivo_invalidacao="FORCA_BRUTA")
            )
            registrar_evento(conn, ator_tipo="SISTEMA", evento="TOKEN_INVALIDADO_FORCA_BRUTA",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        tok = conn.execute(
            select(token_acesso).where(token_acesso.c.token_hash == token_hash)
        ).fetchone()
        if tok is None:
            registrar_evento(conn, ator_tipo="USUARIO", evento="TOKEN_INVALIDO",
                             resultado="FALHA", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        agora = utcnow()
        if tok.consumido_em is not None or tok.invalidado_em is not None:
            registrar_evento(conn, pre_cadastro_id=tok.pre_cadastro_id,
                             ator_tipo="USUARIO", evento="TOKEN_REUTILIZADO",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")
        if tok.expira_em <= agora:
            conn.execute(update(token_acesso).where(token_acesso.c.id == tok.id).values(
                invalidado_em=agora, motivo_invalidacao="EXPIRADO"))
            registrar_evento(conn, pre_cadastro_id=tok.pre_cadastro_id,
                             ator_tipo="SISTEMA", evento="TOKEN_EXPIRADO",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        # Consumo atômico: uso único mesmo sob requisições concorrentes
        resultado = conn.execute(
            update(token_acesso)
            .where(token_acesso.c.id == tok.id,
                   token_acesso.c.consumido_em.is_(None),
                   token_acesso.c.invalidado_em.is_(None),
                   token_acesso.c.expira_em > agora)
            .values(consumido_em=agora)
        )
        if resultado.rowcount != 1:
            registrar_evento(conn, pre_cadastro_id=tok.pre_cadastro_id,
                             ator_tipo="USUARIO", evento="TOKEN_REUTILIZADO",
                             resultado="BLOQUEIO", ip=ip, ua=ua)
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        pc = conn.execute(
            select(pre_cadastro).where(pre_cadastro.c.id == tok.pre_cadastro_id)
        ).fetchone()
        if pc is None or pc.correcao_pendente or pc.status == CORRECAO_SOLICITADA:
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        raw_sessao, csrf, _ = criar_sessao(conn, pc.id, tok.id)
        try:
            mudar_status(conn, pc.id, ACESSO_REALIZADO, ator_tipo="USUARIO",
                         ator_identificador=pc.codigo, ip=ip, ua=ua)
            mudar_status(conn, pc.id, AGUARDANDO_CONFERENCIA, ator_tipo="USUARIO",
                         ator_identificador=pc.codigo, ip=ip, ua=ua)
            _enfileirar_status(conn, pc.codigo, AGUARDANDO_CONFERENCIA, pc.id)
        except TransicaoInvalida:
            return _erro(400, MSG_TOKEN_GENERICA, "TOKEN_INVALIDO")

        registrar_evento(conn, pre_cadastro_id=pc.id, ator_tipo="USUARIO",
                         ator_identificador=pc.codigo, evento="PRIMEIRO_ACESSO_CONCLUIDO",
                         detalhes={"token_consumido": True}, ip=ip, ua=ua)

    resp = make_response(jsonify({"success": True, "redirect": "/processo"}))
    resp.set_cookie(
        COOKIE_NAME, raw_sessao, httponly=True, secure=config.Config.COOKIE_SECURE,
        samesite="Strict", path="/", max_age=config.Config.SESSION_ABSOLUTA_MINUTES * 60,
    )
    integration.disparar_envio_assincrono()
    return resp


@bp.get("/api/v1/processo")
@exigir_sessao
def obter_processo():
    with get_engine().connect() as conn:
        modelos = documents.listar_modelos_ativos(conn)
        regs = conn.execute(
            select(documento_assinado)
            .where(documento_assinado.c.pre_cadastro_id == g.pre_cadastro["id"])
        ).fetchall()
        por_modelo = {r.documento_modelo_id: dict(r._mapping) for r in regs}
        docs = []
        for m in modelos:
            r = por_modelo.get(m["id"])
            docs.append({
                "codigo_modelo": m["codigo"],
                "titulo": m["titulo"],
                "versao": m["versao"],
                "conteudo_html": m["conteudo_html"],
                "sha256_conteudo": m["sha256_conteudo"],
                "modalidade_exigida": m["modalidade_exigida"],
                "obrigatorio": bool(m["obrigatorio"]),
                "aceite_registrado_em": r["aceite_registrado_em"].isoformat() if r and r["aceite_registrado_em"] else None,
                "assinatura_status": r["assinatura_status"] if r else "PENDENTE",
                "assinada_em": r["assinada_em"].isoformat() if r and r["assinada_em"] else None,
                "uuid_verificacao": r["uuid_verificacao"] if r else None,
            })
    provedor = signature.obter_provedor()
    return jsonify({
        "success": True,
        "csrf_token": g.sessao["csrf_token"],
        "pre_cadastro": {
            "codigo": g.pre_cadastro["codigo"],
            "nome": g.pre_cadastro["nome"],
            "cpf": g.pre_cadastro["cpf"],
            "setor_sigla": g.pre_cadastro["setor_sigla"],
            "setor_nome": g.pre_cadastro["setor_nome"],
            "email_externo": g.pre_cadastro["email_externo"],
            "status": g.pre_cadastro["status"],
            "correcao_pendente": bool(g.pre_cadastro["correcao_pendente"]),
        },
        "sessao": {
            "expira_em": g.sessao["expira_em"].isoformat(),
            "fator_extra_verificado": g.sessao.get("fator_extra_verificado_em") is not None,
        },
        "provedor": {"codigo": provedor.codigo, "descricao": provedor.descricao},
        "documentos": docs,
    })


@bp.post("/api/v1/processo/confirmar-dados")
@exigir_sessao
def confirmar_dados():
    body = request.get_json(silent=True) or {}
    if body.get("confirmar") is not True:
        return _erro(400, "É necessário confirmar explicitamente a conferência dos dados.")
    pc = g.pre_cadastro
    if pc["correcao_pendente"] or pc["status"] == CORRECAO_SOLICITADA:
        return _erro(409, "Existe solicitação de correção pendente. Aguarde a análise do RH.", "CORRECAO_PENDENTE")
    with get_engine().begin() as conn:
        if pc["status"] == AGUARDANDO_ASSINATURA:
            return jsonify({"success": True, "status": AGUARDANDO_ASSINATURA})
        try:
            mudar_status(conn, pc["id"], AGUARDANDO_ASSINATURA, ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], ip=client_ip(), ua=user_agent(),
                         detalhes={"conferencia": "confirmada"})
        except TransicaoInvalida:
            return _erro(409, "Não é possível confirmar dados nesta etapa do processo.", "ESTADO_INVALIDO")
        conn.execute(update(pre_cadastro).where(pre_cadastro.c.id == pc["id"]).values(confirmado_em=utcnow()))
        _enfileirar_status(conn, pc["codigo"], AGUARDANDO_ASSINATURA, pc["id"])
    integration.disparar_envio_assincrono()
    return jsonify({"success": True, "status": AGUARDANDO_ASSINATURA})


@bp.post("/api/v1/processo/solicitar-correcao")
@exigir_sessao
def solicitar_correcao():
    body = request.get_json(silent=True) or {}
    justificativa = str(body.get("justificativa") or "").strip()
    if len(justificativa) < 10 or len(justificativa) > 1000:
        return _erro(400, "Descreva a inconsistência encontrada (entre 10 e 1000 caracteres).")
    pc = g.pre_cadastro
    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        try:
            mudar_status(conn, pc["id"], CORRECAO_SOLICITADA, ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], ip=ip, ua=ua,
                         detalhes={"acao": "solicitacao_correcao"}, forcar=True)
        except TransicaoInvalida:
            return _erro(409, "Não é possível solicitar correção nesta etapa.", "ESTADO_INVALIDO")
        conn.execute(update(pre_cadastro).where(pre_cadastro.c.id == pc["id"]).values(correcao_pendente=True))
        conn.execute(solicitacao_correcao.insert().values(
            pre_cadastro_id=pc["id"], justificativa=justificativa,
            status="ABERTA", solicitado_em=utcnow(), ip_address=ip,
        ))
        registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], evento="CORRECAO_SOLICITADA",
                         detalhes={"campo": "dados_cadastrais"}, ip=ip, ua=ua)
        integration.enfileirar(
            conn, pc["id"], "CORRECAO", "/integracao/pre-cadastro/correcao",
            {"codigo": pc["codigo"], "justificativa": justificativa},
            f"correcao:{pc['codigo']}:{pc['id']}",
        )
        encerrar_sessao(conn, g.sessao["id"], "CORRECAO_SOLICITADA")
    notifications.enviar_notificacao_correcao(pc["email_externo"], pc["nome"], justificativa)
    integration.disparar_envio_assincrono()
    resp = make_response(jsonify({
        "success": True,
        "message": "Solicitação registrada. O RH foi notificado e analisará seus dados.",
    }))
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


@bp.post("/api/v1/processo/enviar-otp")
@exigir_sessao
def enviar_otp():
    pc = g.pre_cadastro
    with get_engine().begin() as conn:
        if registrar_tentativa(conn, f"otp:{g.sessao['id']}", "OTP", 5, 900, 15):
            return _erro(429, "Muitas solicitações de código. Aguarde alguns minutos.")
    codigo = gerar_codigo_otp()
    with get_engine().begin() as conn:
        conn.execute(update(otp_acesso).where(
            otp_acesso.c.pre_cadastro_id == pc["id"], otp_acesso.c.consumido_em.is_(None)
        ).values(consumido_em=utcnow()))
        conn.execute(otp_acesso.insert().values(
            pre_cadastro_id=pc["id"],
            codigo_hash=hash_sensivel(codigo, "otp"),
            expira_em=utcnow() + timedelta(minutes=config.Config.OTP_TTL_MINUTES),
            criado_em=utcnow(),
        ))
        registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], evento="OTP_SOLICITADO",
                         ip=client_ip(), ua=user_agent())
    notifications.enviar_otp(pc["email_externo"], codigo)
    return jsonify({"success": True, "message": "Código enviado ao e-mail externo cadastrado."})


@bp.post("/api/v1/processo/verificar-otp")
@exigir_sessao
def verificar_otp():
    body = request.get_json(silent=True) or {}
    codigo = str(body.get("codigo") or "").strip()
    if not codigo.isdigit() or len(codigo) != config.Config.OTP_LENGTH:
        return _erro(400, "Informe o código de 6 dígitos recebido por e-mail.")
    if g.sessao.get("fator_extra_verificado_em"):
        return jsonify({"success": True, "message": "Identidade já confirmada."})
    with get_engine().begin() as conn:
        row = conn.execute(
            select(otp_acesso).where(
                otp_acesso.c.pre_cadastro_id == g.pre_cadastro["id"],
                otp_acesso.c.consumido_em.is_(None),
            ).order_by(otp_acesso.c.id.desc())
        ).fetchone()
        if row is None or row.expira_em <= utcnow():
            return _erro(400, "Código inválido ou expirado. Solicite um novo código.")
        if row.tentativas >= config.Config.OTP_MAX_TENTATIVAS:
            conn.execute(update(otp_acesso).where(otp_acesso.c.id == row.id).values(consumido_em=utcnow()))
            return _erro(429, "Limite de tentativas excedido. Solicite um novo código.")
        if not igual_seguro(hash_sensivel(codigo, "otp"), row.codigo_hash):
            conn.execute(update(otp_acesso).where(otp_acesso.c.id == row.id).values(tentativas=row.tentativas + 1))
            registrar_evento(conn, pre_cadastro_id=g.pre_cadastro["id"], ator_tipo="USUARIO",
                             ator_identificador=g.pre_cadastro["codigo"], evento="OTP_INVALIDO",
                             resultado="FALHA", ip=client_ip(), ua=user_agent())
            return _erro(400, "Código inválido ou expirado. Solicite um novo código.")
        agora = utcnow()
        conn.execute(update(otp_acesso).where(otp_acesso.c.id == row.id).values(consumido_em=agora))
        conn.execute(update(tabela_sessao)
                     .where(tabela_sessao.c.id == g.sessao["id"])
                     .values(fator_extra_verificado_em=agora))
        registrar_evento(conn, pre_cadastro_id=g.pre_cadastro["id"], ator_tipo="USUARIO",
                         ator_identificador=g.pre_cadastro["codigo"], evento="FATOR_EXTRA_VERIFICADO",
                         ip=client_ip(), ua=user_agent())
    return jsonify({"success": True, "message": "Identidade confirmada."})


@bp.post("/api/v1/processo/aceitar-documento")
@exigir_sessao
def aceitar_documento():
    body = request.get_json(silent=True) or {}
    codigo_modelo = str(body.get("codigo_modelo") or "").strip()
    if body.get("aceite") is not True:
        return _erro(400, "Confirme a leitura integral do documento antes de registrar o aceite.")
    pc = g.pre_cadastro
    if pc["status"] != AGUARDANDO_ASSINATURA or pc["correcao_pendente"]:
        return _erro(409, "Etapa indisponível. Confirme seus dados e resolva pendências primeiro.", "ESTADO_INVALIDO")
    if not g.sessao.get("fator_extra_verificado_em"):
        return _erro(403, "Confirme o código de segurança enviado ao seu e-mail antes de prosseguir.", "OTP_PENDENTE")
    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        modelo = conn.execute(select(documento_modelo).where(
            documento_modelo.c.codigo == codigo_modelo,
            documento_modelo.c.ativo == True,
        )).fetchone()
        if modelo is None:
            return _erro(404, "Documento não encontrado.")
        modelo = dict(modelo._mapping)
        registro = documents.obter_ou_criar_assinatura(conn, pc["id"], modelo)
        documents.registrar_aceite(conn, registro["id"], ip, ua)
        registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], evento="ACEITE_REGISTRADO_NAO_E_ASSINATURA",
                         detalhes={"codigo_modelo": codigo_modelo, "versao": modelo["versao"],
                                   "sha256_conteudo": modelo["sha256_conteudo"]},
                         ip=ip, ua=ua)
    return jsonify({"success": True, "message": "Leitura e aceite registrados. Este registro não substitui a assinatura eletrônica."})


@bp.post("/api/v1/processo/assinar-documento")
@exigir_sessao
def assinar_documento():
    body = request.get_json(silent=True) or {}
    codigo_modelo = str(body.get("codigo_modelo") or "").strip()
    pc = g.pre_cadastro
    if pc["status"] != AGUARDANDO_ASSINATURA or pc["correcao_pendente"]:
        return _erro(409, "Não é possível assinar nesta etapa do processo.", "ESTADO_INVALIDO")
    if not g.sessao.get("fator_extra_verificado_em"):
        return _erro(403, "Confirme o código de segurança enviado ao seu e-mail.", "OTP_PENDENTE")

    provedor = signature.obter_provedor()
    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        modelo = conn.execute(select(documento_modelo).where(
            documento_modelo.c.codigo == codigo_modelo,
            documento_modelo.c.ativo == True,
        )).fetchone()
        if modelo is None:
            return _erro(404, "Documento não encontrado.")
        modelo = dict(modelo._mapping)
        registro = documents.obter_ou_criar_assinatura(conn, pc["id"], modelo)
        if registro["assinatura_status"] == "CONCLUIDA":
            return jsonify({"success": True, "message": "Documento já assinado.", "ja_assinado": True})
        if not registro["aceite_registrado_em"]:
            return _erro(409, "Registre a leitura e o aceite do documento antes da assinatura.", "ACEITE_PENDENTE")
        try:
            signature.validar_modalidade_documento(modelo, provedor)
            ctx = signature.SignatureContext(
                pre_cadastro=pc, modelo=modelo, registro=registro, sessao=g.sessao,
                ip=ip, ua=ua, aceite_em_iso=registro["aceite_registrado_em"].isoformat() + "Z",
            )
            resultado = provedor.assinar(ctx)
        except signature.SignatureError as exc:
            registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="SISTEMA",
                             ator_identificador=provedor.codigo, evento="ASSINATURA_INDISPONIVEL",
                             resultado="BLOQUEIO", detalhes={"codigo_modelo": codigo_modelo},
                             ip=ip, ua=ua)
            return _erro(503, str(exc), "PROVEDOR_ASSINATURA")

        conn.execute(
            update(documents.documento_assinado)
            .where(documents.documento_assinado.c.id == registro["id"])
            .values(
                assinatura_status="CONCLUIDA",
                assinatura_modalidade=resultado.modalidade,
                assinatura_provedor=resultado.provedor,
                assinatura_receipt=json.dumps(resultado.receipt, ensure_ascii=False, sort_keys=True),
                assinada_em=utcnow(),
                sha256_documento=resultado.sha256_documento,
                gcs_path=resultado.gcs_path,
            )
        )
        registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], evento="DOCUMENTO_ASSINADO",
                         detalhes={"codigo_modelo": codigo_modelo, "versao": modelo["versao"],
                                   "modalidade": resultado.modalidade,
                                   "sha256_documento": resultado.sha256_documento},
                         ip=ip, ua=ua)

        pendentes = conn.execute(
            select(documents.documento_assinado).where(
                documents.documento_assinado.c.pre_cadastro_id == pc["id"],
                documents.documento_assinado.c.assinatura_status != "CONCLUIDA",
            )
        ).fetchall()
        todos_modelos = documents.listar_modelos_ativos(conn)
        obrigatorios = {m["id"] for m in todos_modelos if m["obrigatorio"]}
        assinados = {r.documento_modelo_id for r in conn.execute(
            select(documents.documento_assinado).where(
                documents.documento_assinado.c.pre_cadastro_id == pc["id"],
                documents.documento_assinado.c.assinatura_status == "CONCLUIDA",
            )
        ).fetchall()}
        concluido_tudo = obrigatorios.issubset(assinados) and not pendentes

        if concluido_tudo and pc["status"] != ASSINATURA_CONCLUIDA:
            mudar_status(conn, pc["id"], ASSINATURA_CONCLUIDA, ator_tipo="USUARIO",
                         ator_identificador=pc["codigo"], ip=ip, ua=ua)
            documentos_rows = conn.execute(
                select(documents.documento_assinado).where(
                    documents.documento_assinado.c.pre_cadastro_id == pc["id"],
                    documents.documento_assinado.c.assinatura_status == "CONCLUIDA",
                )
            ).fetchall()
            audit_rows = conn.execute(
                select(evento_auditoria).where(evento_auditoria.c.pre_cadastro_id == pc["id"])
                .order_by(evento_auditoria.c.id)
            ).fetchall()
            payload = {
                "codigo": pc["codigo"],
                "nome": pc["nome"],
                "cpf": pc["cpf"],
                "setor_sigla": pc["setor_sigla"],
                "setor_nome": pc["setor_nome"],
                "email_externo": pc["email_externo"],
                "status": DOCUMENTOS_ENCAMINHADOS,
                "concluido_em": utcnow().isoformat() + "Z",
                "documentos": [{
                    "codigo_modelo": d.codigo_modelo,
                    "titulo": d.titulo,
                    "versao": d.versao,
                    "modalidade": d.assinatura_modalidade,
                    "sha256_documento": d.sha256_documento,
                    "gcs_path": d.gcs_path,
                    "uuid_verificacao": d.uuid_verificacao,
                    "assinada_em": d.assinada_em.isoformat() + "Z",
                    "receipt": json.loads(d.assinatura_receipt or "{}"),
                } for d in documentos_rows],
                "auditoria": [{
                    "evento": a.evento, "resultado": a.resultado,
                    "created_at": a.created_at.isoformat() + "Z",
                } for a in audit_rows],
            }
            integration.enfileirar(
                conn, pc["id"], "CONCLUSAO", "/integracao/pre-cadastro/conclusao",
                payload, f"conclusao:{pc['codigo']}",
            )

    resumo = integration.enviar_pendentes(limite=10)
    with get_engine().begin() as conn:
        if concluido_tudo:
            enviado = conn.execute(
                select(integracao_outbox.c.status).where(
                    integracao_outbox.c.idempotency_key == f"conclusao:{pc['codigo']}"
                )
            ).fetchone()
            if enviado and enviado.status == "ENVIADO":
                mudar_status(conn, pc["id"], DOCUMENTOS_ENCAMINHADOS,
                             ator_tipo="SISTEMA", ator_identificador="outbox",
                             ip=ip, ua=ua)
    return jsonify({
        "success": True,
        "processo_concluido": concluido_tudo,
        "documentos_encaminhados": concluido_tudo and resumo["erros"] == 0,
        "message": (
            "Processo concluído! Seus documentos foram encaminhados ao Gestão de Lotação."
            if concluido_tudo and resumo["erros"] == 0 else
            "Documento assinado. Aguardando conclusão das demais etapas ou reprocessamento do envio."
        ),
    })


@bp.get("/api/v1/processo/documento/<codigo_modelo>")
@exigir_sessao
def baixar_documento(codigo_modelo: str):
    with get_engine().connect() as conn:
        row = conn.execute(
            select(documents.documento_assinado).where(
                documents.documento_assinado.c.pre_cadastro_id == g.pre_cadastro["id"],
                documents.documento_assinado.c.codigo_modelo == codigo_modelo,
                documents.documento_assinado.c.assinatura_status == "CONCLUIDA",
            )
        ).fetchone()
    if row is None or not row.gcs_path:
        return _erro(404, "Documento assinado ainda não disponível.")
    pdf = documents.ler_pdf(row.gcs_path)
    if pdf is None:
        return _erro(404, "Arquivo do documento não encontrado.")
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{codigo_modelo}.pdf"',
                             "X-Content-Type-Options": "nosniff"})


@bp.post("/api/v1/processo/encerrar")
@exigir_sessao
def encerrar():
    with get_engine().begin() as conn:
        encerrar_sessao(conn, g.sessao["id"])
    resp = make_response(jsonify({"success": True}))
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


@bp.get("/verificar/<uuid>")
def verificar_autenticidade(uuid: str):
    """Verificação pública: somente metadados de integridade, sem dados pessoais."""
    with get_engine().begin() as conn:
        registrar_tentativa(conn, client_ip(), "VERIFICAR", 120, 300, 10)
        row = conn.execute(
            select(documento_assinado).where(
                documento_assinado.c.uuid_verificacao == uuid
            )
        ).fetchone()
    if row is None:
        return _erro(404, "Registro de assinatura não encontrado.")
    pdf = documents.ler_pdf(row.gcs_path) if row.gcs_path else None
    integridade = bool(pdf and documents.sha256_bytes(pdf) == row.sha256_documento)
    return jsonify({
        "success": True,
        "titulo": row.titulo,
        "versao": row.versao,
        "uuid_verificacao": row.uuid_verificacao,
        "status": row.assinatura_status,
        "modalidade": row.assinatura_modalidade,
        "assinada_em": row.assinada_em.isoformat() + "Z" if row.assinada_em else None,
        "sha256_documento": row.sha256_documento,
        "integridade_confirmada": integridade,
    })
