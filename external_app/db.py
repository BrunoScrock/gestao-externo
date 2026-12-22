"""Acesso ao banco do sistema externo (MySQL 8 / Cloud SQL em produção; SQLite em testes).

Todas as consultas usam parâmetros vinculados via SQLAlchemy Core/text — nunca
concatenação de entrada do usuário em SQL.
"""
from datetime import datetime, timezone
from functools import lru_cache

import sqlalchemy
from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Index, Integer,
    MetaData, String, Table, Text, UniqueConstraint, create_engine, text,
)
from sqlalchemy.engine import URL

from . import config


def utcnow() -> datetime:
    """Naive UTC datetime compatível com MySQL DATETIME e SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt) -> str:
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


metadata = MetaData()

# SQLite exige INTEGER PRIMARY KEY para autoincremento; MySQL usa BIGINT.
ID = BigInteger().with_variant(Integer, "sqlite")

pre_cadastro = Table(
    "pre_cadastro", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("codigo", String(36), nullable=False, unique=True, index=True),
    Column("nome", String(255), nullable=False),
    Column("cpf", String(11), nullable=False, index=True),
    Column("setor_sigla", String(50), nullable=False),
    Column("setor_nome", String(255)),
    Column("email_externo", String(255), nullable=False, index=True),
    Column("criado_por", String(255), nullable=False),
    Column("status", String(40), nullable=False, index=True),
    Column("correcao_pendente", Boolean, nullable=False, default=False),
    Column("confirmado_em", DateTime),
    Column("concluido_em", DateTime),
    Column("created_at", DateTime, nullable=False, default=utcnow),
    Column("updated_at", DateTime, nullable=False, default=utcnow, onupdate=utcnow),
)

token_acesso = Table(
    "token_acesso", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("finalidade", String(30), nullable=False, default="PRIMEIRO_ACESSO"),
    Column("criado_em", DateTime, nullable=False, default=utcnow),
    Column("expira_em", DateTime, nullable=False),
    Column("consumido_em", DateTime),
    Column("invalidado_em", DateTime),
    Column("motivo_invalidacao", String(80)),
    Column("ip_criacao", String(64)),
    Index("idx_token_pre_cadastro", "pre_cadastro_id"),
)

sessao = Table(
    "sessao", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("token_id", BigInteger, ForeignKey("token_acesso.id", ondelete="SET NULL")),
    Column("sessao_hash", String(64), nullable=False, unique=True),
    Column("csrf_token", String(64), nullable=False),
    Column("ip_hash", String(64), nullable=False),
    Column("user_agent_hash", String(64), nullable=False),
    Column("criada_em", DateTime, nullable=False, default=utcnow),
    Column("ultima_atividade_em", DateTime, nullable=False, default=utcnow),
    Column("expira_em", DateTime, nullable=False),
    Column("expira_absoluta_em", DateTime, nullable=False),
    Column("fator_extra_verificado_em", DateTime),
    Column("encerrada_em", DateTime),
    Column("motivo_encerramento", String(80)),
    Index("idx_sessao_pre_cadastro", "pre_cadastro_id"),
)

otp_acesso = Table(
    "otp_acesso", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("codigo_hash", String(64), nullable=False),
    Column("expira_em", DateTime, nullable=False),
    Column("tentativas", Integer, nullable=False, default=0),
    Column("consumido_em", DateTime),
    Column("criado_em", DateTime, nullable=False, default=utcnow),
    Index("idx_otp_pre_cadastro", "pre_cadastro_id"),
)

solicitacao_correcao = Table(
    "solicitacao_correcao", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("justificativa", Text, nullable=False),
    Column("status", String(30), nullable=False, default="ABERTA"),
    Column("solicitado_em", DateTime, nullable=False, default=utcnow),
    Column("resolvida_em", DateTime),
    Column("resolvido_por", String(255)),
    Column("resposta", Text),
    Column("ip_address", String(64)),
    Index("idx_correcao_pre_cadastro", "pre_cadastro_id"),
)

documento_modelo = Table(
    "documento_modelo", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("codigo", String(60), nullable=False, unique=True),
    Column("titulo", String(255), nullable=False),
    Column("versao", String(20), nullable=False),
    Column("conteudo_html", Text, nullable=False),
    Column("sha256_conteudo", String(64), nullable=False),
    Column("modalidade_exigida", String(40), nullable=False, default="A_DEFINIR"),
    Column("obrigatorio", Boolean, nullable=False, default=True),
    Column("ativo", Boolean, nullable=False, default=True),
    Column("criado_em", DateTime, nullable=False, default=utcnow),
)

documento_assinado = Table(
    "documento_assinado", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("documento_modelo_id", BigInteger, ForeignKey("documento_modelo.id"), nullable=False),
    Column("codigo_modelo", String(60), nullable=False),
    Column("titulo", String(255), nullable=False),
    Column("versao", String(20), nullable=False),
    Column("sha256_conteudo", String(64), nullable=False),
    Column("sha256_documento", String(64)),
    Column("gcs_path", String(500)),
    Column("uuid_verificacao", String(36), unique=True),
    Column("aceite_registrado_em", DateTime),
    Column("aceite_ip", String(64)),
    Column("aceite_user_agent", String(500)),
    Column("assinatura_status", String(30), nullable=False, default="PENDENTE"),
    Column("assinatura_modalidade", String(60)),
    Column("assinatura_provedor", String(60)),
    Column("assinatura_receipt", Text),
    Column("assinada_em", DateTime),
    Column("created_at", DateTime, nullable=False, default=utcnow),
    UniqueConstraint("pre_cadastro_id", "documento_modelo_id", name="uk_doc_pre_cadastro_modelo"),
)

evento_auditoria = Table(
    "evento_auditoria", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="SET NULL")),
    Column("ator_tipo", String(30), nullable=False),
    Column("ator_identificador", String(255)),
    Column("evento", String(80), nullable=False),
    Column("resultado", String(20), nullable=False, default="SUCESSO"),
    Column("detalhes", Text),
    Column("ip_address", String(64)),
    Column("user_agent", String(500)),
    Column("created_at", DateTime, nullable=False, default=utcnow),
    Index("idx_audit_pre_cadastro", "pre_cadastro_id"),
    Index("idx_audit_data", "created_at"),
)

controle_tentativas = Table(
    "controle_tentativas", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("chave_hash", String(64), nullable=False, unique=True),
    Column("tipo", String(30), nullable=False),
    Column("quantidade", Integer, nullable=False, default=0),
    Column("primeira_em", DateTime, nullable=False, default=utcnow),
    Column("ultima_em", DateTime, nullable=False, default=utcnow),
    Column("bloqueado_ate", DateTime),
)

s2s_nonce = Table(
    "s2s_nonce", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("nonce", String(64), nullable=False, unique=True),
    Column("criado_em", DateTime, nullable=False, default=utcnow),
    Index("idx_nonce_data", "criado_em"),
)

integracao_outbox = Table(
    "integracao_outbox", metadata,
    Column("id", ID, primary_key=True, autoincrement=True),
    Column("pre_cadastro_id", BigInteger, ForeignKey("pre_cadastro.id", ondelete="CASCADE"), nullable=False),
    Column("tipo_evento", String(50), nullable=False),
    Column("idempotency_key", String(80), nullable=False, unique=True),
    Column("endpoint", String(200), nullable=False),
    Column("payload", Text, nullable=False),
    Column("status", String(20), nullable=False, default="PENDENTE"),
    Column("tentativas", Integer, nullable=False, default=0),
    Column("ultimo_erro", String(500)),
    Column("criado_em", DateTime, nullable=False, default=utcnow),
    Column("enviado_em", DateTime),
    Index("idx_outbox_status", "status"),
)


@lru_cache(maxsize=1)
def get_engine():
    if config.Config.DATABASE_URL:
        return create_engine(
            config.Config.DATABASE_URL,
            pool_pre_ping=True,
            pool_recycle=1800,
            future=True,
        )
    url = URL.create(
        drivername="mysql+pymysql",
        username=config.Config.DB_USER,
        password=config.Config.DB_PASS,
        database=config.Config.DB_NAME,
        query={"unix_socket": f"/cloudsql/{config.Config.DB_CONNECTION_NAME}", "charset": "utf8mb4"},
    )
    return create_engine(url, pool_size=5, max_overflow=10, pool_timeout=30,
                         pool_recycle=1800, pool_pre_ping=True, future=True)


def create_all(engine=None):
    """Usado em testes e bootstrap de desenvolvimento; em produção aplicar schema.sql."""
    metadata.create_all(engine or get_engine())


def registrar_evento(conn, *, pre_cadastro_id=None, ator_tipo, ator_identificador=None,
                     evento, resultado="SUCESSO", detalhes=None, ip=None, ua=None):
    """Registra auditoria sem CPF, token, senha ou OTP nos detalhes."""
    import json
    conn.execute(evento_auditoria.insert().values(
        pre_cadastro_id=pre_cadastro_id,
        ator_tipo=ator_tipo,
        ator_identificador=ator_identificador,
        evento=evento,
        resultado=resultado,
        detalhes=json.dumps(detalhes or {}, ensure_ascii=False, sort_keys=True),
        ip_address=(ip or "")[:64] or None,
        user_agent=(ua or "")[:499] or None,
        created_at=utcnow(),
    ))


def row_to_dict(row):
    if row is None:
        return None
    return dict(row._mapping)
