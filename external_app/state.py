"""Máquina de status do processo de pré-cadastro (12 estados)."""
from sqlalchemy import update

from .db import pre_cadastro, registrar_evento, utcnow

PRE_CADASTRO_REALIZADO = "PRE_CADASTRO_REALIZADO"
CONVITE_ENVIADO = "CONVITE_ENVIADO"
AGUARDANDO_PRIMEIRO_ACESSO = "AGUARDANDO_PRIMEIRO_ACESSO"
ACESSO_REALIZADO = "ACESSO_REALIZADO"
AGUARDANDO_CONFERENCIA = "AGUARDANDO_CONFERENCIA"
CORRECAO_SOLICITADA = "CORRECAO_SOLICITADA"
AGUARDANDO_ASSINATURA = "AGUARDANDO_ASSINATURA"
ASSINATURA_CONCLUIDA = "ASSINATURA_CONCLUIDA"
DOCUMENTOS_ENCAMINHADOS = "DOCUMENTOS_ENCAMINHADOS"
AGUARDANDO_ADMINISTRACAO = "AGUARDANDO_ADMINISTRACAO"
CADASTRO_INSTITUCIONAL_CONCLUIDO = "CADASTRO_INSTITUCIONAL_CONCLUIDO"
PROCESSO_FINALIZADO = "PROCESSO_FINALIZADO"

TODOS = (
    PRE_CADASTRO_REALIZADO, CONVITE_ENVIADO, AGUARDANDO_PRIMEIRO_ACESSO,
    ACESSO_REALIZADO, AGUARDANDO_CONFERENCIA, CORRECAO_SOLICITADA,
    AGUARDANDO_ASSINATURA, ASSINATURA_CONCLUIDA, DOCUMENTOS_ENCAMINHADOS,
    AGUARDANDO_ADMINISTRACAO, CADASTRO_INSTITUCIONAL_CONCLUIDO,
    PROCESSO_FINALIZADO,
)

# Transições permitidas (estados geridos pelo externo + espelho dos estados do principal)
TRANSICOES = {
    PRE_CADASTRO_REALIZADO: {CONVITE_ENVIADO},
    CONVITE_ENVIADO: {AGUARDANDO_PRIMEIRO_ACESSO, CORRECAO_SOLICITADA, PRE_CADASTRO_REALIZADO},
    AGUARDANDO_PRIMEIRO_ACESSO: {ACESSO_REALIZADO, CORRECAO_SOLICITADA, CONVITE_ENVIADO},
    ACESSO_REALIZADO: {AGUARDANDO_CONFERENCIA, CORRECAO_SOLICITADA},
    AGUARDANDO_CONFERENCIA: {AGUARDANDO_ASSINATURA, CORRECAO_SOLICITADA},
    CORRECAO_SOLICITADA: {PRE_CADASTRO_REALIZADO, CONVITE_ENVIADO},
    AGUARDANDO_ASSINATURA: {ASSINATURA_CONCLUIDA, CORRECAO_SOLICITADA},
    ASSINATURA_CONCLUIDA: {DOCUMENTOS_ENCAMINHADOS, CORRECAO_SOLICITADA},
    DOCUMENTOS_ENCAMINHADOS: {AGUARDANDO_ADMINISTRACAO, CORRECAO_SOLICITADA},
    AGUARDANDO_ADMINISTRACAO: {CADASTRO_INSTITUCIONAL_CONCLUIDO},
    CADASTRO_INSTITUCIONAL_CONCLUIDO: {PROCESSO_FINALIZADO},
    PROCESSO_FINALIZADO: set(),
}


class TransicaoInvalida(Exception):
    pass


def transicao_valida(atual: str, novo: str) -> bool:
    return novo in TRANSICOES.get(atual, set())


def mudar_status(conn, pre_cadastro_id: int, novo_status: str, *,
                 ator_tipo="SISTEMA", ator_identificador="externo",
                 ip=None, ua=None, detalhes=None, forcar=False) -> None:
    """Aplica transição validada e registra auditoria. `forcar` para reemissão/correção."""
    row = conn.execute(
        pre_cadastro.select().where(pre_cadastro.c.id == pre_cadastro_id)
    ).fetchone()
    if row is None:
        raise TransicaoInvalida("Pré-cadastro inexistente")
    atual = row.status
    if atual == novo_status:
        return
    if not forcar and not transicao_valida(atual, novo_status):
        registrar_evento(conn, pre_cadastro_id=pre_cadastro_id, ator_tipo=ator_tipo,
                         ator_identificador=ator_identificador, evento="TRANSICAO_INVALIDA",
                         resultado="BLOQUEIO", detalhes={"de": atual, "para": novo_status},
                         ip=ip, ua=ua)
        raise TransicaoInvalida(f"Transição não permitida: {atual} -> {novo_status}")
    valores = {"status": novo_status, "updated_at": utcnow()}
    if novo_status in (ASSINATURA_CONCLUIDA, DOCUMENTOS_ENCAMINHADOS, PROCESSO_FINALIZADO):
        valores["concluido_em"] = utcnow()
    conn.execute(
        update(pre_cadastro).where(pre_cadastro.c.id == pre_cadastro_id).values(**valores)
    )
    registrar_evento(conn, pre_cadastro_id=pre_cadastro_id, ator_tipo=ator_tipo,
                     ator_identificador=ator_identificador, evento=f"STATUS_{novo_status}",
                     resultado="SUCESSO", detalhes=detalhes or {"de": atual, "para": novo_status},
                     ip=ip, ua=ua)
