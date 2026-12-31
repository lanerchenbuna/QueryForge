"""Offline observations for docs/data_agent_review.md. Run from the repository root.

Print JSON lines so two revisions can be compared without pinning known defects
as expected behaviour. Exit zero means the probes ran, not that answers passed.
"""

from __future__ import annotations

import json
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from queryforge.application import AgentOptions, AgentService
from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.domain.security import load_sql_policy
from queryforge.infrastructure.db.adapters import open_database
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from queryforge.workflow.workflow import WorkflowError
from queryforge.workflow.workflow_runner import WorkflowRunner
from scripts.benchmark_runners import ScriptedModel, isolated_config


ROOT = Path("sample_data/retail_orders")
DATASET = {
    "database": str(ROOT / "retail_orders.sqlite"),
    "semantic_model": str(ROOT / "semantic_model.yml"),
    "sql_policy": str(ROOT / "sql_policy.yml"),
}
WEB = "net revenue where sales_channel = 'Web'"
BY_REGION = "net revenue by region where sales_channel = 'Web'"
TOP = "net revenue by region top 2"
Q1 = "net revenue in Q1 2024"
TOTAL = "SELECT SUM(fact_order.net_amount_usd) AS net_revenue FROM fact_order"
JOIN = " FROM fact_order o JOIN dim_store s ON s.store_id = o.store_id"
REGION = "SELECT s.region, SUM(o.net_amount_usd) AS net_revenue" + JOIN
WEB_SQL = REGION + " WHERE o.sales_channel = 'Web' GROUP BY s.region"
GROUPED = REGION + " GROUP BY s.region"
TOP_SQL = GROUPED + " ORDER BY net_revenue DESC, s.region LIMIT 2"
LABEL_SQL = "SELECT s.region" + JOIN + " GROUP BY s.region ORDER BY SUM(o.net_amount_usd) DESC LIMIT 1"
DIAGNOSIS = "Explain net revenue monthly for March 2024 month over month by sales channel"


def emit(**record):
    print(json.dumps(record, ensure_ascii=False, allow_nan=False))


def run_reference_queries():
    policy, source = load_sql_policy(DATASET["sql_policy"])
    with open_database(DATASET["database"]) as connection:
        tool = DatabaseTool(connection, policy, policy_source_path=source)
        for sql in (
            TOTAL + " WHERE order_date_key BETWEEN 20240101 AND 20240331",
            TOTAL + " WHERE order_date_key BETWEEN 20240101 AND 20241231",
            "SELECT COUNT(*), SUM(o.net_amount_usd)" + JOIN
            + " WHERE s.store_format = 'Outlet' AND o.order_date_key BETWEEN 20240101 AND 20240331",
            "SELECT sales_channel, SUM(net_amount_usd) FROM fact_order GROUP BY sales_channel",
            "SELECT COUNT(DISTINCT store_id) FROM fact_order",
            WEB_SQL, TOP_SQL, LABEL_SQL,
            "SELECT order_date_key / 100 AS m, SUM(net_amount_usd) FROM fact_order "
            "WHERE order_date_key BETWEEN 20240201 AND 20240331 GROUP BY m ORDER BY m",
            "SELECT order_date_key / 100 AS m, sales_channel, SUM(net_amount_usd) FROM fact_order "
            "WHERE order_date_key BETWEEN 20240201 AND 20240331 GROUP BY m, sales_channel ORDER BY m, sales_channel",
        ):
            emit(path="reference", sql=sql, rows=tool.execute_sql(sql).rows)


def run_analysis(config):
    planner = AnalysisPlannerService(config_loader=lambda: config)
    for question in (
        Q1, "net revenue in 2024-01-01 to 2024-03-31",
        Q1 + " where store.store_format = 'Outlet'", "net revenue in 2024-02-30",
        "net revenue by store", "net revenue by store name", "net revenue by channel",
        "net revenue by sales_channel", "net revenue and gross profit", "按地区统计 net revenue",
        "net revenue by region and brand_name", TOP, WEB, BY_REGION, DIAGNOSIS,
    ):
        result = planner.analyze(question)
        answer = result.get("answer") or {}
        diagnostic = answer.get("diagnosis") or {}
        emit(path="analyze", question=question, status=result["status"],
             request=result["analysis_request"], reason=result.get("stop_reason"),
             rows=answer.get("rows"), period=answer.get("period_completeness"),
             anomaly=diagnostic.get("anomalies", {}).get("net_revenue", {}).get("state"))


def run_ask(config):
    for question, sql, count in (
        (BY_REGION, WEB_SQL, 1), (BY_REGION, WEB_SQL, 2),
        (WEB, TOTAL, 1), (WEB, TOTAL + " WHERE sales_channel = 'App'", 1),
        (WEB, TOTAL + " WHERE sales_channel = 'Web'", 1),
        ("net revenue in 2024", TOTAL + " WHERE order_date_key BETWEEN 20240101 AND 20240131", 1),
        (TOP, GROUPED, 1), (TOP, TOP_SQL, 1),
        ("Which region had the highest net revenue? Return only the region.", LABEL_SQL, 1),
        ("net revenue", "SELECT SUM(fact_order.net_amount_usd) OVER () AS net_revenue FROM fact_order LIMIT 1", 1),
    ):
        service = AgentService(
            config_loader=lambda **_: config,
            runner_factory=partial(WorkflowRunner, today_provider=lambda: date(2024, 12, 31)),
            llm_factory=lambda _, fixed=sql: ScriptedModel(fixed),
        )
        options = AgentOptions(
            database=config.database_path, semantic_model_path=config.semantic_model_path,
            sql_policy_path=config.sql_policy_path, orchestration_state_root=config.orchestration_state_root,
            complexity_mode="simple", parallel_candidates=count, max_retries=0,
            history_top_k=0, enable_vector_kb=False, vector_top_k=0,
        )
        case = dict(path="ask", question=question, supplied_sql=sql, parallel_candidates=count)
        try:
            result = service.ask(question, options)
        except WorkflowError as exc:
            emit(**case, status="workflow_error", reason=str(exc).split("Attempt history:")[0])
            continue
        selection = result.get("candidate_selection") or {}
        emit(**case, status=result["status"], sql=result.get("sql"), rows=result.get("rows"),
             semantic=result.get("semantic_validation"), selected=selection.get("selected_index"),
             rejections=[item.get("rejection_reason") for item in selection.get("evaluations", [])],
             answer_status=(result.get("final_answer") or {}).get("status"))


if __name__ == "__main__":
    with TemporaryDirectory() as workspace:
        offline = isolated_config(DATASET, Path(workspace))
        run_reference_queries()
        run_analysis(offline)
        run_ask(offline)
