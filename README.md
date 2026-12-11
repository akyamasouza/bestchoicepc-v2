<div align="center">

# 🖥️ BestChoice PC Backend v2 — Motor de Ranking & Build Optimizer

[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.167+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0_Async-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)](https://www.sqlalchemy.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![Ruff](https://img.shields.io/badge/Ruff-Lint-D7FF64?style=for-the-badge&logo=ruff&logoColor=black)](https://docs.astral.sh/ruff/)
[![Mypy](https://img.shields.io/badge/Mypy-Strict-2A6DB2?style=for-the-badge)](https://mypy-lang.org/)

**Plataforma de recomendação de hardware e montagem de PCs completos aderente ao mercado brasileiro.**  
*Projetado como Monólito Modular em Python (FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16 + `pg_trgm`).*

[Visão Geral](#-visão-geral-bento-dashboard) • [Arquitetura](#-arquitetura-do-sistema) • [Execução Docker](#-execução-segura-em-docker) • [Endpoints](#-serviços-e-endpoints-principais) • [Validação](#-validação-e-testes)

</div>

---

## ⚡ Visão Geral (Bento Dashboard)

<table>
<tr>
<td width="50%" valign="top">

### 🏛️ Arquitetura & Infraestrutura
Monólito modular com fonte única de verdade em **PostgreSQL 16** e fila assíncrona nativa via `FOR UPDATE SKIP LOCKED`, eliminando Redis e duplicação de modelos.

- **API HTTP**: FastAPI + Pydantic v2 com erros padronizados em **RFC 7807** (`application/problem+json`)
- **Worker Assíncrono**: Processamento de jobs (`sync_offers`, `recompute_ranking`, `refresh_technical_sources`) e agendador periódico
- **Migrations**: Alembic assíncrono (`0001` a `0004`) com extensão `pg_trgm` e índice GIN para matching fuzzy
- **Segurança**: Rotas admin protegidas por `X-API-Key` (`hmac.compare_digest`), CORS configurável e rate limit via `slowapi`

</td>
<td width="50%" valign="top">

### 📊 Ranking Multi-Benchmark Versionado
Cada recálculo gera um `RankingRun` imutável em escala `0..100` com nível de confiança (`direct`, `anchored`, `spec_estimated`) para as 6 categorias:

- **CPU**: TechPowerUp + PassMark + bônus de cache 3D (`X3D`) + longevidade de socket (`AM5` > `LGA1851` > `LGA1700` > `AM4`)
- **GPU**: Tom's Hardware + PassMark + scores por resolução (`1080p`, `1440p`, `4K`) com curva não-linear de VRAM e DLSS/AV1
- **PSU**: Cybenetics + eficiência + suporte a **ATX 3.0/3.1 (`12V-2x6`)** + penalidade para Tier `E/F`
- **SSD / RAM / Placa-mãe**: TLC+DRAM vs QLC, latência efetiva `ns` + dual-channel, e headroom de VRM/M.2/PCIe

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 🧩 Compatibilidade & Build Optimizer
Motor determinístico de regras combinado com otimização de builds completas por orçamento total:

- **Bloqueios**: Socket, geração DDR e slots DIMM, M.2 NVMe, potência mínima da fonte (`* 1.35`) e PSUs Tier `E/F` > 350W
- **Alertas**: Headroom de VRM, GPU >= 300W sem ATX 3.x, PCIe x8 em slot 3.0 e RAM single-channel
- **Otimizador**: Fronteira de Pareto + Beam Search por plataforma (`AM4/DDR4`, `AM5/DDR5`, `LGA`)
- **Estratégias**: `best_value_now`, `balanced`, `upgrade_path` e modo *Upgrade Advisor* via `owned_parts`

</td>
<td width="50%" valign="top">

### 🔄 Ingestão Plugável & Mercado BR
Pipeline em cascata priorizando resolução determinística antes de acionar IA:

- **Saúde de Mercado**: Classifica SKUs em `active`, `sparse`, `stale` e exclui `dead_retail` do ranking padrão
- **Conectores**: `TelegramConnector` (Telethon), `CybeneticsConnector`, `SsdTesterConnector` e feed JSON de benchmarks
- **Matching**: SKU exato → Alias exato → `pg_trgm` com guardrail de variantes (`4060` ≠ `4060 Ti`, `5600` ≠ `5600X3D`)
- **IA Fallback**: OpenRouter com Structured Output, retry/backoff, circuit breaker e limite diário

</td>
</tr>
</table>

---

## 🧭 Arquitetura do Sistema

```mermaid
flowchart LR
    Client["Cliente / Swagger (/docs)"] --> API["FastAPI (api)"]
    API --> DB[("PostgreSQL 16 + pg_trgm")]
    API -->|"Enfileira job"| DB
    Worker["Worker (SKIP LOCKED + Cron)"] -->|"Consome jobs"| DB
    Worker --> TG["TelegramConnector"]
    Worker --> Tech["Cybenetics / SSD-Tester"]
    Worker -.->|"Fallback ambiguo"| LLM["OpenRouter (Circuit Breaker)"]
```

- **Acesso HTTP Local**: `http://localhost:8000`
- **Swagger UI (OpenAPI)**: `http://localhost:8000/docs`

---

## 🐳 Execução Segura em Docker

Configure `.env` a partir de [`.env.example`](.env.example), ajustando `ADMIN_API_KEY` e, opcionalmente, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` e `OPENROUTER_API_KEY`. Nunca versione `.env` ou a pasta `.telegram/`.

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

Para atualizar apenas `api` ou `worker` sem recriar o banco:

```powershell
docker compose up -d --build --no-deps api worker
```

> O serviço `worker` monta `./.telegram:/app/.telegram` para preservar a sessão autenticada do Telegram entre reinicializações.

### Carga Inicial (Catálogo v1 + Preços Demo)

```powershell
uv run python -m bestchoice.seeds.import_v1_data
uv run python -m bestchoice.seeds.seed_demo_prices
```

### Operações Administrativas (`X-API-Key`)

```powershell
$headers = @{ "X-API-Key" = "dev-admin-key-change-me" }
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/admin/ranking/recompute" -Headers $headers -ContentType "application/json" -Body '{"version":"2.0.0"}'
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/admin/ingestion/sync" -Headers $headers -ContentType "application/json" -Body '{"connector":"telegram","limit":20}'
```

---

## 🔌 Serviços e Endpoints Principais

| Serviço / Rota | Função | Acesso / Porta |
| --- | --- | --- |
| **`postgres`** (`postgres:16-alpine`) | Catálogo, rankings, métricas de mercado e fila `ingestion_jobs` | `5432` |
| **`api`** (`uvicorn`) | `GET /v1/components/{category}`, `POST /v1/builds/validate`, `POST /v1/builds/recommend` | `8000` (HTTP) |
| **`worker`** (`bestchoice.worker`) | Consome `sync_offers`, `recompute_ranking`, `refresh_technical_sources` | Interno |

Para acompanhar ou encerrar os containers:

```powershell
docker compose ps
docker compose logs -f worker
docker compose down
```

---

## ✅ Validação e Testes

```powershell
uv run pytest
uv run ruff check src tests
uv run mypy src
```
