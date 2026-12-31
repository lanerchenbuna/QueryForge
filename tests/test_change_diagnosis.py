"""The conversational path must deliver the planner's evidence and fail closed."""
from dataclasses import replace
from datetime import date
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from queryforge.application import AgentOptions, AgentService
from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.domain.analysis.request import AnalysisRequest
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from scripts.benchmark_agent import load_datasets
from scripts.benchmark_runners import isolated_config


QUESTION = "Why did net revenue increase in March 2024?"


class ChangeDiagnosisTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = isolated_config(load_datasets()["retail_orders"], Path(folder.name))
        self.config = replace(config, streaming_enabled=True)
        self.options = AgentOptions(database=config.database_path,
                                    semantic_model_path=config.semantic_model_path,
                                    sql_policy_path=config.sql_policy_path)

        def no_model(_):
            self.fail("monthly diagnosis must not call the model")

        def today():
            return date(2024, 3, 15)

        self.service = AgentService(config_loader=lambda **_: self.config, llm_factory=no_model, today_provider=today)
        self.planner = AnalysisPlannerService(config_loader=lambda: self.config, today_provider=today)

    def assert_reconciled(self, payload):
        diagnosis = payload["answer"]["diagnosis"]
        self.assertEqual(payload["final_answer"]["status"], "success")
        self.assertFalse(diagnosis["premise_confirmed"])
        self.assertEqual(diagnosis["observed_direction"], "decrease")
        self.assertIsNone(diagnosis["current_is_anomaly"])
        self.assertAlmostEqual(diagnosis["comparison"]["delta"], -1280.05)
        self.assertAlmostEqual(diagnosis["comparison"]["percent_change"], -10.60349769)
        parts = diagnosis["contributions"]["net_revenue"]
        self.assertTrue(parts["residual_explained"])
        self.assertAlmostEqual(parts["independent_current"], 10791.91)
        self.assertAlmostEqual(parts["independent_baseline"], 12071.96)
        self.assertAlmostEqual(parts["leaders"]["decrease"]["delta"], -1369.25)
        self.assertTrue(parts["leaders"]["increase"]["offsetting"])
        self.assertIn("无法证明", diagnosis["summary"])
        self.assertIn("方向不符", diagnosis["summary"])
        self.assertTrue(diagnosis["next_steps"])
        evidence = {e["evidence_id"]: e for e in payload["evidence"]}
        self.assertTrue(set(diagnosis["evidence_ids"]) <= evidence.keys())
        for finding in [*diagnosis["findings"], *diagnosis["next_steps"]]:
            self.assertTrue(finding["evidence_ids"])
            self.assertTrue(set(finding["evidence_ids"]) <= evidence.keys())
        sources = {e["kind"]: e["payload"] for e in evidence.values()}
        self.assertNotEqual(sources["metric_value"]["sql"], sources["metric_totals"]["sql"])
        return diagnosis

    def test_ask_reuses_plan_and_session_retains_only_the_request(self):
        planned = self.planner.analyze(QUESTION)
        expected = self.assert_reconciled(planned)
        result = self.service.ask(QUESTION, replace(self.options, new_session=True))
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.assert_reconciled(result)["summary"], expected["summary"])
        self.assertEqual(result["explanation"], expected["summary"])
        self.assertEqual(result["analysis_request"], planned["analysis_request"])
        self.assertEqual(result["rows"], planned["answer"]["rows"])
        self.assertEqual(result["columns"], planned["answer"]["columns"])
        artifacts = Path(result["agent_team"]["artifacts_dir"])
        saved = json.loads(next(artifacts.glob("*_change_diagnosis.json")).read_text())["payload"]
        self.assertEqual(saved["diagnosis"], result["answer"]["diagnosis"])
        self.assertEqual(saved["evidence"], result["evidence"])
        session = self.service._session_store(self.options, self.config).load_or_create(result["session"]["session_id"])
        turn = session.history[-1]
        self.assertEqual(turn.analysis_request, result["analysis_request"])
        self.assertNotIn('"rows"', session.model_dump_json())

    def test_stream_delivers_one_terminal_diagnosis(self):
        stream = self.service.stream(QUESTION, self.options)
        frames = list(stream)
        self.assertIsNone(stream.error)
        self.assertTrue(all(not f.result for f in frames[:-1]))
        self.assertEqual(frames[-1].outcome, "success")
        self.assert_reconciled(frames[-1].result)
        self.assertEqual(frames[-1].run_id, stream.result["run_id"])
        self.assertTrue(frames[-1].data.get("observability"))

    def test_partial_history_and_explicit_filters(self):
        current = self.service.ask("按渠道分析本月净收入为什么下降？", self.options)
        request = AnalysisRequest.model_validate(current["analysis_request"])
        self.assertEqual(request.time_range, "2024-03-01..2024-03-15")
        self.assertEqual(request.diagnosis.baseline_range, ("2024-02-01", "2024-02-15"))
        self.assertFalse(request.diagnosis.automatic_dimension)
        self.assertTrue(all(end.endswith("-15") for _, end in request.diagnosis.history_ranges))
        self.assertIsNone(current["answer"]["diagnosis"]["current_is_anomaly"])
        filtered = self.service.ask("Why did net revenue change in September 2024 excluding Web?", self.options)
        diagnosis = filtered["answer"]["diagnosis"]
        self.assertIsInstance(diagnosis["current_is_anomaly"], bool)
        self.assertNotIn("order.sales_channel", diagnosis["dimensions"])
        for item in filtered["evidence"]:
            if item["kind"] in ("metric_totals", "metric_value"):
                self.assertIn("sales_channel <> 'Web'", item["payload"]["sql"])

    def test_chinese_and_english_baselines_are_separate_from_target(self):
        for question in ("为什么2024年3月净收入环比下降？", "Why did net revenue decline in March 2024 vs last month?",
                         "What drove the decline in net revenue in March 2024?"):
            with self.subTest(question=question):
                result = self.service.ask(question, self.options)
                self.assertEqual(result["status"], "success", result.get("reason"))
                diagnosis = result["answer"]["diagnosis"]
                self.assertTrue(diagnosis["premise_confirmed"])
                self.assertEqual(diagnosis["baseline_range"], ["2024-02-01", "2024-02-29"])
        for question in ("为什么2024年3月净收入同比下降？", "Why did net revenue drop in January 2024?"):
            result = self.service.ask(question, self.options)
            self.assertEqual(result["status"], "partial")
            self.assertFalse(result.get("answer"))
            self.assertFalse(result.get("rows"))
            self.assertNotIn("对账通过", result["explanation"])

    def test_ambiguous_or_unsupported_change_cannot_run_a_scalar(self):
        for question in ("为什么净收入下降？", "为什么2024年3月广告收入下降？", "为什么2024年3月的净收入和利润下降？",
                         "为什么2024年3月净收入同比环比下降？", "为什么2024年3月净收入增长又下降？",
                         "Why did average order value decline in March 2024?",
                         "Why did net revenue drop in Europe in March 2024?", "2024年3月华东地区净收入为什么下降？",
                         "Why did March 2024 net revenue drop vs the previous week?", "Why did net revenue drop 30% in March 2024?",
                         "Why did net revenue drop in Q1 2024?", "Why did net revenue decline in March 2024 excluding Unknown?"):
            with self.subTest(question=question), patch.object(DatabaseTool, "execute_sql", side_effect=AssertionError("unexpected SQL")):
                result = self.service.ask(question, self.options)
                self.assertEqual(result["status"], "needs_clarification", result.get("reason"))
                self.assertFalse(result["steps"])
                self.assertFalse(result["evidence"])
                self.assertIsNone(result["answer"])

    def test_missing_evidence_or_unapproved_plan_never_yields_success(self):
        with patch("queryforge.domain.analysis.evidence.validate_answer", return_value=["missing evidence"]):
            result = self.service.ask(QUESTION, self.options)
        self.assertNotEqual(result["status"], "success")
        self.assertFalse(result.get("answer"))
        with patch.object(DatabaseTool, "execute_sql", side_effect=AssertionError("approval required")):
            result = self.service.ask(QUESTION, replace(self.options, plan_mode=True))
        self.assertEqual(result["status"], "blocked")

    @unittest.skipUnless(importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"), "API extras absent")
    def test_rest_parity(self):
        from fastapi.testclient import TestClient
        from queryforge.interfaces.api.app import create_app
        params = dict(question=QUESTION, database=self.options.database,
                      semantic_model_path=self.options.semantic_model_path, sql_policy_path=self.options.sql_policy_path)
        with TestClient(create_app(self.service)) as client:
            ask = client.post("/ask", json={**params, "report": True, "visualize": True})
            plan = client.post("/analyze", json=params)
            monthly = {**params, "question": "Why did net revenue drop this month?"}
            current = client.post("/ask", json=monthly).json()
            same = client.post("/analyze", json=monthly).json()
        self.assertEqual(current["analysis_request"]["time_range"], "2024-03-01..2024-03-15")
        self.assertEqual(current["analysis_request"], same["analysis_request"])
        self.assertEqual(ask.status_code, 200, ask.text[:250])
        self.assertEqual(plan.status_code, 200, plan.text[:250])
        self.assertEqual(self.assert_reconciled(ask.json())["summary"], self.assert_reconciled(plan.json())["summary"])
