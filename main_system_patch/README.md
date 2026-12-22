# Alterações aditivas no Gestão de Lotação (DATAPGE v2.3)

**Princípio:** nenhuma das 14 tabelas ou rotas existentes é removida, substituída ou modificada. Os arquivos desta pasta são **novos** e devem ser incorporados sem sobrescrever código existente.

## 1. Banco de dados (`gestao_lotacoes`)
Executar `schema_additions.sql`:
- `pre_cadastro` (espelho do processo, com `codigo_externo` UUID)
- `pre_cadastro_documento` (PDFs assinados recebidos, SHA-256, UUID de verificação, recibo)
- `pre_cadastro_correcao` (pendências abertas/solvidas)
- `s2s_nonce_integracao` (anti-replay dos callbacks S2S)
- Perfil `rh`: cadastrar em `acessos_sistema` (`perfil = 'rh'`, e-mail `@pge.pr.gov.br`). Nenhuma alteração de coluna é necessária.

## 2. Backend (`backend/`)
Copiar:
- `pre_cadastro_routes.py` → `backend/modules/pre_cadastro/routes.py`
- `integracao_routes.py` → `backend/modules/pre_cadastro/integracao.py`
- Criar `backend/modules/pre_cadastro/__init__.py` vazio.

Em `backend/main.py`, **adicione** logo após `app.register_blueprint(termos_bp)` (linhas ~143-145):

```python
from modules.pre_cadastro.routes import criar_blueprint as criar_pre_cadastro_bp
from modules.pre_cadastro.integracao import criar_blueprint as criar_integracao_bp
app.register_blueprint(criar_pre_cadastro_bp(
    get_db_engine=get_db_engine,
    get_request_user=get_request_user,
    check_user_access=check_user_access,
    log_historico=log_historico,
    enviar_email=enviar_email_gmail_api,
))
app.register_blueprint(criar_integracao_bp(
    get_db_engine=get_db_engine,
    get_request_user=get_request_user,
    check_user_access=check_user_access,
    log_historico=log_historico,
    enviar_email=enviar_email_gmail_api,
))
```

> Não alterar `require_admin`, `require_master` nem `verify_caller`: os novos blueprints aplicam suas próprias verificações (`require_rh` e `exigir_externo`). O `before_request` existente continua exigindo Bearer OIDC em todas as rotas privadas.

## 3. Frontend (`frontend/`)
Copiar `frontend_addition.js` → `frontend/static/js/js.pre_cadastro.js` e incluir em `frontend/templates/index.html`:
```html
<script src="/static/js/js.pre_cadastro.js?v=1.0"></script>
```
Expor `window.openRHPreCadastroModal()` no menu para perfis `rh`/`administrador`/`master` e `window.openAdminPreCadastroModal()` no Painel Admin para `administrador`/`master`.

## 4. Variáveis de ambiente (Cloud Run do principal)
| Variável | Finalidade |
|---|---|
| `EXTERNAL_APP_URL` | URL pública do serviço externo (ex.: `https://gestao-externo-...run.app`) |
| `S2S_ALLOWED_AUDIENCES` | Audience do ID token do principal (URL do principal) |
| `S2S_EXTERNAL_CALLERS` | Service account do Cloud Run externo (e-mail, separado por vírgula) |
| `S2S_DEV_MODE` / `S2S_DEV_SECRET` | Apenas testes locais (nunca `true` em produção) |

## 5. Rotas adicionadas
| Método e rota | Permissão | Finalidade |
|---|---|---|
| `GET /pre-cadastro` | `rh`, `administrador`, `master` | Lista paginada de pré-cadastros |
| `POST /pre-cadastro` | `rh`, `administrador`, `master` | Valida CPF completo/setor/duplicidade, chama externo e registra espelho |
| `POST /pre-cadastro/<id>/corrigir` | `rh`, `administrador`, `master` | Corrige dados, invalida chave antiga e reemite convite |
| `POST /pre-cadastro/<id>/reemitir-token` | `rh`, `administrador`, `master` | Reemite chave autorizada |
| `GET /pre-cadastro/<id>` | `rh`, `administrador`, `master` | Detalhes, documentos, correções e auditoria |
| `GET /admin/pre-cadastro` e `/admin/pre-cadastro/<id>` | `administrador`, `master` | Consulta administrativa de documentos assinados e pendências |
| `POST /integracao/pre-cadastro/convite-enviado`, `/correcao`, `/status`, `/conclusao` | S2S (OIDC/HMAC + nonce) | Recebe eventos do sistema externo |

**Nota sobre criação de conta institucional:** permanece integralmente no fluxo administrativo existente (`/servidores`, `/procuradores`, `/acessos`, `/permissoes`). O callback de conclusão apenas atualiza o status para `AGUARDANDO_ADMINISTRACAO` e notifica os administradores; não cria nem libera acessos.
