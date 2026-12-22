"""Primitivas criptográficas, validação de entrada, sessão e proteção S2S."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from datetime import timedelta
from functools import wraps

from flask import g, request
from sqlalchemy import delete, select, update

from . import config
from .db import controle_tentativas, registrar_evento, row_to_dict, sessao, s2s_nonce, utcnow

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
SETOR_RE = re.compile(r"^[A-Za-z0-9._/\- ]{1,50}$")
SETOR_INSTITUCIONAL_DOMAIN = "@pge.pr.gov.br"

MSG_TOKEN_GENERICA = "Link de acesso inválido ou expirado. Solicite um novo convite ao RH."


def _pepper() -> bytes:
    pepper = config.Config.TOKEN_PEPPER or config.Config.SECRET_KEY
    if not pepper:
        # Somente para testes locais; produção falha fechada em validate_production_config.
        if config.Config.APP_ENV.lower() == "producao":
            raise RuntimeError("TOKEN_PEPPER obrigatório em produção")
        pepper = "dev-only-pepper-nao-usar-em-producao"
    return pepper.encode("utf-8")


def hash_sensivel(valor: str, proposito: str) -> str:
    """HMAC-SHA256 com pepper e domínio de uso (token, sessão, OTP, IP)."""
    return hmac.new(_pepper(), f"{proposito}:{valor}".encode("utf-8"), hashlib.sha256).hexdigest()


def igual_seguro(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a or ""), str(b or ""))


def gerar_token_acesso() -> str:
    """Token aleatório criptograficamente seguro (256 bits de entropia)."""
    return secrets.token_urlsafe(32)


def gerar_id_sessao() -> str:
    return secrets.token_urlsafe(32)


def gerar_codigo_otp() -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(config.Config.OTP_LENGTH))


def gerar_uuid() -> str:
    return str(uuid.uuid4())


def normalizar_cpf(valor) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def formatar_cpf(cpf: str) -> str:
    c = normalizar_cpf(cpf)
    if len(c) != 11:
        return cpf or "-"
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}"


def cpf_valido(valor) -> bool:
    """Validação completa dos dígitos verificadores (não apenas 11 dígitos)."""
    c = normalizar_cpf(valor)
    if len(c) != 11 or len(set(c)) == 1:
        return False
    for posicao in (9, 10):
        soma = sum(int(c[i]) * (posicao + 1 - i) for i in range(posicao))
        resto = (soma * 10) % 11
        digito = 0 if resto == 10 else resto
        if digito != int(c[posicao]):
            return False
    return True


def validar_nome(valor) -> tuple[str | None, str | None]:
    nome = re.sub(r"\s+", " ", str(valor or "")).strip()
    if len(nome) < 3:
        return None, "Informe o nome completo."
    if len(nome) > 255:
        return None, "O nome excede o limite permitido."
    if not re.fullmatch(r"[\wÀ-ÿ'.\- ]+", nome, re.UNICODE):
        return None, "O nome contém caracteres inválidos."
    return nome, None


def validar_email_externo(valor) -> tuple[str | None, str | None]:
    email = str(valor or "").strip().lower()
    if not EMAIL_RE.fullmatch(email) or len(email) > 255:
        return None, "Informe um e-mail externo válido."
    if email.endswith(SETOR_INSTITUCIONAL_DOMAIN):
        return None, " Informe um e-mail pessoal (externo), não institucional.".strip()
    return email, None


def validar_setor_sigla(valor) -> tuple[str | None, str | None]:
    sigla = str(valor or "").strip().upper()
    if not sigla or not SETOR_RE.fullmatch(sigla):
        return None, "Informe uma sigla de setor válida."
    return sigla, None


def client_ip() -> str:
    """IP real considerando ProxyFix / X-Forwarded-For (primeiro hop)."""
    xff = request.headers.get("X-Forwarded-For", "")
    ip = xff.split(",")[0].strip() if xff else (request.remote_addr or "0.0.0.0")
    return ip[:64]


def user_agent() -> str:
    return request.headers.get("User-Agent", "")[:499]


def registrar_tentativa(conn, chave: str, tipo: str, limite: int,
                        janela_segundos: int, bloqueio_minutos: int = 0) -> bool:
    """Incrementa contador e retorna True se a chave está bloqueada."""
    chave_hash = hash_sensivel(chave, f"rate:{tipo}")
    agora = utcnow()
    janela_inicio = agora - timedelta(seconds=janela_segundos)
    row = conn.execute(
        select(controle_tentativas).where(controle_tentativas.c.chave_hash == chave_hash)
    ).fetchone()
    if row is None:
        conn.execute(controle_tentativas.insert().values(
            chave_hash=chave_hash, tipo=tipo, quantidade=1,
            primeira_em=agora, ultima_em=agora,
        ))
        return False
    bloqueado_ate = row.bloqueado_ate
    if bloqueado_ate and bloqueado_ate > agora:
        return True
    if row.primeira_em < janela_inicio:
        quantidade = 1
        primeira_em = agora
    else:
        quantidade = row.quantidade + 1
        primeira_em = row.primeira_em
    novo_bloqueio = None
    if quantidade >= limite and bloqueio_minutos > 0:
        novo_bloqueio = agora + timedelta(minutes=bloqueio_minutos)
    conn.execute(
        update(controle_tentativas)
        .where(controle_tentativas.c.chave_hash == chave_hash)
        .values(quantidade=quantidade, primeira_em=primeira_em,
                ultima_em=agora, bloqueado_ate=novo_bloqueio)
    )
    return bool(novo_bloqueio)


def chave_bloqueada(conn, chave: str, tipo: str) -> bool:
    chave_hash = hash_sensivel(chave, f"rate:{tipo}")
    row = conn.execute(
        select(controle_tentativas.c.bloqueado_ate)
        .where(controle_tentativas.c.chave_hash == chave_hash)
    ).fetchone()
    return bool(row and row.bloqueado_ate and row.bloqueado_ate > utcnow())


# ---------------------------------------------------------------------------
# Autenticação S2S (entrada)
# ---------------------------------------------------------------------------

class S2SError(Exception):
    pass


def _verificar_id_token(token: str) -> dict:
    from google.oauth2 import id_token
    from google.auth.transport import requests as google_requests
    claims = id_token.verify_oauth2_token(
        token, google_requests.Request(),
        audience=config.Config.S2S_ALLOWED_AUDIENCES or None,
    )
    if claims.get("iss") not in ("https://accounts.google.com", "accounts.google.com"):
        raise S2SError("Emissor do token não autorizado")
    emails = {str(claims.get("email", "")).lower()}
    if config.Config.S2S_SERVICE_ACCOUNT_EMAIL:
        emails.add(config.Config.S2S_SERVICE_ACCOUNT_EMAIL.lower())
    permitidos = {c.lower() for c in config.Config.S2S_ALLOWED_CALLERS}
    if not (emails & permitidos):
        raise S2SError("Chamador S2S não autorizado")
    return claims


def _verificar_hmac_dev(auth_header: str) -> str:
    if config.Config.APP_ENV.lower() == "producao" or not config.Config.S2S_DEV_MODE:
        raise S2SError("Modo HMAC desabilitado")
    if not config.Config.S2S_DEV_SECRET:
        raise S2SError("Segredo de desenvolvimento não configurado")
    partes = auth_header.split(" ", 1)
    if len(partes) != 2 or partes[0] != "HMAC":
        raise S2SError("Formato de autorização inválido")
    ts = request.headers.get("X-Request-Timestamp", "")
    nonce = request.headers.get("X-Request-Nonce", "")
    metodo = request.method.upper()
    path = request.path
    body = request.get_data(as_text=True)
    mensagem = f"{ts}\n{nonce}\n{metodo}\n{path}\n{body}"
    esperado = hmac.new(config.Config.S2S_DEV_SECRET.encode(), mensagem.encode(), hashlib.sha256).hexdigest()
    if not igual_seguro(partes[1], esperado):
        raise S2SError("Assinatura HMAC inválida")
    return "dev-s2s@local"


def validar_s2s(conn) -> str:
    """Valida OIDC + timestamp + nonce anti-replay. Retorna identificador do chamador."""
    auth_header = request.headers.get("Authorization", "")
    ts_raw = request.headers.get("X-Request-Timestamp", "")
    nonce = request.headers.get("X-Request-Nonce", "")
    try:
        ts = int(ts_raw)
    except (TypeError, ValueError):
        raise S2SError("Timestamp ausente ou inválido")
    if abs(time.time() - ts) > config.Config.S2S_CLOCK_SKEW_SECONDS:
        raise S2SError("Requisição fora da janela temporal permitida")
    if not nonce or len(nonce) > 64:
        raise S2SError("Nonce ausente ou inválido")

    # Anti-replay: única inserção para o nonce
    try:
        conn.execute(s2s_nonce.insert().values(nonce=nonce, criado_em=utcnow()))
    except Exception as exc:
        raise S2SError("Nonce já utilizado") from exc
    conn.execute(delete(s2s_nonce).where(s2s_nonce.c.criado_em < utcnow() - timedelta(minutes=15)))

    if auth_header.startswith("Bearer "):
        return _verificar_id_token(auth_header.split(" ", 1)[1]).get("email", "s2s")
    if auth_header.startswith("HMAC "):
        return _verificar_hmac_dev(auth_header)
    raise S2SError("Cabeçalho Authorization ausente ou inválido")


def exigir_s2s(f):
    """Decorador para rotas /api/v1/integracao/*."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        from .db import get_engine
        try:
            with get_engine().begin() as conn:
                caller = validar_s2s(conn)
            g.s2s_caller = caller
            return f(*args, **kwargs)
        except S2SError as exc:
            with get_engine().begin() as conn:
                registrar_tentativa(conn, client_ip(), "S2S", 60, 60, 5)
            return _json_erro(401, "Acesso S2S não autorizado.", codigo="S2S_INVALIDO", detalhe_interno=str(exc))
    return wrapper


def _json_erro(status, mensagem, codigo=None, detalhe_interno=None):
    from flask import jsonify
    import logging
    if detalhe_interno:
        logging.getLogger(__name__).warning("S2S rejeitado: %s", detalhe_interno)
    body = {"success": False, "message": mensagem}
    if codigo:
        body["code"] = codigo
    return jsonify(body), status


# ---------------------------------------------------------------------------
# Sessão de primeiro acesso
# ---------------------------------------------------------------------------

COOKIE_NAME = "ext_session"


def criar_sessao(conn, pre_cadastro_id: int, token_id: int) -> tuple[str, str, dict]:
    """Consome o token (uso único) e cria sessão ligada ao pré-cadastro."""
    raw_id = gerar_id_sessao()
    csrf = secrets.token_hex(32)
    agora = utcnow()
    inatividade = agora + timedelta(minutes=config.Config.SESSION_INATIVIDADE_MINUTES)
    absoluta = agora + timedelta(minutes=config.Config.SESSION_ABSOLUTA_MINUTES)
    ip = client_ip()
    ua = user_agent()
    conn.execute(sessao.insert().values(
        pre_cadastro_id=pre_cadastro_id,
        token_id=token_id,
        sessao_hash=hash_sensivel(raw_id, "sessao"),
        csrf_token=csrf,
        ip_hash=hash_sensivel(ip, "ip"),
        user_agent_hash=hash_sensivel(ua, "ua"),
        criada_em=agora, ultima_atividade_em=agora,
        expira_em=inatividade, expira_absoluta_em=absoluta,
    ))
    return raw_id, csrf, {"ip": ip, "ua": ua}


def carregar_sessao(conn):
    """Retorna a sessão válida ou None; renova inatividade e valida vínculo de IP."""
    raw_id = request.cookies.get(COOKIE_NAME)
    if not raw_id or len(raw_id) < 32:
        return None
    s_hash = hash_sensivel(raw_id, "sessao")
    row = conn.execute(select(sessao).where(sessao.c.sessao_hash == s_hash)).fetchone()
    if row is None or row.encerrada_em is not None:
        return None
    agora = utcnow()
    if row.expira_em <= agora or row.expira_absoluta_em <= agora:
        conn.execute(update(sessao).where(sessao.c.id == row.id).values(
            encerrada_em=agora, motivo_encerramento="EXPIRADA"))
        return None
    ip = client_ip()
    ua = user_agent()
    if config.Config.SESSION_BIND_IP and not igual_seguro(hash_sensivel(ip, "ip"), row.ip_hash):
        conn.execute(update(sessao).where(sessao.c.id == row.id).values(
            encerrada_em=agora, motivo_encerramento="IP_DIVERGENTE"))
        return None
    if not igual_seguro(hash_sensivel(ua, "ua"), row.user_agent_hash):
        conn.execute(update(sessao).where(sessao.c.id == row.id).values(
            encerrada_em=agora, motivo_encerramento="UA_DIVERGENTE"))
        return None
    nova_exp = agora + timedelta(minutes=config.Config.SESSION_INATIVIDADE_MINUTES)
    conn.execute(update(sessao).where(sessao.c.id == row.id).values(
        ultima_atividade_em=agora,
        expira_em=min(nova_exp, row.expira_absoluta_em),
    ))
    return row_to_dict(row)


def encerrar_sessao(conn, sessao_id: int, motivo: str = "ENCERRADA_PELO_USUARIO"):
    conn.execute(update(sessao).where(sessao.c.id == sessao_id).values(
        encerrada_em=utcnow(), motivo_encerramento=motivo))


def validar_csrf(sessao_atual: dict) -> bool:
    header = request.headers.get("X-CSRF-Token", "")
    return bool(header) and igual_seguro(header, sessao_atual["csrf_token"])


def exigir_sessao(f):
    """Exige sessão válida + CSRF em métodos de mutação; injeta g.sessao e g.pre_cadastro_id."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        from .db import get_engine, pre_cadastro
        engine = get_engine()
        with engine.begin() as conn:
            s = carregar_sessao(conn)
            if s is None:
                return _json_erro(401, "Sua sessão expirou. Solicite um novo convite ao RH.", "SESSAO_INVALIDA")
            if request.method not in ("GET", "HEAD", "OPTIONS") and not validar_csrf(s):
                registrar_evento(conn, pre_cadastro_id=s["pre_cadastro_id"],
                                 ator_tipo="USUARIO", ator_identificador=str(s["id"]),
                                 evento="CSRF_INVALIDO", resultado="BLOQUEIO",
                                 ip=client_ip(), ua=user_agent())
                return _json_erro(403, "Falha de validação de segurança. Atualize a página.", "CSRF_INVALIDO")
            pc = conn.execute(select(pre_cadastro).where(pre_cadastro.c.id == s["pre_cadastro_id"])).fetchone()
            if pc is None:
                return _json_erro(401, "Sua sessão expirou. Solicite um novo convite ao RH.", "SESSAO_INVALIDA")
            g.sessao = s
            g.pre_cadastro = row_to_dict(pc)
        return f(*args, **kwargs)
    return wrapper
