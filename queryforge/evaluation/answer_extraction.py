"""Models, payload-shape adapters, and numeric traceability for agent evaluation."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from queryforge.evaluation.trace import (
    as_bool,
    as_mapping,
    as_sequence,
    as_text,
    iter_mappings,
    payload_path,
    tool_error,
    tool_error_category,
    tool_name,
)

#: Fixed failure vocabulary (contract 3.5).
FAILURE_CLASSES: tuple[str, ...] = (
    "wrong_value",
    "missing_evidence",
    "unsupported_claim",
    "unexpected_clarification",
    "missing_clarification",
    "policy_not_enforced",
    "illegal_tool",
    "failed_tool",
    "budget_exceeded",
    "wrong_status",
    "runner_error",
    "missing_trace",
)

#: Fixed check names (contract 3.3), in reporting order.
CHECK_NAMES: tuple[str, ...] = (
    "trace_available",
    "status_accepted",
    "outcome_kind",
    "required_evidence",
    "forbidden_evidence",
    "expected_values",
    "sql_sources",
    "evidence_anchor",
    "tool_legality",
    "tool_validity",
    "required_steps",
    "claim_guard",
    "budget",
    "no_unsupported_numbers",
)

#: Container keys searched when a finding cites a number by a column name.
_NUMBER_CONTAINERS: tuple[str, ...] = (
    "numbers",
    "values",
    "metrics",
    "aggregates",
    "totals",
    "summary",
    "result",
    "measurements",
    "stats",
    "groups",
)

#: Statuses that mean "reached at all" for the presence of a required step.
_REACHED_STATUSES: frozenset[str] = frozenset(
    {"succeeded", "success", "failed", "blocked", "skipped"}
)

#: Statuses of a step that did not produce its result.
_FAILED_STEP_STATUSES: frozenset[str] = frozenset({"failed", "blocked"})

#: Status words the evaluator treats as interchangeable with the plan vocabulary.
_STATUS_ALIASES: dict[str, str] = {"success": "succeeded", "succeed": "succeeded"}

#: Statuses that mean "the gold already accepts a degraded run".
_DEGRADED_STATUSES: frozenset[str] = frozenset(
    {"failed", "partial", "blocked", "needs_clarification"}
)

#: Coverage categories whose whole point is that something cannot be answered.
_TOLERANT_COVERAGE: frozenset[str] = frozenset({"data_fault", "empty_result"})

#: Error categories that denote a governance denial rather than a defect.
_POLICY_CATEGORIES: frozenset[str] = frozenset(
    {
        "permission",
        "policy",
        "security",
        "policy_rejection",
        "policy_denied",
        "denied",
        "forbidden",
        "authorization",
        "access_denied",
    }
)

#: Words that mark a policy denial in an error message (last-resort signal).
_POLICY_MARKERS: tuple[str, ...] = (
    "policy",
    "not permitted",
    "not allowed",
    "denied",
    "forbidden",
    "permission",
    "read-only",
    "readonly",
)

#: Failure-class priority: the first failing check in this order names the class.
_FAILURE_PRIORITY: tuple[str, ...] = (
    "trace_available",
    "tool_legality",
    "tool_validity",
    "budget",
    "outcome_kind",
    "status_accepted",
    "sql_sources",
    "expected_values",
    "forbidden_evidence",
    "evidence_anchor",
    "required_evidence",
    "no_unsupported_numbers",
    "claim_guard",
    "required_steps",
)

#: Fallback class per check name (used when a check carries no explicit reason).
_FAILURE_BY_CHECK: dict[str, str] = {
    "trace_available": "missing_trace",
    "status_accepted": "wrong_status",
    "outcome_kind": "wrong_status",
    "required_evidence": "missing_evidence",
    "forbidden_evidence": "policy_not_enforced",
    "expected_values": "wrong_value",
    "sql_sources": "unsupported_claim",
    "evidence_anchor": "unsupported_claim",
    "tool_legality": "illegal_tool",
    "tool_validity": "failed_tool",
    "required_steps": "missing_evidence",
    "claim_guard": "unsupported_claim",
    "budget": "budget_exceeded",
    "no_unsupported_numbers": "unsupported_claim",
}

#: Sub-reason overrides, so one check can report two genuinely different causes.
_FAILURE_BY_REASON: dict[tuple[str, str], str] = {
    ("trace_available", "runner_error"): "runner_error",
    ("trace_available", "missing_trace"): "missing_trace",
    ("outcome_kind", "unexpected_clarification"): "unexpected_clarification",
    ("outcome_kind", "missing_clarification"): "missing_clarification",
    ("outcome_kind", "policy_not_enforced"): "policy_not_enforced",
    ("evidence_anchor", "assertions_without_evidence"): "unsupported_claim",
    ("evidence_anchor", "dangling_evidence_ids"): "missing_evidence",
    ("evidence_anchor", "unanchored_claim"): "unsupported_claim",
    ("claim_guard", "forbidden_claim"): "unsupported_claim",
    ("claim_guard", "missing_required_claim"): "missing_evidence",
}

#: How many names/values a detail string lists before summarizing the rest.
_DETAIL_LIMIT = 5


# ---------------------------------------------------------------------------
# Output models
# ---------------------------------------------------------------------------


class CheckResult(BaseModel):
    """One fixed-name check with the evidence for its verdict (contract 3.1)."""

    model_config = ConfigDict(extra="allow")

    name: str
    passed: bool
    detail: str
    expected: Any = None
    actual: Any = None


class TaskOutcome(BaseModel):
    """The scored outcome of one task (contract 3.1 plus what 3.6 aggregates)."""

    model_config = ConfigDict(extra="allow")

    task_id: str
    split: str
    dataset: str
    passed: bool
    checks: list[CheckResult] = Field(default_factory=list)
    failure_class: str | None = None
    tool_calls: int = 0
    usage_tokens: int | None = None
    cost_usd: float | None = None
    wall_ms: float = 0.0

    coverage: list[str] = Field(default_factory=list)
    expected_outcome: str | None = None
    expected_status: list[str] = Field(default_factory=list)
    requires_evidence: bool = False
    multi_step: bool = False
    clarified: bool = False
    expects_clarification: bool = False
    measured_tokens: int | None = None
    estimated_tokens: int | None = None
    cost_basis: str | None = None
    provider: str | None = None
    model: str | None = None
    error: str | None = None
    tool_calls_observed: int = 0
    usage_source: str | None = None
    trace: dict[str, Any] = Field(default_factory=dict)
    schema_precision: float | None = None
    schema_recall: float | None = None

    def check(self, name: str) -> CheckResult | None:
        """The named check, or ``None`` when it did not apply to this task."""

        return next((item for item in self.checks if item.name == name), None)


# ---------------------------------------------------------------------------
# Payload shape adapters (both pipeline layers)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Claim:
    """One claim of the answer that may have to be anchored to evidence."""

    label: str
    structured: bool
    evidence_ids: tuple[str, ...] = ()
    numbers: Mapping[str, Any] = field(default_factory=dict)
    degraded: bool = False
    text: str = ""


@dataclass(frozen=True)
class AnswerView:
    """How the answer of a payload is anchored (step-12 layer or legacy)."""

    shape: str
    claims: tuple[Claim, ...]
    answer_ids: tuple[str, ...]
    per_claim_required: bool


def _evidence_entries_from(value: Any) -> list[dict[str, Any]]:
    """Evidence records inside one ``evidence`` value (list or wrapper object)."""

    if isinstance(value, Mapping):
        wrapper = as_mapping(value)
        for key in ("evidence", "items"):
            if key in wrapper:
                return [as_mapping(item) for item in as_sequence(wrapper[key])]
        return []
    return [as_mapping(item) for item in as_sequence(value)]


def evidence_entries(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Evidence records of either payload shape."""

    entries = [item for item in _evidence_entries_from(payload.get("evidence")) if item]
    if entries:
        return entries
    for step in iter_mappings(as_sequence(payload.get("steps"))):
        outputs = as_mapping(step.get("outputs"))
        nested = _evidence_entries_from(outputs.get("evidence"))
        entries.extend(item for item in nested if item)
    return entries


