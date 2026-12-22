"""Carga dos modelos de documentos versionados (somente TEXTOS DE EXEMPLO).

IMPORTANTE: os textos abaixo são marcados com modalidade `A_DEFINIR` e NÃO
podem ser assinados até que a PGE/PR forneça os textos jurídicos definitivos e
homologue a modalidade de assinatura. Substitua o conteúdo e incremente `versao`
quando os modelos oficiais forem aprovados (isso preserva o sha256_conteudo
das versões anteriores já apresentadas aos usuários).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from external_app import config, documents
from external_app.db import documento_modelo, get_engine, utcnow
from sqlalchemy import select, update

MODELOS = [
    {
        "codigo": "DECLARACAO_VERACIDADE_DADOS",
        "titulo": "Declaração de Veracidade dos Dados Cadastrais",
        "versao": "1.0",
        "modalidade_exigida": "A_DEFINIR",
        "conteudo_html": """
        <p>[MODELO DE EXEMPLO — SUBSTITUIR PELO TEXTO OFICIAL APROVADO PELA PGE/PR]</p>
        <p>Declaro, sob as penas da lei, que as informações pessoais e funcionais
        apresentadas neste processo de pré-cadastro são verdadeiras e conferem com a
        documentação oficial, comprometendo-me a comunicar imediatamente ao RH qualquer
        alteração que venha a ocorrer.</p>
        <p>A presente declaração integra o processo de pré-cadastro e não substitui os
        demais termos institucionais exigidos pela Procuradoria-Geral do Estado do Paraná.</p>
        """,
    },
    {
        "codigo": "TERMO_CONFIDENCIALIDADE",
        "titulo": "Termo de Confidencialidade e Proteção de Dados",
        "versao": "1.0",
        "modalidade_exigida": "A_DEFINIR",
        "conteudo_html": """
        <p>[MODELO DE EXEMPLO — SUBSTITUIR PELO TEXTO OFICIAL APROVADO PELA PGE/PR]</p>
        <p>Comprometo-me a manter sigilo sobre informações institucionais, dados pessoais
        e documentos a que venha a ter acesso em razão do vínculo com a PGE/PR, em
        conformidade com a Lei nº 13.709/2018 (LGPD) e a legislação aplicável.</p>
        <p>O tratamento de dados ocorrerá estritamente para as finalidades institucionais
        autorizadas, observados os princípios da necessidade, transparência e segurança.</p>
        """,
    },
    {
        "codigo": "TERMO_SEGURANCA_INFORMACAO",
        "titulo": "Termo de Aceite das Políticas de Segurança da Informação",
        "versao": "1.0",
        "modalidade_exigida": "A_DEFINIR",
        "conteudo_html": """
        <p>[MODELO DE EXEMPLO — SUBSTITUIR PELO TEXTO OFICIAL APROVADO PELA PGE/PR]</p>
        <p>Declaro ter ciência das políticas de segurança da informação da PGE/PR,
        comprometendo-me a utilizar os sistemas institucionais de forma exclusiva para
        o exercício das minhas atribuições, não compartilhar credenciais e observar as
        diretrizes de autenticação, proteção de dispositivos e sigilo funcional.</p>
        """,
    },
]


def main():
    engine = get_engine()
    with engine.begin() as conn:
        for m in MODELOS:
            sha = documents.sha256_conteudo(m["conteudo_html"])
            existente = conn.execute(
                select(documento_modelo).where(documento_modelo.c.codigo == m["codigo"])
            ).fetchone()
            if existente:
                # Nunca altera texto/versão de modelo já publicado (integridade).
                continue
            conn.execute(documento_modelo.insert().values(
                codigo=m["codigo"], titulo=m["titulo"], versao=m["versao"],
                conteudo_html=m["conteudo_html"].strip(), sha256_conteudo=sha,
                modalidade_exigida=m["modalidade_exigida"], obrigatorio=True,
                ativo=True, criado_em=utcnow(),
            ))
            print(f"Modelo inserido: {m['codigo']} v{m['versao']} sha256={sha[:16]}...")
    print("Carga concluída. Modelos com modalidade A_DEFINIR permanecem bloqueados para assinatura.")


if __name__ == "__main__":
    main()
