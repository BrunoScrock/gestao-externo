# Arquitetura — Sistema Externo de Pré-Cadastro e Assinatura (PGE/PR)

**Versão:** 1.0 | **Data:** 2026-12-22  
**Referência:** DATAPGE – Gestão de Lotação v2.3 (CGTI/DASTI – PGE/PR)  
**Decisões confirmadas:** (1) modalidade de assinatura via **adaptador configurável**; (2) **banco separado** para o sistema externo + **tabelas de espelho aditivas** no `gestao_lotacoes`.

---

## 1. Análise do Gestão de Lotação (baseline mapeado)

| Item | Situação verificada nos anexos | Impacto na solução |
|---|---|---|
| Backend | Flask (`backend/main.py`), SQLAlchemy + PyMySQL, Cloud Run, `ProxyFix`, `flask-limiter`, `flasgger` | Novo serviço usa o mesmo stack para reduzir curva de manutenção |
| Autenticação | `@app.before_request verify_caller()` valida `Authorization: Bearer <Google OIDC ID token>` via `id_token.verify_oauth2_token`; identidade do usuário vem de `X-Forwarded-User-Email` injetado pelo BFF (`frontend/main.py`, OAuth Google Workspace `@pge.pr.gov.br`) | Perfil RH entra como novo valor em `acessos_sistema.perfil` (`rh`); Nenhuma rota pública nova no principal além do callback S2S |
| RBAC | `acessos_sistema(email UK, perfil, atribuido_por)` com `check_user_access()`, `require_admin`, `require_master`; padrão implícito `leitura` | Novo decorador aditivo `require_rh()` (permite `rh`, `administrador`, `master`) sem alterar `require_admin`/`require_master` |
| Banco | MySQL 8 / `utf8mb4_unicode_ci`, Cloud SQL via `/cloudsql/<DB_CONNECTION_NAME>`, 14 tabelas (`procurador`, `servidor`, `setor`, `setor_membro`, `sistema`, `pessoa_sistema`, `beneficio`, `acessos_sistema`, `caixa_institucional`, `historico_alteracoes`, `monitoria_acoes`, `usuarios_legado_lgpd`, `termo_solicitacao`, `termo_historico`) | `setor` é o catálogo de lotação (UK `sigla`); `procurador.cpf` e `servidor.cpf` são a base de duplicidade; `historico_alteracoes` é a trilha global |
| E-mail | `enviar_email_gmail_api()` com `GMAIL_TOKEN_JSON` (OAuth2 `gmail.send`) e `EMAIL_SENDER` padrão `naoresponda.gestaolotacao@pge.pr.gov.br` | Externo replica o padrão para convite, OTP e notificações |
| Termos atuais | `backend/modules/termos/*` + `termo_solicitacao`/`termo_historico`: PDF com SHA-256, IP, `uuid_verificacao` e QR Code; frontend `js.termos.js` faz **aceite em 1 clique** (`termo-aceite-checkbox` → `/termos/<id>/assinar`) | O aceite simples **não** é tratado como assinatura juridicamente válida; o novo fluxo registra `aceite` e `assinatura` em campos/eventos distintos e usa provedor configurável |
| Frontend | BFF Flask + SPA (Tailwind pré-compilado `output.css`, JS modular `ApiService`) | Patches aditivos para aba RH e consulta administrativa, sem substituir arquivos existentes |

**Restrição respeitada:** nenhuma alteração destrutiva nas 14 tabelas ou nas rotas existentes. Tudo é aditivo (`main_system_patch/`).

---

## 2. Arquitetura recomendada (3 serviços, fronteira clara)

