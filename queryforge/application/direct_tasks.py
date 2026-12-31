"""Non-generative application routes with shared orchestration and delivery."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Callable

from queryforge.application.analysis_planner import AnalysisPlannerService
from queryforge.application.options import AgentOptions
from queryforge.core.config import Config
from queryforge.core.outcomes import derive_outcome
from queryforge.core.schemas.models import Context, SQLContext, SqlTask
from queryforge.domain.analysis.request import AnalysisRequest
from queryforge.domain.security import load_sql_policy
from queryforge.infrastructure.db.adapters import open_database as SQLiteConnector
from queryforge.infrastructure.storage import SQLHistoryStore
from queryforge.infrastructure.tools.database_tool import DatabaseTool
from queryforge.infrastructure.tools.reference_sql_tool import ReferenceSqlTool
from queryforge.orchestration.orchestrator.orchestrator import OrchestratorAgent
from queryforge.orchestration.schemas import TaskState
from queryforge.workflow.node.schema_linking_node import SchemaLinkingNode
from queryforge.workflow.node.subject_selection_node import SubjectSelectionNode


class DirectTaskExecutor:
    """Execute non-generative task routes while preserving orchestration artifacts."""

    @staticmethod
    def change_diagnosis(
        state: TaskState, orchestrator: OrchestratorAgent, task: SqlTask,
        config: Config, options: AgentOptions, *,
        cancel_check: Callable[[], bool] | None, today_provider: Callable[[], date] | None,
    ) -> dict:
        """Expose one planner run, including its original findings and evidence, to ask and SSE."""
        if ((options.plan_mode and not options.auto_approve_plan) or options.subject
                or options.subject_tree_enabled or config.subject_tree_enabled):
            # Do not silently execute a plan awaiting approval or drop a subject restriction.
            return {
                "run_id": state.run_id, "question": task.question, "status": "blocked",
                "reason": "Monthly diagnosis requires an approved, domain-scoped analysis without a subject restriction.",
            }
        state.current_phase = "analysis"
        orchestrator.start_phase(state, "analysis")
        bound_config = replace(config, orchestration_state_root=str(orchestrator.state_store.root))
        planner = AnalysisPlannerService(config_loader=lambda: bound_config, today_provider=today_provider)
        result = planner.analyze(
            task.question, run_id=state.run_id, cancel_check=cancel_check,
            database=task.database_path, domain_id=options.domain_id,
            semantic_model_path=options.semantic_model_path, sql_policy_path=options.sql_policy_path,
            entrypoint=options.entrypoint,
        )
        request = AnalysisRequest.model_validate(result["analysis_request"])
        outcome = derive_outcome(
            result_status=result["status"], cancelled=result.get("terminal_outcome") == "cancelled",
        )
        answer = result.get("answer") or {}
        diagnosis = answer.get("diagnosis") or {}
        evidence = result.get("evidence") or []
        grouped = next((e["payload"] for e in evidence if e["kind"] == "metric_value"), None)
        refs = set(diagnosis.get("evidence_ids", []))
        if outcome == "succeeded" and not (
            result.get("terminal_outcome") == "success"
            and grouped and grouped.get("sql") and diagnosis.get("findings") and refs
            and refs <= {e["evidence_id"] for e in evidence}
            and all(f.get("evidence_ids") and set(f["evidence_ids"]) <= refs for f in diagnosis["findings"])
            and (result.get("final_answer") or {}).get("status") == "success"
            and not result.get("validation_problems")
        ):
            outcome = "blocked"
            result.update(answer=None, final_answer=None, terminal_outcome="blocked", stop_reason="unverified_diagnosis")
        window = None
        if request.time_range and ".." in request.time_range:
            start, end = request.time_range.split("..", 1)
            window = {"ranges": [{"start_date": start, "end_date": end}]}
        payload = {**result["analysis_request"], "question": task.question,
                   "metrics": request.metric_ids, "time_range": window}
        if request.unresolved_questions:
            payload["clarifications"] = [
                {"aspect": "diagnosis", "severity": "high", "question": problem}
                for problem in request.unresolved_questions
            ]
        orchestrator.state_store.write_artifact(
            state, artifact_type="analysis_request", producer="AnalysisPlannerService",
            status=request.status, payload=payload,
        )
        result.update(question=task.question, run_id=state.run_id, status=outcome)
        if outcome != "succeeded":
            result["reason"] = result.get("stop_reason") or next(
                (s["error"] for s in result["steps"] if s.get("error")), "Insufficient diagnostic evidence."
            )
            result["explanation"] = "无法完成变化诊断，请核对指标、时间范围和两期数据。"
            return result
        orchestrator.state_store.write_artifact(
            state, artifact_type="change_diagnosis", producer="AnalysisPlannerService",
            status="valid", payload={"diagnosis": diagnosis, "evidence": evidence},
        )
        orchestrator.complete_phase(state, "analysis")
        # The table and copyable SQL are the same grouped dataset. Independent
        # totals and the comparison remain separate, addressable evidence.
        assert grouped is not None
        result.update(status="success", explanation=diagnosis["summary"], sql=grouped["sql"],
                      rows=answer["rows"], columns=answer["columns"], row_count=len(answer["rows"]))
        return result

    def metadata(
        self,
        state: TaskState,
        orchestrator: OrchestratorAgent,
        task: SqlTask,
        config: Config,
        options: AgentOptions,
        run_id: str,
    ) -> dict:
        context = self._new_context(task, config, run_id)
        with SQLiteConnector(task.database_path) as connector:
            database_tool = self._database_tool(connector, config, options)
            self._populate_context(context, database_tool, config, options)
            state.current_phase = "analysis"
            orchestrator.start_phase(state, "analysis")
            orchestrator.schema_architect.run(state, context)
            orchestrator.check_gate(state, "schema", context)
            if context.final_output is not None:
                return context.final_output
            orchestrator.knowledge.run(state, context)
            orchestrator.check_gate(state, "analysis", context)
            orchestrator.complete_phase(state, "analysis")
            if context.final_output is not None:
                return context.final_output
        return {
            "status": "success",
            "run_id": run_id,
            "question": task.question,
            "metadata": self._metadata_payload(context),
        }

    def sql_review(
        self,
        state: TaskState,
        orchestrator: OrchestratorAgent,
        task: SqlTask,
        config: Config,
        options: AgentOptions,
        run_id: str,
    ) -> dict:
        context = self._new_context(task, config, run_id)
        with SQLiteConnector(task.database_path) as connector:
            database_tool = self._database_tool(connector, config, options)
            self._populate_context(context, database_tool, config, options)
            self._run_review_analysis(state, orchestrator, context)
            if context.final_output is not None:
                return context.final_output
            sql = self._run_review_candidate(
                state, orchestrator, context, database_tool, task.question
            )
            review_ref = self._run_review_gate(
                state, orchestrator, context, database_tool, task.question
            )
            if context.final_output is not None:
                return context.final_output
            state.current_phase = "completion"
            orchestrator.start_phase(state, "completion")
            orchestrator.ops.run(state)
            orchestrator.complete_phase(state, "completion")
        return {
            "status": "success",
            "run_id": run_id,
            "question": task.question,
            "sql": sql,
            "review_artifact": review_ref.model_dump(mode="json"),
            "executed": False,
        }

    @staticmethod
    def _run_review_analysis(
        state: TaskState,
        orchestrator: OrchestratorAgent,
        context: Context,
    ) -> None:
        state.current_phase = "analysis"
        orchestrator.start_phase(state, "analysis")
        orchestrator.product_analyst.run(state, context)
        orchestrator.schema_architect.run(state, context)
        orchestrator.check_gate(state, "analysis", context)
        orchestrator.complete_phase(state, "analysis")

    @staticmethod
    def _run_review_candidate(
        state: TaskState,
        orchestrator: OrchestratorAgent,
        context: Context,
        database_tool: DatabaseTool,
        question: str,
    ) -> str | None:
        sql = orchestrator.sql_review.extract_sql(question)
        state.current_phase = "candidate"
        orchestrator.start_phase(state, "candidate")
        if sql:
            context.sql_context = SQLContext(
                sql=sql,
                explanation="User-provided SQL for static review.",
                tables_used=[],
            )
            orchestrator.sql_developer.run(state, context)
            try:
                orchestrator.governance.run(state, context, database_tool)
            except Exception:
                pass  # Governance already persisted the blocking decision.
        else:
            orchestrator.state_store.write_artifact(
                state,
                artifact_type="sql_candidate",
                producer="SQLDeveloperAgent",
                status="blocked",
                payload={
                    "sql": None,
                    "reason": "No SELECT or WITH statement was found in the request.",
                    "generated_by": "user_input_extraction",
                },
            )
        orchestrator.complete_phase(state, "candidate")
        return sql

    @staticmethod
    def _run_review_gate(
        state: TaskState,
        orchestrator: OrchestratorAgent,
        context: Context,
        database_tool: DatabaseTool,
        question: str,
    ):
        state.current_phase = "review"
        orchestrator.start_phase(state, "review")
        review_ref = orchestrator.sql_review.run(
            state,
            question,
            database_tool,
            context.semantic_model,
        )
        orchestrator.complete_phase(state, "review")
        orchestrator.check_gate(state, "review", context)
        if context.final_output is None:
            orchestrator.check_gate(state, "sql_candidate", context)
        return review_ref

    @staticmethod
    def _new_context(task: SqlTask, config: Config, run_id: str) -> Context:
        return Context(
            task=task,
            run_id=run_id,
            selected_provider=config.llm_provider,
            selected_model=config.llm_model,
            reference_examples=ReferenceSqlTool(task.database_path).find_similar(
                task.question
            ),
            vector_kb_enabled=False,
            vector_kb_status="disabled",
            vector_write_status="disabled",
        )

    @staticmethod
    def _database_tool(
        connector: SQLiteConnector,
        config: Config,
        options: AgentOptions,
    ) -> DatabaseTool:
        policy, source = load_sql_policy(
            options.sql_policy_path or config.sql_policy_path
        )
        return DatabaseTool(connector, policy, policy_source_path=source)

    @staticmethod
    def _populate_context(
        context: Context,
        database_tool: DatabaseTool,
        config: Config,
        options: AgentOptions,
    ) -> None:
        context.sql_policy = database_tool.policy_summary
        subject_result = SubjectSelectionNode(
            enabled=options.subject_tree_enabled or config.subject_tree_enabled,
            subject_tree_path=options.subject_tree_path or config.subject_tree_path,
            requested_subject=options.subject,
            default_subject=options.default_subject or config.default_subject,
        ).execute(context)
        context.node_results.append(subject_result)
        if not subject_result.success:
            raise ValueError(subject_result.error or "Could not select subject scope")
        schema_result = SchemaLinkingNode(
            database_tool,
            vector_store=None,
            vector_top_k=0,
            semantic_model_path=(
                options.semantic_model_path or config.semantic_model_path
            ),
        ).execute(context)
        context.node_results.append(schema_result)
        if not schema_result.success:
            raise ValueError(schema_result.error or "Could not inspect database schema")
        if options.history_top_k > 0:
            try:
                # This is the second production reader of the same history table.
                # It must apply the same governance as the workflow reader
                # (`WorkflowRunner`): a run bound to a data domain may not be fed
                # another domain's SQL as a few-shot example, and only examples a
                # human reviewed (or the curated import) count as trusted
                # positives — execution success alone does not prove correctness.
                store = SQLHistoryStore(config.history_db_path)
                result = store.search_with_evidence(
                    context.task.question,
                    top_k=options.history_top_k,
                    domain_id=getattr(options, "domain_id", None),
                    trusted_only=True,
                )
                context.history_matches = result.matches
                context.task_context["history_retrieval"] = result.evidence
            except Exception as exc:
                context.history_error = str(exc)
                context.history_write_status = "failed"

    @staticmethod
    def _metadata_payload(context: Context) -> dict:
        return {
            "tables": [
                {
                    "name": schema.table_name,
                    "columns": [
                        column.model_dump(mode="json") for column in schema.columns
                    ],
                    "foreign_keys": [
                        foreign_key.model_dump(mode="json")
                        for foreign_key in schema.foreign_keys
                    ],
                }
                for schema in context.relevant_tables
            ],
            "semantic_model": (
                {
                    "name": context.semantic_model.model.name,
                    "entities": [
                        entity.model_dump(mode="json")
                        for entity in context.semantic_model.model.entities
                    ],
                    "metrics": [
                        metric.model_dump(mode="json")
                        for metric in context.semantic_model.model.metrics
                    ],
                }
                if context.semantic_model
                else None
            ),
            "history_examples": [
                match.model_dump(mode="json") for match in context.history_matches
            ],
            "reference_examples": [
                example.model_dump(mode="json")
                for example in context.reference_examples
            ],
        }
