# QueryForge Architecture

## Runtime Shape

```text
CLI / REST-SSE / MCP / Gateway
              |
              v
        AgentService
              |
              v
      Router + Orchestrator
              |
              v
analysis -> candidate -> execution -> completion -> delivery
              |
              v
       WorkflowRunner
  schema -> SQL -> policy -> execute -> reflect/repair -> output
              |
              v
 DatabaseTool + SQLGlot AST policy
```

Every public transport reaches one of **two** application services:

- `AgentService` for `/ask`, `/ask/stream`, `/plan`, MCP and the Gateway webhook. The
  router classifies the request; the orchestrator manages stages, artifacts, state and
  delivery; `WorkflowRunner` generates and executes the single governed query.
- `AnalysisPlannerService` for `/analyze` and `queryforge --analyze`. It builds a
  `AnalysisPlan` from governed metrics, validates it with `PlanValidator`, executes it
  through `AnalysisExecutor` on the same tool registry, and composes an evidence-backed
  answer.

`WorkflowRunner` is therefore the SQL kernel for the conversational path, **not** the
only execution kernel: the planner path reaches `DatabaseTool` through
`ToolRegistry`. Both paths share `DatabaseTool` and the SQLGlot AST policy as their
execution boundary and their safety invariants; the orchestration above them differs.

## Five Stages

| Stage | Responsibility | Main outputs |
| --- | --- | --- |
| `analysis` | Clarify the request, retrieve context, map schema and semantics | analysis, knowledge, schema artifacts |
| `candidate` | Generate or repair SQL and apply Governance | candidate, policy, optional selector artifacts |
| `execution` | Run one governed read-only statement | result or controlled failure |
| `completion` | Data QA, optional visualization/report, operational readiness | QA, chart/report, ops artifacts |
| `delivery` | Persist final state and return stable response metadata | delivery report |

Role agents are stage-local implementations, not additional public workflow stages.
This keeps the observable state machine short while preserving traceability.

## Safety Invariants

- `DatabaseTool` is the only formal SQL execution boundary.
- Both candidate Governance and `DatabaseTool` evaluate SQLGlot AST policy.
- SQL must be one read-only query and may be constrained by table, column, function,
  CTE, result-size, table-count, join-count, and CROSS JOIN rules.
- Metadata and SQL review are direct read-only paths; they never execute generated SQL.
- Failures produce `blocked`, `failed`, or `degraded` artifacts rather than bypassing
  governance.

## Adaptive Work

Simple requests use the single-candidate path. Complexity routing may enable bounded
tool discovery and two concurrent SQL candidates. Plan mode omits execution but keeps
analysis, candidate governance, completion metadata, and delivery.

Sessions, Subject Tree, streaming, reports, vector retrieval, and MCP are adapters or
bounded extensions around the same service and safety boundary.

## Runtime Artifacts

```text
.queryforge/runs/<run_id>/
├── state.json
├── artifacts/
│   ├── routing_decision.json
│   ├── analysis_request.json
│   ├── schema_plan.json
│   ├── sql_candidate.json
│   ├── governance_report.json
│   ├── qa_report.json
│   └── delivery_report.json
└── logs/
```

Artifacts may be `valid`, `warning`, `blocked`, or `degraded`. Session memory stores
structured context only and never result rows.

## Module Responsibilities

- `application`: stable facade, validated options, direct use cases, read-only resources,
  and event streaming.
- `orchestration`: routing, five-stage lifecycle, artifacts, quality gates, sessions.
- `workflow`: SQL nodes, reflection loop, candidate selection, reports.
- `domain`: semantic model, operational contracts, security policy, prompt skills.
- `infrastructure`: SQLite, model providers, storage, and database tools.
- `interfaces`: CLI-facing API, REST/SSE, MCP, and Gateway transports.

### Internal Package Boundaries

