# BestChoice PC Backend v2

Plataforma de recomendação de hardware e montagem de PCs, organizada em monólito modular com três serviços:

- [`src/bestchoice/main.py`](src/bestchoice/main.py): API FastAPI, documentação OpenAPI e validação/otimização de builds;
- [`src/bestchoice/worker.py`](src/bestchoice/worker.py): worker assíncrono com fila `SKIP LOCKED` no PostgreSQL e agendador periódico;
- [`alembic/`](alembic/): migrations versionadas do PostgreSQL 16 (`pg_trgm`, catálogo, ranking, mercado e ingestão).

O acesso HTTP local padrão está em **http://localhost:8000** e a documentação interativa em **http://localhost:8000/docs**.

## Execução segura em Docker

Configure `.env` a partir de [`.env.example`](.env.example), ajustando `ADMIN_API_KEY` e, opcionalmente, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` e `OPENROUTER_API_KEY`. Nunca versione `.env` ou a pasta `.telegram/`.

Para subir PostgreSQL 16, API (com `alembic upgrade head` automático) e Worker:

```powershell
docker compose up -d --build
```

Para renovar apenas `api` ou `worker` sem recriar o banco:

```powershell
docker compose up -d --build --no-deps api worker
```

> O `worker` monta `./.telegram:/app/.telegram` para reutilizar a sessão autenticada do Telegram entre reinicializações.

Para popular o catálogo base (datasets da v1) e preços de demonstração no PostgreSQL local:

```powershell
uv run python -m bestchoice.seeds.import_v1_data
uv run python -m bestchoice.seeds.seed_demo_prices
```

As rotas administrativas (`/v1/admin/*`) exigem o header `X-API-Key` validado em tempo constante contra `ADMIN_API_KEY`. A chave do OpenRouter e as credenciais do Telegram permanecem exclusivamente no servidor/worker. Todas as respostas de erro seguem **RFC 7807 (`application/problem+json`)**.

Para disparar o recálculo de ranking ou sincronização manual via API:

```powershell
$headers = @{ "X-API-Key" = "dev-admin-key-change-me" }
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/admin/ranking/recompute" -Headers $headers -ContentType "application/json" -Body '{"version":"2.0.0"}'
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/admin/ingestion/sync" -Headers $headers -ContentType "application/json" -Body '{"connector":"telegram","limit":20}'
```

Para validar o código localmente sem depender de containers:

```powershell
uv run pytest
uv run ruff check src tests
uv run mypy src
```

Para acompanhar ou encerrar os containers:

```powershell
docker compose logs -f worker
docker compose logs -f api
docker compose down
```

### Serviços e Endpoints Principais

| Serviço / Rota | Função | Porta / Acesso |
| --- | --- | --- |
| **`postgres`** (`postgres:16-alpine`) | Banco relacional, `pg_trgm` e fila `ingestion_jobs` | `5432` |
| **`api`** (`uvicorn`) | Catálogo `/v1/components/{category}`, `/v1/builds/validate`, `/v1/builds/recommend` | `8000` (HTTP) |
| **`worker`** (`bestchoice.worker`) | Consome jobs (`sync_offers`, `recompute_ranking`, `refresh_technical_sources`) | Interno |

Para confirmar o estado e o ambiente ativo nos containers em execução:

```powershell
docker exec bestchoicepc-v2-api-1 printenv APP_ENV
docker compose ps
```
