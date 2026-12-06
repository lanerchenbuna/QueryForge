"""End-to-end cross-dialect tests for SQLite, DuckDB, and PostgreSQL."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from queryforge.application import AgentService
from queryforge.core.config import Config
from queryforge.core.schemas.models import (
    Context,
    DateContext,
    DateRange,
    ExecutionResult,
    ReasoningFilter,
    ReasoningJoin,
    ReasoningResult,
    ReasoningSort,
    SQLContext,
    SqlTask,
    TableSchema,
)
from queryforge.domain.semantic import (
    QuerySpecCompiler,
    SemanticModelLoader,
    SemanticSQLValidator,
)
from queryforge.domain.skills import SkillManager, SkillRegistry
from queryforge.evaluation.sources import check_sql_sources
from queryforge.infrastructure.db.adapter import CAPABILITY_REGISTRY, DatabaseAdapter
from queryforge.infrastructure.db.adapters import open_database
from queryforge.infrastructure.models.base import BaseModelProvider
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from queryforge.orchestration.agents.governance import GovernanceAgent
from queryforge.orchestration.agents.sql_developer import SQLDeveloperAgent
from queryforge.orchestration.agents.sql_review import SQLReviewAgent
from queryforge.orchestration.runtime.state_store import AgentTeamStateStore
from queryforge.orchestration.schemas import RoutingDecision, TaskState
from queryforge.workflow.errors import WorkflowErrorCategory, categorize_error
from queryforge.workflow.node.execute_sql_node import ExecuteSqlNode
from queryforge.workflow.node.fix_node import FixNode
from queryforge.workflow.node.gen_sql_node import GenSqlNode
from queryforge.workflow.sql_selector import SQLSelector
from queryforge.workflow.workflow_runner import WorkflowRunner


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DUCKDB_AVAILABLE = importlib.util.find_spec("duckdb") is not None

EVALUATE_SPEC = importlib.util.spec_from_file_location(
    "evaluate_sql", PROJECT_ROOT / "scripts" / "evaluate_sql.py"
)
assert EVALUATE_SPEC and EVALUATE_SPEC.loader
evaluate_sql = importlib.util.module_from_spec(EVALUATE_SPEC)
EVALUATE_SPEC.loader.exec_module(evaluate_sql)


SEMANTIC_YAML = """version: 1
name: cross_dialect_sales
description: Deterministic fixture semantic model for cross-dialect tests.
entities:
  - name: store
    table: dim_store
    entity_type: dimension
    owner: analytics
    primary_key: [store_id]
    grain: [store_id]
    expected_columns: [store_id, region]
    dimensions:
      - name: store_id
        column: store_id
      - name: region
        column: region
  - name: order_fact
    table: fact_orders
    entity_type: fact
    owner: analytics
    primary_key: [order_id]
    grain: [order_id]
    expected_columns: [order_id, store_id, order_date, amount, paid_flag, is_valid, status]
    dimensions:
      - name: order_id
        column: order_id
      - name: order_date
        column: order_date
      - name: status
        column: status
  - name: return_fact
    table: fact_returns
    entity_type: fact
    owner: analytics
    primary_key: [return_id]
    grain: [return_id]
    expected_columns: [return_id, store_id, refund_amount, approved]
    dimensions:
      - name: return_id
        column: return_id
relationships:
  - name: orders_to_store
    from: fact_orders.store_id
    to: dim_store.store_id
    relationship_type: many_to_one
  - name: returns_to_store
    from: fact_returns.store_id
    to: dim_store.store_id
    relationship_type: many_to_one
join_paths:
  - name: orders_store_path
    from_entity: order_fact
    to_entity: store
    relationships: [orders_to_store]
  - name: returns_store_path
    from_entity: return_fact
    to_entity: store
    relationships: [returns_to_store]
metrics:
  - name: net_revenue
    description: Validated order revenue
    entity: order_fact
    owner: analytics
    sensitivity: internal
    aggregation: sum
    expression: SUM(fact_orders.amount)
    default_filters:
      - fact_orders.is_valid = 1
    time_field: fact_orders.order_date
    allowed_dimensions:
      - store.region
      - order_fact.order_date
  - name: fulfillment_rate
    description: Paid share of valid orders
    entity: order_fact
    owner: analytics
    sensitivity: internal
    aggregation: ratio
    ratio:
      numerator: SUM(fact_orders.paid_flag)
      denominator: COUNT(*)
      scale: 1
    default_filters:
      - fact_orders.is_valid = 1
    time_field: fact_orders.order_date
    allowed_dimensions:
      - store.region
  - name: refund_total
    description: Total refunded amount
    entity: return_fact
    owner: analytics
    sensitivity: internal
    aggregation: sum
    expression: SUM(fact_returns.refund_amount)
    default_filters:
      - fact_returns.approved = 1
    allowed_dimensions:
      - store.region
