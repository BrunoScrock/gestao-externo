"""Assinatura eletrônica: adaptador configurável (separação rigorosa aceite vs. assinatura).

O registro de aceite (`aceite_registrado_em`) NÃO constitui assinatura eletrônica.
Somente um `SignatureProvider` homologado pela PGE pode gerar
`assinatura_status = CONCLUIDA`.
"""
import base64
import json
import logging
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

from . import config, documents

logger = logging.getLogger(__name__)


class SignatureError(Exception):
    """Falha de configuração, identificação ou do provedor de assinatura."""


@dataclass
class SignatureContext:
    pre_cadastro: dict
    modelo: dict
    registro: dict
    sessao: dict
    ip: str
    ua: str
    aceite_em_iso: str


@dataclass
class SignatureResult:
    modalidade: str
    provedor: str
    assinada_em_iso: str
    receipt: dict
    sha256_documento: str
    gcs_path: str


class SignatureProvider(ABC):
    codigo: str = ""
    descricao: str = ""

    @abstractmethod
    def assinar(self, ctx: SignatureContext) -> SignatureResult:
        raise NotImplementedError


class ProvedorAdefinir(SignatureProvider):
    codigo = "A_DEFINIR"
    descricao = "Aguardando definição da modalidade exigida pela PGE/PR"

    def assinar(self, ctx):
        raise SignatureError(
            "A modalidade de assinatura exigida pela PGE/PR ainda não foi homologada. "
            "Não é possível concluir a assinatura eletrônica neste momento."
        )


