"""Endpoints S2S consumidos pelo Gestão de Lotação (autenticação OIDC/HMAC + anti-replay)."""
import logging
from datetime import timedelta

from flask import Blueprint, jsonify, request
from sqlalchemy import select, update

from .. import config, integration, notifications, state
from ..db import (
    get_engine, pre_cadastro, registrar_evento, solicitacao_correcao,
    sessao as tabela_sessao, token_acesso, utcnow,
)
from ..security import (
    client_ip, exigir_s2s, gerar_token_acesso, hash_sensivel,
    normalizar_cpf, user_agent, validar_email_externo, validar_nome,
    validar_setor_sigla,
)
from ..state import (
    AGUARDANDO_PRIMEIRO_ACESSO, CONVITE_ENVIADO, PRE_CADASTRO_REALIZADO,
    PROCESSO_FINALIZADO, CADASTRO_INSTITUCIONAL_CONCLUIDO, AGUARDANDO_ADMINISTRACAO,
    TransicaoInvalida, mudar_status,
)

logger = logging.getLogger(__name__)
bp = Blueprint("integration", __name__, url_prefix="/api/v1/integracao")

STATUS_PRINCIPAL = {AGUARDANDO_ADMINISTRACAO, CADASTRO_INSTITUCIONAL_CONCLUIDO, PROCESSO_FINALIZADO}


def _erro(status: int, mensagem: str, codigo: str = None):
    body = {"success": False, "message": mensagem}
    if codigo:
        body["code"] = codigo
    return jsonify(body), status


def _validar_dados(body: dict):
    nome, e1 = validar_nome(body.get("nome"))
    if e1:
        return None, e1
    cpf = normalizar_cpf(body.get("cpf"))
    from ..security import cpf_valido
    if not cpf_valido(cpf):
        return None, "CPF inválido."
    sigla, e2 = validar_setor_sigla(body.get("setor_sigla"))
    if e2:
        return None, e2
    email, e3 = validar_email_externo(body.get("email_externo"))
    if e3:
        return None, e3
    setor_nome = str(body.get("setor_nome") or "").strip()[:255] or None
    return {
        "nome": nome, "cpf": cpf, "setor_sigla": sigla,
        "setor_nome": setor_nome, "email_externo": email,
    }, None


def _invalidar_tokens_e_sessoes(conn, pre_cadastro_id: int, motivo: str):
    agora = utcnow()
    conn.execute(
        update(token_acesso)
        .where(token_acesso.c.pre_cadastro_id == pre_cadastro_id,
               token_acesso.c.invalidado_em.is_(None))
        .values(invalidado_em=agora, motivo_invalidacao=motivo)
    )
    conn.execute(
        update(tabela_sessao)
        .where(tabela_sessao.c.pre_cadastro_id == pre_cadastro_id,
               tabela_sessao.c.encerrada_em.is_(None))
        .values(encerrada_em=agora, motivo_encerramento=motivo)
    )


def _emitir_token(conn, pc: dict, ip: str, finalidade: str) -> tuple[str, object]:
    """Gera chave, persiste somente HMAC e retorna (raw_token, expira_em)."""
    raw = gerar_token_acesso()
    expira = utcnow() + timedelta(minutes=config.Config.TOKEN_TTL_MINUTES)
    conn.execute(token_acesso.insert().values(
        pre_cadastro_id=pc["id"],
        token_hash=hash_sensivel(raw, "token"),
        finalidade=finalidade,
        criado_em=utcnow(),
        expira_em=expira,
        ip_criacao=ip,
    ))
    return raw, expira


def _convite(conn, pc: dict, raw_token: str, expira, ip: str, ua: str) -> None:
    chave = hash_sensivel(raw_token, "convite")[:32]
    integration.enfileirar(
        conn, pc["id"], "CONVITE_ENVIADO", "/integracao/pre-cadastro/convite-enviado",
        {"codigo": pc["codigo"], "status": AGUARDANDO_PRIMEIRO_ACESSO,
         "expira_em": expira.isoformat() + "Z"},
        f"convite:{pc['codigo']}:{chave}",
    )
    registrar_evento(conn, pre_cadastro_id=pc["id"], ator_tipo="SISTEMA",
                     ator_identificador="gmail", evento="CONVITE_ENVIADO",
                     detalhes={"finalidade": "primeiro_acesso"}, ip=ip, ua=ua)


