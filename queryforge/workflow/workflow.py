"""Fixed sequential workflow implementation."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone

from queryforge.workflow.node.base import Node
from queryforge.workflow.event_emitter import emit_event
from queryforge.core.schemas.models import Context, NodeResult, SqlAttempt
from queryforge.core.observability import (
    current_span_recorder,
    node_logging_context,
    run_logging_context,
)
from queryforge.domain.semantic import normalize_sql_signature


LOGGER = logging.getLogger("queryforge.workflow")


def _context_summary(context: Context) -> dict:
    """Bounded, payload-free summary of how far a stopped workflow got."""

    return {
        "completed_nodes": [
            result.node_name for result in context.node_results if result.success
        ],
        "tables_loaded": len(context.relevant_tables),
        "date_ranges": (
            len(context.date_context.ranges) if context.date_context else 0
        ),
        "sql_generated": context.sql_context is not None,
        "plan_approved": context.plan_approved,
        "query_executed": context.execution_result is not None,
        "retry_count": context.retry_count,
        "sql_attempts": len(context.sql_attempt_history),
        "fix_attempts": len(context.fix_attempts),
        "last_execution_error": context.last_execution_error,
    }


def _execute_observed_node(context: Context, node: Node) -> NodeResult:
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    emit_event(
        context.event_emitter,
        "node_started",
        context.run_id,
        node_name=node.name,
        status="running",
        message=f"Started {node.name}.",
    )
    recorder = current_span_recorder(context.run_id)
    with run_logging_context(context.run_id), node_logging_context(node.name):
        # The span is opened inside the node context so its run/node identity is
        # the node that actually produced the work.
        span = (
            recorder.begin(f"step.{node.name}", "step", attributes={"node": node.name})
            if recorder is not None
            else None
        )
        status = "success"
        try:
            LOGGER.info(
                "node_start node=%s started_at=%s", node.name, started_at.isoformat()
            )
            try:
                result = node.execute(context)
            except WorkflowCancelled:
                # Cancellation is not a node failure: it must reach the client as
                # ``cancelled`` and must never be persisted as a failed run.
                status = "cancelled"
                raise
            except Exception as exc:
                result = NodeResult(
                    node_name=node.name,
                    success=False,
                    status="failed",
                    error=f"Unexpected node error: {exc}",
                )
            ended_at = datetime.now(timezone.utc)
            duration_ms = round((time.perf_counter() - started) * 1000, 3)
            result = result.model_copy(
                update={
                    "started_at": started_at.isoformat(),
                    "ended_at": ended_at.isoformat(),
                    "duration_ms": duration_ms,
                }
            )
            context.node_results.append(result)
            status = "success" if result.success else "failed"
            emit_event(
                context.event_emitter,
                "node_completed" if result.success else "node_failed",
                context.run_id,
                node_name=node.name,
                status=result.status,
                message=result.message if result.success else result.error,
                data={"duration_ms": duration_ms},
            )
            log = LOGGER.info if result.success else LOGGER.error
            log(
                "node_end node=%s ended_at=%s duration_ms=%s success=%s error=%s",
                node.name,
                ended_at.isoformat(),
                duration_ms,
                result.success,
                result.error,
            )
        except BaseException:
            if status == "success":
                status = "failed"
            raise
        finally:
            if recorder is not None and span is not None:
                recorder.end(span, status=status)
    return result


class WorkflowError(RuntimeError):
    """Raised when a workflow node reports failure."""

    def __init__(self, node_name: str, error: str, context: Context) -> None:
        super().__init__(
            f"node={node_name}: {error}; context={_context_summary(context)}"
        )
        self.node_name = node_name
        self.context = context


class WorkflowCancelled(BaseException):
    """Raised when a streaming client disconnects and the run should stop.

    Deliberately *not* an :class:`Exception`: cancellation is not a workflow
    failure, so a generic ``except Exception`` handler (for example the
    orchestrator's failure path) must not catch it and persist the run as
    ``failed``. Streaming transports catch it explicitly and report the
    ``cancelled`` outcome.
    """

    def __init__(self, node_name: str, error: str, context: Context) -> None:
        super().__init__(
            f"node={node_name}: {error}; context={_context_summary(context)}"
        )
        self.node_name = node_name
        self.context = context
        self.cancelled = True


class Workflow:
    def __init__(self, context: Context, nodes: list[Node]) -> None:
        self.context = context
        self.nodes = nodes

    def run(self) -> dict:
        for node in self.nodes:
            result = _execute_observed_node(self.context, node)
            if not result.success:
                raise WorkflowError(
                    result.node_name,
                    result.error or f"Node {result.node_name} failed",
                    self.context,
                )

        if self.context.final_output is None:
            raise WorkflowError(
                "workflow",
                "Workflow completed without final output",
                self.context,
            )
        return self.context.final_output


class ReflectiveWorkflow:
    """Small bounded feedback loop for execution, reflection, and SQL repair."""

    def __init__(
        self,
        context: Context,
        setup_nodes: list[Node],
        gen_sql_node: Node,
        execute_sql_node: Node,
        reflect_node: Node,
        fix_node: Node,
        output_node: Node,
        parallel_candidates_node: Node | None = None,
        tool_loop_node: Node | None = None,
        visualization_node: Node | None = None,
        plan_output_node: Node | None = None,
        plan_node: Node | None = None,
        max_retries: int = 2,
        analysis_hook: Callable[[Context], None] | None = None,
        candidate_hook: Callable[[Context], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be zero or greater")
        self.context = context
        self.setup_nodes = setup_nodes
        self.gen_sql_node = gen_sql_node
        self.parallel_candidates_node = parallel_candidates_node
        self.tool_loop_node = tool_loop_node
        self.execute_sql_node = execute_sql_node
        self.reflect_node = reflect_node
        self.fix_node = fix_node
        self.output_node = output_node
        self.visualization_node = visualization_node
        self.plan_output_node = plan_output_node
        self.plan_node = plan_node
        self.max_retries = max_retries
        self.analysis_hook = analysis_hook
        self.candidate_hook = candidate_hook
        self.cancel_check = cancel_check

    def run(self) -> dict:
        for node in self.setup_nodes:
            self._run_required(node)
        if self.analysis_hook is not None:
            self._run_hook("agent_analysis", self.analysis_hook)
        if getattr(self.context, "final_output", None) is not None:
            assert self.context.final_output is not None
            return self.context.final_output
        request = getattr(self.context, "analysis_request", None)
        if request is not None and request.is_blocked:
            self.context.final_output = {
                "status": "needs_clarification", "question": self.context.task.question,
                "analysis_request": request.model_dump(mode="json"),
                "clarification_reasons": request.unresolved_questions,
            }
            return self.context.final_output
        # Candidate strategy. Exactly one SQL producer runs per attempt, and the
        # precedence is deliberate:
        #
        # 1. a tool-loop ``final_answer`` already produced SQL, so it is used as-is;
        # 2. otherwise, if several candidates are configured, they are generated and
        #    the selector picks one;
        # 3. otherwise a single generation runs.
        #
        # The consequence of (1) is that candidates are skipped whenever the tool
        # loop produced SQL — which is most complex requests, because complexity
        # routing enables both the tool loop *and* extra candidates. That is not a
        # dead branch, it is the intended precedence (observations gathered first,
        # then one answer), but it means "complex" does not imply "candidates ran".
        # Recorded here because the behaviour was previously inferable only from the
        # control flow, and a run could not report which strategy it used.
        tool_loop_produced_sql = False
        if self.tool_loop_node is not None and self.context.sql_context is None:
            self._run_required(self.tool_loop_node)
            tool_loop_produced_sql = self.context.sql_context is not None
            if getattr(self.context, "final_output", None) is not None:
                assert self.context.final_output is not None
                return self.context.final_output
        if not tool_loop_produced_sql and self.context.sql_context is None:
            if self.parallel_candidates_node is not None:
                self._run_required(self.parallel_candidates_node)
            else:
                self._run_required(self.gen_sql_node)
        self.context.candidate_strategy = (
            "tool_loop"
            if tool_loop_produced_sql
            else "parallel_candidates"
            if self.parallel_candidates_node is not None
            and self.context.candidate_selection is not None
            else "single_generation"
        )

        while True:
            self._check_cancelled()
            if self.candidate_hook is not None:
                self._run_hook("agent_candidate", self.candidate_hook)
                if getattr(self.context, "final_output", None) is not None:
                    assert self.context.final_output is not None
                    return self.context.final_output
            if self.plan_node is not None:
                self._run_required(self.plan_node)
                if self.plan_output_node is not None:
                    self._run_required(self.plan_output_node)
                    assert self.context.final_output is not None
                    return self.context.final_output

            self._register_attempt_signature()
            execute_result = self._run(self.execute_sql_node)
            attempt = SqlAttempt(
                attempt_number=len(self.context.sql_attempt_history) + 1,
                sql=self.context.sql_context.sql if self.context.sql_context else "",
                status="success" if execute_result.success else "failed",
                row_count=(
                    self.context.execution_result.row_count
                    if execute_result.success and self.context.execution_result
                    else None
                ),
                error=execute_result.error if not execute_result.success else None,
                execution_duration_ms=self.context.sql_execution_duration_ms,
            )
            self.context.sql_attempt_history.append(attempt)

            if not execute_result.success:
                error = execute_result.error or "Unknown SQL execution error"
                self.context.last_execution_error = error
                self.context.execution_errors.append(error)
                if (
                    self.context.sql_policy_decisions
                    and not self.context.sql_policy_decisions[-1].allowed
                ):
                    raise WorkflowError("execute_sql", error, self.context)
                LOGGER.warning(
                    "sql_retry_requested trigger=execution_failure retry_count=%s error=%s",
                    self.context.retry_count,
                    error,
                )
                self._require_retry("execution failure", error)
                self.context.retry_count += 1
                self._run_required(self.fix_node)
                continue

            self.context.last_execution_error = None
            # Reflection runs on every execution, unconditionally.
            #
            # A conditional skip was implemented and measured, then removed: the
            # gate required a self-verified generation (high confidence, no declared
            # assumptions, no declared risks) and it fired on **0 of 40** cases,
            # because the model correctly reports high confidence *together with*
            # material assumptions on essentially every question. Skipping on that
            # signal would have meant not asking for assumptions at all, which
            # trades audit visibility for latency. Measurements and the three
            # alternatives considered are recorded in docs/evaluation_baselines.md.
            self._run_required(self.reflect_node)
            reflection = self.context.reflection_result
            if reflection is None:
                raise WorkflowError(
                    "reflect", "ReflectNode did not produce a result", self.context
                )
            attempt.reflection_strategy = reflection.strategy
            attempt.reflection_reason = reflection.reason
            LOGGER.info(
                "reflection strategy=%s success=%s reason=%s",
                reflection.strategy,
                reflection.success,
                reflection.reason,
            )

            if reflection.strategy == "SUCCESS":
                self._finish_successfully()
                assert self.context.final_output is not None
                return self.context.final_output

            if reflection.strategy == "NEED_USER_REVIEW":
                # The reflection verdict is "I cannot decide whether this answers
                # the question". That is a clarification request, not a failure:
                # raising here produced zero payload and recorded the run as
                # failed, even though the model had correctly identified an
                # ambiguity (observed on the benchmark's only multi-turn case).
                # ``needs_clarification`` is already part of the platform's
                # terminal vocabulary (event protocol, REST mapping, gateway
                # wording, evaluator outcome set), so surface it as a result.
                self.context.final_output = self._clarification_output(reflection)
                return self.context.final_output

            self._require_retry(reflection.strategy, reflection.reason)
            self.context.retry_count += 1
            if reflection.strategy == "FIX_SQL":
                self.context.last_execution_error = (
                    "Reflection requested FIX_SQL: " + reflection.reason
                )
                if reflection.suggested_fix:
                    self.context.last_execution_error += (
                        " | Suggested fix: " + reflection.suggested_fix
                    )
                self._run_required(self.fix_node)
                continue

            if reflection.strategy == "REGENERATE":
                self.context.regeneration_feedback = reflection.reason
                if reflection.suggested_fix:
                    self.context.regeneration_feedback += (
                        " | Suggested direction: " + reflection.suggested_fix
                    )
                self.context.execution_result = None
                self.context.reflection_result = None
                self._run_required(self.gen_sql_node)
                continue

            raise WorkflowError(
                "reflect",
                f"Unsupported reflection strategy: {reflection.strategy}",
                self.context,
            )

    def _finish_successfully(self) -> None:
        """Assemble the final output, with the table fallback if a chart fails.

        Shared by the reflected-success path and the self-verified path so the two
        cannot drift apart in how a failed visualization is reported.
        """

        self._run_required(self.output_node)
        if self.visualization_node is None:
            return
        visualization_result = self._run(self.visualization_node)
        if visualization_result.success:
            return
        assert self.context.final_output is not None
        execution = self.context.execution_result
        self.context.final_output["visualization"] = {
            "chart_type": "table",
            "chart_config": {
                "format": "table",
                "columns": execution.columns if execution else [],
                "rows": execution.rows if execution else [],
            },
            "chart_path": None,
            "reason": "Visualization failed; SQL output remains valid.",
            "error": visualization_result.error,
        }

    def _clarification_output(self, reflection: Any) -> dict[str, Any]:
        """Structured clarification result for a NEED_USER_REVIEW verdict.

        Shaped to match the payload ``AnalysisPlannerService`` already returns
        for a clarification, so both execution paths report the same terminal
        status and reason vocabulary. The SQL and its result are kept: the
        ambiguity is about meaning, not about whether the query ran.
        """

        sql_context = self.context.sql_context
        execution = self.context.execution_result
        self.context.last_execution_error = None
        return {
            "status": "needs_clarification",
            "run_id": self.context.run_id,
            "question": self.context.task.question,
            "reason": reflection.reason,
            "strategy": reflection.strategy,
            "unresolved_questions": [reflection.reason],
            "sql": sql_context.sql if sql_context else None,
            "explanation": sql_context.explanation if sql_context else None,
            "tables_used": list(sql_context.tables_used) if sql_context else [],
            "columns": execution.columns if execution else [],
            "rows": execution.rows if execution else [],
            "row_count": execution.row_count if execution else 0,
            "retry_count": self.context.retry_count,
            "execution_errors": list(self.context.execution_errors),
        }

    def _register_attempt_signature(self) -> None:
        """Track normalized SQL per attempt and stop A -> B -> A repair cycles."""
        signature = normalize_sql_signature(
            self.context.sql_context.sql if self.context.sql_context else ""
        )
        if not signature:
            return
        signatures = self.context.task_context.setdefault("attempt_signatures", [])
        if not isinstance(signatures, list):
            signatures = []
            self.context.task_context["attempt_signatures"] = signatures
        if signature in signatures:
            previous = signatures.index(signature) + 1
            self._record_budget_error("Repeated SQL cycle")
            raise WorkflowError(
                "retry_limit",
                "Repeated SQL cycle detected: attempt "
                f"{len(signatures) + 1} reuses the normalized SQL already executed at "
                f"attempt {previous}; the repair loop is not making progress.",
                self.context,
            )
        signatures.append(signature)

    def _record_budget_error(self, detail: str) -> None:
        # Imported lazily: queryforge.workflow.errors imports WorkflowError from
        # this module, so a module-level import here would be circular.
        from queryforge.workflow.errors import record_error_category

        record_error_category(self.context, detail)

    def _require_retry(self, trigger: str, detail: str) -> None:
        if self.context.retry_count < self.max_retries:
            emit_event(
                self.context.event_emitter,
                "retrying",
                self.context.run_id,
                node_name="reflect",
                status="retrying",
                message=f"Retry requested: {trigger}.",
                data={"retry_number": self.context.retry_count + 1},
            )
            return
        attempts = [
            {
                "attempt": attempt.attempt_number,
                "status": attempt.status,
                "error": attempt.error,
                "reflection": attempt.reflection_strategy,
            }
            for attempt in self.context.sql_attempt_history
        ]
        self._record_budget_error(
            f"Maximum SQL retries ({self.max_retries}) exhausted after {trigger}"
        )
        raise WorkflowError(
            "retry_limit",
            f"Maximum SQL retries ({self.max_retries}) exhausted after {trigger}. "
            f"Last detail: {detail}. Attempt history: {attempts}",
            self.context,
        )

    def _run_required(self, node: Node) -> NodeResult:
        result = self._run(node)
        if not result.success:
            raise WorkflowError(
                result.node_name,
                result.error or f"Node {result.node_name} failed",
                self.context,
            )
        return result

    def _run(self, node: Node) -> NodeResult:
        self._check_cancelled()
        result = _execute_observed_node(self.context, node)
        # A cancellation that arrived while the node was running (for example the
        # SQLite progress handler interrupting a long statement) makes the node
        # fail, but the run is not a failure: report it as cancelled so it is
        # neither retried nor persisted as ``failed``.
        self._check_cancelled()
        return result

    def _check_cancelled(self) -> None:
        if self.cancel_check is not None and self.cancel_check():
            completed = [
                result.node_name
                for result in self.context.node_results
                if result.success
            ]
            raise WorkflowCancelled(
                completed[-1] if completed else "workflow",
                "Workflow cancelled because the streaming client disconnected.",
                self.context,
            )

    def _run_hook(self, name: str, hook: Callable[[Context], None]) -> None:
        try:
            hook(self.context)
        except WorkflowError:
            raise
        except Exception as exc:
            raise WorkflowError(name, str(exc), self.context) from exc