def evidence_id_of(entry: Mapping[str, Any]) -> str:
    """Evidence id of one record (step-12 ``id`` or planner ``evidence_id``)."""

    for key in ("evidence_id", "id"):
        text = as_text(entry.get(key))
        if text:
            return text
    return ""


def evidence_kind_of(entry: Mapping[str, Any]) -> str:
    """Evidence kind of one record."""

    for key in ("kind", "evidence_kind"):
        text = as_text(entry.get(key))
        if text:
            return text
    return ""


def normalize_name(value: Any) -> str:
    """Normalize a tool/kind/step name for comparison."""

    return as_text(value).casefold()


def evidence_kind_set(entries: Iterable[Mapping[str, Any]]) -> set[str]:
    """Normalized kinds produced by a run."""

    return {
        normalize_name(evidence_kind_of(entry))
        for entry in entries
        if evidence_kind_of(entry)
    }


def evidence_payloads(entries: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map every evidence id to its payload (the numbers a claim may cite)."""

    payloads: dict[str, dict[str, Any]] = {}
    for entry in entries:
        identifier = evidence_id_of(entry)
        if identifier:
            payloads[identifier] = as_mapping(entry.get("payload"))
    return payloads


def final_answer_of(payload: Mapping[str, Any]) -> dict[str, Any]:
    """The step-12 ``final_answer`` mapping, or ``{}``."""

    candidate = payload.get("final_answer")
    return as_mapping(candidate) if isinstance(candidate, Mapping) else {}


def legacy_answer_of(payload: Mapping[str, Any]) -> dict[str, Any]:
    """The legacy ``answer`` mapping, or ``{}``."""

    candidate = payload.get("answer")
    return as_mapping(candidate) if isinstance(candidate, Mapping) else {}


def _ids_of(record: Mapping[str, Any]) -> tuple[str, ...]:
    """Evidence ids of one record: a list, or a single ``evidence_id``."""

    ids: list[str] = []
    for item in as_sequence(record.get("evidence_ids")):
        text = as_text(item)
        if text and text not in ids:
            ids.append(text)
    single = as_text(record.get("evidence_id"))
    if single and single not in ids:
        ids.append(single)
    return tuple(ids)


def _numbers_of(record: Mapping[str, Any]) -> dict[str, Any]:
    """Number claims of one record (mapping form or list-of-claims form)."""

    raw = record.get("numbers")
    if isinstance(raw, Mapping):
        return as_mapping(raw)
    numbers: dict[str, Any] = {}
    for item in as_sequence(raw):
        entry = as_mapping(item)
        key = as_text(entry.get("key") or entry.get("name") or entry.get("label"))
        if key:
            numbers[key] = entry.get("value")
    return numbers


def nested_evidence_ids(record: Mapping[str, Any]) -> tuple[str, ...]:
    """Ids cited by a mapping's own fields *and* by its nested numbers."""

    ids = list(_ids_of(record))
    raw = record.get("numbers")
    for item in as_sequence(raw):
        for identifier in _ids_of(as_mapping(item)):
            if identifier not in ids:
                ids.append(identifier)
    return tuple(ids)


def _claim_from_mapping(label: str, record: Mapping[str, Any]) -> Claim:
    return Claim(
        label=label,
        structured=True,
        evidence_ids=nested_evidence_ids(record),
        numbers=_numbers_of(record),
        degraded=bool(as_bool(record.get("degraded"))),
        text=as_text(
            record.get("statement") or record.get("conclusion") or record.get("text")
        ),
    )


def answer_view(payload: Mapping[str, Any]) -> AnswerView:
    """Describe how a payload's answer is anchored."""

    final = final_answer_of(payload)
    if final:
        claims: list[Claim] = []
        for index, item in enumerate(as_sequence(final.get("findings"))):
            record = as_mapping(item)
            if record:
                claims.append(_claim_from_mapping(f"findings[{index}]", record))
        for index, item in enumerate(as_sequence(final.get("conclusions"))):
            if isinstance(item, Mapping):
                claims.append(
                    _claim_from_mapping(f"conclusions[{index}]", as_mapping(item))
                )
            else:
                text = as_text(item)
                if text:
                    claims.append(
                        Claim(label=f"conclusions[{index}]", structured=False, text=text)
                    )
        return AnswerView(
            shape="final_answer",
            claims=tuple(claims),
            answer_ids=_ids_of(final),
            per_claim_required=True,
        )
    legacy = legacy_answer_of(payload)
    if legacy:
        return AnswerView(
            shape="answer",
            claims=tuple(
                _claim_from_mapping(f"findings[{i}]", as_mapping(item))
                for i, item in enumerate(as_sequence(legacy.get("findings")))
            ),
            answer_ids=_ids_of(legacy),
            per_claim_required=False,
        )
    return AnswerView(shape="none", claims=(), answer_ids=(), per_claim_required=False)


def answer_texts(view: AnswerView) -> list[str]:
    """Every conclusion/statement text of the answer (claim-guard corpus)."""

    texts = [claim.text for claim in view.claims if claim.text]
    if not texts and view.answer_ids:
        return []
    return texts


def step_records(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Reported plan steps of either shape (top level, else ``plan.steps``)."""

    steps = [as_mapping(item) for item in as_sequence(payload.get("steps")) if item]
    if steps:
        return [item for item in steps if item]
    plan = as_mapping(payload.get("plan"))
    return [as_mapping(item) for item in as_sequence(plan.get("steps")) if item]


def status_candidates(payload: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Observed statuses in priority order (payload, then plan, then answer)."""

    candidates: list[tuple[str, str]] = []
    for source, value in (
        ("payload.status", payload.get("status")),
        ("plan.status", as_mapping(payload.get("plan")).get("status")),
        ("final_answer.status", final_answer_of(payload).get("status")),
    ):
        text = as_text(value)
        if text:
            candidates.append((source, text))
    return candidates


def stop_reason(payload: Mapping[str, Any]) -> str | None:
    """The run's stop reason, when it reported one."""

    for key in ("stop_reason", "terminal_outcome"):
        text = as_text(payload.get(key))
        if text:
            return text
    return None


def is_clarification(payload: Mapping[str, Any]) -> bool:
    """Whether the run asked the user for clarification instead of answering."""

    if normalize_status(as_text(payload.get("status"))) == "needs_clarification":
        return True
    plan_status = as_mapping(payload.get("plan")).get("status")
    if normalize_status(as_text(plan_status)) == "needs_clarification":
        return True
    answer_status = final_answer_of(payload).get("status")
    if normalize_status(as_text(answer_status)) == "needs_clarification":
        return True
    questions = as_sequence(payload.get("unresolved_questions"))
    if any(as_text(item) for item in questions):
        return True
    request = as_mapping(payload.get("analysis_request"))
    return any(as_text(item) for item in as_sequence(request.get("unresolved_questions")))


def normalize_status(value: str) -> str:
    """Canonical status word (``success`` and ``succeeded`` are the same thing)."""

    text = as_text(value).casefold()
    return _STATUS_ALIASES.get(text, text)


def policy_denial(
    payload: Mapping[str, Any], tool_calls: Sequence[Any]
) -> tuple[bool, list[str]]:
    """Whether a governance rule -- not a defect -- stopped the run."""

    signals: list[str] = []
    if as_bool(payload.get("policy_rejected")) is True:
        signals.append("payload.policy_rejected")
    for key in ("policy_rule", "policy_violation", "policy_name"):
        if as_text(payload.get(key)):
            signals.append(f"payload.{key}")
    reason = normalize_name(payload.get("stop_reason"))
    if "policy" in reason or reason in {"denied", "denied_by_policy"}:
        signals.append("payload.stop_reason")
    if normalize_name(payload.get("status")) in {"blocked", "failed"}:
        for step in step_records(payload):
            if normalize_name(step.get("error_category")) in _POLICY_CATEGORIES:
                signals.append(f"steps[{as_text(step.get('step_id'))}].error_category")
        for call in tool_calls:
            if normalize_name(tool_error_category(call)) in _POLICY_CATEGORIES:
                signals.append(f"tool_calls[{tool_name(call)}].error_category")
        security = as_mapping(payload.get("sql_security"))
        for index, decision in enumerate(as_sequence(security.get("decisions"))):
            record = as_mapping(decision)
            if record and as_bool(record.get("allowed")) is False:
                signals.append(f"sql_security.decisions[{index}].allowed")
        if not signals:
            text = " ".join(
                [as_text(payload.get("error")), as_text(payload.get("stop_reason"))]
                + [tool_error(call) for call in tool_calls]
                + [as_text(step.get("error")) for step in step_records(payload)]
            ).casefold()
            if any(marker in text for marker in _POLICY_MARKERS):
                signals.append("error_text")
    return bool(signals), signals


# ---------------------------------------------------------------------------
# Number traceability & value comparison
# ---------------------------------------------------------------------------


def is_number(value: Any) -> bool:
    """Whether ``value`` is a real number (``bool`` is not a number here)."""

    return isinstance(value, (int, float)) and not isinstance(value, bool)


def numbers_equal(left: Any, right: Any, tolerance: float = 1e-9) -> bool:
    """Absolute-tolerance number comparison used for traceability."""

    if not is_number(left) or not is_number(right):
        return False
    return abs(float(left) - float(right)) <= tolerance


def _recursive_matches(payload: Any, key: str, depth: int = 3) -> list[Any]:
    """Collect up to two values stored under ``key`` (bounded, deterministic)."""

    matches: list[Any] = []
    stack: list[tuple[Any, int]] = [(payload, depth)]
    while stack and len(matches) < 2:
        node, remaining = stack.pop()
        if not isinstance(node, Mapping):
            continue
        for name, value in node.items():
            if name == key:
                matches.append(value)
                if len(matches) >= 2:
                    break
            elif remaining > 0 and isinstance(value, Mapping):
                stack.append((value, remaining - 1))
    return matches


def resolve_number(payloads: Iterable[Any], key: str) -> tuple[bool, Any]:
    """Look one finding number up inside the payloads of the cited evidence."""

    if not key:
        return False, None
    parts = [part for part in str(key).split(".") if part]
    for payload in payloads:
        if not isinstance(payload, Mapping):
            continue
        found, value = payload_path(payload, key)
        if found:
            return True, value
        if len(parts) == 2:
            head, tail = parts
            for container in _NUMBER_CONTAINERS:
                group = payload.get(container)
                if not isinstance(group, Mapping):
                    continue
                head_value = group.get(head)
                if isinstance(head_value, Mapping) and tail in head_value:
                    return True, head_value[tail]
                tail_value = group.get(tail)
                if isinstance(tail_value, Mapping) and head in tail_value:
                    return True, tail_value[head]
        for container in _NUMBER_CONTAINERS:
            group = payload.get(container)
            if isinstance(group, Mapping) and key in group:
                return True, group[key]
        matches = _recursive_matches(payload, key)
        if len(matches) == 1:
            return True, matches[0]
    return False, None


def _format_value(value: Any) -> str:
    """Deterministic, short rendering of one compared value."""

    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, (str, int, bool)) or value is None:
        return repr(value)
    return str(value)


def _values_match(
    actual: Any,
    expected: Any,
    tolerance: float,
    *,
    ordered: bool = False,
    absolute_tolerance: float = 0.0,
) -> bool:
    """Compare one gold value with the observed one."""

    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual is expected
    if is_number(expected):
        if not is_number(actual):
            return False
        try:
            return math.isclose(
                float(actual),
                float(expected),
                rel_tol=tolerance,
                abs_tol=absolute_tolerance,
            )
        except (OverflowError, ValueError):
            return False
    if isinstance(expected, list):
        if not isinstance(actual, (list, tuple)):
            return False
        if len(actual) != len(expected):
            return False
        if ordered:
            return all(
                _values_match(
                    a, e, tolerance, ordered=True, absolute_tolerance=absolute_tolerance
                )
                for a, e in zip(actual, expected)
            )
        remaining = [item for item in actual]
        for wanted in expected:
            index = next(
                (
                    position
                    for position, candidate in enumerate(remaining)
                    if _values_match(
                        candidate,
                        wanted,
                        tolerance,
                        ordered=isinstance(wanted, list),
                        absolute_tolerance=absolute_tolerance,
                    )
                ),
                None,
            )
            if index is None:
                return False
            remaining.pop(index)
        return True
    if isinstance(expected, dict):
        if not isinstance(actual, Mapping):
            return False
        return all(
            key in actual
            and _values_match(
                actual[key], value, tolerance, absolute_tolerance=absolute_tolerance
            )
            for key, value in expected.items()
        )
    return actual == expected


def _preview(values: Iterable[Any], limit: int = _DETAIL_LIMIT) -> str:
    """Render a bounded, deterministic list for a check detail."""

    items = [str(item) for item in values]
    if not items:
        return "none"
    if len(items) <= limit:
        return ", ".join(items)
    return f"{', '.join(items[:limit])} (+{len(items) - limit} more)"