```
                      ┌──────────────────────────────────────────────┐
                      │  RH / Administrador (OAuth Google Workspace)  │
                      └───────────────────────┬──────────────────────┘
                                              │ HTTPS + Bearer OIDC
                                              ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ DATAPGE – Gestão de Lotação (SISTEMA PRINCIPAL / autoridade)                 │
│  • Perfil RH (require_rh) → POST /pre-cadastro                               │
│  • Valida CPF completo, setor, duplicidade em procurador/servidor            │
│  • Espelho: pre_cadastro, pre_cadastro_documento, pre_cadastro_correcao      │
│  • Admin consulta docs/status/auditoria e cria conta institucional + acessos │
│  • Gmail API: notificação de conclusão / correção aos administradores        │
└──────────┬───────────────────────────────────────▲──────────────────────────┘
           │ S2S: OIDC ID token (audience externa) │ S2S: OIDC ID token
           │ + Idempotency-Key + timestamp + nonce │ + callback de conclusão
           ▼                                       │
┌──────────────────────────────────────────────────┴──────────────────────────┐
│ SISTEMA EXTERNO DE PRIMEIRO ACESSO (serviço independente, Cloud Run)         │
│  • Gera token 256-bit, guarda só HMAC-SHA256, envia link único por e-mail     │
│  • Consome token → sessão HttpOnly vinculada ao pré-cadastro                 │
│  • Etapas: conferência → correção → leitura → OTP/assinatura → conclusão     │
│  • Outbox idempotente para entrega ao principal (retry seguro)               │
│  • Banco próprio `gestao_externo` (mesma instância Cloud SQL)                 │
│  • GCS: PDFs selados (prefixo `pre_cadastro/<codigo>/`)                       │
└──────────────────────────────┬───────────────────────────────────────────────┘
                               │ S2S (quando modalidade = PGE_GATEWAY)
                               ▼
                  ┌────────────────────────────────┐
                  │ Plataforma oficial de assinatura│
                  │ da PGE (ICP-Brasil / gov.br /   │
                  │ e-Protocolo) — adaptador        │
                  └────────────────────────────────┘
```

**Regra fundamental preservada:** o externo **nunca** cria contas institucionais, perfis, permissões ou vínculos em `procurador`/`servidor`/`pessoa_sistema`. Ele apenas conduz até `AGUARDANDO_ADMINISTRACAO`; a conclusão do cadastro institucional e a liberação de acessos permanecem sob responsabilidade dos administradores do Gestão de Lotação.

### Tecnologias
- **Backend externo:** Python 3.12, Flask 3, SQLAlchemy 2 + PyMySQL, Flask-Limiter, ReportLab (PDF), qrcode, `google-auth`, `google-api-python-client` (Gmail), `google-cloud-storage`, Gunicorn.
- **Frontend externo:** HTML5 + CSS responsivo mobile-first (sem frameworks pesados), JS vanilla com `textContent` (sem `innerHTML` de dados do usuário).
- **Infra:** Cloud Run (ingress restrito para APIs S2S, HTTPS obrigatório), Cloud SQL MySQL 8, GCS, Secret Manager, IAM service accounts dedicadas.

---

## 3. Estrutura de pastas

```
Gestao-externo/
├── docs/
│   ├── ARQUITETURA.md            # este documento
│   ├── COMUNICACAO_API.md        # contratos S2S e do fluxo público
│   └── CHECKLIST_PGE.md          # pendências jurídicas e de integração
├── external_app/                 # NOVO SERVIÇO INDEPENDENTE
│   ├── app.py                    # factory Flask, middlewares, error handlers
│   ├── config.py                 # configuração por variáveis de ambiente
│   ├── db.py                     # engine SQLAlchemy + transações
│   ├── security.py               # tokens HMAC, sessão, CSRF, rate limit, nonce
│   ├── state.py                  # máquina de status (12 estados)
│   ├── notifications.py          # Gmail API (convite, OTP, alertas)
│   ├── documents.py              # modelos versionados, PDF selado, GCS
│   ├── signature.py              # SignatureProvider + adaptadores
│   ├── integration.py            # cliente S2S + outbox + autenticação de entrada
│   ├── schema.sql                # DDL MySQL 8 do banco `gestao_externo`
│   ├── routes/
│   │   ├── public.py             # primeiro acesso e wizard
│   │   └── integration.py        # endpoints /api/v1/integracao/*
│   ├── templates/                # acesso.html, processo.html
│   ├── static/                   # css/app.css, js/app.js
│   ├── requirements.txt
│   ├── Dockerfile
│   └── tests/                    # unittest: segurança, fluxo, integração
├── main_system_patch/            # ALTERAÇÕES ADITIVAS NO PRINCIPAL
│   ├── README.md                 # passo a passo de aplicação (sem sobrescrever)
│   ├── schema_additions.sql      # 3 tabelas de espelho + perfil rh
│   ├── pre_cadastro_routes.py    # require_rh + POST/GET /pre-cadastro
│   ├── integracao_routes.py      # callback S2S + consulta admin + notificação
│   └── frontend_addition.js      # aba RH e painel administrativo (aditivo)
└── scripts/
    ├── seed_documentos.py        # carga dos modelos versionados
    └── limpeza_lgpd.py           # retenção e descarte seguro
```

