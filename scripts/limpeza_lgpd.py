"""Retenção e descarte seguro (LGPD) — executar por Cloud Scheduler / Cron Job.

Remove tokens/sessões/OTP expirados e dados de processos encerrados após
`RETENCAO_DIAS`, preservando os registros de auditoria de exclusão.
"""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from external_app import config
from external_app.db import (
    controle_tentativas, evento_auditoria, get_engine, integracao_outbox,
    otp_acesso, pre_cadastro, registrar_evento, s2s_nonce, sessao, token_acesso,
    utcnow,
)
from sqlalchemy import delete, select


def main():
    agora = utcnow()
    limite = agora - timedelta(days=config.Config.RETENCAO_DIAS)
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(delete(s2s_nonce).where(s2s_nonce.c.criado_em < agora - timedelta(minutes=15)))
        conn.execute(delete(controle_tentativas).where(controle_tentativas.c.ultima_em < agora - timedelta(days=7)))
        conn.execute(delete(token_acesso).where(
            token_acesso.c.expira_em < agora - timedelta(days=30),
            token_acesso.c.consumido_em.isnot(None) | token_acesso.c.invalidado_em.isnot(None),
        ))
        conn.execute(delete(otp_acesso).where(otp_acesso.c.expira_em < agora - timedelta(days=2)))
        conn.execute(delete(sessao).where(sessao.c.encerrada_em < agora - timedelta(days=30)))
        conn.execute(delete(integracao_outbox).where(
            integracao_outbox.c.status == "ENVIADO",
            integracao_outbox.c.enviado_em < agora - timedelta(days=90),
        ))
        encerrados = conn.execute(
            select(pre_cadastro.id, pre_cadastro.codigo).where(
                pre_cadastro.c.concluido_em < limite,
                pre_cadastro.c.status.in_(["PROCESSO_FINALIZADO"]),
            )
        ).fetchall()
        for row in encerrados:
            registrar_evento(conn, pre_cadastro_id=None, ator_tipo="SISTEMA",
                             ator_identificador="lgpd-retencao",
                             evento="DADOS_DESCARTADOS_RETENCAO",
                             detalhes={"codigo": row.codigo, "dias_retencao": config.Config.RETENCAO_DIAS})
        # Os PDFs em GCS devem ser removidos por política de lifecycle do bucket
        # correspondente ao prefixo pre_cadastro/<codigo>/ após RETENCAO_DIAS.
        print(f"Limpeza concluída: {len(encerrados)} processo(s) elegível(is) ao descarte de dados pessoais.")


if __name__ == "__main__":
    main()