@bp.post("/pre-cadastro")
@exigir_s2s
def criar_pre_cadastro():
    body = request.get_json(silent=True) or {}
    codigo = str(body.get("codigo") or "").strip()
    criado_por = str(body.get("criado_por") or "").strip()[:255]
    if not codigo or len(codigo) > 36 or not criado_por:
        return _erro(400, "Código do pré-cadastro e identificador do RH são obrigatórios.")
    dados, erro = _validar_dados(body)
    if erro:
        return _erro(400, erro)

    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        existente = conn.execute(
            select(pre_cadastro).where(pre_cadastro.c.codigo == codigo)
        ).fetchone()
        if existente:
            if existente.cpf != dados["cpf"]:
                return _erro(409, "Código de pré-cadastro já utilizado para outro CPF.", "CONFLITO_CODIGO")
            return jsonify({"success": True, "codigo": codigo, "status": existente.status,
                            "ja_existia": True})

        duplicado = conn.execute(
            select(pre_cadastro).where(
                pre_cadastro.c.cpf == dados["cpf"],
                pre_cadastro.c.status.notin_([PROCESSO_FINALIZADO]),
            )
        ).fetchone()
        if duplicado:
            return _erro(409, "Já existe pré-cadastro em andamento para este CPF.", "CPF_DUPLICADO")

        pc = conn.execute(pre_cadastro.insert().values(
            codigo=codigo, **dados, criado_por=criado_por,
            status=PRE_CADASTRO_REALIZADO, correcao_pendente=False,
            created_at=utcnow(), updated_at=utcnow(),
        ))
        pc_id = pc.inserted_primary_key[0]
        pc_dict = dict(conn.execute(select(pre_cadastro).where(pre_cadastro.c.id == pc_id)).fetchone()._mapping)
        registrar_evento(conn, pre_cadastro_id=pc_id, ator_tipo="RH",
                         ator_identificador=criado_por, evento="PRE_CADASTRO_REALIZADO",
                         ip=ip, ua=ua)
        raw_token, expira = _emitir_token(conn, pc_dict, ip, "PRIMEIRO_ACESSO")
        mudar_status(conn, pc_id, CONVITE_ENVIADO, ator_tipo="SISTEMA",
                     ator_identificador="externo", ip=ip, ua=ua)
        mudar_status(conn, pc_id, AGUARDANDO_PRIMEIRO_ACESSO, ator_tipo="SISTEMA",
                     ator_identificador="externo", ip=ip, ua=ua)

    enviado = notifications.enviar_convite(dados["email_externo"], dados["nome"],
                                           raw_token, expira.isoformat() + "Z")
    if not enviado and config.Config.APP_ENV.lower() == "producao":
        with get_engine().begin() as conn:
            _invalidar_tokens_e_sessoes(conn, pc_id, "FALHA_ENVIO_CONVITE")
            conn.execute(update(pre_cadastro).where(pre_cadastro.c.id == pc_id)
                         .values(status=PRE_CADASTRO_REALIZADO, updated_at=utcnow()))
        return _erro(502, "Não foi possível enviar o convite. Solicite a reemissão ao RH.", "ENVIO_CONVITE_FALHOU")
    with get_engine().begin() as conn:
        _convite(conn, pc_dict, raw_token, expira, ip, ua)
    integration.disparar_envio_assincrono()
    return jsonify({
        "success": True, "codigo": codigo, "status": AGUARDANDO_PRIMEIRO_ACESSO,
        "expira_em": expira.isoformat() + "Z",
    }), 201