class ProvedorGatewayPGE(SignatureProvider):
    """Adaptador para a plataforma oficial de assinatura da PGE (ICP-Brasil/gov.br/e-Protocolo)."""
    codigo = "PGE_GATEWAY"
    descricao = "Gateway oficial de assinatura eletrônica da PGE/PR"

    def assinar(self, ctx: SignatureContext) -> SignatureResult:
        if not config.Config.PGE_SIGNATURE_API_URL:
            raise SignatureError("Gateway oficial de assinatura não configurado.")
        agora_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        payload = {
            "codigo_pre_cadastro": ctx.pre_cadastro["codigo"],
            "nome": ctx.pre_cadastro["nome"],
            "cpf": ctx.pre_cadastro["cpf"],
            "setor": ctx.pre_cadastro["setor_sigla"],
            "email_externo": ctx.pre_cadastro["email_externo"],
            "codigo_documento": ctx.modelo["codigo"],
            "titulo": ctx.modelo["titulo"],
            "versao": ctx.modelo["versao"],
            "sha256_conteudo": ctx.modelo["sha256_conteudo"],
            "uuid_verificacao": ctx.registro["uuid_verificacao"],
            "aceite_registrado_em": ctx.aceite_em_iso,
            "fator_extra_verificado_em": ctx.sessao.get("fator_extra_verificado_em").isoformat()
            if ctx.sessao.get("fator_extra_verificado_em") else None,
            "solicitado_em": agora_iso,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if config.Config.PGE_SIGNATURE_API_TOKEN:
            headers["Authorization"] = f"Bearer {config.Config.PGE_SIGNATURE_API_TOKEN}"
        req = urllib.request.Request(config.Config.PGE_SIGNATURE_API_URL, data=body,
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            logger.error("Falha na integração com o gateway de assinatura: %s", type(exc).__name__)
            raise SignatureError("Serviço oficial de assinatura indisponível. Tente novamente mais tarde.") from exc

        receipt = data.get("receipt") or {
            "signature_id": data.get("signature_id"),
            "certificate": data.get("certificate"),
            "verification_url": data.get("verification_url"),
            "timestamp_token": data.get("timestamp_token"),
        }
        pdf_bytes = None
        if data.get("signed_pdf_base64"):
            try:
                pdf_bytes = base64.b64decode(data["signed_pdf_base64"], validate=True)
            except (ValueError, base64.binascii.Error) as exc:
                raise SignatureError("PDF retornado pelo gateway inválido.") from exc
        else:
            pdf_bytes = documents.gerar_pdf_selado(
                ctx.pre_cadastro, ctx.modelo, ctx.registro, {
                    "modalidade": "ASSINATURA_ELETRONICA_PGE_GATEWAY",
                    "provedor": self.codigo,
                    "assinada_em_iso": data.get("signed_at") or agora_iso,
                    "aceite_em_iso": ctx.aceite_em_iso,
                    "receipt": receipt,
                },
            )
        sha = documents.sha256_bytes(pdf_bytes)
        path = documents.armazenar_pdf(
            ctx.pre_cadastro["codigo"], ctx.modelo["codigo"],
            ctx.modelo["versao"], ctx.registro["uuid_verificacao"], pdf_bytes,
        )
        return SignatureResult(
            modalidade="ASSINATURA_ELETRONICA_PGE_GATEWAY",
            provedor=self.codigo,
            assinada_em_iso=data.get("signed_at") or agora_iso,
            receipt=receipt,
            sha256_documento=sha,
            gcs_path=path,
        )


class ProvedorAceiteQualificadoInterno(SignatureProvider):
    """Aceite eletrônico com fator extra (OTP), selo SHA-256 e auditoria.

    ATENÇÃO: não equivale a assinatura qualificada ICP-Brasil. Somente pode ser
    usado se a PGE/PR formalizar esta modalidade (SIGNATURE_ALLOW_INTERNAL=true).
    """
    codigo = "ACEITE_QUALIFICADO"
    descricao = "Aceite eletrônico forte interno (depende de homologação jurídica da PGE)"

    def assinar(self, ctx: SignatureContext) -> SignatureResult:
        if not config.Config.SIGNATURE_ALLOW_INTERNAL:
            raise SignatureError("Provedor interno desabilitado: ausência de homologação jurídica.")
        if not ctx.sessao.get("fator_extra_verificado_em"):
            raise SignatureError("Confirmação por código de segurança (OTP) pendente.")
        agora_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        receipt = {
            "tipo": "ACEITE_ELETRONICO_COM_OTP",
            "observacao_juridica": "Modalidade própria; não equivale a ICP-Brasil.",
            "sessao_id": str(ctx.sessao["id"]),
            "fator_extra_verificado_em": ctx.sessao["fator_extra_verificado_em"].isoformat() + "Z",
            "ip": ctx.ip,
            "user_agent": ctx.ua,
            "cpf_vinculado": True,
            "sha256_conteudo": ctx.modelo["sha256_conteudo"],
        }
        pdf_bytes = documents.gerar_pdf_selado(
            ctx.pre_cadastro, ctx.modelo, ctx.registro, {
                "modalidade": "ACEITE_ELETRONICO_FORTE_NAO_ICP_BRASIL",
                "provedor": self.codigo,
                "assinada_em_iso": agora_iso,
                "aceite_em_iso": ctx.aceite_em_iso,
                "receipt": receipt,
            },
        )
        sha = documents.sha256_bytes(pdf_bytes)
        path = documents.armazenar_pdf(
            ctx.pre_cadastro["codigo"], ctx.modelo["codigo"],
            ctx.modelo["versao"], ctx.registro["uuid_verificacao"], pdf_bytes,
        )
        return SignatureResult(
            modalidade="ACEITE_ELETRONICO_FORTE_NAO_ICP_BRASIL",
            provedor=self.codigo,
            assinada_em_iso=agora_iso,
            receipt=receipt,
            sha256_documento=sha,
            gcs_path=path,
        )


PROVEDORES = {
    p.codigo: p for p in (
        ProvedorAdefinir(), ProvedorGatewayPGE(), ProvedorAceiteQualificadoInterno()
    )
}


def obter_provedor() -> SignatureProvider:
    return PROVEDORES.get(config.Config.SIGNATURE_PROVIDER, ProvedorAdefinir())


def validar_modalidade_documento(modelo: dict, provedor: SignatureProvider) -> None:
    """Impede rebaixamento silencioso da modalidade exigida por cada documento."""
    exigida = (modelo.get("modalidade_exigida") or "A_DEFINIR").upper()
    if exigida == "A_DEFINIR":
        raise SignatureError("A modalidade deste documento ainda não foi definida pela PGE/PR.")
    if exigida != provedor.codigo:
        raise SignatureError(
            f"O documento exige a modalidade {exigida}, incompatível com o provedor ativo."
        )