---

## 4. Comunicação entre aplicações

Autenticação **S2S mTLS/OIDC** (sem segredo estático compartilhado): o chamador obtém um Google ID token com `audience = EXTERNAL_SERVICE_URL` (Metadata Server no Cloud Run) e envia:

```
Authorization: Bearer <id_token com aud da URL de destino>
X-Request-Timestamp: <epoch seconds>
X-Request-Nonce: <uuid v4>
Idempotency-Key: <uuid determinístico da operação>
Content-Type: application/json
```

O receptor valida: assinatura Google, `aud`, `iss`, `exp`, `email` contra allowlist de service accounts (`S2S_ALLOWED_CALLERS`), janela de timestamp (±300s) e unicidade do nonce (tabela `s2s_nonce`, anti-replay). Em ambiente local de testes, `S2S_DEV_MODE=true` permite HMAC com `S2S_DEV_SECRET` **apenas fora de produção**.

**Nenhuma chave de acesso original (`raw_token`) trafega entre sistemas, é salva no banco, em logs, e-mails de terceiros ou payloads de API.** O token nasce no externo, é enviado somente ao e-mail externo do usuário e consumido no primeiro acesso.

Contratos completos em `docs/COMUNICACAO_API.md`.

---

## 5. Persistência (tokens, documentos, auditoria)

- **`gestao_externo` (banco do externo):** `pre_cadastro`, `token_acesso` (somente `token_hash` HMAC-SHA256), `sessao` (`sessao_hash`), `otp_acesso` (`codigo_hash`), `solicitacao_correcao`, `documento_modelo` (imutável por versão + `sha256_conteudo`), `documento_assinado` (`sha256_documento`, `uuid_verificacao`, `receipt_json`), `evento_auditoria` (somente `codigo` do pré-cadastro; sem CPF/token), `controle_tentativas`, `s2s_nonce`, `integracao_outbox`.
- **`gestao_lotacoes` (espelho aditivo):** `pre_cadastro`, `pre_cadastro_documento`, `pre_cadastro_correcao`. Sem FK para o banco externo (fronteira de serviço); vínculo lógico por `codigo_externo` UUID.
- **GCS:** `pre_cadastro/<codigo>/<codigo_modelo>_v<versao>_<uuid>.pdf`, com `sha256` conferido antes e depois do upload; `generation match` quando disponível para evitar sobrescrita.

---

## 6. Fluxo completo e controle de status

| # | Status | Quem | Gatilho |
|---|---|---|---|
| 1 | `PRE_CADASTRO_REALIZADO` | RH (principal) | `POST /pre-cadastro` válido → cria registro no externo via S2S |
| 2 | `CONVITE_ENVIADO` | Externo | Gera token, envia e-mail, registra `convite_enviado` (sem token) no principal |
| 3 | `AGUARDANDO_PRIMEIRO_ACESSO` | Externo | State inicial após envio; token ativo até TTL |
| 4 | `ACESSO_REALIZADO` | Externo | Token validado (uso único) → sessão first-access; token marcado `consumido_em` |
| 5 | `AGUARDANDO_CONFERENCIA` | Externo | Exibe nome/CPF/setor/e-mail externo para conferência |
| 6 | `CORRECAO_SOLICITADA` | Usuário → RH | Usuário solicita correção com justificativa; notifica RH; **bloqueia assinatura**; RH corrige no principal e reemite novo token (invalida sessão/token anteriores) |
| 7 | `AGUARDANDO_ASSINATURA` | Usuário | `confirmar-dados` → documentos versionados liberados para leitura |
| 8 | `ASSINATURA_CONCLUIDA` | Externo | Todos os documentos obrigatórios assinados pelo provedor configurado + OTP verificado + selo SHA-256 |
| 9 | `DOCUMENTOS_ENCAMINHADOS` | Externo → Principal | Outbox entrega payload idempotente; principal persiste espelho + documentos + notifica admins |
| 10 | `AGUARDANDO_ADMINISTRACAO` | Principal | Disponível na consulta administrativa; **aguarda ação humana** |
| 11 | `CADASTRO_INSTITUCIONAL_CONCLUIDO` | Admin (principal) | Criação do e-mail institucional / cadastro definitivo (fora do externo) |
| 12 | `PROCESSO_FINALIZADO` | Admin (principal) | Liberação de perfis e acessos conforme setor/atribuições |

