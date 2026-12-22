# Checklist de Homologação Jurídica e Institucional (PGE/PR)

O sistema foi construído para **não simular validade jurídica** antes da definição formal da modalidade pela PGE.

## 1. Itens que dependem de manifestação da PGE / CGTI-DASTI

| # | Item | Situação no código | Ação necessária |
|---|---|---|---|
| 1 | Modalidade de assinatura eletrônica (ICP-Brasil, gov.br, plataforma institucional) | `SignatureProvider` com 3 provedores: `A_DEFINIR` (padrão seguro, bloqueia), `PGE_GATEWAY` (adaptador HTTP/mTLS) e `ACEITE_QUALIFICADO` (interno, **desligado por padrão**) | Definir `SIGNATURE_PROVIDER` e credenciais; se `ACEITE_QUALIFICADO`, registrar aprovação jurídica formal do uso de assinatura simples/avançada própria |
| 2 | Lista oficial de documentos obrigatórios e textos jurídicos | `scripts/seed_documentos.py` traz 3 modelos de exemplo **marcados como `A_DEFINIR`** (não assináveis até substituição) | Substituir pelos textos oficiais aprovados pela PGE e versionar (`versao` + `sha256_conteudo`) |
| 3 | Mecanismo de fator extra de identificação do signatário | **Decisão atual:** o token único enviado ao e-mail externo é o fator de posse; o bloco/etapa de OTP foi removido da interface e não é exigido para aceite/assinatura. Os endpoints `/enviar-otp` e `/verificar-otp` permanecem disponíveis para reativação caso a PGE exija 2FA | Confirmar se o token único por e-mail atende ao nível de garantia exigido ou se será obrigatório SMS / gov.br / biometria |
| 4 | Fonte confiável de CPF | CPF informado pelo RH e **validado por dígitos verificadores**; conferido pelo usuário; vinculado ao `codigo` do pré-cadastro | Confirmar se deve haver conferência adicional com base oficial (Receita Federal / e-CPF) antes da assinatura |
| 5 | Carimbo de tempo / selo temporal | Registro de data/hora UTC do servidor + hash SHA-256 + UUID de verificação; adapter aceita `timestamp_token` do gateway | Avaliar exigência de RFC 3161 (TSA) ou selo do gateway PGE |
| 6 | Política de retenção LGPD | `RETENCAO_DIAS` (padrão 1825 dias = 5 anos, configurável); purga de tokens/sessões expirados | Validar prazo com a CGPD/Procuradoria e definir destino dos PDFs após retenção |
| 7 | Canal de notificação aos administradores | Gmail API (`EMAIL_SENDER`) para perfis `administrador`/`master` | Confirmar lista de destinatários e modelo de e-mail institucional |
| 8 | Endpoint do gateway PGE e service accounts S2S | Contrato definido em `docs/COMUNICACAO_API.md`, validação OIDC por `aud` + allowlist | Informar URL, audience, service accounts e certificados/mTLS |

## 2. Distinção explícita: aceite vs. assinatura

- **`aceite_registrado_em` / `evento DOCUMENTO_ACEITO`**: evidência de leitura do documento versionado (`sha256_conteudo`) e manifestação de concordância na sessão autenticada. **Não** é considerado assinatura eletrônica.
- **`assinatura_status` / `assinatura_modalidade` / `assinatura_receipt`**: somente preenchidos pelo `SignatureProvider` homologado, com identificação do signatário, CPF, data/hora, versão exata, hash do PDF e comprovante do provedor.
- O status `ASSINATURA_CONCLUIDA` e o envio ao Gestão de Lotação **só ocorrem** quando todos os documentos obrigatórios possuem `assinatura_status = 'CONCLUIDA'`.

## 3. Regras de bloqueio implementadas

- Sem token válido → nenhum dado pessoal é retornado.
- Token reutilizado, expirado ou com excesso de tentativas → invalidado + mensagem genérica.
- `CORRECAO_SOLICITADA` pendente → rotas de assinatura retornam `409`.
- Dados não confirmados → documentos indisponíveis.
- Provedor `A_DEFINIR` ou não configurado → `503` com orientação institucional; nenhum documento é marcado como assinado.
- Sem OTP verificado na sessão → assinatura bloqueada (`403`).
