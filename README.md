# Sistema Externo de Pré-Cadastro e Assinatura Eletrônica — PGE/PR

Solução independente e integrada ao **DATAPGE – Gestão de Lotação (v2.3)** para conduzir o primeiro acesso, a conferência de dados cadastrais e a assinatura dos documentos obrigatórios exigidos pela PGE/PR antes da criação da conta institucional.

**Decisões homologadas com o solicitante:**
- Assinatura eletrônica via **adaptador configurável** (`A_DEFINIR` por padrão → bloqueia; `PGE_GATEWAY` para plataforma oficial; `ACEITE_QUALIFICADO` interno somente com aprovação jurídica formal).
- **Banco separado** (`gestao_externo`) + **tabelas de espelho aditivas** no `gestao_lotacoes`.

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `docs/` | Análise da arquitetura atual, arquitetura proposta, contratos S2S e checklist de homologação PGE |
| `external_app/` | Serviço Flask independente (API + UI mobile-first + segurança + PDF selado + outbox) |
| `main_system_patch/` | Arquivos **novos** para adicionar ao Gestão de Lotação (perfil RH, pré-cadastro, callback S2S, consulta admin, frontend) — sem sobrescrever arquivos existentes |
| `scripts/` | Carga versionada dos modelos de documentos e limpeza LGPD |

## Documentação principal
- [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md) — análise do sistema atual, arquitetura, pastas, banco, fluxo de 12 status e segurança.
- [`docs/COMUNICACAO_API.md`](docs/COMUNICACAO_API.md) — contratos S2S (OIDC/HMAC, timestamp, nonce, idempotência) e rotas públicas.
- [`docs/CHECKLIST_PGE.md`](docs/CHECKLIST_PGE.md) — pendências jurídicas/institucionais antes de ativar assinatura em produção.
- [`main_system_patch/README.md`](main_system_patch/README.md) — instruções exatas de aplicação aditiva no Gestão de Lotação.

## Teste local sem service accounts (ideal antes de configurar o GitHub/Cloud)

O modo de desenvolvimento inclui **caixa de e-mail local** (`dev_mailbox.jsonl`, ignorada pelo git) para receber o link de convite e o código OTP sem Gmail API nem service accounts, e **HMAC local** para autenticar as chamadas S2S.

```powershell
$PY = 'C:\Users\BruNo\AppData\Local\Programs\Python\Python312\python.exe'
& $PY -m pip install -r external_app/requirements.txt pytest

# Testa o bloqueio seguro padrão (SIGNATURE_PROVIDER=A_DEFINIR)
& $PY scripts/simular_fluxo_local.py

# Testa o fluxo completo com assinatura simulada (apenas local!)
& $PY scripts/simular_fluxo_local.py --assinatura-simulada

# Suíte de testes automatizados
& $PY -m pytest -q external_app/tests
```

Para rodar a aplicação web localmente (UI em `http://localhost:8081`), copie `.env.example` para `.env`, ajuste os segredos locais e execute:

```powershell
# Carregar .env na sessão PowerShell (exemplo)
Get-Content .env | Where-Object { $_ -match '=' -and -not $_.StartsWith('#') } | ForEach-Object {
  $k,$v = $_ -split '=',2; [Environment]::SetEnvironmentVariable($k,$v,'Process')
}
& $PY -m external_app.app
```

> **Aviso:** `S2S_DEV_MODE=true`, `DEV_MAILBOX=true` e `SIGNATURE_ALLOW_INTERNAL=true` são exclusivos de desenvolvimento/teste. `validate_production_config()` falha fechada se `APP_ENV=producao` com esses modos ativos ou sem `SECRET_KEY`/`TOKEN_PEPPER`.

## Publicação no GitHub (fase de testes)

Recomenda-se **repositório privado** (o projeto manipula CPF, PDFs assinados e auditoria):

```powershell
git init
git add .
git commit -m "feat: sistema externo de pre-cadastro e assinatura (testes locais)"
gh auth login
gh repo create gestao-externo --private --source=. --remote=origin --push
```

Se preferir criar o repositório pelo site, use `git remote add origin <URL> && git push -u origin main`.
Nunca comite `.env`, `dev_mailbox*.jsonl`, `*.db` ou `storage*/` — já protegidos pelo `.gitignore`.

