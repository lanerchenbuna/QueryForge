# Model Specifications, Runtime Limits & Verified Scale

This document summarizes QueryForge's default model configurations, token and execution budgets, concurrency boundaries, and verified dataset scale. All limits below reflect the actual defaults enforced in code rather than aspirational targets.

## 1. Default Models & Token Budgets

Default provider mappings live in [models.yml](../models.yml) and can be overridden via `.env` variables (`OPENAI_MODEL`, `DEEPSEEK_MODEL`, etc.).

| Provider | Default Model | Adapter Type | Upstream Context Window (Ref.) | QueryForge Per-Call Token Cap | QueryForge Per-Run Token Cap | Output `max_tokens` Policy | Structured JSON Mode |
| --- | --- | --- | --- | ---: | ---: | --- | --- |
| `openai` (default) | `gpt-4.1-mini` | `openai_compatible` | Up to 1M tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (not hardcoded; `temperature=0.1`) | Native `response_format: json_object` |
| `claude` | `claude-sonnet-4-6` | `claude` | Up to 200K tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (`temperature=0.1`) | Prompt-enforced JSON (`supports_response_format=False`) |
| `gemini` | `gemini-3.5-flash` | `gemini` (OpenAI-compat) | Up to 1M tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (`temperature=0.1`) | Native `response_format: json_object` |
| `deepseek` | `deepseek-v4-flash` | `openai_compatible` | Up to 128K tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (`temperature=0.1`) | Native `response_format: json_object` |
| `qwen` | `qwen-plus` | `openai_compatible` | Up to 128K–1M tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (`temperature=0.1`) | Native `response_format: json_object` |
| `glm` | `glm-5.1` | `openai_compatible` | Up to 128K tokens | 20,000 est. tokens | 100,000 est. tokens | Provider default (`temperature=0.1`) | Native `response_format: json_object` |

Notes:
- **Upstream context windows** are provider-published reference capacities and may vary by provider tier or region.
- **QueryForge-side token caps** are enforced atomically by `BudgetManager` (`queryforge/orchestration/tools/budget.py`, `DEFAULT_PER_CALL.max_estimated_tokens = 20_000` and `DEFAULT_LIMITS.max_estimated_tokens = 100_000`) before each model call reserves budget.
- **Accuracy & latency benchmarks**: Real-model accuracy (`semantic_correctness_rate`) and latency (`p50_latency_ms` / `p95_latency_ms`) depend on the chosen provider, model snapshot, and schema complexity. See [Evaluation Guide](nl2sql_evaluation.md) for reproducible benchmark commands (`--skill-mode auto --parallel-candidates 1 --repeat 3`).

## 2. Concurrency, Retries & Resource Limits

All workflow, planner, and transport defaults enforced in code:

| Area | Setting / Parameter | Default | Scope / Notes |
| --- | --- | ---: | --- |
| **Analysis Planner** | `AnalysisExecutor.max_workers` | `4` | Thread-pool concurrency for independent DAG steps sharing one `BudgetManager` lock |
| **Analysis Planner** | `AnalysisExecutor.max_steps` | `32` | Maximum steps allowed in a single validated `AnalysisPlan` |
| **Analysis Planner** | `AnalysisExecutor.max_replans` | `2` | Bounded replanning attempts when a metric slice returns no data |
| **Analysis Planner** | `AnalysisExecutor.lease_ttl_seconds` | `60.0 s` | Step execution lease TTL for durable journal resume |
| **SQL Workflow** | `WorkflowRunner.max_retries` | `2` | Maximum repair/regenerate retries after SQL execution or reflection failure |
| **Parallel Candidates** | `parallel_candidates` | `1` | Disabled by default; setting `N > 1` multiplies generation calls & token usage by `N` |
| **Parallel Preview** | `parallel_max_preview` / `parallel_preview_limit` | `2` / `20` rows | At most 2 candidates previewed (`10 s` timeout each); duplicates/invalid SQL do not consume preview budget |
| **Tool Loop** | `tool_loop_max_rounds` / `tool_loop_timeout_seconds` | `5` / `30 s` | Opt-in bounded read-only schema/value exploration (`preview_limit = 20`) |
| **Global Tool Budget** | `max_tool_calls` | `64` / run (`1` / call) | Atomic reservation in `BudgetManager` |
| **SQL Execution Timeout** | `max_sql_duration_ms` | `30,000 ms` / call (`120,000 ms` / run) | Enforced via SQLite progress handler / backend cancellation |
| **Model Call Deadline** | `model_deadline_ms` | `120,000 ms` | Remaining wall-clock budget forwarded to the LLM HTTP client timeout |
| **Result Payload Cap** | `max_output_rows` / `max_output_bytes` | `1,000` rows / `2 MB` | Prevents oversized query results from overflowing memory or LLM context |
| **SSE Streaming** | `STREAMING_EVENT_BUFFER_SIZE` | `100` events | Per-stream bounded event buffer; client disconnects trigger cooperative cancellation |
| **Reports & MCP** | `REPORT_MAX_ROWS` / `REPORT_MAX_CHARTS` / `REPORT_RETENTION_DAYS` | `50` / `3` / `30 d` | Retention bounded to `1–3650` days; `MCP_HISTORY_LIMIT = 20` |

### Database Engine Concurrency Boundaries

| Backend | Connection Mode | Concurrency Profile & Recommended Use |
| --- | --- | --- |
| **SQLite** (default) | Local read-only URI (`mode=ro`) | Best for local-first single-user Studio, embedded CLI, and low-concurrency read workloads; not suited for multi-tenant concurrent writes |
| **DuckDB** (`queryforge[duckdb]`) | Local read-only embedded file | Strong single-process OLAP aggregation speed; DuckDB enforces single-writer / read-only multi-reader file locking within a host |
| **PostgreSQL** (`queryforge[postgres]`) | Network read-only session (`default_transaction_read_only=on`) | Recommended backend for multi-user REST/MCP deployments requiring concurrent read isolation and warehouse-scale tables |

## 3. Verified Scale & Reference Workloads

QueryForge's offline acceptance suite (`make check`, `make semantic-check`) continuously verifies three bundled synthetic business domains:

| Dataset | Tables | Total Rows | Largest Fact Tables | Semantic & Evaluation Coverage |
| --- | ---: | ---: | --- | --- |
| `anime_streaming` | 15 | 370,762 | `fact_watch_session` (150,000), `fact_ad_impression` (80,000), `fact_rating` (40,000), `fact_merch_order_item` (37,500), `fact_user_follow` (24,000) | Multi-hop star + bridge schema; **86** semantic contract checks; 5 reference SQL queries; 120 multi-domain gold cases + 18 cross-dialect SQLite/DuckDB/PostgreSQL cases |
| `retail_orders` | 6 | 2,264 | `fact_order_item` (1,214), `fact_order` (480) | Governed order/store/product semantic model used in regression & holdout agent benchmarks |
| `support_tickets` | 6 | 1,082 | `fact_ticket` (420), `fact_csat_response` (260), `fact_ticket_sla_breach` (0) | Explicitly tests empty-table / data-absence handling and honest `partial` / `data_absent` outcomes |

### Practical Scope Boundaries

- **Well-suited today**: Local analyst workstations, departmental BI semantic layers (tens of tables, dozens of governed metrics), governed NL2SQL APIs/MCP tools over SQLite, DuckDB, or read-only PostgreSQL replicas.
- **Not yet turnkey out of the box**: High-concurrency multi-tenant SaaS with centralized RBAC/row-level security (RLS) pushdown, distributed multi-node job scheduling, or unindexed petabyte-scale ad-hoc scans without warehouse query governance.