Transições são validadas por `state.py`; qualquer salto inválido retorna `409` e gera evento de auditoria `TRANSICAO_INVALIDA`.

---

## 7. Mecanismos de segurança (mapeados aos requisitos)

| Requisito | Implementação |
|---|---|
| Token CSPRNG exclusivo | `secrets.token_urlsafe(32)` (256 bits) por pré-cadastro |
| Uso único | `UPDATE ... WHERE consumido_em IS NULL` atômico + checagem de `invalidado_em` |
| Validade limitada/configurável | `TOKEN_TTL_MINUTES` (padrão 1440) + `expira_em` no banco |
| Vinculado ao pré-cadastro | FK `token_acesso.pre_cadastro_id` |
| Armazenamento somente hash | `HMAC-SHA256(pepper, raw_token)`; comparação `hmac.compare_digest` |
| Original só na geração | Token existe apenas em memória no instante do envio; nunca logado/retornado |
| Força bruta / reutilização | Rate limit por IP + contador por hash do token, bloqueio após `TOKEN_MAX_TENTATIVAS` e invalidação imediata |
| Reemissão autorizada | `POST /api/v1/integracao/pre-cadastro/<codigo>/reemitir-token` (S2S, após correção ou solicitação RH): invalida todos os tokens e sessões anteriores atomicamente |
| Sessão de primeiro acesso | Cookie `HttpOnly; Secure; SameSite=Strict`, hash no banco, expiração por inatividade (30 min) e absoluta (2h), vínculo a IP/UA, CSRF double-check |
| HTTPS e headers | HSTS, CSP, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff` |
| SQLi / XSS / CSRF | Parâmetros vinculados SQLAlchemy, Jinja2 autoescape + CSP, token CSRF em todas as mutações autenticadas |
| Assinatura com validade jurídica | Separação explícita entre `aceite_registrado_em` e `assinatura_*`; OTP no e-mail externo; PDF com SHA-256, versão, CPF, data/hora, IP, UUID verificável; `SignatureProvider` trocável (interno condicionado a autorização da PGE / gateway oficial) |
| Integridade | `sha256_conteudo` do modelo versionado + `sha256_documento` do PDF selado + verificação pública por `uuid_verificacao` |
| Auditoria | `evento_auditoria` (quem, quando, ação, resultado, IP/UA) + espelho em `historico_alteracoes` no principal, sem dados sensíveis |
| LGPD / retenção | `scripts/limpeza_lgpd.py` purge de tokens/sessões expirados e processos encerrados após `RETENCAO_DIAS`, com log de exclusão |
| Idempotência / retry | `Idempotency-Key` + `integracao_outbox` com reprocessamento seguro e deduplicação por `codigo_externo` |

---

## 8. Plano de implementação por etapas

1. **Etapa A (concluída):** análise da arquitetura atual, decisões de fronteira e desenho do contrato.
2. **Etapa B (concluída):** DDL do banco externo e tabelas de espelho; máquina de status; biblioteca de segurança (token, hash, sessão, CSRF, rate limit, nonce S2S).
3. **Etapa C (concluída):** serviço externo completo (rotas públicas, wizard mobile-first, modelos versionados, PDF selado, OTP, adaptador de assinatura, outbox S2S, notificações).
4. **Etapa D (concluída):** módulos aditivos do Gestão de Lotação (perfil RH, pré-cadastro, callback S2S, consulta admin, notificação) e scripts de carga/limpeza.
5. **Etapa E (concluída):** testes de segurança (token/hash/uso único/expiração/força bruta/CSRF/replay), de fluxo completo e de integração/idempotência.
6. **Etapa F (pendente de validação institucional):** homologar com CGTI/DASTI e PGE a modalidade de assinatura, os modelos jurídicos definitivos e o serviço de e-mail/OTP; ativar `SIGNATURE_PROVIDER` correspondente em produção.

---

## 9. Pendências a confirmar com a PGE (ver `CHECKLIST_PGE.md`)

- Modalidade jurídica exata (ICP-Brasil, gov.br, plataforma PGE) e endpoint/credenciais do gateway.
- Relação oficial de documentos obrigatórios e versões/textos jurídicos aprovados.
- Política de retenção (LGPD) e canal de OTP (e-mail externo ou SMS).
- Service accounts e audiences OIDC para S2S entre Cloud Run.
