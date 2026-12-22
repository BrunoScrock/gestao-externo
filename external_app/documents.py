"""Modelos versionados, geração/selagem de PDF e armazenamento seguro."""
import hashlib
import html
import io
import json
import logging
import os
import re
from html.parser import HTMLParser
from pathlib import Path

from sqlalchemy import select, update

from . import config
from .db import documento_assinado, documento_modelo, utcnow
from .security import formatar_cpf, gerar_uuid

logger = logging.getLogger(__name__)


class _TextoHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas = []
        self._atual = []
        self._ignorar = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            self._flush()
        if tag in ("script", "style"):
            self._ignorar += 1

    def handle_endtag(self, tag):
        if tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self._flush()
        if tag in ("script", "style") and self._ignorar:
            self._ignorar -= 1

    def handle_data(self, data):
        if not self._ignorar:
            self._atual.append(data)

    def _flush(self):
        texto = re.sub(r"\s+", " ", "".join(self._atual)).strip()
        if texto:
            self.linhas.append(texto)
        self._atual = []


def html_para_paragrafos(conteudo_html: str) -> list[str]:
    parser = _TextoHTML()
    parser.feed(conteudo_html or "")
    parser.close()
    parser._flush()
    return parser.linhas


def sha256_bytes(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def sha256_conteudo(conteudo_html: str) -> str:
    return sha256_bytes(conteudo_html.strip().encode("utf-8"))


def listar_modelos_ativos(conn) -> list[dict]:
    rows = conn.execute(
        select(documento_modelo).where(documento_modelo.c.ativo == True)
        .order_by(documento_modelo.c.id)
    ).fetchall()
    return [dict(r._mapping) for r in rows]


def obter_ou_criar_assinatura(conn, pre_cadastro_id: int, modelo: dict) -> dict:
    """Cria (ou recupera) o registro por pré-cadastro + modelo, sem duplicar."""
    row = conn.execute(
        select(documento_assinado).where(
            documento_assinado.c.pre_cadastro_id == pre_cadastro_id,
            documento_assinado.c.documento_modelo_id == modelo["id"],
        )
    ).fetchone()
    if row:
        return dict(row._mapping)
    uid = gerar_uuid()
    conn.execute(documento_assinado.insert().values(
        pre_cadastro_id=pre_cadastro_id,
        documento_modelo_id=modelo["id"],
        codigo_modelo=modelo["codigo"],
        titulo=modelo["titulo"],
        versao=modelo["versao"],
        sha256_conteudo=modelo["sha256_conteudo"],
        uuid_verificacao=uid,
        assinatura_status="PENDENTE",
        created_at=utcnow(),
    ))
    row = conn.execute(
        select(documento_assinado).where(documento_assinado.c.uuid_verificacao == uid)
    ).fetchone()
    return dict(row._mapping)


def registrar_aceite(conn, registro_id: int, ip: str, ua: str):
    conn.execute(
        update(documento_assinado)
        .where(documento_assinado.c.id == registro_id)
        .values(aceite_registrado_em=utcnow(), aceite_ip=(ip or "")[:64], aceite_user_agent=(ua or "")[:499])
    )


def _compat(texto: str) -> str:
    return str(texto or "").encode("latin-1", "replace").decode("latin-1")


def gerar_pdf_selado(pre_cadastro: dict, modelo: dict, registro: dict,
                     assinatura_info: dict) -> bytes:
    """Gera PDF definitivo com dados do signatário, versão, hash e QR verificador."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    import qrcode

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    largura, altura = A4
    margem = 20 * mm
    y = altura - margem

    def linha(texto, tamanho=10, espaco=14, negrito=False, cor=(0.12, 0.16, 0.22)):
        nonlocal y
        if y < margem + 30 * mm:
            pdf.showPage()
            y = altura - margem
        pdf.setFont("Helvetica-Bold" if negrito else "Helvetica", tamanho)
        pdf.setFillColorRGB(*cor)
        for pedaco in textwrap(_compat(texto), 95):
            pdf.drawString(margem, y, pedaco)
            y -= espaco

    pdf.setFillColorRGB(0.19, 0.41, 0.65)
    pdf.rect(0, altura - 22 * mm, largura, 22 * mm, stroke=0, fill=1)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(margem, altura - 12 * mm, _compat(config.Config.INSTITUICAO))
    pdf.setFont("Helvetica", 9)
    pdf.drawString(margem, altura - 17 * mm, _compat("CGTI / DASTI · Documento de primeiro acesso"))

    y = altura - 32 * mm
    linha(modelo["titulo"], 14, 18, True)
    linha(f"Versão do documento: {modelo['versao']}  |  Código: {modelo['codigo']}", 9, 13)
    linha(f"SHA-256 do conteúdo original: {modelo['sha256_conteudo']}", 8, 12, cor=(0.35, 0.4, 0.45))
    y -= 6

    linha("IDENTIFICAÇÃO DO SIGNATÁRIO", 10, 14, True, (0.19, 0.41, 0.65))
    linha(f"Nome: {pre_cadastro['nome']}", 10, 14)
    linha(f"CPF: {formatar_cpf(pre_cadastro['cpf'])}", 10, 14)
    linha(f"Setor de lotação: {pre_cadastro['setor_sigla']} - {pre_cadastro.get('setor_nome') or ''}", 10, 14)
    linha(f"E-mail externo: {pre_cadastro['email_externo']}", 9, 13)
    y -= 6

    linha("CONTEÚDO DO TERMO", 10, 14, True, (0.19, 0.41, 0.65))
    for paragrafo in html_para_paragrafos(modelo["conteudo_html"]):
        linha(paragrafo, 9.5, 13)
    y -= 8

    linha("REGISTRO DE ASSINATURA ELETRÔNICA", 10, 14, True, (0.19, 0.41, 0.65))
    linha(f"Modalidade: {assinatura_info.get('modalidade')}", 9.5, 13)
    linha(f"Provedor: {assinatura_info.get('provedor')}", 9.5, 13)
    linha(f"Data/hora (UTC): {assinatura_info.get('assinada_em_iso')}", 9.5, 13)
    linha(f"Identificador do pré-cadastro: {pre_cadastro['codigo']}", 9.5, 13)
    linha(f"Leitura/aceite registrado em: {assinatura_info.get('aceite_em_iso') or '-'}", 9, 12)
    linha(f"Recibo do provedor: {json.dumps(assinatura_info.get('receipt') or {}, ensure_ascii=False, sort_keys=True)}", 7.5, 10)
    y -= 4

    # QR Code de verificação (sem expor CPF ou token)
    url_verificacao = f"{config.Config.EXTERNAL_URL}/verificar/{registro['uuid_verificacao']}"
    if config.Config.PGE_VERIFICATION_URL:
        url_verificacao = config.Config.PGE_VERIFICATION_URL.format(uuid=registro["uuid_verificacao"])
    qr = qrcode.QRCode(box_size=3, border=1)
    qr.add_data(url_verificacao)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_buf.seek(0)
    if y < margem + 45 * mm:
        pdf.showPage()
        y = altura - margem
    from reportlab.lib.utils import ImageReader
    pdf.drawImage(ImageReader(qr_buf), margem, y - 34 * mm, width=32 * mm, height=32 * mm)
    tx = margem + 38 * mm
    pdf.setFont("Helvetica-Bold", 9)
    pdf.setFillColorRGB(0.12, 0.16, 0.22)
    pdf.drawString(tx, y - 8 * mm, "Verificação de autenticidade e integridade")
    pdf.setFont("Helvetica", 8)
    pdf.drawString(tx, y - 13 * mm, _compat(url_verificacao))
    pdf.drawString(tx, y - 18 * mm, _compat("UUID: " + registro["uuid_verificacao"]))
    pdf.drawString(tx, y - 24 * mm, "SHA-256 do PDF: (gravado no banco de dados)")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _storage_path(codigo: str, codigo_modelo: str, versao: str, uid: str) -> str:
    return f"pre_cadastro/{codigo}/{codigo_modelo}_v{versao}_{uid}.pdf"


def armazenar_pdf(codigo: str, codigo_modelo: str, versao: str, uid: str, pdf_bytes: bytes) -> str:
    """Grava PDF no GCS (produção) ou diretório local (dev/test); retorna o path."""
    path = _storage_path(codigo, codigo_modelo, versao, uid)
    if config.Config.GCS_BUCKET:
        from google.cloud import storage
        client = storage.Client()
        bucket = client.bucket(config.Config.GCS_BUCKET)
        blob = bucket.blob(path)
        blob.upload_from_string(pdf_bytes, content_type="application/pdf",
                                if_generation_match=0)
        return path
    destino = Path(config.Config.STORAGE_DIR) / path
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(pdf_bytes)
    return path


def ler_pdf(path: str) -> bytes | None:
    if config.Config.GCS_BUCKET:
        from google.cloud import storage
        client = storage.Client()
        blob = client.bucket(config.Config.GCS_BUCKET).blob(path)
        return blob.download_as_bytes() if blob.exists() else None
    destino = Path(config.Config.STORAGE_DIR) / path
    return destino.read_bytes() if destino.is_file() else None


def textwrap(texto: str, largura: int):
    palavras = texto.split()
    linha = ""
    for palavra in palavras:
        if len(linha) + len(palavra) + 1 > largura and linha:
            yield linha
            linha = palavra
        else:
            linha = f"{linha} {palavra}".strip()
    if linha:
        yield linha
