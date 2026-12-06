"""Isolated, recomputable scoring of one agent trace against one gold task.

Step 16 of the optimization plan.  Three properties drive every decision here:

**Goal oriented, never path oriented.**  A task is scored on the observable
outcome -- the status the pipeline reported, the evidence it produced, the
values it published, the claims it made and opt-in physical source requirements
-- never on exact SQL text or the order in which steps ran. Two runs that reach
the same declared goal by different routes both pass (16-T2).

**Nothing self-assessed is trusted.**  ``validation_problems``,
``answer_validation.review_required``, a payload's own ``passed`` flag and any
``success`` marker are ignored: number traceability, evidence anchoring, tool
legality and the task verdict are re-derived here from the raw payload and the
recorded tool calls (16-T1).

**Recomputable.**  :func:`aggregate` embeds the raw trace of every result, so
:func:`recompute` can rebuild the whole report from ``report["results"]`` alone
-- the step's exit gate ("从原始 case 与 trace 可重算报告") is executable, not
aspirational.

This evaluator uses the standard library, pydantic and SQLGlot for independent
source analysis. It never delegates verdicts to the runtime it grades (see
``tests/test_agent_task_gold.py::test_evaluator_does_not_import_runtime_being_graded``).
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from queryforge.evaluation.answer_extraction import (
    _FAILURE_BY_CHECK,
    _FAILURE_BY_REASON,
    _FAILURE_PRIORITY,
    CHECK_NAMES,
    FAILURE_CLASSES,
    AnswerView,
    CheckResult,
    Claim,
    TaskOutcome,
    answer_texts,
    answer_view,
    evidence_entries,
    evidence_id_of,
    evidence_kind_of,
    evidence_kind_set,
    evidence_payloads,
    final_answer_of,
    is_clarification,
    is_number,
    legacy_answer_of,
    nested_evidence_ids,
    normalize_name,
    normalize_status,
    numbers_equal,
    policy_denial,
    resolve_number,
    status_candidates,
    step_records,
    stop_reason,
)
from queryforge.evaluation.task_checks import (
    _check_budget,
    _check_claim_guard,
    _check_evidence_anchor,
    _check_expected_values,
    _check_forbidden_evidence,
    _check_outcome_kind,
    _check_required_evidence,
    _check_required_steps,
    _check_sql_sources,
    _check_status,
    _check_tool_legality,
    _check_tool_validity,
    _check_trace_available,
    _check_unsupported_numbers,
    classify_failure,
    failure_tolerance,
)
from queryforge.evaluation.tasks import TaskSpec, spec_index
from queryforge.evaluation.trace import TaskTrace, as_mapping, as_text
from queryforge.evaluation.usage_and_aggregation import (
    _threshold_mapping,
    aggregate,
    cost_accounting,
    estimate_cost,
    usage_accounting,
)


def evaluate_task(
    spec: TaskSpec,
    trace: TaskTrace,
    *,
    price_table: Mapping[str, Any] | None = None,
) -> TaskOutcome:
    """Score one trace against one gold task (contract 3.2)."""

    payload = as_mapping(trace.payload)
    entries = evidence_entries(payload)
    kinds = evidence_kind_set(entries)
    payloads = evidence_payloads(entries)
    known_ids = set(payloads)
    view = answer_view(payload)
    steps = step_records(payload)
    statuses = status_candidates(payload)
    clarified = is_clarification(payload)
    denied, denial_signals = policy_denial(payload, trace.tool_calls)
    usage = usage_accounting(trace)
    cost, cost_basis = cost_accounting(trace, usage, price_table)
    source_check = _check_sql_sources(spec, payload)

    checks: list[CheckResult] = [
        _check_trace_available(trace),
        _check_status(spec, statuses, stop_reason(payload)),
        _check_outcome_kind(spec, clarified, denied, denial_signals),
        _check_required_evidence(spec, kinds, entries),
        _check_forbidden_evidence(spec, kinds),
        _check_expected_values(spec, payload),
        *([source_check] if source_check is not None else []),
        _check_evidence_anchor(spec, view, known_ids),
        _check_tool_legality(spec, trace),
        _check_tool_validity(spec, trace, steps),
        _check_required_steps(spec, steps),
    ]
    for optional in (_check_claim_guard(spec, view),):
        if optional is not None:
            checks.append(optional)
    checks.append(_check_unsupported_numbers(view, payloads))
    budget_check = _check_budget(spec, trace, payload)
    if budget_check is not None:
        checks.append(budget_check)

    outcome = TaskOutcome(
        task_id=spec.task_id,
        split=spec.split,
        dataset=spec.dataset,
        passed=all(check.passed for check in checks),
        checks=checks,
        failure_class=None,
        tool_calls=len(trace.tool_calls),
        usage_tokens=usage["total_tokens"],
        cost_usd=cost,
        wall_ms=round(trace.wall_ms, 3),
        coverage=list(spec.coverage),
        expected_outcome=spec.expected_outcome,
        expected_status=list(spec.expected_status),
        requires_evidence=spec.requires_evidence(),
        multi_step=spec.is_multi_step(),
        clarified=clarified,
        expects_clarification=spec.expected_outcome == "clarification",
        measured_tokens=usage["measured_tokens"],
        estimated_tokens=usage["estimated_tokens"],
        cost_basis=cost_basis,
        provider=trace.provider,
        model=trace.model,
        error=trace.error,
        tool_calls_observed=len(trace.tool_calls) + len(steps),
        usage_source=usage["source"] or None,
        trace=trace.model_dump(mode="json"),
        schema_precision=(
            len(
                set(getattr(spec, "expected_tables", []))
                & set(payload.get("relevant_tables") or [])
            )
            / len(payload["relevant_tables"])
            if getattr(spec, "expected_tables", None) and payload.get("relevant_tables")
            else None
        ),
        schema_recall=(
            len(
                set(getattr(spec, "expected_tables", []))
                & set(payload.get("relevant_tables") or [])
            )
            / len(set(spec.expected_tables))
            if getattr(spec, "expected_tables", None)
            else None
        ),
    )
    outcome.failure_class = classify_failure(outcome) or None
    return outcome


def _is_outcome_record(record: Mapping[str, Any]) -> bool:
    """Whether one ``report["results"]`` entry is an outcome (vs a raw trace)."""

    return isinstance(record.get("checks"), (list, tuple)) and "passed" in record


def recompute(report: dict, specs: Sequence[TaskSpec]) -> dict:
    """Rebuild the whole report from ``report["results"]`` alone (contract 3.7)."""

    results = report.get("results")
    if not isinstance(results, (list, tuple)):
        raise ValueError('report["results"] must be a list of task results')
    index = spec_index(specs)
    outcomes: list[TaskOutcome] = []
    for entry in results:
        record = as_mapping(entry)
        if not record:
            raise ValueError("report['results'] contains a non-object entry")
        spec = index.get(as_text(record.get("task_id")))
        if _is_outcome_record(record):
            stored = TaskOutcome.model_validate(record)
            raw = as_mapping(record.get("trace"))
        else:
            raw = as_mapping(record)
            stored = None
        if spec is None:
            if stored is None:
                raise ValueError(
                    f"no gold task spec for result {as_text(record.get('task_id'))!r}; "
                    "recompute cannot score a trace without its gold"
                )
            fresh = stored.model_copy(
                update={"passed": all(check.passed for check in stored.checks)}
            )
        else:
            trace = TaskTrace.model_validate(raw)
            fresh = evaluate_task(spec, trace)
            if stored is not None:
                fresh = fresh.model_copy(
                    update={
                        "usage_tokens": stored.usage_tokens,
                        "measured_tokens": stored.measured_tokens,
                        "estimated_tokens": stored.estimated_tokens,
                        "cost_usd": stored.cost_usd,
                        "cost_basis": stored.cost_basis,
                        "usage_source": stored.usage_source,
                    }
                )
        fresh = fresh.model_copy(
            update={"failure_class": classify_failure(fresh) or None}
        )
        outcomes.append(fresh)
    thresholds = _threshold_mapping(report.get("thresholds"))
    return aggregate(outcomes, thresholds=thresholds or None)


__all__ = [
    "CHECK_NAMES",
    "FAILURE_CLASSES",
    "AnswerView",
    "CheckResult",
    "Claim",
    "TaskOutcome",
    "_FAILURE_BY_CHECK",
    "_FAILURE_BY_REASON",
    "_FAILURE_PRIORITY",
    "_check_expected_values",
    "aggregate",
    "answer_texts",
    "answer_view",
    "classify_failure",
    "cost_accounting",
    "estimate_cost",
    "evaluate_task",
    "evidence_entries",
    "evidence_id_of",
    "evidence_kind_of",
    "evidence_kind_set",
    "evidence_payloads",
    "failure_tolerance",
    "final_answer_of",
    "is_clarification",
    "is_number",
    "legacy_answer_of",
    "nested_evidence_ids",
    "normalize_name",
    "normalize_status",
    "numbers_equal",
    "policy_denial",
    "recompute",
    "resolve_number",
    "status_candidates",
    "step_records",
    "stop_reason",
    "usage_accounting",
]