"""


class ScriptedSequenceLLM(BaseModelProvider):
    provider = "scripted"
    model = "scripted-dialect"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.prompts: list[str] = []

    def generate_with_messages(
        self, messages: list[dict[str, str]], json_mode: bool = False, timeout: float | None = None
    ) -> str:
        prompt = messages[-1]["content"]
        self.prompts.append(prompt)
        if not self._responses:
            raise AssertionError("ScriptedSequenceLLM ran out of responses")
        return json.dumps(self._responses.pop(0))


class StubPostgresAdapter(DatabaseAdapter):
    """In-memory PostgreSQL dialect adapter for server-free pipeline verification."""

    dialect = "postgres"
    capabilities = CAPABILITY_REGISTRY["postgres"]

    def __init__(self, schemas: list[TableSchema]) -> None:
        self._schemas = {schema.table_name: schema for schema in schemas}
        self.executed_sql: list[str] = []

    def close(self) -> None:
        return None

    def cancel(self) -> None:
        return None

    def list_tables(self) -> list[str]:
        return list(self._schemas)

    def describe_table(self, table_name: str) -> TableSchema:
        return self._schemas[table_name]

    def find_matching_values(
        self, table_name: str, column_name: str, keywords: list[str], limit: int = 3
    ) -> list[str]:
        return []

    def execute_sql(self, sql: str) -> ExecutionResult:
        self.executed_sql.append(sql)
        if "missing_orders" in sql:
            raise RuntimeError('relation "missing_orders" does not exist')
        return ExecutionResult(
            columns=["region", "fulfillment_rate"],
            rows=[["APAC", 0.75], ["EMEA", 0.5]],
            row_count=2,
        )


def _populate_sales_sqlite(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE dim_store (
                store_id INTEGER PRIMARY KEY NOT NULL,
                region TEXT NOT NULL
            );
            CREATE TABLE fact_orders (
                order_id INTEGER PRIMARY KEY NOT NULL,
                store_id INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                amount REAL NOT NULL,
                paid_flag INTEGER NOT NULL,
                is_valid INTEGER NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE fact_returns (
                return_id INTEGER PRIMARY KEY NOT NULL,
                store_id INTEGER NOT NULL,
                refund_amount REAL NOT NULL,
                approved INTEGER NOT NULL
            );
            INSERT INTO dim_store VALUES (1, 'APAC'), (2, 'EMEA');
            INSERT INTO fact_orders VALUES
                (10, 1, '2025-01-10', 100.0, 1, 1, 'paid'),
                (11, 1, '2025-01-18', 300.0, 1, 1, 'paid'),
                (12, 1, '2025-02-05', 200.0, 0, 1, 'pending'),
                (13, 1, '2025-02-09', 999.0, 1, 0, 'void'),
                (14, 2, '2025-01-15', 150.0, 1, 1, 'paid'),
                (15, 2, '2025-02-20', 50.0, 0, 1, 'pending');
            INSERT INTO fact_returns VALUES
                (100, 1, 40.0, 1),
                (101, 1, 25.0, 0),
                (102, 2, 15.0, 1);
            """
        )


def _populate_sales_duckdb(sqlite_path: Path, duckdb_path: Path) -> None:
    import duckdb

    with sqlite3.connect(sqlite_path) as src:
        duck = duckdb.connect(str(duckdb_path))
        try:
            duck.execute(
                "CREATE TABLE dim_store (store_id BIGINT PRIMARY KEY, region VARCHAR NOT NULL)"
            )
            duck.execute(
                """CREATE TABLE fact_orders (
                    order_id BIGINT PRIMARY KEY,
                    store_id BIGINT NOT NULL,
                    order_date VARCHAR NOT NULL,
                    amount DOUBLE NOT NULL,
                    paid_flag BIGINT NOT NULL,
                    is_valid BIGINT NOT NULL,
                    status VARCHAR NOT NULL
                )"""
            )
            duck.execute(
                """CREATE TABLE fact_returns (
                    return_id BIGINT PRIMARY KEY,
                    store_id BIGINT NOT NULL,
                    refund_amount DOUBLE NOT NULL,
                    approved BIGINT NOT NULL
                )"""
            )
            for table in ("dim_store", "fact_orders", "fact_returns"):
                rows = src.execute(f"SELECT * FROM {table}").fetchall()
                placeholders = ", ".join(["?"] * len(rows[0]))
                duck.executemany(
                    f"INSERT INTO {table} VALUES ({placeholders})", rows
                )
        finally:
            duck.close()


class CrossDialectPipelineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.sqlite_db = self.root / "sales.sqlite"
        self.semantic_path = self.root / "semantic.yml"
        _populate_sales_sqlite(self.sqlite_db)
        self.semantic_path.write_text(SEMANTIC_YAML, encoding="utf-8")
        with open_database(str(self.sqlite_db)) as conn:
            self.schemas = [conn.describe_table(t) for t in conn.list_tables()]
        self.semantic_ctx = SemanticModelLoader.load_and_validate(
            self.semantic_path, self.schemas, "Compare net_revenue and fulfillment_rate by region"
        )

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_prompts_and_reasoning_are_dialect_clean_for_sqlite_duckdb_postgres(self) -> None:
        for dialect, expected_label, expected_snippet in (
            ("sqlite", "SQLite", "CAST(numerator AS REAL) / NULLIF(denominator, 0)"),
            ("duckdb", "DuckDB", "External file readers/extensions and non-main schemas"),
            ("postgres", "PostgreSQL", "Never emit STRFTIME or QUALIFY on PostgreSQL"),
        ):
            ctx = Context(
                task=SqlTask(question="Show fulfillment_rate by region", database_path="db"),
                relevant_tables=self.schemas,
                semantic_model=self.semantic_ctx,
            )
            ctx.task_context["sql_dialect"] = dialect
            prompt = GenSqlNode._build_prompt(ctx)
            self.assertIn(f"You are a {expected_label} SQL expert.", prompt)
            self.assertIn(expected_snippet, prompt)
            if dialect != "sqlite":
                self.assertNotIn("SQLite", prompt)

        pg_reasoning = ReasoningResult(
            goal="Fulfillment rate by region",
            grain="region",
            tables=["fact_orders", "dim_store"],
            joins=[
                ReasoningJoin(
                    left_table="fact_orders",
                    right_table="dim_store",
                    join_type="inner",
                    left_key="store_id",
                    right_key="store_id",
                )
            ],
            dimensions=["region"],
            filters=[ReasoningFilter(column="is_valid", operator="=", value="1", logic="AND")],
            sorting=[ReasoningSort(column="fulfillment_rate", direction="DESC")],
            confidence=0.9,
        )
        pg_sql = (
            "SELECT s.region, SUM(o.paid_flag)::DOUBLE PRECISION / NULLIF(COUNT(*), 0) AS fulfillment_rate "
            "FROM fact_orders o JOIN dim_store s ON o.store_id = s.store_id "
            "WHERE o.is_valid = 1 AND s.region ILIKE 'ap%' "
            "GROUP BY s.region ORDER BY fulfillment_rate DESC"
        )
        validation = GenSqlNode._validate_reasoning(pg_sql, pg_reasoning, dialect="postgres")
        self.assertEqual(validation["status"], "valid")
        self.assertEqual(validation["warnings"], [])

    def test_semantic_validator_and_compiler_support_postgres_and_duckdb_idioms(self) -> None:
        matches = SemanticModelLoader.match_metrics(
            self.semantic_ctx.model, "fulfillment_rate by region"
        )
        paths = [
            SemanticModelLoader.resolve_join_path(
                self.semantic_ctx.model, "order_fact", "store"
            )
        ]
        paths = [p for p in paths if p is not None]
        dates = DateContext(
            reference_date="2025-02-01",
            ranges=[DateRange(expression="Jan 2025", start_date="2025-01-01", end_date="2025-01-31")],
        )

        # PostgreSQL ::DOUBLE PRECISION cast + DATE '...' typed bounds + ILIKE
        pg_validator = SemanticSQLValidator(
            self.semantic_ctx,
            matches,
            metric_join_paths=paths,
            requested_dimensions=["store.region"],
            date_context=dates,
            dialect="postgres",
        )
        pg_sql = (
            "SELECT s.region, (SUM(o.paid_flag)::DOUBLE PRECISION / NULLIF(COUNT(*), 0)) AS fulfillment_rate "
            "FROM fact_orders o JOIN dim_store s ON o.store_id = s.store_id "
            "WHERE o.is_valid = 1 AND o.order_date BETWEEN DATE '2025-01-01' AND '2025-01-31'::date "
            "GROUP BY s.region"
        )
        pg_result = pg_validator.validate(pg_sql)
        self.assertEqual(pg_result.status, "passed", pg_result.violations)

        # Missing default filter still fails closed in PostgreSQL
        pg_bad = pg_sql.replace("o.is_valid = 1 AND ", "")
        self.assertEqual(pg_validator.validate(pg_bad).status, "violation")

        # Multi-metric separate CTE compilation uses IS NOT DISTINCT FROM on Postgres & DuckDB
        multi_matches = SemanticModelLoader.match_metrics(
            self.semantic_ctx.model, "Compare net_revenue and refund_total"
        )
        all_paths = [
            p
            for target in ("order_fact", "return_fact")
            for p in [SemanticModelLoader.resolve_join_path(self.semantic_ctx.model, target, "store")]
            if p is not None
        ]
        for dialect in ("duckdb", "postgres"):
            compiled = QuerySpecCompiler.compile(
                semantic_model=self.semantic_ctx,
                metric_matches=multi_matches,
                metric_join_paths=all_paths,
                requested_dimensions=["store.region"],
                dialect=dialect,
            )
            self.assertIsNotNone(compiled)
            assert compiled is not None
            self.assertIn("IS NOT DISTINCT FROM", compiled.sql)
            multi_validator = SemanticSQLValidator(
                self.semantic_ctx,
                multi_matches,
                metric_join_paths=all_paths,
                requested_dimensions=["store.region"],
                dialect=dialect,
            )
            self.assertEqual(multi_validator.validate(compiled.sql).status, "passed")

    @unittest.skipUnless(DUCKDB_AVAILABLE, "duckdb driver not installed")
    def test_duckdb_compiled_specs_and_repair_loop_execute_end_to_end(self) -> None:
        duckdb_path = self.root / "sales.duckdb"
        _populate_sales_duckdb(self.sqlite_db, duckdb_path)

        # 1. Compiled monthly time-grain QuerySpec executes identically on SQLite & DuckDB
        matches = SemanticModelLoader.match_metrics(self.semantic_ctx.model, "net_revenue")
        sqlite_spec = QuerySpecCompiler.compile(
            semantic_model=self.semantic_ctx,
            metric_matches=matches,
            requested_dimensions=["order_fact.order_date"],
            time_grain="monthly",
            dialect="sqlite",
        )
        duckdb_spec = QuerySpecCompiler.compile(
            semantic_model=self.semantic_ctx,
            metric_matches=matches,
            requested_dimensions=["order_fact.order_date"],
            time_grain="monthly",
            dialect="duckdb",
        )
        assert sqlite_spec is not None and duckdb_spec is not None
        with open_database(str(self.sqlite_db)) as sq_conn, open_database(str(duckdb_path)) as dk_conn:
            sq_rows = DatabaseTool(sq_conn).execute_sql(sqlite_spec.sql).rows
            dk_rows = DatabaseTool(dk_conn).execute_sql(duckdb_spec.sql).rows
        self.assertEqual(sq_rows, dk_rows)
        self.assertEqual(dk_rows, [["2025-01", 550.0], ["2025-02", 250.0]])

        # 2. Full WorkflowRunner repair loop on real DuckDB
        llm = ScriptedSequenceLLM(
            [
                # gen_sql: broken column triggers DuckDB Binder Error
                {
                    "sql": "SELECT s.region, SUM(o.nonexistent_amount) AS net_revenue FROM fact_orders o JOIN dim_store s ON o.store_id = s.store_id WHERE o.is_valid = 1 GROUP BY s.region",
                    "explanation": "Initial broken attempt",
                    "tables_used": ["fact_orders", "dim_store"],
                },
                # fix: repairs using DuckDB-native ::DOUBLE cast
                {
                    "fixed_sql": "SELECT s.region, SUM(o.amount)::DOUBLE AS net_revenue FROM fact_orders o JOIN dim_store s ON o.store_id = s.store_id WHERE o.is_valid = 1 GROUP BY s.region ORDER BY s.region",
                    "explanation": "Repaired column and cast to DOUBLE for DuckDB",
                    "tables_used": ["fact_orders", "dim_store"],
                },
                # reflect: accepts
                {
                    "success": True,
                    "strategy": "SUCCESS",
                    "reason": "DuckDB query matches governed metric contract",
                    "suggested_fix": None,
                },
            ]
        )
        config = Config(
            llm_provider="scripted",
            llm_api_key=None,
            llm_model="scripted-dialect",
            llm_base_url=None,
            database_path=str(duckdb_path),
            semantic_model_path=str(self.semantic_path),
            history_db_path=str(self.root / "history.db"),
            orchestration_state_root=str(self.root / "runs"),
        )
        runner = WorkflowRunner(
            config=config,
            llm_factory=lambda _cfg: llm,
            semantic_model_path=str(self.semantic_path),
            selected_skills=[],
        )
        output = runner.run(
            SqlTask(
                question="Show net_revenue by store region",
                database_path=str(duckdb_path),
            )
        )
        self.assertEqual(output["status"], "success")
        self.assertEqual(output["retry_count"], 1)
        self.assertEqual(output["rows"], [["APAC", 600.0], ["EMEA", 200.0]])
        self.assertIn("Repair the DuckDB query", llm.prompts[1])
        self.assertNotIn("SQLite", llm.prompts[0])
        self.assertNotIn("SQLite", llm.prompts[1])

    def test_postgres_repair_selector_and_orchestration_agents_end_to_end(self) -> None:
        # Error taxonomy recognizes PostgreSQL & DuckDB diagnostics
        self.assertEqual(
            categorize_error('ERROR: relation "missing_orders" does not exist'),
            WorkflowErrorCategory.identifier,
        )
        self.assertEqual(
            categorize_error("ERROR: column o.region must appear in the GROUP BY clause"),
            WorkflowErrorCategory.semantic,
        )
        self.assertEqual(
            categorize_error("ERROR: cannot execute DELETE in a read-only transaction"),
            WorkflowErrorCategory.permission,
        )

        adapter = StubPostgresAdapter(self.schemas)
        tool = DatabaseTool(adapter)
        matches = SemanticModelLoader.match_metrics(
            self.semantic_ctx.model, "fulfillment_rate by region"
        )
        paths = [
            p
            for p in [SemanticModelLoader.resolve_join_path(self.semantic_ctx.model, "order_fact", "store")]
            if p is not None
        ]
        ctx = Context(
            task=SqlTask(
                question="Show fulfillment_rate by store region. Return region, fulfillment_rate.",
                database_path="postgresql://localhost/test",
            ),
            relevant_tables=self.schemas,
            semantic_model=self.semantic_ctx,
            metric_matches=matches,
            metric_join_paths=paths,
            metric_requested_dimensions=["store.region"],
        )
        ctx.task_context["sql_dialect"] = "postgres"

        # 1. ExecuteSqlNode fails on broken table -> FixNode repairs with Postgres ::DOUBLE PRECISION
        ctx.sql_context = SQLContext(
            sql="SELECT s.region, CAST(SUM(o.paid_flag) AS REAL) / NULLIF(COUNT(*), 0) AS fulfillment_rate FROM missing_orders o JOIN dim_store s ON o.store_id = s.store_id WHERE o.is_valid = 1 GROUP BY s.region",
            explanation="Broken relation",
            tables_used=["fact_orders", "dim_store"],
        )
        exec_node = ExecuteSqlNode(tool)
        first_exec = exec_node.execute(ctx)
        self.assertFalse(first_exec.success)
        ctx.last_execution_error = first_exec.error
        ctx.retry_count = 1

        fix_llm = ScriptedSequenceLLM(
            [
                {
                    "fixed_sql": (
                        "SELECT s.region, (SUM(o.paid_flag)::DOUBLE PRECISION / NULLIF(COUNT(*), 0)) AS fulfillment_rate "
                        "FROM fact_orders o JOIN dim_store s ON o.store_id = s.store_id "
                        "WHERE o.is_valid = 1 GROUP BY s.region ORDER BY s.region"
                    ),
                    "explanation": "Fixed table name and used PostgreSQL ::DOUBLE PRECISION",
                    "tables_used": ["fact_orders", "dim_store"],
                }
            ]
        )
        fix_node = FixNode(fix_llm, SkillManager(SkillRegistry()))
        fix_res = fix_node.execute(ctx)
        self.assertTrue(fix_res.success, fix_res.error)
        self.assertIn("Repair the PostgreSQL query", fix_llm.prompts[0])

        second_exec = exec_node.execute(ctx)
        self.assertTrue(second_exec.success, second_exec.error)
        self.assertEqual(ctx.execution_result.rows, [["APAC", 0.75], ["EMEA", 0.5]])

        # 2. SQLSelector, SQLDeveloperAgent, GovernanceAgent, SQLReviewAgent, check_sql_sources
        selector = SQLSelector(tool, max_preview=2)
        selection = selector.select(
            [{"sql": ctx.sql_context.sql, "explanation": "pg", "tables_used": ["fact_orders", "dim_store"]}],
            ctx,
        )
        self.assertEqual(selection["selected_index"], 0)

        store = AgentTeamStateStore(self.root / "agent_state")
        state = TaskState(
            run_id="qf_pg_test",
            task_id="task_pg",
            entrypoint="ask",
            classification=RoutingDecision(
                task_type="nl2sql",
                entrypoint="ask",
                confidence=1.0,
                reason="test",
                pipeline="nl2sql",
            ),
        )
        store.initialize(state)

        def _payload(ref: Any) -> dict[str, Any]:
            return json.loads((store.run_dir(state.run_id) / ref.path).read_text(encoding="utf-8"))[
                "payload"
            ]

        dev_ref = SQLDeveloperAgent(store).run(state, ctx)
        dev_payload = _payload(dev_ref)
        self.assertEqual(dev_payload["dialect"], "postgres")

        gov_ref = GovernanceAgent(store).run(state, ctx, tool)
        gov_payload = _payload(gov_ref)
        self.assertTrue(gov_payload["allowed"])

        review_ref = SQLReviewAgent(store).run(
            state, f"```sql\n{ctx.sql_context.sql}\n```", tool, self.semantic_ctx
        )
        review_payload = _payload(review_ref)
        self.assertTrue(review_payload["security"]["allowed"])

        coverage = check_sql_sources(
            "SELECT a.order_id FROM public.fact_orders a JOIN public.dim_store s ON a.store_id = s.store_id",
            ["fact_orders", "dim_store"],
            dialect="postgres",
        )
        self.assertTrue(coverage.passed)

    @unittest.skipUnless(DUCKDB_AVAILABLE, "duckdb driver not installed")
    def test_cross_dialect_gold_evaluation_set_passes_all_queries_and_probes(self) -> None:
        cases = evaluate_sql.load_cases(
            PROJECT_ROOT / "evaluation" / "gold" / "cross_dialect_nl2sql.jsonl"
        )
        self.assertEqual(len(cases), 18)
        sql_by_question = {
            (case["question"], "duckdb" if str(case["database"]).startswith("duckdb://") else "sqlite"): case["expected_sql"]
            for case in cases
            if case["expected_outcome"] == "query"
        }

        class OracleRoutingService:
            def ask(self, question: str, options: Any) -> dict[str, Any]:
                is_duck = str(options.database).endswith(".duckdb")
                dialect = "duckdb" if is_duck else "sqlite"
                sql = sql_by_question[(question, dialect)]
                with open_database(str(options.database)) as conn:
                    res = DatabaseTool(conn).execute_sql(sql)
                return {
                    "status": "success",
                    "sql": sql,
                    "columns": res.columns,
                    "rows": res.rows,
                    "row_count": res.row_count,
                    "sql_execution_duration_ms": 1.0,
                    "model_provider": "scripted",
                    "model": "oracle",
                }

        env = evaluate_sql.EvaluationEnvironment(self.root / "eval_assets")
        report = evaluate_sql.evaluate_cases(
            cases,
            service=OracleRoutingService(),  # type: ignore[arg-type]
            environment=env,
        )
        failures = [
            (r["id"], r.get("status"), r.get("error"))
            for r in report["results"]
            if r.get("expected_outcome") == "query" and not r.get("semantic_correct")
        ]
        self.assertEqual(report["metrics"]["sql_execution_success_rate"], 1.0, failures)
        self.assertEqual(report["metrics"]["semantic_correctness_rate"], 1.0, failures)
        self.assertEqual(report["metrics"]["policy_rejection_recall"], 1.0)
        self.assertEqual(report["metrics"]["policy_probe_errors"], 0)
        self.assertEqual(set(report["per_dialect"]), {"duckdb", "postgres", "sqlite"})
        self.assertEqual(report["per_dialect"]["sqlite"]["semantic_correctness_rate"], 1.0)
        self.assertEqual(report["per_dialect"]["duckdb"]["semantic_correctness_rate"], 1.0)
        self.assertEqual(report["per_dialect"]["postgres"]["policy_rejection_recall"], 1.0)


if __name__ == "__main__":
    unittest.main()
