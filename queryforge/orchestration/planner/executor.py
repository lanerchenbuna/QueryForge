"""Dependency-ordered execution of an analysis plan with bounded replanning.

The executor is deliberately deterministic about *control flow* and agnostic
about *who* produced the plan: independent steps run concurrently on a thread
pool that shares exactly one :class:`~queryforge.orchestration.tools.budget.BudgetManager`,
dependent steps wait for their dependencies, and every failure is classified
through :mod:`queryforge.workflow.errors`.

Stopping is evidence driven: the task only reports ``succeeded`` when
``compose_answer`` completed *and* every promised evidence kind was produced.
A missing intermediate evidence kind yields ``partial``/``failed`` — never
``succeeded``.  When a metric query fails because the requested slice has no
data, the executor may replan at most ``max_replans`` times by swapping in a
legal alternative dimension that the semantic model declares.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Callable, Mapping, Sequence

from queryforge.core.observability import (
    Span,
    SpanRecorder,
    sanitize_attributes,
    stable_digest,
)
from queryforge.domain.analysis import AnalysisRequest
from queryforge.domain.semantic.model import SemanticModelLoader
from queryforge.domain.semantic.periods import (
    period_bounds,
    period_label,
    require_complete_period,
)
from queryforge.domain.semantic.query_constraints import (
    UnsupportedConstraint,
    require_filter_predicates,
)
from queryforge.domain.semantic.schemas import MetricMatch, MetricTimeContract
from queryforge.domain.semantic.sql_ast_index import normalize_dialect
from queryforge.domain.semantic.sql_validator import (
    QuerySpec,
    QuerySpecCompiler,
    SemanticSQLValidator,
)
from queryforge.orchestration.planner.executor_diagnostics import (
    _ExecutorDiagnosticsMixin,
)
from queryforge.orchestration.planner.executor_models import (
    EVIDENCE_KINDS,
    STEP11_ACTIONS,
    AnalysisExecutionResult,
    DataAbsentError,
    StepResult,
    StepStatus,
    UnsupportedAnalysisError,
    _calendar_position,
    _canonical,
    _entity_of_dimension,
    _ExecutionState,
    _STEP_SPAN_STATUS,
    _with_alternative_dimensions,
)
from queryforge.orchestration.planner.plan import (
    LOCAL_ACTIONS,
    AnalysisPlan,
    PlanStep,
    PlanValidator,
    PlanViolation,
)
from queryforge.orchestration.runtime.execution_journal import (
    IDEMPOTENCY_POLICY,
    ExecutionJournal,
    RunNotResumable,
)
from queryforge.orchestration.tools.budget import BudgetManager
from queryforge.orchestration.tools.registry import ToolRegistry
from queryforge.orchestration.tools.specs import (
    ToolBudgetError,
    ToolContext,
    ToolDenied,
    ToolObservation,
    ToolUnavailable,
)
from queryforge.workflow.errors import WorkflowErrorCategory, categorize_error


def _dialect_for_tool_context(context: ToolContext) -> str:
    database_tool = getattr(context, "database_tool", None)
    return normalize_dialect(getattr(database_tool, "dialect", None))


class AnalysisExecutor(_ExecutorDiagnosticsMixin):
    """Execute a validated plan, sharing one budget across parallel steps."""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        budget_manager: BudgetManager | None = None,
        max_replans: int = 2,
        max_workers: int = 4,
        mode: str = "execute",
        tool_context_factory: Callable[[], ToolContext] | None = None,
        max_steps: int = 32,
        clock: Callable[[], float] = time.monotonic,
        journal: ExecutionJournal | None = None,
        run_versions: dict[str, Any] | None = None,
        worker_id: str = "worker",
        lease_ttl_seconds: float = 60.0,
        cancel_check: Callable[[], bool] | None = None,
        force_resume: bool = False,
        analysis_request: AnalysisRequest | None = None,
        compile_spec: bool = True,
        evidence_layer: bool = True,
        span_recorder: SpanRecorder | None = None,
    ) -> None:
        if max_replans < 0:
            raise ValueError("max_replans must be zero or greater")
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        self.registry = registry
        self.budget_manager = budget_manager or registry.budget_manager
        self.max_replans = max_replans
        self.max_workers = max_workers
        self.mode = mode
        self.tool_context_factory = tool_context_factory
        self.max_steps = max_steps
        self._clock = clock
        self.journal = journal
        self.run_versions: dict[str, Any] = dict(run_versions or {})
        self.worker_id = worker_id
        self.lease_ttl_seconds = max(float(lease_ttl_seconds), 1.0)
        self.cancel_check = cancel_check
        self.force_resume = force_resume
        self.analysis_request = analysis_request
        self.compile_spec = bool(compile_spec)
        self.evidence_layer = bool(evidence_layer)
        self.span_recorder = span_recorder

    # ---------------------------------------------------------- observability

    def _begin_span(
        self, name: str, kind: str, attributes: dict[str, Any] | None = None
    ) -> Span | None:
        """Start a span of this run, or return ``None`` when observed by nobody."""

        if self.span_recorder is None:
            return None
        return self.span_recorder.begin(name, kind, attributes=attributes)

    def _end_span(
        self,
        span: Span | None,
        *,
        status: str,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        """Finish a span, sanitizing late attributes exactly like ``begin`` does."""

        if span is None or self.span_recorder is None:
            return
        if attributes:
            span.attributes.update(sanitize_attributes(attributes))
        self.span_recorder.end(span, status=status)

    def _budget_category(self, tool: str) -> str | None:
        """The declared budget category of ``tool`` (``None`` when undeclared)."""

        try:
            return str(self.registry.resolve(tool).budget_category)
        except Exception:  # pragma: no cover
            return None

    @staticmethod
    def _tool_span_status(observation: ToolObservation) -> str:
        """Map one tool observation onto the span status vocabulary."""

        return "success" if observation.status == "succeeded" else "failed"

    def _execute_tool(
        self,
        tool: str,
        params: Mapping[str, Any],
        *,
        context: ToolContext,
        step: PlanStep,
    ) -> ToolObservation:
        """Call one registry tool and record its ``tool`` span."""

        span = self._begin_span(
            f"tool.{tool}",
            "tool",
            {
                "tool": tool,
                "action": step.action,
                "step_id": step.id,
                "mode": self.mode,
                "cache": "miss",
                "budget_category": self._budget_category(tool),
            },
        )
        try:
            observation = self.registry.execute(
                tool, params, context=context, mode=self.mode
            )
        except BaseException as exc:
            self._end_span(
                span,
                status="failed",
                attributes={"error_type": type(exc).__name__},
            )
            raise
        call = observation.call
        self._end_span(
            span,
            status=self._tool_span_status(observation),
            attributes={
                "tool_status": observation.status,
                "error_category": observation.error_category,
                "budget_outcome": (
                    "denied"
                    if observation.error_category == WorkflowErrorCategory.budget.value
                    else "allowed"
                ),
                "budget_remaining_tool_calls": self.budget_manager.remaining(
                    "max_tool_calls"
                ),
                "truncated": observation.truncated,
                "duration_ms": observation.duration_ms,
                "output_rows": getattr(call, "output_rows", None),
            },
        )
        return observation

    def _execute_sql(
        self,
        tool: str,
        sql: str,
        *,
        context: ToolContext,
        step: PlanStep,
        limit: int | None = None,
    ) -> ToolObservation:
        """Run one governed SQL tool with a ``sql`` span around it."""

        statement = sql if isinstance(sql, str) else str(sql)
        span = self._begin_span(
            "sql.execute",
            "sql",
            {
                "tool": tool,
                "step_id": step.id,
                "statement_chars": len(statement),
                "statement_digest": stable_digest(statement),
            },
        )
        params: dict[str, Any] = {"sql": statement}
        if limit is not None:
            params["limit"] = limit
        try:
            observation = self._execute_tool(tool, params, context=context, step=step)
        except BaseException as exc:
            self._end_span(
                span,
                status="failed",
                attributes={"error_type": type(exc).__name__},
            )
            raise
        payload = observation.result if isinstance(observation.result, dict) else {}
        row_count = payload.get("row_count")
        self._end_span(
            span,
            status=self._tool_span_status(observation),
            attributes={
                "tool_status": observation.status,
                "row_count": row_count if isinstance(row_count, int) else None,
                "truncated": observation.truncated,
            },
        )
        return observation

    # ----------------------------------------------------------------- execute

    def execute(
        self,
        plan: AnalysisPlan,
        *,
        tool_context: ToolContext | None = None,
        validate: bool = True,
    ) -> AnalysisExecutionResult:
        """Run ``plan`` to completion (or to a documented stop condition)."""

        if validate:
            PlanValidator.validate(plan, self.registry, self.mode)
        if len(plan.steps) > self.max_steps:
            raise PlanViolation(
                [f"too_many_steps: {len(plan.steps)} > {self.max_steps}"]
            )

        state = _ExecutionState(plan=plan, generated_by=self.budget_manager)
        state.inherited_usage = dict(
            (self.journal.budget() or {}).get("usage") or {}
            if self.journal is not None
            else {}
        )
        if self.journal is not None:
            if self.journal.journal.terminal() and not self.force_resume:
                raise RunNotResumable(
                    f"run {self.journal.journal.run_id!r} already ended as "
                    f"{self.journal.journal.terminal_outcome!r}; refusing to revive it"
                )
            self.journal.expire_leases()
            self.journal.register_plan(plan, versions=self.run_versions)
            state.reuse_allowed, state.reuse_denied = self._reuse_plan(plan)
        plan.status = "running"
        base_context = self._base_context(tool_context)

        while True:
            if self._cancelled():
                state.stop_reason = "cancelled"
                break
            ordered = [step.id for step in PlanValidator.topological_order(plan)]
            ready = self._ready_steps(ordered, state)
            if not ready:
                break
            if state.stop_reason is not None:
                break
            self._run_batch(ready, state, base_context)
            if state.stop_reason is not None:
                break
            if state.clarification is not None:
                state.stop_reason = "needs_clarification"
                break
            if state.blocked_reason is not None:
                state.stop_reason = "blocked"
                break
            if state.budget_exhausted:
                state.stop_reason = "budget_exhausted"
                break
            if state.no_progress_repeat:
                state.stop_reason = "no_progress_repeat"
                break
            if not self._replan_failed_metric_steps(state):
                continue
            if not self._ready_steps(
                [item.id for item in PlanValidator.topological_order(plan)], state
            ):
                break

        self._finalize(plan, state)
        result = state.result(self.budget_manager)
        result.reused_steps = list(state.reused_steps)
        result.recomputed_steps = list(state.recomputed_steps)
        result.lease_conflicts = list(state.lease_conflicts)
        result.reuse_denied = dict(state.reuse_denied)
        if self.journal is not None:
            self.journal.record_budget(self.budget_manager.snapshot())
            outcome = self._terminal_outcome(result, state)
            self.journal.mark_terminal(outcome)
            result.terminal_outcome = outcome
        return result

    # ------------------------------------------------------- durable execution

    def _cancelled(self) -> bool:
        if self.cancel_check is None:
            return False
        try:
            return bool(self.cancel_check())
        except Exception:  # pragma: no cover
            return False

    @staticmethod
    def _terminal_outcome(result: AnalysisExecutionResult, state: _ExecutionState) -> str:
        if state.stop_reason == "cancelled":
            return "cancelled"
        mapping = {
            "succeeded": "success",
            "partial": "partial",
            "blocked": "blocked",
            "failed": "failed",
        }
        return mapping.get(result.status, "failed")

    def _reuse_step(
        self,
        step: PlanStep,
        step_id: str,
        context: ToolContext,
        state: _ExecutionState,
        result: StepResult,
    ) -> bool:
        """Reuse a recorded success instead of executing the step again."""
        assert self.journal is not None
        record = self.journal.step(step_id)
        if record is None or not record.reusable():
            return False
        kind = self._evidence_kind(step)
        outputs = dict(record.outputs or {})
        if step.action not in LOCAL_ACTIONS:
            evidence_id = (
                record.evidence_ids[0] if record.evidence_ids else context.evidence_id(kind)
            )
            state.record_evidence(step, evidence_id, kind, outputs)
            result.evidence_ids = [evidence_id]
        else:
            result.evidence_ids = list(record.evidence_ids)
            if outputs.get("answer") is not None:
                state.answer = outputs.get("answer")
        result.outputs = outputs
        result.status = "succeeded"
        result.duration_ms = 0.0
        result.tool_calls = 0
        state.reused_steps.append(step_id)
        return True

    def _reuse_plan(
        self, plan: AnalysisPlan
    ) -> tuple[dict[str, bool], dict[str, str]]:
        """Decide which steps may reuse a recorded success."""
        allowed: dict[str, bool] = {}
        denied: dict[str, str] = {}
        assert self.journal is not None
        for step in PlanValidator.topological_order(plan):
            fingerprint = self.journal.fingerprint_step(
                step.action,
                dict(step.inputs or {}),
                plan_version=plan.version,
                versions=self.journal.versions,
            )
            blocker = self._reuse_blocker(step)
            if blocker is not None:
                allowed[step.id] = False
                denied[step.id] = blocker
                continue
            upstream_ok = all(
                allowed.get(dependency, False) for dependency in step.depends_on
            )
            record = self.journal.reusable_step(step.id, fingerprint)
            allowed[step.id] = bool(upstream_ok and record is not None)
            if record is not None and not upstream_ok:
                denied[step.id] = (
                    "upstream step must be recomputed; this step's inputs are "
                    "unproven"
                )
        return allowed, denied

    def _non_repeatable_blocker(self, step: PlanStep) -> str | None:
        """Refuse to blindly repeat a side effect with an unknown outcome (15-E1)."""
        if self.journal is None or self.force_resume:
            return None
        record = self.journal.step(step.id)
        if record is None or record.outcome_certain:
            return None
        policy = IDEMPOTENCY_POLICY.get(record.idempotency_class) or {}
        if policy.get("safe_to_repeat", True):
            return None
        max_attempts = int(policy.get("max_attempts", 1) or 1)
        if record.attempt < max_attempts:
            return None
        return (
            f"side_effect_not_repeatable: step {step.id!r} was interrupted after "
            f"{record.attempt} attempt(s) of {record.idempotency_class.value} with an "
            "unknown outcome; verify the external state before resuming "
            "(pass force_resume to confirm the verification)"
        )

    def _reuse_blocker(self, step: PlanStep) -> str | None:
        """Why this step must not be reused right now, or ``None`` when it may."""
        from queryforge.orchestration.planner.plan import ACTION_TOOL_MAP

        tool = ACTION_TOOL_MAP.get(step.action)
        if tool is None:
            return None
        try:
            if not self.registry.is_available(tool):
                return f"tool {tool!r} is no longer implemented"
            if not self.registry.allows(tool, self.mode):
                return (
                    f"tool {tool!r} is not authorised in mode {self.mode!r} any more"
                )
        except Exception as exc:  # pragma: no cover
            return f"authorisation could not be verified: {exc}"
        return None

    # ------------------------------------------------------------------ batching

    def _ready_steps(self, ordered: Sequence[str], state: _ExecutionState) -> list[str]:
        ready: list[str] = []
        for step_id in ordered:
            if state.results[step_id].status != "pending":
                continue
            step = state.plan.step(step_id)
            assert step is not None
            dependencies = [state.results[item] for item in step.depends_on]
            if any(not item.terminal for item in dependencies):
                continue
            failed = [item for item in dependencies if not item.succeeded]
            if failed:
                state.results[step_id].status = "skipped"
                state.results[step_id].error = (
                    "upstream_failure: " + ", ".join(item.step_id for item in failed)
                )
                state.results[step_id].error_category = (
                    failed[0].error_category or WorkflowErrorCategory.unknown.value
                )
                continue
            if self._is_repeat(step, state):
                state.results[step_id].status = "skipped"
                state.results[step_id].error = "no_progress_repeat: identical step already ran"
                state.results[step_id].error_category = WorkflowErrorCategory.budget.value
                state.no_progress_repeat = True
                continue
            ready.append(step_id)
        return ready

    def _run_batch(
        self,
        step_ids: Sequence[str],
        state: _ExecutionState,
        base_context: ToolContext,
    ) -> None:
        if not step_ids:
            return
        if len(step_ids) == 1:
            self._execute_step(step_ids[0], state, base_context)
            return
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {
                pool.submit(self._execute_step, step_id, state, base_context): step_id
                for step_id in step_ids
            }
            for future in futures:
                future.result()

    # -------------------------------------------------------------- step runner

    def _execute_step(
        self, step_id: str, state: _ExecutionState, base_context: ToolContext
    ) -> None:
        """Run one plan step and record its ``step`` span around the attempt."""

        step = state.plan.step(step_id)
        if step is None:  # pragma: no cover
            return
        span = self._begin_span(
            f"step.{step.id}",
            "step",
            {
                "action": step.action,
                "step_id": step.id,
                "plan_version": state.plan.version,
                "cache": "miss",
            },
        )
        try:
            self._run_step(step_id, state, base_context)
        finally:
            result = state.results[step_id]
            self._end_span(
                span,
                status=_STEP_SPAN_STATUS.get(result.status, "failed"),
                attributes={
                    "step_status": result.status,
                    "cache": "hit" if step_id in state.reused_steps else "miss",
                    "tool_calls": result.tool_calls,
                    "error_category": result.error_category,
                    "duration_ms": result.duration_ms,
                },
            )

    def _run_step(
        self, step_id: str, state: _ExecutionState, base_context: ToolContext
    ) -> None:
        step = state.plan.step(step_id)
        if step is None:  # pragma: no cover
            return
        result = state.results[step_id]
        result.status = "running"
        started = self._clock()
        context = self._step_context(base_context, step, state)
        if self.journal is not None:
            fingerprint = self.journal.fingerprint_step(
                step.action,
                dict(step.inputs or {}),
                plan_version=state.plan.version,
                versions=self.journal.versions,
            )
            if state.reuse_allowed.get(step_id):
                reused = self._reuse_step(step, step_id, context, state, result)
                if reused:
                    return
            lease = self.journal.acquire_lease(
                step_id, owner=self.worker_id, ttl_seconds=self.lease_ttl_seconds
            )
            if lease is None:
                result.status = "blocked"
                result.error = "lease_held_by_another_worker"
                result.error_category = WorkflowErrorCategory.budget.value
                state.lease_conflicts.append(step_id)
                state.stop_reason = "lease_conflict"
                return
            if self.journal is not None:
                blocker = self._non_repeatable_blocker(step)
                if blocker is not None:
                    result.status = "blocked"
                    result.error = blocker
                    result.error_category = WorkflowErrorCategory.permission.value
                    state.blocked_reason = blocker
                    state.stop_reason = "blocked"
                    self.journal.record_failure(
                        step_id, error=blocker, status="blocked"
                    )
                    return
            state.recomputed_steps.append(step_id)
            self.journal.begin_attempt(
                step_id,
                action=step.action,
                fingerprint=fingerprint,
                budget=dict(step.budget or {}),
            )
        before_calls = len(self.registry.journal)
        try:
            outputs = self._dispatch(step, context, state, result)
        except ToolBudgetError as exc:
            self._fail(
                result,
                exc,
                WorkflowErrorCategory.budget.value,
                state,
                status="failed",
            )
            state.budget_exhausted = True
        except ToolDenied as exc:
            self._fail(
                result, exc, WorkflowErrorCategory.permission.value, state, status="blocked"
            )
            state.blocked_reason = str(exc)
        except ToolUnavailable as exc:
            self._fail(
                result, exc, WorkflowErrorCategory.unsupported.value, state, status="failed"
            )
        except Exception as exc:
            category = (
                WorkflowErrorCategory.data_quality
                if isinstance(exc, DataAbsentError)
                else categorize_error(exc)
            )
            status = "blocked" if category is WorkflowErrorCategory.permission else "failed"
            self._fail(result, exc, category.value, state, status=status)
            if status == "blocked":
                state.blocked_reason = str(exc)
        else:
            result.outputs = outputs
            kind = self._evidence_kind(step)
            evidence_id = context.evidence_id(kind)
            if step.action not in LOCAL_ACTIONS:
                state.record_evidence(step, evidence_id, kind, outputs)
                result.evidence_ids = [evidence_id]
            elif outputs.get("answer") is not None:
                result.evidence_ids = state.answer_evidence_ids(step, outputs)
            result.status = "succeeded"
            if self.journal is not None:
                self.journal.record_success(
                    step_id,
                    evidence_ids=list(result.evidence_ids),
                    outputs=dict(outputs or {}),
                )
        finally:
            result.duration_ms = round(max(0.0, (self._clock() - started) * 1000.0), 3)
            result.tool_calls = max(0, len(self.registry.journal) - before_calls)
            if self.journal is not None:
                self.journal.release_lease(step_id, owner=self.worker_id)

    def _fail(
        self,
        result: StepResult,
        error: Exception,
        category: str,
        state: _ExecutionState,
        *,
        status: StepStatus,
    ) -> None:
        result.status = status
        result.error = str(error)
        result.error_category = category
        state.error_categories.append(category)
        if status == "failed" and category == WorkflowErrorCategory.data_quality.value:
            result.outputs["data_absent"] = True
        if self.journal is not None:
            journal_status = (
                "cancelled"
                if state.stop_reason == "cancelled"
                else "blocked"
                if status == "blocked"
                else "failed"
            )
            self.journal.record_failure(
                result.step_id,
                error=str(error),
                error_category=category,
                status=journal_status,
            )

    # ------------------------------------------------------------- dispatch

    @staticmethod
    def _evidence_kind(step: PlanStep) -> str:
        if step.action == "query_metric" and step.inputs.get("result_role") == "metric_totals":
            return "metric_totals"
        return EVIDENCE_KINDS.get(step.action, step.action)

    def _dispatch(
        self,
        step: PlanStep,
        context: ToolContext,
        state: _ExecutionState,
        result: StepResult,
    ) -> dict[str, Any]:
        action = step.action
        if action == "resolve_metric":
            return self._resolve_metric(step, context, state)
        if action == "check_data_quality":
            return self._check_data_quality(step, context, state)
        if action == "query_metric":
            return self._query_metric(step, context, state, result)
        if action == "compose_answer":
            return self._compose_answer(step, state)
        if action in STEP11_ACTIONS:
            return self._dispatch_computed(action, step, context, state)
        observation = self._execute_tool(
            self._tool_for(action), dict(step.inputs), context=context, step=step
        )
        if not observation.ok:
            raise self._error_for_observation(observation)
        return dict(observation.result or {})

    def _tool_for(self, action: str) -> str:
        from queryforge.orchestration.planner.plan import ACTION_TOOL_MAP

        tool = ACTION_TOOL_MAP.get(action)
        if tool is None:
            raise ToolUnavailable(
                f"plan action {action!r} has no tool binding",
                tool=action,
                reason="not_implemented",
            )
        return tool

    @staticmethod
    def _error_for_observation(observation: ToolObservation) -> Exception:
        message = (observation.call.error if observation.call else None) or (
            f"tool {observation.tool!r} failed"
        )
        category = observation.error_category
        if category == WorkflowErrorCategory.unsupported.value:
            return ToolUnavailable(message, tool=observation.tool, reason="not_implemented")
        if category == WorkflowErrorCategory.permission.value:
            return ToolDenied(message, tool=observation.tool)
        if category == WorkflowErrorCategory.budget.value:
            return ToolBudgetError(message)
        if observation.status == "timeout":
            return TimeoutError(message)
        return ValueError(message)

    # ----------------------------------------------------------- action handlers

    def _resolve_metric(
        self, step: PlanStep, context: ToolContext, state: _ExecutionState
    ) -> dict[str, Any]:
        model_context = context.semantic_model
        if model_context is None:
            raise ToolUnavailable(
                "resolve_metric needs a governed semantic model",
                tool="resolve_metric",
                reason="semantic_model_unavailable",
            )
        term = str(step.inputs.get("term") or "").strip()
        question = str(step.inputs.get("question") or context.question or "").strip()
        matches = SemanticModelLoader.match_metrics(model_context.model, term or question)
        requested = [str(item) for item in (step.inputs.get("dimensions") or [])]
        if not matches:
            state.clarification = (
                f"No governed metric matches {term or question!r}; confirm the "
                "intended metric definition before running business SQL."
            )
            raise ValueError(
                f"needs_clarification: no governed metric matches {term or question!r}"
            )
        entity_names = {match.metric.name for match in matches}
        if len(entity_names) > 1 and not term:
            state.clarification = (
                f"Multiple governed metrics match the question: {sorted(entity_names)}; "
                "confirm which one is intended."
            )
            raise ValueError("needs_clarification: ambiguous metric resolution")
        chosen = matches[0]
        metric = chosen.metric
        entities = {entity.name: entity for entity in model_context.model.entities}
        entity = entities.get(metric.entity)
        dimensions = [
            f"{metric.entity}.{dimension.name}"
            for dimension in (entity.dimensions if entity else [])
        ]
        legal = [
            item for item in (metric.allowed_dimensions or []) if item in dimensions
        ] or dimensions
        return {
            "metric": metric.name,
            "aggregation": metric.aggregation,
            "entity": metric.entity,
            "table": entity.table if entity else None,
            "expression": metric.expression,
            "analysis": QuerySpecCompiler._analysis_metadata(metric, entity),
            "time_field": metric.time_field,
            "declared_dimensions": dimensions,
            "legal_dimensions": legal,
            "requested_dimensions": requested,
            "matched_term": chosen.matched_term,
            "semantic_version": model_context.model.version,
            "candidates": sorted(entity_names),
        }

    def _check_data_quality(
        self, step: PlanStep, context: ToolContext, state: _ExecutionState
    ) -> dict[str, Any]:
        params = dict(step.inputs)
        resolution = state.evidence_payload("metric_resolution")
        if not params.get("table_name") and resolution:
            params["table_name"] = resolution.get("table")
        observation = self._execute_tool(
            "check_data_quality", params, context=context, step=step
        )
        if not observation.ok:
            raise self._error_for_observation(observation)
        payload = dict(observation.result or {})
        if payload.get("status") == "error" or payload.get("blocking"):
            reason = (
                ", ".join(
                    f"{item.get('table')}.{item.get('check')}:{item.get('reason')}"
                    for item in payload.get("errors", [])
                )
                or "blocking quality failure"
            )
            state.blocked_reason = f"data_quality_blocked: {reason}"
            raise ValueError(f"data_quality_blocked: {reason}")
        return payload

    def _query_metric(
        self,
        step: PlanStep,
        context: ToolContext,
        state: _ExecutionState,
        result: StepResult,
    ) -> dict[str, Any]:
        dialect = _dialect_for_tool_context(context)
        resolution = state.evidence_payload("metric_resolution") or {}
        metric_name = step.inputs.get("metric") or resolution.get("metric")
        dimensions = [str(item) for item in (step.inputs.get("dimensions") or [])]
        limit = int(step.inputs.get("limit") or 100)
        explicit_sql = step.inputs.get("sql")
        metric_ids = list(step.inputs.get("metric_ids") or [metric_name])
        filters = [str(item["expression"]) for item in (step.inputs.get("filters") or [])]
        spec: QuerySpec | None = None
        request = self.analysis_request
        if request:
            # Caller-supplied plans and restored journals must satisfy the same
            # obligations as the freshly planned query, before any metric SQL.
            mismatch = []
            if request.is_blocked or metric_ids != request.metric_ids or metric_name != metric_ids[0]:
                mismatch.append("metrics")
            if (request.dimensions and step.inputs.get("result_role") != "metric_totals"
                    and not state.replans and request.dimensions != dimensions):
                mismatch.append("dimensions")
            if filters != [f["expression"] for f in request.filters]:
                mismatch.append("filters")
            if (step.inputs.get("order_by"), step.inputs.get("order_direction")) != (
                request.order_by, request.order_direction
            ) or (request.top_n is not None and limit != request.top_n):
                mismatch.append("ranking")
            if (step.inputs.get("time_grain") != request.time_grain
                    or step.inputs.get("comparison_baseline") != request.comparison_baseline):
                mismatch.append("time")
            if explicit_sql:
                mismatch.append("explicit_sql")
            if mismatch:
                raise ToolDenied("request_incomplete: " + ", ".join(mismatch), tool="query_metric")
        if explicit_sql:
            governed = context.semantic_model.model if context.semantic_model else None
            if governed and any(m.ratio for m in governed.metrics if m.name in metric_ids):
                raise UnsupportedAnalysisError(
                    "unsupported_request: explicit SQL cannot prove declared ratio components"
                )
            if (
                filters
                or len(metric_ids) > 1
                or step.inputs.get("order_by")
                or step.inputs.get("time_grain")
                or getattr(context, "date_context", None)
            ):
                raise UnsupportedAnalysisError(
                    "unsupported_request: explicit SQL cannot prove these request constraints"
                )
            sql = str(explicit_sql)
            degraded, degraded_reason = False, None
        else:
            spec = self._compile_spec(
                context,
                str(metric_name or ""),
                dimensions,
                limit,
                resolution,
                metric_ids=metric_ids,
                user_filters=filters,
                order_by=step.inputs.get("order_by"),
                order_direction=step.inputs.get("order_direction"),
                time_grain=step.inputs.get("time_grain"),
                comparison_baseline=step.inputs.get("comparison_baseline"),
            )
            if spec is not None:
                sql = spec.sql
                degraded, degraded_reason = False, None
            elif dimensions or filters or len(metric_ids) > 1 or step.inputs.get("time_grain"):
                raise UnsupportedAnalysisError(
                    "unsupported_dimension: no governed query could be compiled "
                    f"for metric {metric_name!r} by {', '.join(dimensions)}"
                )
            else:
                return self._query_metric_fallback(step, context, state, result, resolution)

        try:
            require_filter_predicates(
                sql,
                filters,
                metric_ctes=spec.evidence.get("metric_ctes") if spec else None,
                dialect=dialect,
            )
        except UnsupportedConstraint as exc:
            raise UnsupportedAnalysisError(str(exc)) from exc
        if spec:
            for metadata in spec.evidence.get("metric_contracts", {}).values():
                temporal = metadata.get("time") or {}
                if temporal.get("require_complete_periods"):
                    first = date.fromisoformat(temporal["coverage_start"])
                    last = date.fromisoformat(temporal["complete_through"])
                    for start, end in spec.evidence.get("requested_ranges", []):
                        start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
                        if end_day < first or start_day > last:
                            raise DataAbsentError(
                                "data_absent: no value for the requested scope outside complete coverage"
                            )
                        if start_day < first or end_day > last:
                            raise UnsupportedAnalysisError(
                                "incomplete_period: requested window extends outside complete coverage"
                            )
            if request or spec.evidence.get("metric_ctes"):
                selected = [
                    MetricMatch(
                        matched_term=name,
                        metric=next(
                            m for m in context.semantic_model.model.metrics if m.name == name
                        ),
                    )
                    for name in metric_ids
                ]
                verdict = SemanticSQLValidator(
                    context.semantic_model,
                    selected,
                    # Totals and drill-downs have different working dimensions.
                    # The final composition separately checks the original grain.
                    request=request.model_copy(update={"dimensions": dimensions, "label_only": False})
                    if request else None,
                    requested_dimensions=dimensions,
                    date_context=getattr(context, "date_context", None),
                    time_grain=spec.time_grain,
                    comparison_baseline=step.inputs.get("comparison_baseline"),
                    user_filters=filters,
                    dialect=dialect,
                ).validate(sql)
                if verdict.status != "passed":
                    raise UnsupportedAnalysisError(verdict.summary())
            for validation_sql in spec.evidence.get("time_validations", []):
                observation = self._execute_sql(
                    "execute_sql", validation_sql, context=context, step=step
                )
                payload = dict(observation.result or {})
                if not observation.ok or payload.get("rows") != [[0]]:
                    raise UnsupportedAnalysisError(
                        "unverified_time_values: metric event dates violate the time contract"
                    )
                spec.evidence.setdefault("time_checks", []).append(
                    {"sql": validation_sql, "invalid_dates": 0}
                )
            checks = [(table, [column]) for table, column in spec.evidence.get("join_keys", [])]
            checks += [
                (table, grain)
                for table, grain in spec.evidence.get("source_grains", [])
                if table != spec.base_table
            ]
            for table, grain in dict.fromkeys((table, tuple(grain)) for table, grain in checks):
                unique = self._execute_tool(
                    "check_data_quality",
                    {
                        "table_name": table,
                        "checks": ["grain_unique"],
                        "options": {"grain_columns": list(grain)},
                    },
                    context=context,
                    step=step,
                )
                check = dict(unique.result or {})
                spec.evidence.setdefault("grain_checks", []).append(check)
                if unique.ok and any(
                    c.get("reason") == "empty_table" for c in check.get("checks", [])
                ):
                    suggestions = state.note_missing_dimension(
                        metric_name, dimensions, resolution
                    )
                    raise DataAbsentError(
                        _with_alternative_dimensions(
                            f"data_absent: join population {table!r} is empty for dimensions {dimensions}",
                            suggestions,
                        )
                    )
                if not unique.ok or check.get("status") != "ok":
                    raise UnsupportedAnalysisError(
                        f"unverified_join_grain: {table}.{grain} is not proven unique"
                    )
        observation = self._execute_sql("execute_sql", sql, context=context, step=step)
        if not observation.ok:
            if observation.error_category == WorkflowErrorCategory.budget.value:
                raise ToolBudgetError(observation.call.error or "budget exhausted")
            raise self._error_for_observation(observation)
        payload = dict(observation.result or {})
        rows = list(payload.get("rows") or [])
        columns = list(payload.get("columns") or [])
        if spec is not None and not set(metric_ids).issubset(columns):
            raise UnsupportedAnalysisError(
                "request_incomplete: result is missing requested metric columns"
            )
        if not rows:
            suggestions = state.note_missing_dimension(
                metric_name, dimensions, resolution
            )
            raise DataAbsentError(
                _with_alternative_dimensions(
                    f"data_absent: metric {metric_name!r} returned no rows for "
                    f"dimensions {dimensions or ['<none>']}",
                    suggestions,
                )
            )
        values = (
            {name: rows[0][columns.index(name)] for name in metric_ids}
            if spec and not dimensions and len(rows) == 1
            else {}
        )
        if any(value is None for value in values.values()):
            raise DataAbsentError(
                "data_absent: a requested metric has no value for the requested scope (absent data or zero denominator)"
            )
        if spec and any(
            row[columns.index(name)] is None for row in rows for name in metric_ids
        ):
            raise DataAbsentError(
                "unverified_measure: a group is absent or has a zero denominator; no complete answer can be claimed"
            )
        value = None
        if len(rows) == 1 and (
            (spec and not dimensions and len(metric_ids) == 1) or len(columns) == 1
        ):
            value = rows[0][columns.index(metric_ids[0])] if spec else rows[0][0]
            if value is None:
                suggestions = state.note_missing_dimension(
                    metric_name, dimensions, resolution
                )
                raise DataAbsentError(
                    _with_alternative_dimensions(
                        f"data_absent: metric {metric_name!r} has no value for the "
                        "requested scope",
                        suggestions,
                    )
                )
        prepared: dict[str, Any] = {
            "metric": metric_name,
            "metrics": metric_ids,
            "values": values,
            "filters": list(spec.user_filters) if spec else [],
            "time_grain": spec.time_grain if spec else None,
            "time_filter": spec.time_filter if spec else None,
            "truncated": observation.truncated,
            "aggregation": (spec.aggregation if spec else resolution.get("aggregation")),
            "sql": sql,
            "columns": columns,
            "rows": rows,
            "row_count": int(payload.get("row_count") or len(rows)),
            "value": value,
            "dimensions": dimensions,
            "degraded": degraded,
            "semantic_version": resolution.get("semantic_version"),
            "query_spec": (
                {
                    "metric": spec.metric_name,
                    "aggregation": spec.aggregation,
                    "base_table": spec.base_table,
                    "group_by": list(spec.group_by),
                    "limit": spec.limit,
                    **spec.evidence,
                }
                if spec
                else None
            ),
            "metric_contracts": spec.evidence.get("metric_contracts", {}) if spec else {},
            "ratio_components": spec.evidence.get("ratio_components", {}) if spec else {},
            "period_completeness": "unverified",
        }
        if (
            spec
            and spec.time_grain
            and dimensions
            and spec.evidence.get("time_dimension") == dimensions[0]
        ):
            metadatas = list(spec.evidence["metric_contracts"].values())
            for metadata in metadatas:
                temporal = (
                    MetricTimeContract.model_validate(metadata["time"])
                    if metadata.get("time")
                    else None
                )
                if not temporal or not temporal.require_complete_periods:
                    continue
                requested = spec.evidence.get("requested_ranges", [])
                try:
                    labels = {str(row[0]) for row in rows}
                    for label in labels:
                        require_complete_period(label, spec.time_grain, temporal)
                    for start, end in requested:
                        cursor = period_bounds(
                            date.fromisoformat(start), spec.time_grain, temporal
                        )[0]
                        while cursor <= date.fromisoformat(end):
                            label = period_label(cursor, spec.time_grain, temporal)
                            require_complete_period(
                                label, spec.time_grain, temporal, requested
                            )
                            if label not in labels:
                                raise DataAbsentError(
                                    f"data_absent: complete-period request is missing {label}"
                                )
                            cursor = period_bounds(
                                cursor, spec.time_grain, temporal
                            )[1] + timedelta(days=1)
                except UnsupportedConstraint as exc:
                    raise UnsupportedAnalysisError(str(exc)) from exc
            if all(
                (metadata.get("time") or {}).get("require_complete_periods")
                for metadata in metadatas
            ):
                prepared["period_completeness"] = "complete"
        if degraded and degraded_reason:
            prepared["degraded_reason"] = degraded_reason
        return prepared

    def _query_metric_fallback(
        self,
        step: PlanStep,
        context: ToolContext,
        state: _ExecutionState,
        result: StepResult,
        resolution: dict[str, Any],
    ) -> dict[str, Any]:
        """Governed preview path used when no QuerySpec can be compiled."""

        table = step.inputs.get("table_name") or resolution.get("table")
        fallback_sql = step.inputs.get("fallback_sql") or (
            f'SELECT * FROM "{table}" LIMIT 5' if table else None
        )
        if not fallback_sql:
            raise ValueError(
                "query_metric requires a compilable metric or an explicit SQL statement"
            )
        observation = self._execute_sql(
            "preview_sql", str(fallback_sql), context=context, step=step, limit=5
        )
        if not observation.ok:
            raise self._error_for_observation(observation)
        payload = dict(observation.result or {})
        rows = list(payload.get("rows") or [])
        if not rows:
            suggestions = state.note_missing_dimension(
                step.inputs.get("metric") or resolution.get("metric"),
                [str(item) for item in (step.inputs.get("dimensions") or [])],
                resolution,
            )
            raise DataAbsentError(
                _with_alternative_dimensions(
                    "data_absent: governed preview returned no rows", suggestions
                )
            )
        return {
            "metric": step.inputs.get("metric") or resolution.get("metric"),
            "aggregation": resolution.get("aggregation"),
            "sql": str(fallback_sql),
            "columns": list(payload.get("columns") or []),
            "rows": rows,
            "row_count": int(payload.get("row_count") or len(rows)),
            "value": None,
            "dimensions": [str(item) for item in (step.inputs.get("dimensions") or [])],
            "degraded": True,
            "degraded_reason": "query_spec_unavailable: evidence came from a bounded preview",
            "semantic_version": resolution.get("semantic_version"),
            "query_spec": None,
        }

    def _compile_spec(
        self,
        context: ToolContext,
        metric_name: str,
        dimensions: list[str],
        limit: int,
        resolution: dict[str, Any],
        *,
        metric_ids: list[str] | None = None,
        user_filters: list[str] | None = None,
        order_by: str | None = None,
        order_direction: str | None = None,
        time_grain: str | None = None,
        comparison_baseline: str | None = None,
    ) -> QuerySpec | None:
        """Compile the governed metric SQL, resolving dimension join paths."""
        model_context = context.semantic_model
        if not self.compile_spec:
            return None
        if model_context is None or not metric_name:
            return None
        metric = next(
            (item for item in model_context.model.metrics if item.name == metric_name),
            None,
        )
        if metric is None:
            return None
        selected = [
            next((m for m in model_context.model.metrics if m.name == name), None)
            for name in (metric_ids or [metric_name])
        ]
        if any(m is None for m in selected):
            raise UnsupportedAnalysisError(
                "unsupported_metric: an undeclared metric was requested"
            )
        paths, problems = [], []
        for selected_metric in selected:
            assert selected_metric is not None
            current_paths, current_problems = self._dimension_join_paths(
                model_context, selected_metric.entity, dimensions
            )
            paths.extend(current_paths)
            problems.extend(current_problems)
        if problems:
            raise UnsupportedAnalysisError("; ".join(problems))
        return QuerySpecCompiler.compile(
            semantic_model=model_context,
            metric_matches=[
                MetricMatch(matched_term=m.name, metric=m)
                for m in selected
                if m is not None
            ],
            metric_join_paths=paths or None,
            requested_dimensions=dimensions,
            date_context=getattr(context, "date_context", None),
            limit=limit,
            user_filters=user_filters,
            order_by_key=order_by,
            order_direction=order_direction,
            time_grain=time_grain,
            comparison_baseline=comparison_baseline,
            dialect=_dialect_for_tool_context(context),
        )

    def _dimension_join_paths(
        self,
        model_context: Any,
        metric_entity: str | None,
        dimensions: Sequence[str],
    ) -> tuple[list[Any], list[str]]:
        """Governed join paths for ``dimensions``, plus every reason one is refused."""
        model = getattr(model_context, "model", None)
        if model is None:
            return [], []
        paths: list[Any] = []
        problems: list[str] = []
        for name in dimensions:
            entity = _entity_of_dimension(model, str(name))
            if entity is None:
                problems.append(
                    f"unsupported_dimension: {name!r} is not a declared dimension"
                )
                continue
            if not metric_entity or entity.name == metric_entity:
                continue
            resolved = SemanticModelLoader.resolve_join_path(
                model, metric_entity, entity.name
            )
            if resolved is None:
                problems.append(
                    f"unsupported_dimension: no governed join path from "
                    f"{metric_entity!r} to {entity.name!r} for {name!r}"
                )
                continue
            if not resolved.safe:
                problems.append(
                    f"fanout_risk: dimension {name!r} would fan out the metric grain: "
                    + "; ".join(resolved.fanout_steps)
                )
                continue
            if all(existing.name != resolved.name for existing in paths):
                paths.append(resolved)
        return paths, problems

    # -------------------------------------------------------------- replanning

    def _replan_failed_metric_steps(self, state: _ExecutionState) -> bool:
        """Swap in a legal alternative dimension for data-absent metric steps."""

        if state.replans >= self.max_replans:
            return False
        for step_id in list(state.results):
            result = state.results[step_id]
            step = state.plan.step(step_id)
            if step is None or step.action != "query_metric" or result.status != "failed":
                continue
            if not result.outputs.get("data_absent"):
                continue
            resolution = state.evidence_payload("metric_resolution") or {}
            metric = step.inputs.get("metric") or resolution.get("metric")
            tried = [str(item) for item in (step.inputs.get("dimensions") or [])]
            candidates = [
                item
                for item in (state.alternative_dimensions(metric, resolution) or [])
                if item not in tried
            ]
            if not candidates:
                continue
            alternative = candidates[0]
            capability = (str(metric), alternative)
            if capability in state.replanned_capabilities:
                continue
            self._append_replan(state, step, alternative, tried, result)
            return True
        return False

    def _append_replan(
        self,
        state: _ExecutionState,
        step: PlanStep,
        alternative: str,
        tried: list[str],
        result: StepResult,
    ) -> None:
        state.replans += 1
        new_id = f"{step.id}~r{state.replans}"
        new_inputs = dict(step.inputs)
        new_inputs["dimensions"] = [alternative]
        new_step = PlanStep(
            id=new_id,
            action="query_metric",
            inputs=new_inputs,
            depends_on=[
                dependency for dependency in step.depends_on if dependency != step.id
            ],
            expected_evidence=list(step.expected_evidence),
            validation=dict(step.validation),
            budget=dict(step.budget),
        )
        state.plan.steps.append(new_step)
        state.plan.version += 1
        state.results[new_id] = StepResult(step_id=new_id, action="query_metric")
        for other in state.plan.steps:
            if other.id == new_id or step.id not in other.depends_on:
                continue
            other.depends_on = [
                new_id if dependency == step.id else dependency
                for dependency in other.depends_on
            ]
            dependent = state.results.get(other.id)
            if (
                dependent is not None
                and dependent.status == "skipped"
                and "upstream_failure" in (dependent.error or "")
            ):
                dependent.status = "pending"
                dependent.error = None
                dependent.error_category = None
        state.replanned_capabilities.add(
            (str(step.inputs.get("metric") or ""), alternative)
        )
        reason = (
            f"replan:{step.id} returned no data for dimensions {tried or ['<none>']}; "
            f"retried with declared alternative dimension {alternative!r} "
            f"(step {new_id}, plan version {state.plan.version})"
        )
        state.replan_reasons.append(reason)
        result.outputs = {**result.outputs, "replanned_as": new_id, "reason": reason}

    # ----------------------------------------------------------------- finalize

    def _finalize(self, plan: AnalysisPlan, state: _ExecutionState) -> None:
        missing = [
            kind for kind in plan.expected_evidence() if kind not in state.evidence_by_kind
        ]
        compose = next(
            (item for item in state.results.values() if item.action == "compose_answer"),
            None,
        )
        if state.clarification is not None:
            plan.status = "needs_clarification"
        elif state.blocked_reason is not None:
            plan.status = "blocked"
        elif (
            compose is not None
            and compose.succeeded
            and not missing
            and state.answer is not None
        ):
            plan.status = "succeeded"
        elif state.evidence_by_kind:
            plan.status = "partial"
        else:
            plan.status = "failed"
        state.missing_evidence = missing

    # ---------------------------------------------------------------- contexts

    def _base_context(self, tool_context: ToolContext | None) -> ToolContext:
        if tool_context is not None:
            return tool_context
        if self.tool_context_factory is not None:
            return self.tool_context_factory()
        return ToolContext()

    def _step_context(
        self, base: ToolContext, step: PlanStep, state: _ExecutionState
    ) -> ToolContext:
        """A per-step context; a factory call keeps DB handles thread-local."""

        context = self.tool_context_factory() if self.tool_context_factory else base
        context.evidence_prefix = f"{state.plan.plan_id}:{step.id}"
        return context

    def _is_repeat(self, step: PlanStep, state: _ExecutionState) -> bool:
        signature = (step.action, _canonical(step.inputs))
        for existing_id, result in state.results.items():
            if existing_id == step.id or not result.succeeded:
                continue
            previous = state.plan.step(existing_id)
            if previous is None:
                continue
            if (previous.action, _canonical(previous.inputs)) == signature:
                return True
        return False


__all__ = [
    "AnalysisExecutionResult",
    "AnalysisExecutor",
    "DataAbsentError",
    "EVIDENCE_KINDS",
    "STEP11_ACTIONS",
    "StepResult",
    "StepStatus",
    "UnsupportedAnalysisError",
    "_calendar_position",
]
