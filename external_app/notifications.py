"""Disparo de e-mails institucionais via Gmail API (padrão DATAPGE).

A chave original de acesso aparece APENAS no link do e-mail de convite e nunca
é registrada em logs, banco de dados ou respostas de API.
"""
import base64
import html
import json
import logging
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from . import config

logger = logging.getLogger(__name__)


def _gmail_service():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    scopes = ["https://www.googleapis.com/auth/gmail.send"]
    info = json.loads(config.Config.GMAIL_TOKEN_JSON)
    creds = Credentials.from_authorized_user_info(info, scopes)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        raise RuntimeError("Credencial OAuth2 do Gmail inválida")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _dev_mailbox(tipo: str, destinatario: str, assunto: str, **extra) -> None:
    """Caixa local de desenvolvimento para testar o fluxo sem Gmail/service accounts.

    Falha fechada em produção: nunca grava token ou OTP em arquivo no ambiente real.
    """
    if config.Config.APP_ENV.lower() == "producao":
        raise RuntimeError("DEV_MAILBOX é proibido em produção")
    import json
    from datetime import datetime, timezone
    from pathlib import Path
    destino = Path(config.Config.DEV_MAILBOX_FILE)
    destino.parent.mkdir(parents=True, exist_ok=True)
    registro = {"tipo": tipo, "destinatario": destinatario, "assunto": assunto,
                "enviado_em": datetime.now(timezone.utc).isoformat(), **extra}
    with destino.open("a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    logger.info("Caixa local de desenvolvimento: registro '%s' gravado (conteúdo omitido do log)", tipo)


def enviar_email(destinatario: str, assunto: str, corpo_html: str, dev_dados: dict = None) -> bool:
    """Envia e-mail via Gmail API; em dev sem credencial usa caixa local se habilitada."""
    if not config.Config.GMAIL_TOKEN_JSON:
        if config.Config.DEV_MAILBOX and config.Config.APP_ENV.lower() != "producao":
            _dev_mailbox("EMAIL", destinatario, assunto, **(dev_dados or {}))
            return True
        logger.info("GMAIL_TOKEN_JSON ausente: e-mail simulado (assunto: %s)", assunto)
        return False
    try:
        service = _gmail_service()
        message = MIMEMultipart()
        remetente = config.Config.EMAIL_SENDER
        message["From"] = formataddr((str(Header("DASTI - Primeiro Acesso", "utf-8")), remetente))
        message["To"] = destinatario
        message["Subject"] = assunto
        message.attach(MIMEText(corpo_html, "html"))
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        logger.info("E-mail enviado com sucesso (destinatário omitido do log)")
        return True
    except Exception as exc:
        logger.error("Falha no envio de e-mail: %s", type(exc).__name__)
        return False


def _layout(titulo: str, conteudo: str) -> str:
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"></head>
<body style="font-family:Arial,Helvetica,sans-serif;color:#2d3748;background:#f4f6f9;margin:0;padding:20px;">
<div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;">
<div style="background:#3168a6;color:#fff;padding:20px 24px;">
<h2 style="margin:0;font-size:18px;">{html.escape(config.Config.INSTITUICAO)}</h2>
<span style="font-size:12px;opacity:.85;">CGTI / DASTI · {html.escape(config.Config.APP_NAME)}</span>
</div>
<div style="padding:24px;">
<h3 style="margin-top:0;color:#1e293b;font-size:16px;">{html.escape(titulo)}</h3>
{conteudo}
<hr style="border:none;border-top:1px solid #edf2f7;margin:22px 0 14px;">
<p style="font-size:11px;color:#94a3b8;text-align:center;margin:0;">
Mensagem automática da Coordenadoria de Gestão Estratégica e TI (PGE/PR).<br>
Não responda a este e-mail. Não compartilhe este link com terceiros.
</p></div></div></body></html>"""


def enviar_convite(email_externo: str, nome: str, raw_token: str, expira_em_brt: str) -> bool:
    link = f"{config.Config.EXTERNAL_URL}/acesso?token={raw_token}"
    corpo = _layout("Convite para primeiro acesso", f"""
<p>Prezado(a) {html.escape(nome)},</p>
<p>Seu pré-cadastro foi realizado pelo RH da PGE/PR. Para conferir seus dados e assinar os documentos obrigatórios, acesse o link exclusivo abaixo:</p>
<p style="text-align:center;margin:24px 0;">
<a href="{html.escape(link, quote=True)}" style="background:#3168a6;color:#fff;padding:13px 22px;border-radius:8px;text-decoration:none;font-weight:bold;display:inline-block;">Acessar sistema de primeiro acesso</a>
</p>
<p style="font-size:12.5px;color:#475569;">Se o botão não funcionar, copie e cole este endereço no navegador:<br>
<span style="word-break:break-all;font-family:monospace;font-size:11.5px;">{html.escape(link, quote=True)}</span></p>
<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:6px;padding:12px 14px;font-size:12.5px;color:#92400e;">
<strong>Aviso de segurança:</strong> este link é individual, de uso único e válido até {html.escape(expira_em_brt)}.
Não compartilhe. Caso não tenha solicitado este cadastro, ignore esta mensagem e contate o RH.
</div>""")
    return enviar_email(email_externo, "[PGE/PR] Convite para primeiro acesso e assinatura de termos",
                        corpo, dev_dados={"link": link, "token": raw_token, "expira_em": expira_em_brt})


def enviar_otp(email_externo: str, codigo: str) -> bool:
    corpo = _layout("Código de confirmação de identidade", f"""
<p>Para prosseguir com a assinatura eletrônica, informe o código abaixo no sistema:</p>
<p style="text-align:center;font-size:30px;font-weight:bold;letter-spacing:8px;color:#3168a6;margin:24px 0;">{html.escape(codigo)}</p>
<p style="font-size:12.5px;color:#475569;">Código válido por {config.Config.OTP_TTL_MINUTES} minutos e de uso único. Se você não solicitou este código, desconsidere este e-mail.</p>""")
    return enviar_email(email_externo, "[PGE/PR] Código de confirmação para assinatura",
                        corpo, dev_dados={"codigo": codigo})


def enviar_notificacao_correcao(email_externo: str, nome: str, justificativa: str) -> bool:
    corpo = _layout("Pendência de correção de dados registrada", f"""
<p>Prezado(a) {html.escape(nome)},</p>
<p>Registramos sua solicitação de correção dos dados do pré-cadastro. O RH foi notificado e analisará a pendência.</p>
<div style="background:#f8fafc;border-left:4px solid #3168a6;padding:12px 14px;font-size:13px;">
<strong>Justificativa informada:</strong> {html.escape(justificativa)}
</div>
<p style="font-size:12.5px;color:#475569;">Após a correção, você receberá um novo link de acesso. O processo permanece bloqueado até a regularização.</p>""")
    return enviar_email(email_externo, "[PGE/PR] Solicitação de correção registrada", corpo)
