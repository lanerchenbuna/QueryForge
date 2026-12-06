"""State models, error types, and calendar helpers for the analysis executor."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field

from queryforge.orchestration.planner.plan import (
    AnalysisPlan,
    PlanStep,
    PlanValidator,
)
from queryforge.orchestration.tools.budget import BudgetManager

StepStatus = Literal["pending", "running", "succeeded", "failed", "blocked", "skipped"]


class UnsupportedAnalysisError(ValueError):
    """The request cannot be answered with the governed semantic model.

    Raised for a breakdown the semantic model cannot express (an undeclared
    dimension, no governed join path, or a fan-out risk). It is deliberately not
    a generic ``ValueError``: the failure must surface as an honest unsupported
    request instead of degrading into a preview that answers something else.
    """


class DataAbsentError(ValueError):
    """The requested slice genuinely has no data (typed as a data-quality gap).

    Kept separate from a generic ``ValueError`` so the failure is classified
    ``data_quality`` by the shared taxonomy, which is what makes it eligible for
    the bounded replan instead of silently reporting an execution error.
    """


def _entity_of_dimension(model: Any, reference: str) -> Any | None:
    """The entity named by a dimension reference (``entity`` or ``entity.dimension``)."""
    text = str(reference).strip()
    entity_name, _, dimension_name = text.partition(".")
    for entity in getattr(model, "entities", ()) or ():
        if entity_name and getattr(entity, "name", None) == entity_name:
            if not dimension_name:
                return entity
            if any(
                getattr(dimension, "name", None) == dimension_name
                for dimension in getattr(entity, "dimensions", ()) or ()
            ):
                return entity
    if entity_name and getattr(model, "entities", None) is None:  # pragma: no cover
        return None
    if dimension_name:
        return None
    for entity in getattr(model, "entities", ()) or ():
        for dimension in getattr(entity, "dimensions", ()) or ():
            if getattr(dimension, "name", None) == text:
                return entity
    return None


def _with_alternative_dimensions(message: str, suggestions: Sequence[str]) -> str:
    """Append the legal untried dimensions a data-absence failure could retry."""

    if not suggestions:
        return message
    return f"{message}; legal alternative dimensions: {', '.join(suggestions)}"


#: Month names as the conformed calendar dimension exposes them (``month_name``).
_MONTH_ORDINALS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

#: Calendar shapes a governed time result can label its points with.
_PERIOD_PATTERNS = (
    (re.compile(r"(\d{4})[-/](\d{1,2})(?:[-/]\d{1,2})?"), "month"),
    (re.compile(r"(\d{4})[\s\-/]?[Qq]([1-4])"), "quarter"),
    (re.compile(r"[Qq]([1-4])[\s\-/](\d{4})"), "quarter_reversed"),
    (re.compile(r"(\d{4})"), "year"),
)


def _calendar_position(label: str) -> tuple[int, int] | None:
    """Sortable ``(year, month)`` when ``label`` names a calendar period."""

    text = str(label).strip()
    if not text:
        return None
    ordinal = _MONTH_ORDINALS.get(text.casefold())
    if ordinal is not None:
        return (0, ordinal)
    for pattern, kind in _PERIOD_PATTERNS:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        groups = match.groups()
        if kind == "month":
            month = int(groups[1])
            return (int(groups[0]), month) if 1 <= month <= 12 else None
        if kind == "quarter":
            return (int(groups[0]), (int(groups[1]) - 1) * 3 + 1)
        if kind == "quarter_reversed":
            return (int(groups[1]), (int(groups[0]) - 1) * 3 + 1)
        return (int(groups[0]), 1)
    return None


def _canonical(payload: Any) -> str:
    try:
        return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return str(payload)


#: Evidence kind produced by each action's successful step.
EVIDENCE_KINDS: dict[str, str] = {
    "resolve_metric": "metric_resolution",
    "check_data_quality": "data_quality",
    "query_metric": "metric_value",
    "compare_periods": "period_comparison",
    "drill_down": "drill_down",
    "calculate_contribution": "contribution",
    "detect_anomaly": "anomaly",
    "render_chart": "chart",
    "compose_answer": "answer",
}

#: Step 11 actions whose tool inputs are assembled from governed results.
STEP11_ACTIONS: frozenset[str] = frozenset(
    {
        "compare_periods",
        "drill_down",
        "calculate_contribution",
        "detect_anomaly",
        "render_chart",
    }
)

#: Span status a finished step publishes.
_STEP_SPAN_STATUS: dict[str, str] = {
    "succeeded": "success",
    "failed": "failed",
    "blocked": "failed",
    "skipped": "failed",
}


class StepResult(BaseModel):
    """Final state of one executed plan step."""

    model_config = ConfigDict(extra="forbid")

    step_id: str
    action: str
    status: StepStatus = "pending"
    evidence_ids: list[str] = Field(default_factory=list)
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    error_category: str | None = None
    duration_ms: float = 0.0
    tool_calls: int = 0

    @property
    def terminal(self) -> bool:
        return self.status in {"succeeded", "failed", "blocked", "skipped"}

    @property
    def succeeded(self) -> bool:
        return self.status == "succeeded"

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class AnalysisExecutionResult(BaseModel):
    """Structured outcome of one plan execution."""

    model_config = ConfigDict(extra="forbid")

    plan: AnalysisPlan
    steps: list[StepResult] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    answer: dict[str, Any] | None = None
    status: str = "pending"
    replan_reasons: list[str] = Field(default_factory=list)
    budgets: dict[str, Any] = Field(default_factory=dict)
    inherited_usage: dict[str, Any] = Field(default_factory=dict)
    stop_reason: str | None = None
    reused_steps: list[str] = Field(default_factory=list)
    recomputed_steps: list[str] = Field(default_factory=list)
    lease_conflicts: list[str] = Field(default_factory=list)
    reuse_denied: dict[str, str] = Field(default_factory=dict)
    terminal_outcome: str | None = None

    def step(self, step_id: str) -> StepResult | None:
        return next((item for item in self.steps if item.step_id == step_id), None)

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class _ExecutionState:
    """Mutable bookkeeping for one plan execution."""

    def __init__(self, plan: AnalysisPlan, generated_by: BudgetManager) -> None:
        self.plan = plan
        self.results: dict[str, StepResult] = {
            step.id: StepResult(step_id=step.id, action=step.action) for step in plan.steps
        }
        self.evidence: list[dict[str, Any]] = []
        self.inherited_usage: dict[str, Any] = {}
        self.evidence_by_kind: dict[str, str] = {}
        self.evidence_payloads: dict[str, dict[str, Any]] = {}
        self.answer: dict[str, Any] | None = None
        self.replan_reasons: list[str] = []
        self.error_categories: list[str] = []
        self.replans = 0
        self.max_replans = 2
        self.replanned_capabilities: set[tuple[str, str]] = set()
        self.missing_evidence: list[str] = []
        self.clarification: str | None = None
        self.blocked_reason: str | None = None
        self.stop_reason: str | None = None
        self.budget_exhausted = False
        self.no_progress_repeat = False
        self.budget_manager = generated_by
        self.reuse_allowed: dict[str, bool] = {}
        self.reuse_denied: dict[str, str] = {}
        self.reused_steps: list[str] = []
        self.recomputed_steps: list[str] = []
        self.lease_conflicts: list[str] = []

    def record_evidence(
        self,
        step: PlanStep,
        evidence_id: str,
        kind: str,
        outputs: dict[str, Any],
    ) -> None:
        entry = {
            "evidence_id": evidence_id,
            "kind": kind,
            "step_id": step.id,
            "action": step.action,
            "domain_id": self.plan.domain_id,
            "payload": outputs,
        }
        self.evidence.append(entry)
        self.evidence_by_kind[kind] = evidence_id
        self.evidence_payloads[kind] = outputs

    def answer_evidence_ids(self, step: PlanStep, outputs: dict[str, Any]) -> list[str]:
        required = outputs.get("required_evidence") or []
        return self.evidence_ids_for([str(item) for item in required])

    def evidence_ids_for(self, kinds: Sequence[str]) -> list[str]:
        return [
            self.evidence_by_kind[kind] for kind in kinds if kind in self.evidence_by_kind
        ]

    def evidence_payload(self, kind: str) -> dict[str, Any] | None:
        return self.evidence_payloads.get(kind)

    def alternative_dimensions(
        self, metric: Any, resolution: dict[str, Any]
    ) -> list[str]:
        legal = [str(item) for item in (resolution.get("legal_dimensions") or [])]
        if not legal:
            legal = [str(item) for item in (resolution.get("declared_dimensions") or [])]
        return sorted(dict.fromkeys(legal))

    def note_missing_dimension(
        self, metric: Any, dimensions: Sequence[str], resolution: dict[str, Any]
    ) -> list[str]:
        """Return the legal dimensions that were not tried for this metric."""

        tried = set(dimensions)
        return [
            item
            for item in self.alternative_dimensions(metric, resolution)
            if item not in tried
        ]

    def result(self, budget_manager: BudgetManager) -> AnalysisExecutionResult:
        ordered = [
            self.results[step.id]
            for step in PlanValidator.topological_order(self.plan)
            if step.id in self.results
        ]
        return AnalysisExecutionResult(
            plan=self.plan,
            steps=ordered,
            evidence=self.evidence,
            answer=self.answer,
            status=self.plan.status,
            replan_reasons=self.replan_reasons,
            budgets=budget_manager.snapshot(),
            inherited_usage=dict(self.inherited_usage),
            stop_reason=self.stop_reason,
        )


__all__ = [
    "AnalysisExecutionResult",
    "DataAbsentError",
    "EVIDENCE_KINDS",
    "STEP11_ACTIONS",
    "StepResult",
    "StepStatus",
    "UnsupportedAnalysisError",
    "_ExecutionState",
    "_STEP_SPAN_STATUS",
    "_calendar_position",
    "_canonical",
    "_entity_of_dimension",
    "_with_alternative_dimensions",
]