@bp.patch("/pre-cadastro/<codigo>")
@exigir_s2s
def corrigir_pre_cadastro(codigo: str):
    body = request.get_json(silent=True) or {}
    dados, erro = _validar_dados(body)
    if erro:
        return _erro(400, erro)
    resolvido_por = str(body.get("resolvido_por") or "RH").strip()[:255]
    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        pc = conn.execute(select(pre_cadastro).where(pre_cadastro.c.codigo == codigo)).fetchone()
        if pc is None:
            return _erro(404, "Pré-cadastro não encontrado.", "NAO_ENCONTRADO")
        pc_id = pc.id
        _invalidar_tokens_e_sessoes(conn, pc_id, "CORRECAO_DE_DADOS")
        conn.execute(update(pre_cadastro).where(pre_cadastro.c.id == pc_id).values(
            **dados, correcao_pendente=False, updated_at=utcnow()))
        conn.execute(update(solicitacao_correcao).where(
            solicitacao_correcao.c.pre_cadastro_id == pc_id,
            solicitacao_correcao.c.status == "ABERTA",
        ).values(status="RESOLVIDA", resolvida_em=utcnow(), resolvido_por=resolvido_por,
                 resposta=str(body.get("resposta") or "Dados corrigidos pelo RH")[:1000]))
        mudar_status(conn, pc_id, PRE_CADASTRO_REALIZADO, ator_tipo="RH",
                     ator_identificador=resolvido_por, ip=ip, ua=ua, forcar=True)
        pc_dict = dict(conn.execute(select(pre_cadastro).where(pre_cadastro.c.id == pc_id)).fetchone()._mapping)
        mudar_status(conn, pc_id, AGUARDANDO_PRIMEIRO_ACESSO, ator_tipo="RH",
                     ator_identificador=resolvido_por, ip=ip, ua=ua, forcar=True)
        raw_token, expira = _emitir_token(conn, pc_dict, ip, "REEMISSAO_APOS_CORRECAO")
        registrar_evento(conn, pre_cadastro_id=pc_id, ator_tipo="RH",
                         ator_identificador=resolvido_por, evento="CORRECAO_RESOLVIDA_E_TOKEN_REEMITIDO",
                         ip=ip, ua=ua)
    notifications.enviar_convite(dados["email_externo"], dados["nome"], raw_token,
                                 expira.isoformat() + "Z")
    with get_engine().begin() as conn:
        _convite(conn, pc_dict, raw_token, expira, ip, ua)
    integration.disparar_envio_assincrono()
    return jsonify({"success": True, "codigo": codigo, "status": AGUARDANDO_PRIMEIRO_ACESSO,
                    "expira_em": expira.isoformat() + "Z"})


@bp.post("/pre-cadastro/<codigo>/reemitir-token")
@exigir_s2s
def reemitir_token(codigo: str):
    body = request.get_json(silent=True) or {}
    autorizado_por = str(body.get("autorizado_por") or "RH").strip()[:255]
    ip, ua = client_ip(), user_agent()
    with get_engine().begin() as conn:
        pc = conn.execute(select(pre_cadastro).where(pre_cadastro.c.codigo == codigo)).fetchone()
        if pc is None:
            return _erro(404, "Pré-cadastro não encontrado.", "NAO_ENCONTRADO")
        if pc.status in (PROCESSO_FINALIZADO, CADASTRO_INSTITUCIONAL_CONCLUIDO,
                         AGUARDANDO_ADMINISTRACAO):
            return _erro(409, "Processo já encaminhado à administração; reemissão não permitida.", "ESTADO_INVALIDO")
        _invalidar_tokens_e_sessoes(conn, pc.id, "REEMISSAO_AUTORIZADA")
        pc_dict = dict(pc._mapping)
        mudar_status(conn, pc.id, AGUARDANDO_PRIMEIRO_ACESSO, ator_tipo="RH",
                     ator_identificador=autorizado_por, ip=ip, ua=ua, forcar=True)
        raw_token, expira = _emitir_token(conn, pc_dict, ip, "REEMISSAO")
        registrar_evento(conn, pre_cadastro_id=pc.id, ator_tipo="RH",
                         ator_identificador=autorizado_por, evento="TOKEN_REEMITIDO",
                         ip=ip, ua=ua)
    notifications.enviar_convite(pc_dict["email_externo"], pc_dict["nome"], raw_token,
                                 expira.isoformat() + "Z")
    with get_engine().begin() as conn:
        _convite(conn, pc_dict, raw_token, expira, ip, ua)
    integration.disparar_envio_assincrono()
    return jsonify({"success": True, "codigo": codigo, "status": AGUARDANDO_PRIMEIRO_ACESSO,
                    "expira_em": expira.isoformat() + "Z"})


@bp.post("/pre-cadastro/<codigo>/status")
@exigir_s2s
def atualizar_status_principal(codigo: str):
    body = request.get_json(silent=True) or {}
    novo = str(body.get("status") or "").strip()
    if novo not in STATUS_PRINCIPAL:
        return _erro(400, "Status não permitido via sincronização do principal.")
    with get_engine().begin() as conn:
        pc = conn.execute(select(pre_cadastro).where(pre_cadastro.c.codigo == codigo)).fetchone()
        if pc is None:
            return _erro(404, "Pré-cadastro não encontrado.")
        try:
            mudar_status(conn, pc.id, novo, ator_tipo="ADMINISTRADOR",
                         ator_identificador=str(body.get("ator") or "principal"),
                         ip=client_ip(), ua=user_agent(), forcar=True)
        except TransicaoInvalida as exc:
            return _erro(409, str(exc))
    return jsonify({"success": True, "codigo": codigo, "status": novo})


@bp.post("/reprocessar")
@exigir_s2s
def reprocessar_outbox():
    return jsonify({"success": True, **integration.enviar_pendentes(limite=50)})
