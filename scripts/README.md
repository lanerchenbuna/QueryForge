# QueryForge Utility & Engineering Scripts

Command-line tools for building semantic assets, running deterministic or live
benchmarks, and enforcing repository quality gates. Run every script from the
repository root using the project virtual environment (`.venv/bin/python`).

## 1. Semantic Layer & Data Asset Builders

| Script | Purpose |
| --- | --- |
| [`build_semantic_model.py`](build_semantic_model.py) | Infer, validate, and atomically publish a governed `semantic_model.yml` from a SQLite database |
| [`semantic_model_tool.py`](semantic_model_tool.py) | Validate physical schema references, operational contracts, and export Markdown summaries |
| [`check_semantic_drift.py`](check_semantic_drift.py) | Compare a database and semantic YAML against a reviewed baseline (`make semantic-check`) |
| [`scaffold_data_asset.py`](scaffold_data_asset.py) | Generate a mandatory-semantic upload contract draft from CSV or Parquet files |
| [`build_data_assets.py`](build_data_assets.py) | Ingest CSV, Parquet, or JSON APIs and publish tables plus semantics atomically |

## 2. Evaluation & Paired Benchmarks

| Script | Purpose |
| --- | --- |
| [`benchmark_agent.py`](benchmark_agent.py) | Run Tier-1 (offline governance), Tier-2 (integration), or Tier-3 (live LLM) agent benchmarks |
| [`benchmark_runners.py`](benchmark_runners.py) | Isolated workspace configuration and deterministic `ScriptedModel` harness |
| [`evaluate_sql.py`](evaluate_sql.py) | Multi-domain, cross-dialect NL2SQL result-equivalence and policy-recall evaluator |
| [`run_paired_benchmark.py`](run_paired_benchmark.py) | Repeated A/B paired evaluation for parallel-candidate and skill-routing ablations |
| [`audit_paired_benchmark.py`](audit_paired_benchmark.py) | Verify provenance digests and pair completeness on paired benchmark artifacts |
| [`benchmark_phase_a.py`](benchmark_phase_a.py) | Offline latency and model-call budget baseline for the single-query kernel |
| [`benchmark_phase_bc.py`](benchmark_phase_bc.py) | Offline model-call budget gate for Tool Loop and parallel-candidate extensions |
| [`generate_nl2sql_gold.py`](generate_nl2sql_gold.py) | Deterministically regenerate `evaluation/gold/nl2sql_multidomain.jsonl` |
| [`generate_context_gold.py`](generate_context_gold.py) | Regenerate multi-turn and context-dependent evaluation fixtures |
| [`freeze_live_tasks.py`](freeze_live_tasks.py) | Pin task digests and result contracts for `evaluation/live_tasks_v3/` |
| [`freeze_diagnostic_tasks.py`](freeze_diagnostic_tasks.py) | Pin two-period reconciliation and diagnostic tasks under `evaluation/diagnostics/` |
| [`prepare_bird_mini_dev.py`](prepare_bird_mini_dev.py) | Convert external BIRD Mini-Dev SQLite benchmarks into QueryForge JSONL + physical semantic YAML |

## 3. Repository Hygiene & End-to-End Acceptance

| Script | Purpose |
| --- | --- |
| [`check_repository.py`](check_repository.py) | Verify required files, UTF-8 encoding, broken Markdown links, secret patterns, and sample DB integrity |
| [`run_acceptance.py`](run_acceptance.py) | Execute the 13-stage offline acceptance suite (`make check` / `make acceptance`) |
| [`check_local_studio.py`](check_local_studio.py) | Disposable offline end-to-end check over real Studio HTTP routes, D1/R2, SSE cancellation, and replay |
| [`check_studio_http.mjs`](check_studio_http.mjs) | Node HTTP smoke probe for local Studio endpoints |
| [`demo_phase2.py`](demo_phase2.py) | Offline walkthrough of multi-step orchestration, artifacts, and report output |
