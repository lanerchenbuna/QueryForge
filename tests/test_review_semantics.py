"""Regressions for the audited single-query and multi-candidate populations."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docs.demo.replay_project_review import ask, reference, today
from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.workflow.node.date_parser_node import DateParserNode
from scripts.benchmark_agent import load_datasets
from scripts.benchmark_runners import ScriptedModel, isolated_config

TOTAL = "SELECT SUM(net_amount_usd) AS net_revenue FROM fact_order"


class ReviewedRequestsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datasets = load_datasets()
        cls.retail = cls.datasets["retail_orders"]
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        config = isolated_config(cls.retail, Path(folder.name))
        cls.planner = AnalysisPlannerService(config_loader=lambda: config, today_provider=today)

    def test_continuous_distinct_and_reversed_windows(self):
        for text in ("from January 2024 to March 2024", "January through March 2024",
                     "2024 年 1 月至 3 月", "between January and March 2024",
                     "2024-01 ~ 2024-03"):
            ranges = DateParserNode.parse_rules(text, today())
            self.assertEqual([(r.start_date, r.end_date) for r in ranges],
                             [("2024-01-01", "2024-03-31")], text)
        windows = DateParserNode.parse_rules("March 2024 and January 2024", today())
        self.assertEqual([r.start_date for r in windows], ["2024-03-01", "2024-01-01"])
        for text in ("March 2024 to January 2024", "2024年2月30日", "2024 年 13 月"):
            with self.assertRaises(ValueError):
                DateParserNode.parse_rules(text, today())

    def test_audited_values_match_independent_sql_on_both_paths(self):
        for question, predicate, amount in (
            ("net revenue from January 2024 to March 2024", "order_date_key BETWEEN 20240101 AND 20240331", 32453.73),
            ("net revenue in 2024 年 3 月", "order_date_key BETWEEN 20240301 AND 20240331", 10791.91),
            ("2024年3月1日的净收入", "order_date_key = 20240301", 1865.75),
            ("net revenue excluding Web", "sales_channel <> 'Web'", 110196.88),
            ("净收入（不含 Web）", "sales_channel <> 'Web'", 110196.88),
            ("2024年3月Web渠道净收入", "order_date_key BETWEEN 20240301 AND 20240331 AND sales_channel = 'Web'", 3315.24),
        ):
            with self.subTest(question=question):
                sql = TOTAL + " WHERE " + predicate
                rows = reference(self.retail, sql).rows
                self.assertAlmostEqual(rows[0][0], amount)
                planned = self.planner.analyze(question)
                self.assertEqual(planned["status"], "succeeded", planned.get("stop_reason"))
                self.assertAlmostEqual(planned["answer"]["value"], amount)
                for count in (1, 2):
                    # The extra compiled candidate can repair a wrong model only
                    # if the same constraints were applied to both.
                    result, _ = ask(self.retail, question, sql if count == 1 else TOTAL, count)
                    self.assertEqual(result["status"], "success")
                    self.assertEqual(result["rows"], rows)
                    self.assertTrue(result["semantic_validation"]["verified"])
                    if count == 2:
                        self.assertFalse(result["candidate_selection"]["evaluations"][0].get("preview_attempted"))

    def test_unknown_conditions_and_incomplete_dates_do_not_reach_sql(self):
        for question in ("net revenue excluding Unknown", "net revenue excluding Web or App",
                         "net revenue in Europe", "net revenue for March", "net revenue after March 2024",
                         "net revenue last 3 weeks", "net revenue in calendar month 13",
                         "2024年2月30日净收入", "2024年3月上旬净收入", "2024年3月第一周净收入",
                         "net revenue on weekdays", "净收入和利润", "gross revenue", "average net revenue"):
            with self.subTest(question=question):
                result = self.planner.analyze(question)
                self.assertEqual(result["status"], "needs_clarification")
                self.assertEqual(result["steps"], [])
                with patch.object(ScriptedModel, "generate_json", side_effect=AssertionError("unresolved")):
                    result, _ = ask(self.retail, question, TOTAL, 2)
                self.assertIn(result["status"], {"blocked", "needs_clarification"})
                self.assertFalse(result.get("rows"))
                self.assertTrue(result["analysis_request"]["unresolved_questions"])

    def test_month_number_requires_a_permitted_dimension(self):
        result = self.planner.analyze("net revenue in calendar month 3")
        self.assertAlmostEqual(result["answer"]["value"], 10791.91)
        self.assertEqual(result["analysis_request"]["filters"], [{"expression": "dim_date.month_number = 3"}])
        dataset = self.datasets["anime_streaming"]
        sql = "SELECT SUM(revenue_usd) AS ad_revenue FROM fact_ad_impression"
        result, _ = ask(dataset, "Show ad revenue in calendar month 1.", sql, 2)
        self.assertIn(result["status"], {"blocked", "needs_clarification"})
        self.assertFalse(result.get("rows"))

    def test_natural_null_is_mandatory(self):
        dataset = self.datasets["support_tickets"]
        question = "How many stored customer satisfaction survey responses have a NULL score? Return one column named n."
        sql = "SELECT COUNT(*) AS n FROM fact_csat_response"
        for condition, success in ((" WHERE csat_score IS NULL", True), ("", False),
                                   (" WHERE csat_score IS NULL OR 1=1", False)):
            result, _ = ask(dataset, question, sql + condition, 1)
            self.assertEqual(result["status"], "success" if success else "blocked")
            if success:
                self.assertEqual(result["rows"], [[126]])
                self.assertEqual(result["analysis_request"]["filters"], [{"expression": "fact_csat_response.csat_score IS NULL"}])
