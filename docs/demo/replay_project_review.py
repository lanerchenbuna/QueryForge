"""Offline observations for the 2026-12-30 project review.

Run from the repository root with python -B -m docs.demo.replay_project_review.
No provider is configured. Success means the observations were collected.
"""

import argparse
import json
from collections import Counter
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from queryforge.application import AgentOptions, AgentService
from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.domain.security import load_sql_policy
from queryforge.infrastructure.db.adapters import open_database
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from queryforge.workflow.workflow_runner import WorkflowRunner
from scripts.benchmark_agent import load_datasets
from scripts.benchmark_runners import ScriptedModel, isolated_config


def today():
    return date(2024, 12, 31)


def emit(**record):
    print(json.dumps(record, ensure_ascii=False, allow_nan=False))


def reference(dataset, sql):
    policy, source = load_sql_policy(dataset["sql_policy"])
    with open_database(dataset["database"]) as connection:
        return DatabaseTool(connection, policy, policy_source_path=source).execute_sql(sql)


class LocalModel(ScriptedModel):
    """Check the reflection input locally without logging the prompt."""

    sample = None

    def generate_json(self, prompt):
        if "Evaluate whether the SQL and result" in prompt:
            raw = prompt.partition("Execution result summary:")[2].lstrip()
            if raw:
                summary, _ = json.JSONDecoder().raw_decode(raw)
                self.sample = summary.get("sample_rows")
        return super().generate_json(prompt)


def ask(dataset, question, sql, count):
    with TemporaryDirectory() as folder:
        config = isolated_config(dataset, Path(folder))
        model = LocalModel(sql)
        service = AgentService(
            config_loader=lambda **_: config,
            runner_factory=partial(WorkflowRunner, today_provider=today),
            llm_factory=lambda _: model,
        )
        result = service.ask(question, AgentOptions(
            database=config.database_path, semantic_model_path=config.semantic_model_path,
            sql_policy_path=config.sql_policy_path, orchestration_state_root=config.orchestration_state_root,
            complexity_mode="simple", parallel_candidates=count, max_retries=0,
            history_top_k=0, enable_vector_kb=False, vector_top_k=0,
        ))
        return result, model.sample


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def replay_gold(count):
    """Check unchanged reference SQL, excluding probes and multi-turn tasks."""
    cases = jsonl("evaluation/gold/nl2sql_multidomain.jsonl")
    keys = {(c["question"], c.get("expected_sql") or c.get("policy_probe_sql")) for c in cases}
    selected = [c for c in cases if c["expected_outcome"] == "query" and not c["follow_up_context"]]
    totals, unique = Counter(), {}
    for case in selected:
        question, sql = case["question"], case["expected_sql"]
        expected = reference(case, sql)
        result, _ = ask(case, question, sql, count)
        same = result.get("columns") == expected.columns and result.get("rows") == expected.rows
        status = result["status"]
        verdict = (result.get("semantic_validation") or {}).get("status")
        label = f"{status}/{verdict}/identical={same}"
        totals[label] += 1
        unique.setdefault((question, sql), set()).add(label)
        request = result.get("analysis_request") or {}
        emit(case=case["id"], question=question, result=label, reason=request.get("unresolved_questions"),
             selected_sql=result.get("sql"), reference_sql=sql,
             expected_first=expected.rows[:1], actual_first=(result.get("rows") or [])[:1])
    emit(candidates=count, corpus=len(cases), distinct_corpus=len(keys), single_turn=len(selected),
         observations=totals, distinct=Counter(" | ".join(sorted(items)) for items in unique.values()))


CHART_QUESTION = "net revenue by region and channel"
CHART_SQL = (
    "SELECT s.region, o.sales_channel, SUM(o.net_amount_usd) AS net_revenue "
    "FROM fact_order o JOIN dim_store s ON o.store_id=s.store_id GROUP BY s.region, o.sales_channel"
)


def replay_examples():
    datasets = load_datasets()
    retail = datasets["retail_orders"]
    total = "SELECT SUM(fact_order.net_amount_usd) AS net_revenue FROM fact_order"
    q1 = total + " WHERE order_date_key BETWEEN 20240101 AND 20240331"
    march = total + " WHERE order_date_key BETWEEN 20240301 AND 20240331"
    exclude = total + " WHERE sales_channel <> 'Web'"
    why = "Why did net revenue increase in March 2024?"
    examples = [
        ("net revenue in Q1 2024", q1),
        ("net revenue from January 2024 to March 2024", q1),
        ("net revenue in 2024 年 3 月", march),
        ("2024年3月1日的 net revenue", total + " WHERE order_date_key = 20240301"),
        ("net revenue excluding Web", exclude),
        ("net revenue where sales_channel <> 'Web'", exclude),
    ]
    with TemporaryDirectory() as folder:
        config = isolated_config(retail, Path(folder))
        planner = AnalysisPlannerService(config_loader=lambda: config, today_provider=today)
        for question, _ in [*examples, (why, march)]:
            result = planner.analyze(question)
            answer = result.get("answer") or {}
            request = result["analysis_request"]
            emit(path="analyze", question=question, status=result["status"], window=request.get("time_range"),
                 filters=request.get("filters"), value=answer.get("value"),
                 diagnosis=(answer.get("diagnosis") or {}).get("summary"))
    null_case = next(c for c in jsonl("evaluation/live_tasks_v3/holdout.jsonl")
                     if c["task_id"] == "live_support_tickets_holdout_4")
    # For the "why" question the supplied SQL deliberately answers only the target month.
    for dataset, question, sql in [
        *((retail, q, s) for q, s in examples),
        (retail, why, march),
        (retail, "List all order item identifiers.", "SELECT order_item_id FROM fact_order_item ORDER BY order_item_id"),
        (datasets["support_tickets"], null_case["question"], null_case["reference_sql"]),
        (datasets["support_tickets"], "csat response count where csat_score IS NULL", null_case["reference_sql"]),
    ]:
        expected = reference(dataset, sql)
        for count in (1, 2):
            result, sample = ask(dataset, question, sql, count)
            rows = result.get("rows") or []
            choice = result.get("candidate_selection") or {}
            emit(path="ask", question=question, candidates=count, supplied_sql=sql,
                 supplied_first=expected.rows[:1], status=result["status"], selected=choice.get("selected_index"),
                 rejections=[item.get("rejection_reason") for item in choice.get("evaluations", [])],
                 selected_sql=result.get("sql"), semantic=result.get("semantic_validation"),
                 actual_first=rows[:1], delivered=len(rows), truncated=result.get("truncated"),
                 reflection_rows=len(sample or []), reflection_matches=bool(sample) and sample == rows[:20])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gold", type=int, choices=(1, 2), help="Generate this many identical reference candidates")
    mode.add_argument("--chart", action="store_true", help="Print the synthetic retail result for Studio rendering")
    args = parser.parse_args()
    if args.gold:
        replay_gold(args.gold)
    elif args.chart:
        payload, _ = ask(load_datasets()["retail_orders"], CHART_QUESTION, CHART_SQL, 1)
        emit(**{key: payload.get(key) for key in ("question", "status", "columns", "rows", "semantic_validation")})
    else:
        replay_examples()
