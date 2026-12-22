# Contratos de Comunicação — S2S e Fluxo Público

## 1. Autenticação entre sistemas (S2S)

**Direção:** Gestão de Lotação → Sistema Externo (pré-cadastro, correção, reemissão, status final) e Sistema Externo → Gestão de Lotação (convite enviado, correção solicitada, conclusão com documentos).

Cabeçalhos obrigatórios em toda chamada `/api/v1/integracao/*`:

| Cabeçalho | Descrição |
|---|---|
| `Authorization: Bearer <id_token>` | Google OIDC ID token emitido para a **audience** da URL de destino (`EXTERNAL_SERVICE_URL` ou `MAIN_SERVICE_URL`), obtido via Metadata Server do Cloud Run |
| `X-Request-Timestamp` | Unix epoch em segundos; rejeitado se divergência > 300s |
| `X-Request-Nonce` | UUID v4 único; rejeitado em repetição (anti-replay) |
| `Idempotency-Key` | UUID estável por operação lógica; reenvios com a mesma chave retornam a resposta original sem duplicar registros |

Receptor valida `aud`, `iss`, `exp`, `email` do token contra `S2S_ALLOWED_CALLERS` (service accounts autorizadas). Em desenvolvimento/testes, `S2S_DEV_MODE=true` + `S2S_DEV_SECRET` habilita HMAC-SHA256 equivalente (`Authorization: HMAC <hex>`), **bloqueado se `APP_ENV=producao`**.

Nenhuma resposta S2S contém `raw_token`, `token_hash`, `sessao_hash` ou `codigo_hash`.

---

## 2. Principal → Externo

### `POST /api/v1/integracao/pre-cadastro`
Cria o pré-cadastro, gera a chave e dispara o convite.

```json
{
  "codigo": "uuid-do-pre-cadastro",
  "nome": "Maria Aparecida da Silva",
  "cpf": "12345678901",
  "setor_sigla": "CGTI",
  "setor_nome": "Coordenadoria de Gestão Estratégica e TI",
  "email_externo": "maria.silva@exemplo.com",
  "criado_por": "rh@pge.pr.gov.br"
}
```
Resposta `201`: `{ "success": true, "codigo": "...", "status": "CONVITE_ENVIADO", "expira_em": "2026-12-23T12:00:00Z" }`.

### `PATCH /api/v1/integracao/pre-cadastro/<codigo>`
Aplicação de correção de dados pelo RH no principal. Invalida tokens/sessões ativos e reemite novo convite.

```json
{ "nome": "...", "cpf": "12345678901", "setor_sigla": "CGTI", "setor_nome": "...", "email_externo": "...", "resolvido_por": "rh@pge.pr.gov.br", "resposta": "Setor corrigido" }
```

### `POST /api/v1/integracao/pre-cadastro/<codigo>/reemitir-token`
Solicitação autorizada de nova chave (invalida imediatamente a anterior e todas as sessões).

### `POST /api/v1/integracao/pre-cadastro/<codigo>/status`
Espelha status geridos pelo principal (`AGUARDANDO_ADMINISTRACAO`, `CADASTRO_INSTITUCIONAL_CONCLUIDO`, `PROCESSO_FINALIZADO`).

---

## 3. Externo → Principal

### `POST /integracao/pre-cadastro/convite-enviado`
```json
{ "codigo": "...", "status": "CONVITE_ENVIADO", "expira_em": "...", "data_convite": "..." }
```

### `POST /integracao/pre-cadastro/correcao`
```json
{ "codigo": "...", "justificativa": "Setor de lotação incorreto", "solicitado_em": "..." }
```

### `POST /integracao/pre-cadastro/conclusao`
Payload idempotente gerado pelo `integracao_outbox`:

```json
{
  "codigo": "...",
  "nome": "...",
  "cpf": "12345678901",
  "setor_sigla": "CGTI",
  "email_externo": "...",
  "status": "DOCUMENTOS_ENCAMINHADOS",
  "concluido_em": "2026-12-22T15:30:00-03:00",
  "documentos": [
    {
      "codigo_modelo": "TERMO_CONFIDENCIALIDADE",
      "titulo": "Termo de Confidencialidade",
      "versao": "1.0",
      "modalidade": "PGE_GATEWAY",
      "sha256_documento": "<64 hex>",
      "gcs_path": "pre_cadastro/<codigo>/...pdf",
      "uuid_verificacao": "<uuid>",
      "assinada_em": "...",
      "receipt": { "...": "comprovante do provedor" }
    }
  ],
  "auditoria": [
    { "evento": "DADOS_CONFIRMADOS", "resultado": "SUCESSO", "created_at": "..." }
  ]
}
```
O principal valida `sha256`, deduplica por `codigo` + `codigo_modelo`, persiste o espelho, registra em `historico_alteracoes`, atualiza status para `AGUARDANDO_ADMINISTRACAO` e notifica os administradores (`acessos_sistema.perfil IN ('administrador','master')`) via Gmail API.

---

## 4. Rotas públicas do externo (sem autenticação prévia)

| Método e rota | Finalidade | Proteção |
|---|---|---|
| `GET /` | Tela inicial de acesso (institucional, orientações, aviso LGPD) | CSP, sem dados pessoais |
| `POST /api/v1/acesso/validar-token` | Valida chave única; consome token e emite cookie de sessão | rate limit IP + contador por hash, comparação HMAC constant-time |
| `GET /api/v1/processo` | Dados do pré-cadastro da sessão e documentos disponíveis | sessão HttpOnly + CSRF em mutações |
| `POST /api/v1/processo/confirmar-dados` | Confirmação dos dados | sessão + CSRF |
| `POST /api/v1/processo/solicitar-correcao` | Abre pendência e notifica RH | sessão + CSRF |
| `POST /api/v1/processo/enviar-otp` / `verificar-otp` | Fator extra de posse do e-mail externo | rate limit por sessão |
| `POST /api/v1/processo/aceitar-documento` | Registra **leitura + aceite** (distinto de assinatura) | sessão + CSRF + OTP |
| `POST /api/v1/processo/assinar-documento` | Invoca `SignatureProvider` configurado e gera PDF selado | sessão + CSRF + OTP + provedor configurado |
| `GET /api/v1/processo/documento/<modelo>` | PDF assinado/versãoPIs anterior para visualização | sessão |
| `GET /verificar/<uuid>` | Verificação pública de autenticidade/integridade (somente hash + status) | rate limit |
| `POST /api/v1/processo/encerrar` | Encerra sessão | sessão + CSRF |

**Erros genéricos:** chave inválida/expirada/usada sempre retorna a mesma mensagem (`"Link de acesso inválido ou expirado. Solicite um novo convite ao RH."`) e HTTP `400`, sem revelar CPF, nome, status do token ou motivo exato.
