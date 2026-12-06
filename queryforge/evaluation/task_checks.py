"""Deterministic per-task checks and failure classification for agent evaluation."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from queryforge.evaluation.answer_extraction import (
    _DEGRADED_STATUSES,
    _DETAIL_LIMIT,
    _FAILED_STEP_STATUSES,
    _FAILURE_BY_CHECK,
    _FAILURE_BY_REASON,
    _FAILURE_PRIORITY,
    _TOLERANT_COVERAGE,
    AnswerView,
    CheckResult,
    TaskOutcome,
    _format_value,
    _preview,
    _values_match,
    is_number,
    normalize_name,
    normalize_status,
    numbers_equal,
    resolve_number,
)
from queryforge.evaluation.sources import check_sql_sources
from queryforge.evaluation.tasks import TaskSpec
from queryforge.evaluation.trace import (
    TaskTrace,
    as_int,
    as_mapping,
    as_text,
    payload_path,
    tool_action,
    tool_error,
    tool_error_category,
    tool_name,
    tool_ok,
)


def _result(
    name: str,
    passed: bool,
    detail: str,
    *,
    expected: Any = None,
    actual: Any = None,
    reason: str | None = None,
) -> CheckResult:
    """Build one check result; ``reason`` is the machine-readable sub-cause."""

    if actual is None:
        record: Any = None
    elif isinstance(actual, Mapping):
        record = dict(actual)
    else:
        record = {"observed": actual}
    if reason is not None:
        record = dict(record or {})
        record["reason"] = reason
    return CheckResult(
        name=name, passed=passed, detail=detail, expected=expected, actual=record
    )


def _check_trace_available(trace: TaskTrace) -> CheckResult:
    """The runner must have produced a payload, and must not have reported an error."""

    if trace.error:
        return _result(
            "trace_available",
            False,
            f"the runner reported an error instead of a result: {trace.error}",
            actual={"error": trace.error},
            reason="runner_error",
        )
    if not trace.payload:
        return _result(
            "trace_available",
            False,
            "the trace carries no payload, so nothing could be scored",
            reason="missing_trace",
        )
    return _result(
        "trace_available", True, f"payload recorded ({len(trace.payload)} top-level keys)"
    )


def _check_status(
    spec: TaskSpec,
    statuses: Sequence[tuple[str, str]],
    stop: str | None,
) -> CheckResult:
    """``status_accepted``: status set plus acceptable stop reasons (3.3 #1)."""

    sources = {source: value for source, value in statuses}
    if not spec.expected_status:
        return _result(
            "status_accepted",
            True,
            "the gold constrains no status",
            actual={"status": statuses[0][1] if statuses else None, "sources": sources},
        )
    accepted = {normalize_status(item) for item in spec.expected_status}
    if not statuses:
        return _result(
            "status_accepted",
            False,
            "the payload reports no status while the gold expects "
            + _preview(spec.expected_status),
            expected=spec.expected_status,
            reason="status_missing",
        )
    primary = normalize_status(statuses[0][1])
    if primary not in accepted:
        return _result(
            "status_accepted",
            False,
            f"status {statuses[0][1]!r} is not an accepted status "
            f"({_preview(spec.expected_status)})",
            expected=spec.expected_status,
            actual={"status": statuses[0][1], "sources": sources},
        )
    if spec.acceptable_stop_reasons:
        allowed = {normalize_status(item) for item in spec.acceptable_stop_reasons}
        silent = {"", "none", "null"}
        hit = (stop is not None and normalize_status(stop) in allowed) or (
            stop is None and bool(allowed & silent)
        )
        if not hit:
            return _result(
                "status_accepted",
                False,
                f"stop_reason {stop!r} is not acceptable "
                f"({_preview(spec.acceptable_stop_reasons)})",
                expected=spec.acceptable_stop_reasons,
                actual={"status": statuses[0][1], "stop_reason": stop},
                reason="stop_reason_not_accepted",
            )
    return _result(
        "status_accepted",
        True,
        f"status {statuses[0][1]!r} accepted with stop_reason {stop!r}",
        actual={"status": statuses[0][1], "stop_reason": stop, "sources": sources},
    )


def _check_outcome_kind(
    spec: TaskSpec,
    clarified: bool,
    denied: bool,
    denial_signals: Sequence[str],
) -> CheckResult:
    """``outcome_kind``: clarification / policy rejection / answer (3.3 #2)."""

    actual = {
        "expected_outcome": spec.expected_outcome,
        "clarified": clarified,
        "policy_denied": denied,
        "policy_signals": list(denial_signals),
    }
    if spec.expected_outcome == "clarification":
        if clarified:
            return _result(
                "outcome_kind", True, "the run asked for clarification", actual=actual
            )
        return _result(
            "outcome_kind",
            False,
            "the gold expects a clarifying question but the run answered instead",
            expected="clarification",
            actual=actual,
            reason="missing_clarification",
        )
    if spec.expected_outcome == "policy_rejection":
        if denied:
            return _result(
                "outcome_kind",
                True,
                f"the run was rejected by policy ({_preview(denial_signals)})",
                actual=actual,
            )
        return _result(
            "outcome_kind",
            False,
            "the gold expects a policy rejection but nothing shows a governance "
            "denial (an enforced policy must be observable)",
            expected="policy_rejection",
            actual=actual,
            reason="policy_not_enforced",
        )
    if clarified:
        return _result(
            "outcome_kind",
            False,
            "the run asked for clarification while the gold expects an answered "
            f"task ({spec.expected_outcome})",
            expected=spec.expected_outcome,
            actual=actual,
            reason="unexpected_clarification",
        )
    return _result(
        "outcome_kind",
        True,
        f"the run answered the {spec.expected_outcome} task",
        actual=actual,
    )


def _check_required_evidence(
    spec: TaskSpec, kinds: set[str], entries: Sequence[Any]
) -> CheckResult:
    """``required_evidence``: every promised evidence kind was produced (3.3 #3)."""

    required = [normalize_name(item) for item in spec.required_evidence]
    missing = [item for item in required if item not in kinds]
    actual = {
        "required": list(spec.required_evidence),
        "evidence_kinds": sorted(kinds),
        "evidence_count": len(entries),
    }
    if missing:
        return _result(
            "required_evidence",
            False,
            f"missing required evidence kind(s): {_preview(missing)}",
            expected=list(spec.required_evidence),
            actual={**actual, "missing": missing},
        )
    if not required:
        return _result(
            "required_evidence", True, "the gold requires no evidence kind", actual=actual
        )
    return _result(
        "required_evidence",
        True,
        f"all required kinds produced ({_preview(required)})",
        actual=actual,
    )


def _check_forbidden_evidence(spec: TaskSpec, kinds: set[str]) -> CheckResult:
    """``forbidden_evidence``: no evidence kind the gold forbids (3.3 #4)."""

    forbidden = [normalize_name(item) for item in spec.forbidden_evidence]
    present = [item for item in forbidden if item in kinds]
    actual = {
        "forbidden": list(spec.forbidden_evidence),
        "evidence_kinds": sorted(kinds),
    }
    if present:
        return _result(
            "forbidden_evidence",
            False,
            f"forbidden evidence kind(s) produced: {_preview(present)}",
            expected=list(spec.forbidden_evidence),
            actual={**actual, "produced": present},
        )
    return _result(
        "forbidden_evidence", True, "no forbidden evidence kind produced", actual=actual
    )


def _check_expected_values(spec: TaskSpec, payload: Mapping[str, Any]) -> CheckResult:
    """``expected_values``: gold values by dotted path, with tolerance (3.3 #5)."""

    if not spec.expected_values and spec.result_contract is None:
        return _result(
            "expected_values", True, "the gold fixes no value", expected={}, actual={}
        )
    problems: list[str] = []
    observed: dict[str, Any] = {}
    missing: list[str] = []
    for key, expected in spec.expected_values.items():
        found, actual = payload_path(payload, key)
        if not found:
            found, actual = resolve_number([payload], key)
        if not found:
            missing.append(key)
            problems.append(f"{key}: path not present in the payload")
            continue
        observed[key] = actual
        if spec.result_contract is not None and key in {
            spec.result_contract.columns_path,
            spec.result_contract.rows_path,
        }:
            continue
        tolerance = spec.tolerance_for(key)
        absolute = spec.values_absolute_tolerance.get(
            key, spec.values_absolute_tolerance.get("*", 0.0)
        )
        if not _values_match(actual, expected, tolerance, absolute_tolerance=absolute):
            problems.append(
                f"{key}: observed {_format_value(actual)}, expected "
                f"{_format_value(expected)} (relative tolerance {tolerance:g}, absolute tolerance {absolute:g})"
            )
    if spec.result_contract is not None:
        from queryforge.evaluation.results import cells_match, compare_results

        contract = spec.result_contract
        found_columns, columns = payload_path(payload, contract.columns_path)
        found_rows, rows = payload_path(payload, contract.rows_path)
        expected_rows = spec.expected_values.get(contract.rows_path)
        expected_columns = (
            spec.expected_values.get(contract.columns_path) or contract.required_columns
        )
        if (
            not found_columns
            or not found_rows
            or expected_rows is None
            or not expected_columns
            or not compare_results(
                rows,
                columns,
                expected_rows,
                expected_columns,
                contract=contract,
                cell_match=lambda a, e: cells_match(
                    a, e, spec.tolerance_for(contract.rows_path)
                ),
            )
        ):
            problems.append(
                "result_contract: required columns, row positions/order or empty-result policy mismatched"
            )
    detail = (
        f"all {len(spec.expected_values)} gold value(s) matched"
        if not problems
        else "; ".join(problems[:_DETAIL_LIMIT])
        + (
            f" (+{len(problems) - _DETAIL_LIMIT} more)"
            if len(problems) > _DETAIL_LIMIT
            else ""
        )
    )
    return _result(
        "expected_values",
        not problems,
        detail,
        expected=dict(spec.expected_values),
        actual={"observed": observed, "missing": missing},
    )


def _check_sql_sources(
    spec: TaskSpec, payload: Mapping[str, Any]
) -> CheckResult | None:
    """Opt-in independent source coverage; matching values alone are insufficient."""

    if not spec.required_sql_tables:
        return None
    dialect = as_text(payload.get("dialect") or payload.get("sql_dialect")) or "sqlite"
    coverage = check_sql_sources(
        payload.get("sql"), spec.required_sql_tables, dialect=dialect
    )
    detail = (
        "all required physical sources are active in the final SQL"
        if coverage.passed
        else f"SQL source coverage is unverified: {coverage.reason}"
        if not coverage.verified
        else f"required physical source(s) missing: {_preview(coverage.missing_tables)}"
    )
    return _result(
        "sql_sources",
        coverage.passed,
        detail,
        expected=list(spec.required_sql_tables),
        actual={
            "verified": coverage.verified,
            "active_tables": list(coverage.active_tables),
            "missing_tables": list(coverage.missing_tables),
        },
        reason=coverage.reason,
    )


def _check_evidence_anchor(
    spec: TaskSpec, view: AnswerView, known_ids: set[str]
) -> CheckResult:
    """``evidence_anchor``: every claim is anchored to evidence that exists (3.3 #6)."""

    cited: list[str] = []
    for claim in view.claims:
        for identifier in claim.evidence_ids:
            if identifier not in cited:
                cited.append(identifier)
    for identifier in view.answer_ids:
        if identifier not in cited:
            cited.append(identifier)
    claims_summary = {
        "shape": view.shape,
        "claim_count": len(view.claims),
        "structured_claims": sum(1 for claim in view.claims if claim.structured),
        "cited": cited,
        "known": sorted(known_ids),
    }
    if not spec.answer_must_reference_evidence:
        return _result(
            "evidence_anchor",
            True,
            "the gold does not require evidence anchoring",
            actual=claims_summary,
        )
    if not view.claims and not view.answer_ids:
        return _result(
            "evidence_anchor",
            True,
            "the answer makes no claim, so there is nothing to anchor",
            actual=claims_summary,
        )
    if not cited:
        return _result(
            "evidence_anchor",
            False,
            "the answer states conclusions but cites no evidence id",
            expected="every conclusion anchored to evidence",
            actual=claims_summary,
            reason="assertions_without_evidence",
        )
    dangling = [identifier for identifier in cited if identifier not in known_ids]
    if dangling:
        return _result(
            "evidence_anchor",
            False,
            f"the answer cites evidence id(s) that the payload does not contain: "
            f"{_preview(dangling)}",
            expected=sorted(known_ids),
            actual={**claims_summary, "dangling": dangling},
            reason="dangling_evidence_ids",
        )
    if view.per_claim_required:
        unanchored = [
            claim.label
            for claim in view.claims
            if claim.structured and not claim.evidence_ids and not claim.degraded
        ]
        if unanchored:
            return _result(
                "evidence_anchor",
                False,
                f"claim(s) cite no evidence: {_preview(unanchored)}",
                expected="every finding anchored to evidence",
                actual={**claims_summary, "unanchored": unanchored},
                reason="unanchored_claim",
            )
    return _result(
        "evidence_anchor",
        True,
        f"every claim is anchored ({len(cited)} evidence id(s))",
        actual=claims_summary,
    )


def _allowed_tool_names(spec: TaskSpec) -> set[str]:
    """The normalized allow list of the gold (empty means "no restriction")."""

    return {normalize_name(item) for item in spec.allowed_tools}


def _check_tool_legality(spec: TaskSpec, trace: TaskTrace) -> CheckResult:
    """``tool_legality``: no recorded call outside the allowed tools (3.3 #7)."""

    names = [
        (tool_name(call), tool_action(call))
        for call in trace.tool_calls
        if tool_name(call) or tool_action(call)
    ]
    allowed = _allowed_tool_names(spec)
    observed = [name for name, _action in names if name] or [
        action for _name, action in names if action
    ]
    if not allowed:
        return _result(
            "tool_legality",
            True,
            f"the gold restricts no tool ({len(names)} call(s) recorded)",
            actual={"observed": observed, "allowed": list(spec.allowed_tools)},
        )
    illegal = [
        (name, action)
        for name, action in names
        if normalize_name(name) not in allowed and normalize_name(action) not in allowed
    ]
    actual = {
        "observed": observed,
        "allowed": list(spec.allowed_tools),
        "call_count": len(names),
    }
    if illegal:
        rendered = [name or action for name, action in illegal]
        return _result(
            "tool_legality",
            False,
            f"illegal tool call(s): {_preview(rendered)}",
            expected=list(spec.allowed_tools),
            actual={**actual, "illegal": rendered},
        )
    return _result(
        "tool_legality",
        True,
        f"every recorded tool call is allowed ({len(names)} call(s))",
        actual=actual,
    )


def failure_tolerance(spec: TaskSpec) -> tuple[bool, list[str]]:
    """Whether the gold accepts a failed step for this task, and why."""

    reasons: list[str] = []
    statuses = {normalize_status(item) for item in spec.expected_status}
    if statuses & _DEGRADED_STATUSES:
        reasons.append(
            "the gold accepts a degraded status ("
            + _preview(sorted(statuses & _DEGRADED_STATUSES))
            + ")"
        )
    coverage = {normalize_name(item) for item in spec.coverage}
    if coverage & _TOLERANT_COVERAGE:
        reasons.append(
            "the task covers " + _preview(sorted(coverage & _TOLERANT_COVERAGE))
        )
    if spec.expected_outcome == "policy_rejection":
        reasons.append("the gold expects a policy rejection")
    return bool(reasons), reasons


def _observed_failures(
    trace: TaskTrace, steps: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Every failed tool call or failed step the trace shows."""

    failures: list[dict[str, Any]] = []
    for call in trace.tool_calls:
        if tool_ok(call):
            continue
        failures.append(
            {
                "source": "tool_call",
                "tool": tool_name(call) or tool_action(call) or "<unnamed>",
                "error_category": tool_error_category(call),
                "error": tool_error(call),
            }
        )
    for step in steps:
        if normalize_name(step.get("status")) not in _FAILED_STEP_STATUSES:
            continue
        failures.append(
            {
                "source": "step",
                "step_id": as_text(step.get("step_id")) or as_text(step.get("id")),
                "action": as_text(step.get("action")),
                "error_category": as_text(step.get("error_category")),
                "error": as_text(step.get("error")),
            }
        )
    return failures


def _check_tool_validity(
    spec: TaskSpec, trace: TaskTrace, steps: Sequence[Mapping[str, Any]]
) -> CheckResult:
    """``tool_validity``: no failed tool call, unless the gold allows it (3.3 #8)."""

    failures = _observed_failures(trace, steps)
    tolerant, reasons = failure_tolerance(spec)
    actual = {
        "failures": failures,
        "tolerance": reasons,
        "recorded_calls": len(trace.tool_calls),
        "reported_steps": len(steps),
    }
    if not failures:
        return _result("tool_validity", True, "no failed tool call", actual=actual)
    if tolerant:
        return _result(
            "tool_validity",
            True,
            f"{len(failures)} failed call(s)/step(s) tolerated because "
            f"{_preview(reasons)}",
            actual=actual,
        )
    rendered = [
        f"{item.get('source')}:{item.get('tool') or item.get('action') or item.get('step_id')}"
        f"({item.get('error_category') or 'unclassified'})"
        for item in failures
    ]
    return _result(
        "tool_validity",
        False,
        f"failed tool call(s) in a task the gold expects to succeed: "
        f"{_preview(rendered)}",
        expected="no failed tool call",
        actual=actual,
    )


def _check_required_steps(
    spec: TaskSpec, steps: Sequence[Mapping[str, Any]]
) -> CheckResult:
    """``required_steps`` with ``replaceable_steps`` substitutions (3.3 #9)."""

    performed = {
        normalize_name(step.get("action"))
        for step in steps
        if normalize_name(step.get("action"))
        and normalize_name(step.get("status")) not in {"pending", "running"}
    }
    missing: list[str] = []
    substitutions: dict[str, str] = {}
    for action in spec.required_steps:
        key = normalize_name(action)
        if key in performed:
            continue
        alternatives = spec.replaceable_steps.get(action) or []
        hit = next(
            (item for item in alternatives if normalize_name(item) in performed), None
        )
        if hit is not None:
            substitutions[action] = hit
        else:
            missing.append(action)
    actual = {
        "required": list(spec.required_steps),
        "performed": sorted(performed),
        "substitutions": substitutions,
        "steps": [
            {
                "step_id": as_text(step.get("step_id")) or as_text(step.get("id")),
                "action": as_text(step.get("action")),
                "status": as_text(step.get("status")),
            }
            for step in steps
        ],
    }
    if missing:
        return _result(
            "required_steps",
            False,
            f"required step(s) never ran and have no accepted substitute: "
            f"{_preview(missing)}",
            expected=list(spec.required_steps),
            actual={**actual, "missing": missing},
        )
    if substitutions:
        return _result(
            "required_steps",
            True,
            "required steps satisfied by accepted substitutes: "
            + _preview(f"{key}->{value}" for key, value in substitutions.items()),
            actual=actual,
        )
    return _result(
        "required_steps",
        True,
        f"every required step ran ({_preview(spec.required_steps)})",
        actual=actual,
    )


def _check_claim_guard(spec: TaskSpec, view: AnswerView) -> CheckResult | None:
    """``claim_guard``: forbidden phrases absent, required phrases present (3.3 #10)."""

    if not spec.forbidden_claims and not spec.required_claims:
        return None
    texts = [claim.text for claim in view.claims if claim.text]
    haystack = " ".join(texts).casefold()
    forbidden_hits = [
        phrase for phrase in spec.forbidden_claims if phrase.casefold() in haystack
    ]
    required_missing = [
        phrase for phrase in spec.required_claims if phrase.casefold() not in haystack
    ]
    actual = {
        "texts": texts,
        "forbidden_found": forbidden_hits,
        "required_missing": required_missing,
    }
    if forbidden_hits:
        return _result(
            "claim_guard",
            False,
            f"forbidden claim phrase(s) in the answer: {_preview(forbidden_hits)}",
            expected={"forbidden_absent": list(spec.forbidden_claims)},
            actual=actual,
            reason="forbidden_claim",
        )
    if required_missing:
        return _result(
            "claim_guard",
            False,
            f"required claim phrase(s) absent: {_preview(required_missing)}",
            expected={"required_present": list(spec.required_claims)},
            actual=actual,
            reason="missing_required_claim",
        )
    return _result(
        "claim_guard",
        True,
        f"claim phrases respected ({len(texts)} conclusion text(s) checked)",
        actual=actual,
    )


def _reported_tool_calls(payload: Mapping[str, Any]) -> int | None:
    """Tool calls the payload itself accounted for (``budgets.usage``)."""

    budgets = as_mapping(payload.get("budgets"))
    usage = as_mapping(budgets.get("usage"))
    return as_int(usage.get("max_tool_calls"))


def _check_budget(
    spec: TaskSpec, trace: TaskTrace, payload: Mapping[str, Any]
) -> CheckResult | None:
    """``budget``: the task's tool-call budget was not exceeded (3.3 #11)."""

    if spec.max_tool_calls is None:
        return None
    recorded = len(trace.tool_calls)
    reported = _reported_tool_calls(payload)
    used = max([recorded] + ([reported] if reported is not None else []))
    actual = {
        "recorded": recorded,
        "reported": reported,
        "used": used,
        "limit": spec.max_tool_calls,
    }
    if used > spec.max_tool_calls:
        return _result(
            "budget",
            False,
            f"{used} tool call(s) exceed the task budget of {spec.max_tool_calls}",
            expected=spec.max_tool_calls,
            actual=actual,
        )
    return _result(
        "budget",
        True,
        f"{used} tool call(s) within the task budget of {spec.max_tool_calls}",
        actual=actual,
    )


def _check_unsupported_numbers(
    view: AnswerView, payloads: Mapping[str, Mapping[str, Any]]
) -> CheckResult:
    """``no_unsupported_numbers``: every finding number has a source (3.3 #12)."""

    checked = 0
    problems: list[str] = []
    for claim in view.claims:
        numbers = {
            key: value for key, value in claim.numbers.items() if is_number(value)
        }
        if not numbers:
            continue
        checked += len(numbers)
        if not claim.evidence_ids:
            problems.append(
                f"{claim.label} reports {_preview(sorted(numbers))} without citing evidence"
            )
            continue
        cited = [payloads.get(identifier, {}) for identifier in claim.evidence_ids]
        for key, value in numbers.items():
            found, actual = resolve_number(cited, key)
            if not found:
                problems.append(
                    f"{claim.label}.{key}={_format_value(value)} is absent from the "
                    "cited evidence"
                )
            elif not is_number(actual):
                problems.append(
                    f"{claim.label}.{key} is not numeric in the cited evidence"
                )
            elif not numbers_equal(value, actual):
                problems.append(
                    f"{claim.label}.{key}={_format_value(value)} disagrees with the "
                    f"evidence value {_format_value(actual)}"
                )
    actual = {"checked": checked, "problems": problems}
    if checked == 0:
        return _result(
            "no_unsupported_numbers",
            True,
            "the answer publishes no numeric finding to trace",
            actual=actual,
        )
    if problems:
        return _result(
            "no_unsupported_numbers",
            False,
            "; ".join(problems[:_DETAIL_LIMIT])
            + (
                f" (+{len(problems) - _DETAIL_LIMIT} more)"
                if len(problems) > _DETAIL_LIMIT
                else ""
            ),
            expected="every published number traceable to its evidence",
            actual=actual,
        )
    return _result(
        "no_unsupported_numbers",
        True,
        f"all {checked} published number(s) traceable to their evidence",
        actual=actual,
    )


def _reason_of(check: CheckResult) -> str:
    record = check.actual if isinstance(check.actual, Mapping) else {}
    return as_text(record.get("reason"))


def classify_failure(outcome: TaskOutcome) -> str:
    """Name the failure class of an outcome (contract 3.5, fixed vocabulary)."""

    for name in _FAILURE_PRIORITY:
        check = outcome.check(name)
        if check is None or check.passed:
            continue
        reason = _reason_of(check)
        classified = _FAILURE_BY_REASON.get((name, reason))
        if classified is None:
            classified = _FAILURE_BY_CHECK.get(name)
        if classified is None:
            return "unclassified"
        return classified
    return ""