```text
application/
├── agent_service.py   # ask/plan/stream orchestration facade
├── options.py         # request contracts and budget validation
├── resources.py       # schema, metric, history, preview, health resources
├── direct_tasks.py    # metadata and static SQL-review routes
└── event_stream.py

domain/semantic/
├── schemas.py              # strict semantic and contract data structures
├── model.py                # loading, physical validation, matching, Join Path resolution
├── sql_ast_index.py        # dialect normalization, AST scope index, SQL signatures
├── query_spec_compiler.py  # governed QuerySpec compilation across SQLite/DuckDB/PostgreSQL
├── sql_validator.py        # deterministic AST business-semantics validator
├── contract_validator.py
└── subject.py

data_assets/
├── models.py               # declarative asset contracts
├── sources.py              # CSV, Parquet, JSON API adapters
├── transforms.py           # normalization, quality, watermark helpers
└── pipeline.py             # build transaction and publication coordination

orchestration/
├── gates.py                # deterministic stage-gate evaluation
├── quality.py              # artifact payload validation
├── planner/                # plan validation, executor, executor_models, executor_diagnostics
└── orchestrator/           # lifecycle and delivery coordination

evaluation/
├── answer_extraction.py    # payload adapters, evidence lookup, numeric traceability
├── task_checks.py          # fixed-name checks and failure classification
├── usage_and_aggregation.py # token/cost accounting and report aggregation
└── evaluator.py            # isolated per-task scoring and report recomputation
```

## Legacy Compatibility Shims & Deprecation Schedule

Top-level compatibility shims from the pre-modular layout emit `DeprecationWarning` on import via `queryforge/_compat.py` during the `0.1.x`–`0.2.x` migration window and are scheduled for physical removal in **QueryForge `0.3.0`**.

| Deprecated Namespace | Canonical Replacement | Kind | Removal Target |
|---|---|---|---|
| `queryforge.agent` | `queryforge.workflow` | Package shim | `0.3.0` |
| `queryforge.agent_team` | `queryforge.orchestration` | Package shim | `0.3.0` |
| `queryforge.api` | `queryforge.interfaces.api` | Package shim | `0.3.0` |
| `queryforge.db` | `queryforge.infrastructure.db` | Package shim | `0.3.0` |
| `queryforge.gateway` | `queryforge.interfaces.gateway` | Package shim | `0.3.0` |
| `queryforge.mcp` | `queryforge.interfaces.mcp` | Package shim | `0.3.0` |
| `queryforge.models` | `queryforge.infrastructure.models` | Package shim | `0.3.0` |
| `queryforge.schemas` | `queryforge.core.schemas` | Package shim | `0.3.0` |
| `queryforge.security` | `queryforge.domain.security` | Package shim | `0.3.0` |
| `queryforge.semantic` | `queryforge.domain.semantic` | Package shim | `0.3.0` |
| `queryforge.service` | `queryforge.application` | Package shim | `0.3.0` |
| `queryforge.skills` | `queryforge.domain.skills` | Package shim | `0.3.0` |
| `queryforge.storage` | `queryforge.infrastructure.storage` | Package shim | `0.3.0` |
| `queryforge.config` | `queryforge.core.config` | Root module shim | `0.3.0` |
| `queryforge.observability` | `queryforge.core.observability` | Root module shim | `0.3.0` |

### Migration & Removal Gates

1. **Zero internal usage**: All modules under `queryforge/`, `scripts/`, and new tests must import exclusively from canonical namespaces. `tests/test_legacy_imports.py` statically parses the repository AST to block any internal regression back to legacy shim paths.
2. **Observable deprecation warnings**: External callers running Python with `-Wd` or `PYTHONWARNINGS=default` receive a `DeprecationWarning` naming the exact canonical replacement module and target removal version (`0.3.0`).
3. **`0.3.0` cutover checklist**: Delete the 13 `queryforge/<shim>/` directories, `queryforge/config.py`, `queryforge/observability.py`, and `queryforge/_compat.py`, and convert `tests/test_legacy_imports.py` to assert `ModuleNotFoundError` for retired paths.
