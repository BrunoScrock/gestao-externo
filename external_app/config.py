"""Configuração do serviço externo via variáveis de ambiente (12-factor)."""
import os
from datetime import timezone


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Config:
    APP_ENV = os.environ.get("APP_ENV", "desenvolvimento")
    APP_NAME = "DATAPGE · Primeiro Acesso e Assinatura"
    INSTITUICAO = "Procuradoria-Geral do Estado do Paraná"
    SECRET_KEY = os.environ.get("SECRET_KEY", "")
    TOKEN_PEPPER = os.environ.get("TOKEN_PEPPER", "")

    # Banco: Cloud SQL via Unix socket em produção; DATABASE_URL para testes/desenvolvimento
    DB_USER = os.environ.get("DB_USER", "")
    DB_PASS = os.environ.get("DB_PASS", "")
    DB_NAME = os.environ.get("DB_NAME", "gestao_externo")
    DB_CONNECTION_NAME = os.environ.get("DB_CONNECTION_NAME", "")
    DATABASE_URL = os.environ.get("DATABASE_URL", "")

    # URLs e CORS
    EXTERNAL_URL = os.environ.get("EXTERNAL_URL", "http://localhost:8081").rstrip("/")
    MAIN_API_URL = os.environ.get("MAIN_API_URL", "http://localhost:8080").rstrip("/")
    ALLOWED_ORIGINS = [
        o.strip() for o in os.environ.get("ALLOWED_ORIGINS", EXTERNAL_URL).split(",") if o.strip()
    ]

    # Segurança do token de primeiro acesso
    TOKEN_TTL_MINUTES = _int("TOKEN_TTL_MINUTES", 1440)
    TOKEN_MAX_TENTATIVAS = _int("TOKEN_MAX_TENTATIVAS", 5)
    TOKEN_IP_MAX_TENTATIVAS = _int("TOKEN_IP_MAX_TENTATIVAS", 10)
    TOKEN_LOCKOUT_MINUTES = _int("TOKEN_LOCKOUT_MINUTES", 30)
    RATE_TOKEN_MINUTE = os.environ.get("RATE_TOKEN_MINUTE", "10 per minute")
    RATE_IP_MINUTE = os.environ.get("RATE_IP_MINUTE", "60 per minute")

    # Sessão
    SESSION_INATIVIDADE_MINUTES = _int("SESSION_INATIVIDADE_MINUTES", 30)
    SESSION_ABSOLUTA_MINUTES = _int("SESSION_ABSOLUTA_MINUTES", 120)
    SESSION_BIND_IP = _bool("SESSION_BIND_IP", True)
    COOKIE_SECURE = _bool("COOKIE_SECURE", APP_ENV == "producao")

    # OTP / fator extra
    OTP_TTL_MINUTES = _int("OTP_TTL_MINUTES", 10)
    OTP_MAX_TENTATIVAS = _int("OTP_MAX_TENTATIVAS", 5)
    OTP_LENGTH = 6

    # S2S
    S2S_ALLOWED_CALLERS = [
        c.strip() for c in os.environ.get("S2S_ALLOWED_CALLERS", "").split(",") if c.strip()
    ]
    S2S_ALLOWED_AUDIENCES = [
        a.strip() for a in os.environ.get("S2S_ALLOWED_AUDIENCES", EXTERNAL_URL).split(",") if a.strip()
    ]
    S2S_CLOCK_SKEW_SECONDS = _int("S2S_CLOCK_SKEW_SECONDS", 300)
    S2S_DEV_MODE = _bool("S2S_DEV_MODE", False)
    S2S_DEV_SECRET = os.environ.get("S2S_DEV_SECRET", "")
    S2S_SERVICE_ACCOUNT_EMAIL = os.environ.get("S2S_SERVICE_ACCOUNT_EMAIL", "")

    # Assinatura (adaptador configurável)
    SIGNATURE_PROVIDER = os.environ.get("SIGNATURE_PROVIDER", "A_DEFINIR").upper()
    SIGNATURE_ALLOW_INTERNAL = _bool("SIGNATURE_ALLOW_INTERNAL", False)
    PGE_SIGNATURE_API_URL = os.environ.get("PGE_SIGNATURE_API_URL", "")
    PGE_SIGNATURE_API_TOKEN = os.environ.get("PGE_SIGNATURE_API_TOKEN", "")
    PGE_VERIFICATION_URL = os.environ.get("PGE_VERIFICATION_URL", "")

    # E-mail / armazenamento
    GMAIL_TOKEN_JSON = os.environ.get("GMAIL_TOKEN_JSON", "")
    EMAIL_SENDER = os.environ.get("EMAIL_SENDER", "naoresponda.gestaolotacao@pge.pr.gov.br")
    GCS_BUCKET = os.environ.get("GCS_BUCKET", "")
    STORAGE_DIR = os.environ.get("STORAGE_DIR", "./storage")

    # Caixa local de desenvolvimento (NUNCA habilitar em produção):
    # grava convites/OTP em arquivo local para testar sem Gmail API / service accounts.
    DEV_MAILBOX = _bool("DEV_MAILBOX", APP_ENV != "producao")
    DEV_MAILBOX_FILE = os.environ.get("DEV_MAILBOX_FILE", "./dev_mailbox.jsonl")

    # LGPD
    RETENCAO_DIAS = _int("RETENCAO_DIAS", 1825)

    # Timezone de exibição (BRT) para registros e PDFs
    DISPLAY_TZ = timezone.utc


def validate_production_config(cfg: Config) -> None:
    """Falha fechada: impede subir produção sem segredos mínimos e sem provedor definido."""
    if cfg.APP_ENV.lower() != "producao":
        return
    erros = []
    if not cfg.SECRET_KEY:
        erros.append("SECRET_KEY")
    if not cfg.TOKEN_PEPPER:
        erros.append("TOKEN_PEPPER")
    if not cfg.DB_NAME:
        erros.append("DB_NAME")
    if cfg.S2S_DEV_MODE:
        erros.append("S2S_DEV_MODE deve ser false em producao")
    if cfg.SIGNATURE_PROVIDER == "ACEITE_QUALIFICADO" and not cfg.SIGNATURE_ALLOW_INTERNAL:
        erros.append("SIGNATURE_ALLOW_INTERNAL=true exige aprovacao juridica formal da PGE")
    if cfg.SIGNATURE_PROVIDER == "PGE_GATEWAY" and not cfg.PGE_SIGNATURE_API_URL:
        erros.append("PGE_SIGNATURE_API_URL")
    if erros:
        raise RuntimeError("Configuracao obrigatoria ausente em producao: " + ", ".join(erros))
