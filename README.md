<div align="center">

<img src="docs/assets/queryforge-hero.svg" width="100%" alt="QueryForge — governed AI analytics from natural language to trusted SQL">

# QueryForge

### Governed AI analytics, from natural language to auditable SQL

Turn business questions into safe, traceable SQLite queries—with a semantic layer,
policy enforcement, bounded recovery, and production-friendly delivery interfaces.

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Architecture](#how-it-works) · [Documentation](#documentation)

![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)
![Dialects](https://img.shields.io/badge/SQL-SQLite%20%7C%20DuckDB%20%7C%20PostgreSQL-003B57)
![SQLGlot](https://img.shields.io/badge/SQL%20policy-SQLGlot-6B4FBB)
![Tests](https://img.shields.io/badge/tests-1115%20passed%2C%2025%20skipped-2EA44F)
![Offline acceptance](https://img.shields.io/badge/acceptance-13%2F13-7C3AED)
![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)

</div>

---

QueryForge is a local-first, domain-first AI data analytics platform built around
one principle:
**generated SQL should be governed like application code, not trusted like prose**.

Users create or select a data domain first—such as retail, finance, product, or
the bundled Anime Streaming sample—then onboard that domain's data, review its
semantic contract, and ask questions inside the same governance boundary.
QueryForge combines that workflow with natural-language-to-SQL, AST-level
security, read-only execution, bounded recovery, and complete run artifacts.

> Studio serves local single-user workflows with read-only SQLite analysis by default.

## Product Tour

Studio is a desktop data workspace with persistent navigation, a shared domain
switcher, and light and dark themes. The screenshots below show the running local
interface at a 1440 × 1000 desktop viewport, using the synthetic Anime Streaming
sample. Analysis and history are explicitly labelled as demo data, not live results.

<div align="center">
  <img src="docs/assets/queryforge-studio-domains.png" width="100%" alt="QueryForge Data Domain Center for creating and selecting isolated business contexts">
  <sub>Data Domains · select a business context or create a new one, with the onboarding path in view.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-overview.png" width="100%" alt="QueryForge Studio overview with semantic health, business metrics, and engagement trends">
  <sub>Overview in dark mode · ask a question, inspect sample metrics, and open the semantic workspace.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-semantic.png" width="100%" alt="QueryForge Semantic Studio with searchable entities, an automatically fitted relationship graph, and a read only sample contract inspector">
  <sub>Semantic Studio · explore entities, search metrics, zoom the relationship graph, and inspect the sample contract.</sub>
</div>

<br>

<div align="center">
  <img src="docs/assets/queryforge-studio-analysis.png" width="100%" alt="QueryForge desktop analysis with a demo answer, result chart, generated SQL, and clearly labelled Trust Trace">
  <sub>Ask &amp; Analyze · compare the result chart and SQL beside the evidence panel. Demo provenance stays visible.</sub>
</div>

<details>
<summary>Data sources and run history</summary>

<br>

<img src="docs/assets/queryforge-studio-sources.png" width="100%" alt="QueryForge data source summary, searchable table inventory, and atomic publication workflow">

Data Sources keeps the physical inventory and semantic publication steps together.
CSV and Parquet uploads open the review wizard inside the active domain.

<img src="docs/assets/queryforge-studio-runs.png" width="100%" alt="QueryForge run history with status filters, question search, demo labels, and JSON history export">

Run History supports question and run ID search, status filters, replay, and JSON
export of the active domain's history. Failed and blocked outcomes stay visible.

</details>

## Why QueryForge?

Most NL2SQL demos stop after a model emits a query. QueryForge covers the full
delivery loop:

| Need | QueryForge approach |
| --- | --- |
| Trust the generated SQL | Parse with SQLGlot and enforce a named policy before execution |
| Keep business meaning consistent | Define metrics, dimensions, grain, and join paths in YAML |
| Prevent context from leaking | Scope sources, semantic contracts, policies, and run history to a selected data domain |
| Recover from imperfect output | Reflect, repair, and retry within explicit budgets |
| Handle harder questions | Use bounded schema discovery, a tool loop, and serviceable failure classification |
| Trace what happened | Persist run state, policy decisions, quality evidence, and artifacts |
| Integrate with other tools | Expose CLI, REST/SSE, MCP, gateway, JSON, charts, and HTML reports |
| Start from raw data | Build governed SQLite assets from CSV, Parquet, and paginated JSON APIs |

## Quick Start

### 1. Install

Requirements: **Python 3.11 or 3.12**; Studio uses **Node.js 22**.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
cp -n .env.example .env
```

### 2. Configure a model

Set one provider in `.env`. OpenAI-compatible, Claude, Gemini, Qwen, DeepSeek,
and GLM configurations are included.

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your-api-key
```

Provider defaults and environment-variable mappings live in [`models.yml`](models.yml).

### 3. Run the bundled example

```bash
queryforge --prepare-sample-data

queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --question "Which anime generated the most watch hours?"
```

Try a multi-hop semantic query:

```bash
queryforge \
  --database sample_data/anime_streaming/anime_streaming.sqlite \
  --semantic-model sample_data/anime_streaming/semantic_model.yml \
  --sql-policy sample_data/anime_streaming/sql_policy.yml \
  --question "Compare watch completion and merchandise GMV by anime genre"
```

### Explore QueryForge Studio

Create a domain, upload CSV/Parquet, review semantics and publish. Then query,
inspect SQL and Trust Trace, or replay saved results bound to their data version.

```bash
# Terminal 1: QueryForge API
python -m pip install -e ".[api,assets]"
queryforge --serve-api --api-host 127.0.0.1 --api-port 8000

# Terminal 2: QueryForge Studio
make web-install
make web-dev
```

Open <http://localhost:3000>. Start in **Data Domains**, select the bundled Anime
Streaming example or create a clean domain, then add data inside that domain. If
the Python API is offline, the sample-domain analysis remains explorable with a
deterministic demo response. See the [Studio guide](docs/studio.md).

The desktop workflow is:

1. **Data Domains**: select the sample or create your own business context.
2. **Data Sources**: upload CSV or Parquet, inspect the profile, review the semantic
   contract, and publish. The bundled sample model is read only in Studio.
3. **Semantic Studio**: find entities and metrics and inspect reviewed Join Paths.
4. **Ask & Analyze**: ask a question, switch between a chart and table, and inspect
   the SQL and Trust Trace. Live answers require the Python API and a configured provider.
5. **Run History**: search, filter, export, or replay saved runs in the same domain.

Use the sun or moon control in the top bar to switch themes. Studio remembers the
choice in this browser. Dialogs support keyboard focus navigation and **Esc** to close.

## How It Works

<div align="center">
  <img src="docs/assets/queryforge-flow.svg" width="100%" alt="Animated QueryForge runtime architecture">
</div>

The public lifecycle stays intentionally small:

```text
analysis → candidate → execution → completion → delivery
```

Role-specific agents operate inside those stages. A deterministic router chooses
the path; the model does not control the security boundary.

## SQL Governance

Every generated query passes through an auditable pipeline:

```text
SQL candidate
  → SQLite AST parse
  → single read-only statement
  → table and column scope
  → dangerous-function checks
  → recursive CTE and cross-join checks
  → table, join, and LIMIT budgets
  → measure, filter and active-output checks
  → governed preview
  → execution-boundary revalidation
```

A policy can be as small as:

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

Policy denials return a structured `SQL_SECURITY_ERROR` before SQLite execution.

## Semantic Layer

QueryForge's YAML semantic models give generated SQL business context that raw
schemas cannot provide:

```yaml
metrics:
  - name: watch_hours
    description: Total valid viewing time in hours.
    entity: watch_session
    aggregation: sum
    expression: SUM(fact_watch_session.watch_seconds) / 3600.0
    default_filters:
      - fact_watch_session.is_valid = 1
    owner: audience-analytics
    sensitivity: internal
```

Models define entities, dimensions, measures, grain, relationships and quality
rules. Queries require a validated model by default and auto-discover nearby YAML.
Independent facts aggregate before joining; ratios use declared components, and
each measure follows its event time, unit and reviewed coverage. Change diagnostics
return category contributions, independently reconciled totals and evidence.

Studio onboarding follows:

```text
Create/select domain
  → upload CSV/Parquet
  → review entity, grain, dimensions and measures
  → confirm owner and sensitivity
  → validate physical data and semantic contracts
  → publish data + semantics
```

New domains start with an empty contract. Studio edits single-entity dimensions
and measures; complete relationships, time and units are authored in YAML.
Queries require successful physical publication. Skill prefiltering and
content-version caches reduce unused context; repair and candidate previews have
explicit budgets. History preserves the original domain and data version, while
expired reports can be quarantined for recovery.

Build or incrementally refresh one:

```bash
python scripts/build_semantic_model.py \
  --database warehouse.sqlite \
  --output warehouse.semantic.yml \
  --owner data-platform
```

The generated report separates high-confidence physical evidence from definitions
that need business review. See [Semantic layer authoring](docs/semantic_authoring.md)
and [Semantic contracts](docs/semantic_contracts.md).

The repository also includes a Monday-morning
[semantic drift workflow](.github/workflows/semantic-weekly.yml) that checks schema,
metrics, relationships, Join Paths, and data-quality contracts against a reviewed
baseline.

### Bundled sample domain: Anime Streaming

Anime Streaming is one ready-to-run example data domain, not a product-wide
schema. The dataset is purpose-built for QueryForge and fully synthetic: **370,762
rows**, **15 tables**, **30 declared relationships**, **7 governed Join Paths**, and
**11 business metrics** across content, engagement, subscriptions, advertising,
community, and merchandise.

```mermaid
flowchart LR
  Studio[Studio] --> Anime[Anime]
  Genre[Genre] --- Bridge[Anime–Genre Bridge] --- Anime
  Anime --> Episode[Episode] --> Watch[Watch Session]
  User[User] --> Watch
  User --> Rating[Rating] --> Anime
  User --> Subscription[Subscription]
  Watch --> Ad[Ad Impression]
  User --> Order[Merch Order] --> Item[Order Item]
  Product[Merch Product] --> Item
  Anime --> Product
  User --> Follow[User Follow] --> User

  classDef dimension fill:#111827,stroke:#7c3aed,color:#f9fafb;
  classDef fact fill:#172554,stroke:#22d3ee,color:#f9fafb;
  class Anime,Studio,Genre,Episode,User,Product,Bridge dimension;
  class Watch,Rating,Subscription,Ad,Order,Item,Follow fact;
```

See the [dataset contract](sample_data/anime_streaming/README.md), inspect the
[semantic model](sample_data/anime_streaming/semantic_model.yml), or regenerate
the database and optional CSV exports with
`python sample/generate_anime_streaming.py`.

## Common Workflows

### Preview a plan without executing SQL

```bash
queryforge \
  --plan-mode \
  --question "Compare monthly watch hours by subscription tier"
```

### Enable the complex execution profile

```bash
queryforge \
  --complexity-mode complex \
  --parallel-candidates 3 \
  --question "Explain completion-rate changes by genre, device, and membership tier"
```

### Stream progress or create a report

```bash
queryforge --stream --question "List the top ten anime by watch hours"
queryforge --report --question "Build a report for monthly engagement by genre"
```

### Build a governed data asset

```bash
python -m pip install -e ".[assets]"

python scripts/scaffold_data_asset.py \
  --source events.csv \
  --output events.assets.yml \
  --owner engagement-analytics

# Review the semantic draft and set semantic_model.reviewed: true.
python scripts/build_data_assets.py \
  --config sample_data/data_assets/assets.yml \
  --publish-database .queryforge/demo/analytics.sqlite
```

Every uploaded asset must carry entity semantics. Data and semantics publish
atomically, so a failed metric, relationship, grain, or quality contract rolls the
whole upload back.

### Start the REST API

```bash
python -m pip install -e ".[api]"
queryforge --serve-api --api-host 127.0.0.1 --api-port 8000
```

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H 'content-type: application/json' \
  -d '{
    "question": "List the ten anime with the highest completion rate",
    "database": "sample_data/anime_streaming/anime_streaming.sqlite"
  }'
```

### Start the MCP server

```bash
python -m pip install -e ".[mcp]"
python -m queryforge.interfaces.mcp.server --transport stdio
```

## Interfaces

| Surface | Entry point | Best for |
| --- | --- | --- |
| Studio | `make web-dev` | Data-domain management, visual onboarding, semantic authoring, and governed analysis |
| CLI | `queryforge --question "..."` | Local exploration and engineering workflows |
| REST | `POST /ask` (conversational), `POST /analyze` (planner) | Application integration |
| SSE | `POST /ask/stream` | Progress-aware clients |
| MCP | `queryforge.interfaces.mcp.server` | IDEs and MCP-compatible assistants |
| Gateway | `POST /gateway/webhook` | Stable user/channel session adapters |
| Artifacts | JSON, Vega-Lite, SVG, HTML | Review, sharing, and audit |

## Project Structure

```text
queryforge/
├── cli.py             # Installed CLI implementation
├── application/       # Transport-neutral service facade and resources
├── core/              # Configuration, schemas, workspace paths, observability
├── data_assets/       # Ingestion, quality, lineage, and publication
├── domain/            # SQL policy, semantics, contracts, and skills
├── infrastructure/    # Database adapters, model providers, storage, and tools
├── evaluation/        # Benchmark thresholds and evaluator-side contract rules
├── interfaces/        # CLI-adjacent API, MCP, and gateway adapters
├── orchestration/     # Router, role agents, lifecycle, and state
├── workflow/          # NL2SQL nodes, selection, repair, and reporting
└── bundled_skills/    # Prompt-only skill definitions shipped with the package

evaluation/gold/       # Multi-domain NL2SQL evaluation cases
evaluation/tasks/      # Deterministic agent-benchmark tasks (dev/regression/holdout)
sample_data/           # Ready-to-run SQLite datasets and semantic models
web/                   # QueryForge Studio and local D1/R2 storage
scripts/               # Build, benchmark, evaluation, and acceptance tools
tests/                 # Unit, integration, boundary, and acceptance tests
docs/                  # Architecture and feature documentation
.github/               # CI, semantic drift audit, and contribution templates
```

Dependencies flow inward from interfaces and application code toward domain,
infrastructure, and core contracts.

## Development Checks

```bash
./init.sh             # environment and offline tests
make check            # repository hygiene and full acceptance
make semantic-check   # semantic-model drift
make web-check        # Studio lint, types, build and tests
```

Evaluation separates deterministic governance checks from real-model behaviour.
See the [evaluation guide](docs/nl2sql_evaluation.md) for benchmark commands and result interpretation.

## Documentation

| Topic | Guide |
| --- | --- |
| Architecture | [Agent team architecture](docs/agent_team_architecture.md) |
| Configuration | [Configuration reference](docs/configuration.md) |
| Limits & scale | [Model specs, runtime limits & verified scale](docs/runtime_limits.md) |
| Studio | [Visual workspace and semantic onboarding](docs/studio.md) |
| REST API | [API reference](docs/api_reference.md) |
| MCP | [MCP server](docs/mcp_server.md) |
| Semantic layer | [Semantic contracts](docs/semantic_contracts.md) |
| Semantic authoring | [Build, review, and require semantic models](docs/semantic_authoring.md) |
| Data assets | [Data asset builds](docs/data_assets.md) |
| Evaluation | [NL2SQL evaluation](docs/nl2sql_evaluation.md) |
| Reports | [Report artifacts](docs/report_artifact.md) |
| Subject scoping | [Subject tree](docs/subject_tree.md) |
| Documentation index | [All guides](docs/README.md) |

## Contributing and Security

- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Adopters & case studies](ADOPTERS.md)
- [Changelog](CHANGELOG.md)
- [Apache License 2.0](LICENSE)

## Deployment, Governance & Compliance

- **Operating model**: QueryForge is an **open-source, local-first, bring-your-own-key (BYOK)** software project. It does **not** operate a centralized hosted SaaS service, does not collect user telemetry or business data, and therefore does not involve public hosted-service ICP/algorithm filing.
- **Maintainer & license**: Maintained by the QueryForge open-source maintainers (`lanerchenbuna`, `hengchuanxu1@gmail.com`) under the [Apache License 2.0](LICENSE). Official repository and documentation live on [GitHub](https://github.com/lanerchenbuna/QueryForge).
- **Data residency & model routing**: Database files, query execution, run state, and artifacts remain strictly on the user's local machine or private network. Only prompt context (schema metadata and user questions—never bulk table rows) is sent to the LLM provider configured in `.env` (OpenAI, Anthropic, Gemini, DeepSeek, Qwen, GLM), subject to that provider's service region and compliance terms.
- **Verified scale & boundaries**: Offline CI verifies synthetic datasets up to 15 tables / 370,762 rows (`anime_streaming`, 86 semantic contract checks) alongside `retail_orders` and `support_tickets`. See [Model specs, runtime limits & verified scale](docs/runtime_limits.md) for token caps, concurrency limits, and engine guidance, and [ADOPTERS.md](ADOPTERS.md) to submit real-world case studies.
- **Transport hardening**: Studio binds locally and enforces same-origin requests; analysis permits read-only SQL. For controlled REST/MCP deployments, keep secrets in the gitignored `.env` and configure:
  - `QUERYFORGE_API_KEY`: enable REST/Gateway request authentication.
  - `DATABASE_ALLOWLIST` / `REPORT_ROOT_ALLOWLIST`: restrict data and report roots.
  - `REPORT_RETENTION_DAYS`: set report access lifetime; the default is 30 days.

SSE disconnects cancel cooperatively at execution boundaries. Domain history
preserves its original data version. See [configuration](docs/configuration.md).

## Roadmap

- Database adapters beyond SQLite
- First-class authentication and tenant policy boundaries
- Durable workflow execution and cancellation
- Warehouse-catalog integrations
- Provider-independent usage and cost accounting

Contributions and design discussions are welcome under the [Apache License 2.0](LICENSE).