### Página online no GitHub Pages (demonstração estática)

Os arquivos `docs/index.html`, `docs/app.css` e `docs/app.js` contêm uma **demonstração estática** da interface e das 5 etapas do fluxo, sem backend e sem validade jurídica, própria para GitHub Pages:

1. Após o push, acesse `https://github.com/BrunoScrock/gestao-externo/settings/pages`.
2. Em **Build and deployment → Source**, selecione `Deploy from a branch`.
3. Escolha `main` e a pasta `/docs`, clique em **Save**.
4. A página ficará disponível em `https://brunoscrock.github.io/gestao-externo/`.

> O GitHub Pages **não executa Flask/Python**: para o fluxo real (tokens, banco, PDF assinado e API S2S) é necessário implantar `external_app/` em Cloud Run (ou executar localmente conforme a seção anterior).

Para subir o serviço externo localmente:

```powershell
$env:AUTO_CREATE_SCHEMA='true'
$env:DATABASE_URL='sqlite:///./dev_externo.db'
$env:S2S_DEV_MODE='true'
$env:S2S_DEV_SECRET='segredo-local'
$env:SECRET_KEY='chave-local'
$env:TOKEN_PEPPER='pepper-local'
$env:SIGNATURE_PROVIDER='A_DEFINIR'
& $PY -m external_app.app
```

> Em `AUTO_CREATE_SCHEMA=true` o SQLAlchemy cria o schema em SQLite para desenvolvimento. Em produção, aplicar `external_app/schema.sql` no Cloud SQL MySQL 8 (`gestao_externo`).

## Variáveis de ambiente essenciais (produção)

| Variável | Descrição |
|---|---|
| `APP_ENV=producao` | Ativa falha fechada de configuração |
| `DB_USER`, `DB_PASS`, `DB_NAME=gestao_externo`, `DB_CONNECTION_NAME` | Cloud SQL via Unix socket |
| `SECRET_KEY`, `TOKEN_PEPPER` | Segredos no Secret Manager (pepper do HMAC de tokens/sessões) |
| `EXTERNAL_URL`, `MAIN_API_URL`, `ALLOWED_ORIGINS` | URLs dos serviços e CORS restrito |
| `S2S_ALLOWED_CALLERS`, `S2S_ALLOWED_AUDIENCES` | Service accounts e audiences OIDC |
| `GMAIL_TOKEN_JSON`, `EMAIL_SENDER` | Gmail API OAuth2 (convite, OTP, notificações) |
| `GCS_BUCKET` | Bucket dos PDFs assinados (`pre_cadastro/<codigo>/...`) |
| `TOKEN_TTL_MINUTES`, `TOKEN_MAX_TENTATIVAS`, `TOKEN_IP_MAX_TENTATIVAS`, `TOKEN_LOCKOUT_MINUTES` | Política da chave de uso único |
| `SIGNATURE_PROVIDER`, `PGE_SIGNATURE_API_URL`, `PGE_SIGNATURE_API_TOKEN`, `SIGNATURE_ALLOW_INTERNAL` | Modalidade de assinatura homologada |
| `RETENCAO_DIAS` | Política LGPD (`scripts/limpeza_lgpd.py`) |

## Status dos testes

`13 passed` (`pytest -q external_app/tests`):
- Segurança: CPF completo, token CSPRNG/HMAC sem texto puro, uso único atômico, expiração, força bruta por hash e por IP, vínculo de sessão a IP/UA, CSRF, anti-replay/timestamp/assinatura S2S.
- Fluxo: convite → primeiro acesso → solicitação de correção → correção e reemissão (invalidando anterior) → confirmação → OTP → **aceite registrado ≠ assinatura** → bloqueio por `A_DEFINIR` → assinatura selada → SHA-256 do PDF → verificação pública → outbox idempotente ao principal.
- Integração: validações de entrada, duplicidade de CPF, idempotência, reemissão, reprocessamento e sincronização de status.

## Regra fundamental

O Gestão de Lotação permanece como **autoridade** de usuários, perfis, permissões e acessos institucionais. O sistema externo apenas conduz até `AGUARDANDO_ADMINISTRACAO` e entrega os documentos assinados; **nenhuma conta ou acesso institucional é criado ou liberado automaticamente**.
