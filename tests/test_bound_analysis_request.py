"""End-to-end regressions for the retail cases in docs/data_agent_review.md."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from queryforge.application import AgentOptions, AgentService
from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.core.schemas.models import Context, SqlTask
from queryforge.domain.analysis import AnalysisRequest, apply_patch
from queryforge.domain.semantic import QuerySpecCompiler, SemanticModelLoader, SemanticSQLValidator
from queryforge.infrastructure.db.adapters import open_database
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from queryforge.orchestration.planner import AnalysisPlan
from queryforge.workflow.node.date_parser_node import DateParserNode
from queryforge.workflow.node.metric_search_node import MetricSearchNode
from queryforge.workflow.sql_selector import SQLSelector
from scripts.benchmark_runners import ScriptedModel, isolated_config


ROOT = Path(__file__).resolve().parents[1] / "sample_data/retail_orders"
DATASET = {
    "database": str(ROOT / "retail_orders.sqlite"),
    "semantic_model": str(ROOT / "semantic_model.yml"),
    "sql_policy": str(ROOT / "sql_policy.yml"),
}
TOTAL = "SELECT SUM(o.net_amount_usd) AS net_revenue FROM fact_order o"
JOIN = " FROM fact_order o JOIN dim_store s ON o.store_id = s.store_id"
REGION = "SELECT s.region, SUM(o.net_amount_usd) AS net_revenue" + JOIN
WEB = " WHERE o.sales_channel = 'Web'"
GROUP = " GROUP BY s.region"
RANK = " ORDER BY net_revenue DESC LIMIT 2"
LABEL = "Which region had the highest net revenue? Return only the region."
TOP = "net revenue by region top 2"
QUESTION = "net revenue by region where sales_channel = 'Web'"


class BoundAnalysisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = TemporaryDirectory()
        cls.addClassCleanup(cls.workspace.cleanup)
        cls.config = isolated_config(DATASET, Path(cls.workspace.name))
        with open_database(DATASET["database"]) as connection:
            db = DatabaseTool(connection)
            schemas = [db.describe_table_for_validation(t) for t in db.list_tables()]
        cls.model = SemanticModelLoader.load_and_validate(DATASET["semantic_model"], schemas, "")
        cls.planner = AnalysisPlannerService(config_loader=lambda: cls.config)

    def context(self, question):
        context = Context(task=SqlTask(question=question, database_path=DATASET["database"]),
                          semantic_model=self.model)
        self.assertTrue(DateParserNode().execute(context).success)
        result = MetricSearchNode().execute(context)
        self.assertTrue(result.success, result.error)
        return context

    def ask(self, question, sql, count=1):
        agent = AgentService(config_loader=lambda **_: self.config,
                             llm_factory=lambda _: ScriptedModel(sql))
        return agent.ask(question, AgentOptions(
            database=self.config.database_path, semantic_model_path=self.config.semantic_model_path,
            sql_policy_path=self.config.sql_policy_path, orchestration_state_root=self.config.orchestration_state_root,
            complexity_mode="simple", parallel_candidates=count, max_retries=0,
            history_top_k=0, enable_vector_kb=False, vector_top_k=0,
        ))

    def test_single_and_parallel_answers_share_the_planners_filter_and_grain(self):
        analysis = self.planner.analyze(QUESTION)
        expected = [["Central", 10045.65], ["East", 9048.06], ["South", 21251.37], ["West", 14918.19]]
        self.assertEqual(analysis["answer"]["rows"], expected)
        for sql, count in [(REGION + WEB + GROUP, 1), (REGION + GROUP, 2)]:
            with self.subTest(count=count):
                result = self.ask(QUESTION, sql, count)
                self.assertEqual(result["rows"], expected)
                self.assertTrue(result["semantic_validation"]["verified"])
                for key in ("metric_ids", "metric_definitions", "filters", "dimensions"):
                    self.assertEqual(result["analysis_request"][key], analysis["analysis_request"][key])
                if count == 2:
                    selection = result["candidate_selection"]
                    self.assertEqual(selection["selected_index"], 2)
                    self.assertFalse(selection["evaluations"][0].get("preview_attempted"))

    def test_wrong_population_and_unsupported_shapes_never_reach_preview(self):
        context = self.context("net revenue where sales_channel = 'Web'")
        sql = [
            TOTAL, TOTAL + WEB.replace("Web", "App"), TOTAL + WEB + " OR 1=1",
            TOTAL + WEB + " AND o.item_count=1",
            "WITH dead AS (" + TOTAL + WEB + ") " + TOTAL,
            TOTAL.replace(") AS", ") * 2 AS") + WEB,
            TOTAL.replace(") AS", ") OVER () AS") + WEB,
        ]
        with open_database(DATASET["database"]) as connection:
            db = DatabaseTool(connection)
            with patch.object(db, "execute_sql_preview", side_effect=AssertionError("unexpected preview")) as preview:
                selection = SQLSelector(db).select([{"sql": s} for s in sql], context)
                self.assertIsNone(selection["selected_index"])
                preview.assert_not_called()
        self.assertEqual(len(selection["evaluations"]), len(sql))

    def test_unverifiable_window_aggregate_cannot_be_reflected_as_success(self):
        result = self.ask("net revenue", TOTAL.replace(") AS", ") OVER () AS") + " LIMIT 1")
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["semantic_validation"]["verified"])
        self.assertEqual(result["semantic_validation"]["status"], "unsupported")
        self.assertFalse(result.get("rows"))

    def test_exact_window_rejects_partial_excessive_optional_and_disconnected_bounds(self):
        validator = SemanticSQLValidator.for_context(self.context("net revenue in 2024"))
        query = TOTAL + " WHERE o.order_date_key "
        for clause in ("BETWEEN 20240101 AND 20240131", "BETWEEN 20230101 AND 20241231",
                       "BETWEEN 20240101 AND 20241231 OR 1=1",
                       ">= 20240101 OR o.order_date_key <= 20241231",
                       "> 20240101 AND o.order_date_key <= 20241231"):
            with self.subTest(clause=clause):
                self.assertIn("time_filter", validator.validate(query + clause).rule_names)
        self.assertEqual(validator.validate(query + ">= 20240101 AND o.order_date_key < 20250101").status, "passed")

    def test_quarter_precedes_year_and_invalid_date_cannot_become_all_time(self):
        for phrase in ("Q1 2024", "2024 Q1", "first quarter of 2024", "2024 年第一季度"):
            with self.subTest(phrase=phrase):
                result = self.planner.analyze("net revenue in " + phrase)
                self.assertEqual(result["analysis_request"]["time_range"], "2024-01-01..2024-03-31")
                self.assertIsNone(result["analysis_request"]["time_grain"])
                self.assertEqual(result["answer"]["value"], 32453.73)
        empty = self.planner.analyze("net revenue in Q1 2024 where store.store_format = 'Outlet'")
        self.assertEqual(empty["status"], "partial")
        self.assertIsNone(empty["answer"])
        for phrase in ("2024-02-30", "2024 Q5"):
            invalid = self.planner.analyze("net revenue in " + phrase)
            self.assertEqual(invalid["status"], "needs_clarification")
            self.assertEqual(invalid["steps"], [])

    def test_rank_requires_actual_order_direction_count_and_projection(self):
        validator = SemanticSQLValidator.for_context(self.context(TOP))
        for suffix in ("", " LIMIT 2", " ORDER BY net_revenue DESC", RANK.replace("DESC", "ASC"),
                       RANK.replace("net_revenue", "s.region"), RANK.replace("2", "1"), RANK + " OFFSET 1"):
            with self.subTest(suffix=suffix):
                self.assertNotEqual(validator.validate(REGION + GROUP + suffix).status, "passed")
        self.assertEqual(validator.validate(REGION + GROUP + RANK).status, "passed")
        self.assertNotEqual(validator.validate(REGION + GROUP + ", o.sales_channel" + RANK).status, "passed")
        self.assertNotEqual(validator.validate(TOTAL.replace(" FROM fact_order o", JOIN) + GROUP + RANK).status, "passed")
        for question, expected in ((TOP, [["South", 48709.86], ["West", 46055.53]]),
                                   ("net revenue by region bottom 2", [["East", 28358.58], ["Central", 42336.18]])):
            with self.subTest(question=question):
                result = self.planner.analyze(question)
                self.assertEqual(result["answer"]["rows"], expected)

    def test_ranked_label_may_use_the_measure_only_in_order_by(self):
        sql = "SELECT s.region" + JOIN + GROUP + " ORDER BY SUM(o.net_amount_usd) DESC LIMIT 1"
        self.assertEqual(self.ask(LABEL, sql)["rows"], [["South"]])
        self.assertEqual(self.planner.analyze(LABEL)["answer"]["rows"], [["South"]])
        for wrong in (sql.replace("DESC", "ASC"), sql.replace("net_amount_usd", "gross_amount_usd")):
            self.assertEqual(self.ask(LABEL, wrong)["status"], "blocked")

    def test_unresolved_business_terms_never_reach_the_model(self):
        for question in ("net revenue by store", "net revenue and gross profit",
                         "net revenue by region and brand_name", "按地区统计 net revenue"):
            with self.subTest(question=question):
                result = self.planner.analyze(question)
                self.assertEqual(result["status"], "needs_clarification")
                self.assertTrue(result["analysis_request"]["unresolved_questions"])
                self.assertFalse(result["steps"])
                with patch.object(ScriptedModel, "generate_json", side_effect=AssertionError("unresolved")):
                    blocked = self.ask(question, TOTAL)
                    self.assertIn(blocked["status"], {"blocked", "needs_clarification"})
                    self.assertTrue(blocked["analysis_request"]["unresolved_questions"])

    def test_stale_plan_or_changed_compiled_metric_is_not_deliverable(self):
        plan = AnalysisPlan.model_validate(self.planner.analyze("net revenue by region")["plan"])
        stale = self.planner.analyze(TOP, plan=plan)
        self.assertEqual(stale["status"], "blocked")
        self.assertIsNone(stale["answer"])
        original = QuerySpecCompiler.compile

        def corrupt(**kwargs):
            spec = original(**kwargs)
            return spec.model_copy(update={"sql": spec.sql.replace(") AS net_revenue", ") * 2 AS net_revenue")})

        with patch.object(QuerySpecCompiler, "compile", side_effect=corrupt):
            changed = self.planner.analyze("net revenue")
        self.assertNotEqual(changed["status"], "succeeded")
        self.assertIsNone(changed["answer"])

    def test_combined_constraints_and_explicit_dimension_order(self):
        question = QUESTION + " in Q1 2024 order by region desc limit 2"
        result = self.planner.analyze(question)
        self.assertEqual(result["status"], "succeeded", result.get("stop_reason"))
        self.assertEqual([row[0] for row in result["answer"]["rows"]], ["West", "South"])
        context = self.context(question)
        spec = QuerySpecCompiler.for_context(context)
        self.assertEqual(self.ask(question, spec.sql)["rows"], result["answer"]["rows"])
        self.assertIn("sales_channel", spec.sql)
        self.assertIn("20240331", spec.sql)
        self.assertIn("ORDER BY dim_store.region DESC LIMIT 2", spec.sql)
        self.assertNotEqual(SemanticSQLValidator.for_context(context).validate(
            spec.sql.replace("region DESC", "region ASC")
        ).status, "passed")

    def test_missing_quarter_year_and_absent_values_do_not_become_success(self):
        self.assertEqual(self.planner.analyze("net revenue in Q1")["status"], "needs_clarification")
        result = self.ask("net revenue in Q1 1990", TOTAL + " WHERE o.order_date_key BETWEEN 19900101 AND 19900331")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["final_answer"]["status"], "partial")

    def test_time_grain_and_category_are_both_required(self):
        context = self.context("net revenue by region and month in Q1 2024")
        spec = QuerySpecCompiler.for_context(context)
        self.assertEqual(context.analysis_request.dimensions, ["calendar.month", "store.region"])
        validator = SemanticSQLValidator.for_context(context)
        self.assertEqual(validator.validate(spec.sql).status, "passed")
        self.assertNotEqual(validator.validate(
            REGION + " WHERE o.order_date_key BETWEEN 20240101 AND 20240331" + GROUP
        ).status, "passed")

    def test_rebound_date_or_metric_cannot_validate_an_old_request(self):
        for changed in ("date", "definition"):
            with self.subTest(changed=changed):
                context = self.context("net revenue in Q1 2024")
                if changed == "date":
                    context.date_context.ranges[0].end_date = "2024-12-31"
                else:
                    context.analysis_request.metric_definitions["net_revenue"]["expression"] = "SUM(1)"
                self.assertIsNone(QuerySpecCompiler.for_context(context))
                verdict = SemanticSQLValidator.for_context(context).validate(
                    TOTAL + " WHERE o.order_date_key BETWEEN 20240101 AND 20241231"
                )
                self.assertEqual(verdict.status, "unsupported")

    def test_contract_round_trip_and_chinese_ranking_patch(self):
        request = self.context(QUESTION).analysis_request
        ranked, reason = apply_patch("前2名", request)
        self.assertEqual(reason, "set_ranking")
        self.assertEqual((ranked.order_by, ranked.order_direction, ranked.top_n), ("net_revenue", "desc", 2))
        self.assertEqual(AnalysisRequest.model_validate_artifact(ranked.model_dump()), ranked)
        self.assertIsNone(request.top_n)
