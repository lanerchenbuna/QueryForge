<div align="center">

<img src="docs/assets/queryforge-logo.svg" width="76" height="76" alt="QueryForge logo">

# QueryForge

### Governed AI analytics — from natural language to proved SQL and reconciled diagnosis

Turn business questions into safe, auditable analytical queries and evidence-backed monthly change diagnoses across **SQLite**, **DuckDB**, and **PostgreSQL**.

[简体中文](README.zh-CN.md) · [Product tour](#product-tour) · [Quick start](#quick-start) · [Architecture](#how-it-works) · [Documentation](#documentation)

![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Dialects](https://img.shields.io/badge/Engines-SQLite%20%7C%20DuckDB%20%7C%20PostgreSQL-1F6F3F)
![SQLGlot](https://img.shields.io/badge/AST%20Policy-SQLGlot-313131)
![Semantic Checks](https://img.shields.io/badge/Semantic%20Contracts-86%2F86-46926B)
![Tests](https://img.shields.io/badge/Tests-1142%20passed%2C%2025%20skipped-2EA44F)
![Offline Acceptance](https://img.shields.io/badge/Acceptance-13%2F13-181818)
![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)

<br>

<img src="docs/assets/queryforge-hero.svg" width="100%" alt="QueryForge — governed AI analytics from natural language through deterministic AST and semantic gates to verified evidence">

</div>

---

QueryForge is a local-first, domain-first AI data analytics platform built around a single engineering invariant:
**deterministic gates outrank models — generated SQL is governed like production code, never trusted like prose.**

Analysts start by selecting or creating an isolated **data domain** (such as retail commerce, support operations, or the bundled Anime Streaming showcase), publish data alongside a reviewed semantic contract, and ask metric or diagnostic questions inside that boundary. Every query passes through `DatabaseTool`, AST security enforcement, business-semantic proof, and addressable `EvidenceStore` verification before an answer can claim `success`.

> Studio targets local single-user workflows with read-only SQLite execution and domain-isolated D1/R2 persistence by default; CLI and programmatic workflows additionally support read-only DuckDB and PostgreSQL adapters.

## Product Tour

QueryForge Studio is a desktop analytical workspace built on a two-layer light/dark visual system (`Geist` + `Geist Mono`, strict Tailwind type & radius scales, hairline architectural surfaces, and keyboard-first controls). The captures below render the live local interface at a **1440 × 1000** Retina viewport over the synthetic Anime Streaming domain, where offline sample walkthroughs remain explicitly badged as **DEMO**.

<div align="center">
  <img src="docs/assets/queryforge-studio-domains.png" width="100%" alt="QueryForge Data Domains view for creating and switching isolated business contexts">
  <sub><b>Data Domains</b> · Create or switch isolated business contexts with explicit four-step semantic onboarding.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-overview.png" width="100%" alt="QueryForge Studio Overview showing 86/86 contract health, governed KPIs, and editorial governance promise">
  <sub><b>Overview</b> · Launch governed queries, inspect 86/86 contract checks, and monitor workspace runtime health.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-semantic.png" width="100%" alt="QueryForge Semantic Studio with entity search, auto-fitted relationship graph, and contract inspector">
  <sub><b>Semantic Studio</b> · Browse entities, search business metrics, inspect safe Join Paths, and audit grain and ownership contracts.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-analysis.png" width="100%" alt="QueryForge Ask & Analyze view with semantic verification tier badge, multi-metric chart switcher, generated SQL, CSV export, and Trust Trace">
  <sub><b>Ask &amp; Analyze</b> · Switch plotted measures, compare charts beside auditable SQL and right-aligned tabular rows, copy CSV, and verify every Trust Trace artifact.</sub>
</div>

<details>
<summary><b>Inspect Data Sources &amp; Run History screenshots</b></summary>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-sources.png" width="100%" alt="QueryForge Data Sources view with physical table inventory and atomic publication pipeline">
  <sub><b>Data Sources</b> · Filter physical tables, review semantic coverage, and onboard CSV or Parquet files atomically.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-runs.png" width="100%" alt="QueryForge Run History view with status filters, search, provenance badges, and JSON export">
  <sub><b>Run History</b> · Audit passed and blocked runs, replay version-pinned snapshots with zero model calls, and export JSON trails.</sub>
</div>

</details>

## Why QueryForge?

Most NL2SQL prototypes stop the moment an LLM emits a `SELECT` string. QueryForge governs the entire analytical lifecycle:

| Analytical risk | QueryForge deterministic mechanism |
| --- | --- |
| **Silent scope widening** (dropped dates, `excluding` filters, or `NULL` clauses) | Binds one `AnalysisRequest` up front (continuous calendar windows, declared `filter_values`, mandatory `NULL` predicates) and blocks unresolved qualifiers for clarification before SQL runs |
| **Unsafe or write-capable SQL** | Single execution boundary (`DatabaseTool`) parses AST via SQLGlot, enforces read-only statements, table/column allowlists, join/row budgets, and read-only engine connections |
| **Inconsistent metric formulas or fan-out joins** | `SemanticSQLValidator` and `QuerySpecCompiler` prove declared metric expressions, ratio components, independent fact aggregation, and reviewed many-to-one Join Paths |
| **Hallucinated "Why did X change?" explanations** | Routes monthly MoM/YoY change questions across `/ask`, `/ask/stream`, `/analyze`, and Studio through `AnalysisPlannerService` — reconciling category deltas against independent period totals, correcting false directional premises, and citing `[1][2]` evidence IDs |
| **Opaque trust badges in the UI** | Separates `Reconciled diagnosis` and `Semantic verified` answers from unbound `Policy checked · Unbound SQL` table queries and `DEMO` fixtures |
| **Cross-domain leakage** | Isolates sources, semantic contracts, SQL policies, session memory, and version-pinned history snapshots per `domain_id` |

## Quick Start

### 1. Install

Requirements: **Python 3.11 or 3.12**; QueryForge Studio requires **Node.js 22.13+**.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
cp -n .env.example .env
```

Optional extras can be installed selectively (`pip install -e ".[api,mcp,assets,duckdb,postgres,vector]"` or `make install-all`).

### 2. Configure a model provider

Configure one LLM provider in `.env` (OpenAI-compatible, Claude, Gemini, Qwen, DeepSeek, and GLM are pre-mapped in [`models.yml`](models.yml)):

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-api-key
```

### 3. Run governed CLI queries & change diagnosis

```bash
queryforge --prepare-sample-data

# Single-step governed NL2SQL
queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --question "Which anime generated the most watch hours?"

# Multi-hop semantic query with explicit policy enforcement
queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --semantic-model sample_data/anime_streaming/semantic_model.yml \
  --sql-policy sample_data/anime_streaming/sql_policy.yml \
  --question "Compare watch completion and merchandise GMV by anime genre"
```

### 4. Launch QueryForge Studio

```bash
# Terminal 1: Governed Python API (optional; Studio falls back to labelled demo mode when offline)
python -m pip install -e ".[api,assets]"
queryforge --serve-api --api-host 127.0.0.1 --api-port 8000

# Terminal 2: QueryForge Studio
make web-install
make web-dev
```

Open <http://localhost:3000>:

1. **Data Domains** — pick the bundled Anime Streaming domain or create an isolated business domain.
2. **Data Sources** — upload CSV or Parquet, inspect bounded column profiles, complete mandatory semantic review, and publish data + semantics atomically.
3. **Semantic Studio** — search entities and metrics, zoom/fit the relationship graph, and inspect safe Join Paths.
4. **Ask & Analyze** — submit questions (`⌘Enter`), switch plotted metrics, inspect reconciled monthly change diagnoses with `[1]` citations, copy SQL or CSV, and verify Trust Trace evidence.
5. **Run History** — filter passed/blocked runs, replay immutable version-bound snapshots, or export JSON audit logs.

## How It Works

<div align="center">
  <img src="docs/assets/queryforge-flow.svg" width="100%" alt="QueryForge governed runtime lifecycle">
</div>

Every transport enters through `AgentService` or `AnalysisPlannerService` and follows five deterministic phases:

```text
01 analysis (bind & route) → 02 candidate (compile / propose) → 03 governance gate (AST + semantic proof) → 04 execution (DatabaseTool RO) → 05 completion & delivery (reconcile + Trust Trace)
```

Code decides every security, semantic, reconciliation, and terminal-outcome gate (`succeeded`, `needs_clarification`, `blocked`, `partial`, `failed`, `cancelled`). Models may propose SQL; they never declare verification success.

## SQL & Semantic Governance

### Read-only AST policy (`SQLPolicyEngine`)

```yaml
version: 1
name: anime_streaming
allowed_tables:
  - fact_watch_session
  - dim_anime
require_limit: true
max_limit: 500
max_tables: 2
max_joins: 1
allow_cross_join: false
```

Write/DDL statements, multi-statement payloads, dangerous functions, recursive CTEs, cross joins, unauthorized tables/columns, and budget overruns are rejected with a structured `SQL_SECURITY_ERROR` before database execution.

### Operational semantic contracts (`SemanticModel`)

```yaml
metrics:
  - name: watch_hours
    description: Total valid viewing time in hours.
    entity: watch_session
    aggregation: sum
    expression: SUM(fact_watch_session.watch_seconds) / 3600.0
    default_filters:
      - fact_watch_session.is_valid = 1
    allowed_dimensions: [calendar.month, anime.title, watch_session.device]
    time_field: fact_watch_session.watch_date_key
    owner: engagement-analytics
    sensitivity: internal
```

- **Reviewed categorical slices**: Dimensions can declare `filter_values` (for example `[Web, App, In-Store]`) so natural exclusions like `net revenue excluding Web` or `不含 Web` bind deterministically, while unknown regions or ambiguous time windows fail closed into clarification.
- **Multi-fact & ratio safety**: Independent facts aggregate at their own grain before joining on conformed dimensions; ratios compute declared `numerator` / `denominator` components rather than averaging pre-aggregated ratios.
- **Autonomous monthly change diagnosis**: Asking *"Why did net revenue increase in March 2024?"* runs zero LLM calls — it queries independent period totals and category breakdowns via `DatabaseTool`, verifies zero reconciliation residual, flags directional premise mismatches (`-1,280.05` / `-10.60%`), checks comparable historical windows for anomalies, and links every finding to `EvidenceStore` IDs.

Scaffold, validate, or monitor drift from the CLI:

```bash
# Build or refresh a semantic model from an existing SQLite database
python scripts/build_semantic_model.py \
  --database warehouse.sqlite \
  --output warehouse.semantic.yml \
  --owner data-platform

# Check schema, contract, and quality drift against a reviewed baseline
make semantic-check
```

### Bundled showcase domain: Anime Streaming

The repository ships with **Anime Streaming** (**370,762 rows**, **15 tables**, **30 relationships**, **7 governed Join Paths**, **11 business metrics**, and **86/86 operational contract checks**) plus auxiliary benchmark domains (`retail_orders` and `support_tickets`):

```mermaid
flowchart LR
  Studio[Studio] --> Anime[Anime]
  Genre[Genre] --- Bridge[Anime-Genre Bridge] --- Anime
  Anime --> Episode[Episode] --> Watch[Watch Session]
  User[User] --> Watch
  User --> Rating[Rating] --> Anime
  User --> Subscription[Subscription]
  Watch --> Ad[Ad Impression]
  User --> Order[Merch Order] --> Item[Order Item]
  Product[Merch Product] --> Item
  Anime --> Product
  User --> Follow[User Follow] --> User

  classDef dimension fill:#1f1f1f,stroke:#46926b,color:#f7f7f8;
  classDef fact fill:#272727,stroke:#86c3a3,color:#f7f7f8;
  class Anime,Studio,Genre,Episode,User,Product,Bridge dimension;
  class Watch,Rating,Subscription,Ad,Order,Item,Follow fact;
```

## Common Workflows

```bash
# Preflight a plan and validate SQL/semantics without executing against the database
queryforge --plan-mode --question "Compare monthly watch hours by subscription tier"

# Stream real-time progress frames (SSE event protocol v1) or emit a static HTML report
queryforge --stream --question "List the top ten anime by watch hours"
queryforge --report --question "Build a report for monthly engagement by genre"

# Onboard CSV/Parquet assets with mandatory semantic validation and atomic rollback
python scripts/scaffold_data_asset.py --source events.csv --output events.assets.yml --owner engagement-analytics
python scripts/build_data_assets.py --config sample_data/data_assets/assets.yml --publish-database .queryforge/demo/analytics.sqlite

# Start the MCP server over stdio for IDE and agent integrations
python -m queryforge.interfaces.mcp.server --transport stdio
```

## Interfaces

| Surface | Entry point | Primary use case |
| --- | --- | --- |
| **Studio** | `make web-dev` | Domain-first visual onboarding, semantic review, reconciled diagnosis, and Trust Trace inspection |
| **CLI** | `queryforge --question "..."` | Local exploration, plan preflight, streaming, and CI scripting |
| **REST API** | `POST /ask`, `POST /analyze` | Conversational NL2SQL, deterministic multi-step plans, and report management |
| **SSE Stream** | `POST /ask/stream` | Event-protocol-v1 progress frames with cooperative disconnect cancellation |
| **MCP Server** | `queryforge.interfaces.mcp.server` | Governed read-only tools for Claude Desktop, Cursor, and MCP clients |
| **Gateway** | `POST /gateway/webhook` | Session-bound chat and webhook integrations |

## Project Architecture

QueryForge follows an inward-pointing hexagonal / clean domain layout:

```text
queryforge/
├── cli.py                 # Canonical CLI entry point (`queryforge`)
├── interfaces/            # Transport adapters: FastAPI REST/SSE, MCP server, webhook gateway
├── application/           # Transport-neutral facades: AgentService, AnalysisPlannerService, DirectTaskExecutor
├── orchestration/         # Deterministic router, role agents, quality gates, planner DAG, durable journal/resume
├── workflow/              # Reflective NL2SQL nodes, date parser, candidate selector, repair loop, HTML/Vega reports
├── domain/                # Core truth: SQLPolicyEngine, SemanticSQLValidator, Bound AnalysisRequest, EvidenceStore
├── data_assets/           # CSV/Parquet/API ingestion, physical profiling, lineage, atomic publication
├── infrastructure/        # Read-only DB adapters (SQLite/DuckDB/PostgreSQL), LLM providers, history & LanceDB stores
├── evaluation/            # Frozen benchmark thresholds and result/source contract comparators
├── core/                  # Configuration, typed schemas, workspace path resolution, span/token observability
└── bundled_skills/        # Curated prompt-only analytical skills shipped with the package

web/                       # QueryForge Studio (Next.js / React 19 / Vinext + local Miniflare D1/R2)
├── app/design-system.css  # Two-layer color tokens (Core -> Light/Dark), Tailwind type scale, spacing & motion
├── app/studio/            # Modular views (Domains, Overview, Sources, Semantic, Ask, Diagnosis, Runs) & modals
└── tests/                 # Protocol v1 SSE, publication gate, diagnosis citation, chart, and SSR tests

sample_data/               # Deterministic SQLite datasets, semantic YAML models, drift baselines, and policies
evaluation/                # Multi-domain & cross-dialect gold sets, Tier-1..3 agent tasks, diagnostic & v3 suites
scripts/                   # Semantic builders, paired benchmark runners, and CI hygiene gates (see scripts/README.md)
docs/                      # Architecture, API, semantic contract, evaluation guides, and docs/reviews/ audit logs
tests/                     # 1,142 offline unit, contract, dialect, security, and end-to-end regression tests
```

## Verification & Quality Gates

```bash
./init.sh             # Environment check + full offline unittest suite (1,142 tests)
make check            # Repository hygiene (542+ files, link/secret scan) + 13/13 offline acceptance gates
make semantic-check   # Sample semantic-model drift & 86/86 operational contract checks
make web-check        # Studio ESLint + TypeScript + production build + 37/37 Node tests
```

Offline Tier-1/Tier-2 benchmarks verify deterministic governance, candidate filtering, and REST/MCP contracts without API spend. Live Tier-3 LLM benchmarks require explicit credentials and a funded account — see the [Evaluation Guide](docs/nl2sql_evaluation.md).

## Documentation

| Area | Guide |
| --- | --- |
| Documentation index | [All guides & runnable demos](docs/README.md) |
| Architecture | [Agent team & runtime architecture](docs/agent_team_architecture.md) |
| Database engines | [SQLite, DuckDB & PostgreSQL adapters](docs/database_adapters.md) |
| Studio | [Desktop workspace & mandatory semantic onboarding](docs/studio.md) |
| Semantic contracts | [Operational rules, ratios, bound requests & change diagnosis](docs/semantic_contracts.md) |
| Semantic authoring | [Scaffold, review, publish & monitor drift](docs/semantic_authoring.md) |
| REST & SSE API | [HTTP endpoints, error codes & report retention](docs/api_reference.md) |
| MCP server | [Expose governed tools to MCP clients](docs/mcp_server.md) |
| Data assets | [Atomic CSV, Parquet & JSON API ingestion](docs/data_assets.md) |
| Evaluation | [Tier-1..3 benchmarks, paired ablations & replay tools](docs/nl2sql_evaluation.md) |
| Limits & scale | [Model specs, runtime limits & verified scale](docs/runtime_limits.md) |
| Configuration | [Environment variables, providers & transport allowlists](docs/configuration.md) |
| Engineering scripts | [CLI utilities & benchmark scripts](scripts/README.md) |

## Deployment, Data Privacy & Compliance

- **Operating model**: QueryForge is an **open-source, local-first, bring-your-own-key (BYOK)** software project released under the [Apache License 2.0](LICENSE). It operates no centralized hosted SaaS service and collects zero telemetry.
- **Data residency & LLM prompt scope**: Databases, read-only SQL execution, session state, and generated artifacts stay on your machine or private network. Deterministic `/analyze` plans and monthly change diagnoses make **zero LLM calls**. On generative NL2SQL paths (`/ask`), prompt context sent to your configured provider in `.env` contains schema/semantic metadata, the user question, and bounded execution sample rows (up to 20 returned rows during `ReflectNode` quality checks) — evaluate provider regions and data sensitivity before connecting production PII tables.
- **Transport hardening**: Studio binds to loopback (`127.0.0.1`) and rejects cross-origin browser requests. For network REST/SSE/Gateway/MCP deployments, keep secrets in the gitignored `.env` and configure `QUERYFORGE_API_KEY`, `DATABASE_ALLOWLIST`, `REPORT_ROOT_ALLOWLIST`, and `REPORT_RETENTION_DAYS` (30 days default).

## Roadmap

- Configurable result-sample redaction / opt-out for `ReflectNode` and unified row-cap enforcement across unbound queries
- Deduplicated, multi-domain live NL2SQL & diagnostic benchmark expansion
- First-class multi-user authentication and tenant-scoped RBAC policy boundaries
- External warehouse catalog synchronization (dbt / Iceberg / Unity metadata import)
- Provider-normalized measured token & cost ledger across streaming and batch runs

## Community & Governance

- [Contributing guide](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Adopters](ADOPTERS.md) · [Changelog](CHANGELOG.md) · [Apache License 2.0](LICENSE)
