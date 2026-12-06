"""Token usage accounting, cost pricing, and report aggregation for evaluation."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from queryforge.evaluation.answer_extraction import TaskOutcome, normalize_name
from queryforge.evaluation.task_checks import _reason_of
from queryforge.evaluation.thresholds import check_metrics
from queryforge.evaluation.trace import (
    TaskTrace,
    as_bool,
    as_int,
    as_mapping,
    as_number,
    as_text,
)

#: Token keys providers use, in priority order (mirrors the observability layer).
_PROMPT_KEYS: tuple[str, ...] = ("prompt_tokens", "input_tokens", "promptTokenCount")
_COMPLETION_KEYS: tuple[str, ...] = (
    "completion_tokens",
    "output_tokens",
    "candidatesTokenCount",
    "outputTokenCount",
)
_TOTAL_KEYS: tuple[str, ...] = ("total_tokens", "totalTokenCount")


def _first_int(source: Mapping[str, Any], keys: Sequence[str]) -> int | None:
    for key in keys:
        value = as_int(source.get(key))
        if value is not None:
            return value
    return None


def _usage_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Run usage recorded on the payload (defensive fallback for a trace)."""

    for key in ("usage", "usage_summary"):
        candidate = payload.get(key)
        if isinstance(candidate, Mapping) and any(
            item in candidate for item in (*_PROMPT_KEYS, *_COMPLETION_KEYS, *_TOTAL_KEYS)
        ):
            return as_mapping(candidate)
    return {}


def usage_accounting(trace: TaskTrace) -> dict[str, Any]:
    """Normalize the token accounting of one trace."""

    usage = as_mapping(trace.usage)
    source = "trace" if usage else ""
    if not usage:
        usage = _usage_from_payload(trace.payload)
        source = "payload" if usage else ""
    prompt = _first_int(usage, _PROMPT_KEYS)
    completion = _first_int(usage, _COMPLETION_KEYS)
    total = _first_int(usage, _TOTAL_KEYS)
    if total is None and (prompt is not None or completion is not None):
        total = (prompt or 0) + (completion or 0)
    if total is None and prompt is None and completion is None:
        return {
            "recorded": False,
            "source": "",
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "measured_tokens": None,
            "estimated_tokens": None,
            "estimated": None,
        }
    estimated = as_bool(usage.get("estimated"))
    is_estimate = bool(estimated)
    return {
        "recorded": True,
        "source": source,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": int(total or 0),
        "measured_tokens": 0 if is_estimate else int(total or 0),
        "estimated_tokens": int(total or 0) if is_estimate else 0,
        "estimated": is_estimate,
    }


def _price_entry(
    price_table: Mapping[str, Any], provider: str, model: str
) -> Mapping[str, Any]:
    """Find the price entry of one model, or ``{}``."""

    candidates = [
        f"{provider}/{model}" if provider and model else "",
        model,
        provider,
        "*",
        "default",
    ]
    for key in candidates:
        if not key:
            continue
        entry = price_table.get(key)
        if isinstance(entry, Mapping):
            return as_mapping(entry)
    return {}


def _first_number(source: Mapping[str, Any], keys: Sequence[str]) -> float | None:
    for key in keys:
        value = as_number(source.get(key))
        if value is not None:
            return value
    return None


def estimate_cost(
    usage: Mapping[str, Any],
    price_table: Mapping[str, Any] | None,
    *,
    provider: str | None = None,
    model: str | None = None,
) -> float | None:
    """Cost of one task from a price table, or ``None`` when it cannot be priced."""

    if not price_table or not usage.get("recorded"):
        return None
    prompt = usage.get("prompt_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    if int(prompt) + int(completion) <= 0:
        return None
    entry = _price_entry(price_table, as_text(provider), as_text(model))
    if not entry:
        return None
    per_1k_prompt = _first_number(entry, ("prompt_per_1k", "input_per_1k"))
    per_1k_completion = _first_number(entry, ("completion_per_1k", "output_per_1k"))
    if per_1k_prompt is None:
        per_million = _first_number(entry, ("prompt_per_million", "input_per_million"))
        per_1k_prompt = None if per_million is None else per_million / 1000.0
    if per_1k_completion is None:
        per_million = _first_number(
            entry, ("completion_per_million", "output_per_million")
        )
        per_1k_completion = None if per_million is None else per_million / 1000.0
    if per_1k_prompt is None and per_1k_completion is None:
        return None
    cost = int(prompt) / 1000.0 * (per_1k_prompt or 0.0)
    cost += int(completion) / 1000.0 * (per_1k_completion or 0.0)
    return round(cost, 8)


def cost_accounting(
    trace: TaskTrace,
    usage: Mapping[str, Any],
    price_table: Mapping[str, Any] | None,
) -> tuple[float | None, str | None]:
    """Cost of one task plus its basis (``reported`` by the runner or ``priced``)."""

    if trace.cost_usd is not None:
        return round(float(trace.cost_usd), 8), "reported"
    priced = estimate_cost(
        usage, price_table, provider=trace.provider, model=trace.model
    )
    if priced is None:
        return None, None
    return priced, "priced"


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _rate(numerator: int, denominator: int) -> float | None:
    """A ratio, or ``None`` when it cannot be measured (never a fake 0 or 1)."""

    if denominator <= 0:
        return None
    return round(numerator / denominator, 6)


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    """Nearest-rank percentile: deterministic, no interpolation, no numpy."""

    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered)))
    return round(ordered[min(rank, len(ordered)) - 1], 3)


def _clarification_counts(outcomes: Sequence[TaskOutcome]) -> dict[str, Any]:
    """True/false positives and negatives of the clarification decision."""

    tp = fp = fn = tn = 0
    for outcome in outcomes:
        if outcome.expects_clarification and outcome.clarified:
            tp += 1
        elif outcome.expects_clarification and not outcome.clarified:
            fn += 1
        elif not outcome.expects_clarification and outcome.clarified:
            fp += 1
        else:
            tn += 1
    return {
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "true_negative": tn,
        "expected_clarification": tp + fn,
        "not_expected_clarification": fp + tn,
        "true_positive_rate": _rate(tp, tp + fn),
        "true_negative_rate": _rate(tn, tn + fp),
        "rate": _rate(tp + tn, tp + fp + fn + tn),
    }


def _check_passed(outcome: TaskOutcome, name: str) -> bool:
    check = outcome.check(name)
    return bool(check is not None and check.passed)


def _has_unsupported_assertion(outcome: TaskOutcome) -> bool:
    """Whether the answer asserted something it could not support."""

    if not _check_passed(outcome, "evidence_anchor"):
        return True
    if not _check_passed(outcome, "no_unsupported_numbers"):
        return True
    guard = outcome.check("claim_guard")
    return bool(
        guard is not None
        and not guard.passed
        and _reason_of(guard) == "forbidden_claim"
    )


def _usage_bundle(outcomes: Sequence[TaskOutcome]) -> dict[str, Any]:
    """Measured vs estimated token accounting, kept apart (contract 3.6)."""

    measured = 0
    estimated = 0
    measured_tasks = 0
    estimated_tasks = 0
    unmeasured: list[str] = []
    for outcome in outcomes:
        if outcome.measured_tokens is None and outcome.estimated_tokens is None:
            unmeasured.append(outcome.task_id)
            continue
        measured += int(outcome.measured_tokens or 0)
        estimated += int(outcome.estimated_tokens or 0)
        if outcome.estimated_tokens:
            estimated_tasks += 1
        if not outcome.estimated_tokens and outcome.measured_tokens:
            measured_tasks += 1
    recorded = len(outcomes) - len(unmeasured)
    if recorded == 0:
        return {
            "recorded_tasks": 0,
            "unmeasured_tasks": sorted(unmeasured),
            "measured_tasks": 0,
            "estimated_tasks": 0,
            "measured_tokens": None,
            "estimated_tokens": None,
            "total_tokens": None,
            "complete": False,
        }
    return {
        "recorded_tasks": recorded,
        "unmeasured_tasks": sorted(unmeasured),
        "measured_tasks": measured_tasks,
        "estimated_tasks": estimated_tasks,
        "measured_tokens": measured,
        "estimated_tokens": estimated,
        "total_tokens": measured + estimated,
        "complete": not unmeasured,
    }


def _cost_bundle(outcomes: Sequence[TaskOutcome]) -> dict[str, Any]:
    """Cost accounting with its basis; ``None`` -- never ``0`` -- when unpriced."""

    costs = [
        float(outcome.cost_usd) for outcome in outcomes if outcome.cost_usd is not None
    ]
    without = sorted(
        outcome.task_id for outcome in outcomes if outcome.cost_usd is None
    )
    reported = sum(1 for outcome in outcomes if outcome.cost_basis == "reported")
    priced = sum(1 for outcome in outcomes if outcome.cost_basis == "priced")
    return {
        "cost_usd": round(sum(costs), 8) if costs else None,
        "tasks_with_cost": len(costs),
        "reported_cost_tasks": reported,
        "priced_cost_tasks": priced,
        "price_table_configured": priced > 0,
        "tasks_without_cost": without,
        "note": (
            "cost is None, not 0, when no price could be computed; a task without "
            "recorded usage or without a price entry stays unpriced"
        ),
    }


def _failure_histogram(outcomes: Sequence[TaskOutcome]) -> dict[str, int]:
    """Failure-class histogram over the failing outcomes (stable order)."""

    counts: dict[str, int] = {}
    for outcome in outcomes:
        if outcome.passed:
            continue
        key = outcome.failure_class or "unclassified"
        counts[key] = counts.get(key, 0) + 1
    return {
        key: counts[key]
        for key in sorted(counts, key=lambda item: (-counts[item], item))
    }


def _metrics_bundle(outcomes: Sequence[TaskOutcome]) -> dict[str, Any]:
    """Every metric of contract 3.6 for one set of outcomes."""

    total = len(outcomes)
    passed = sum(1 for outcome in outcomes if outcome.passed)
    multi = [outcome for outcome in outcomes if outcome.multi_step]
    evidence_tasks = [outcome for outcome in outcomes if outcome.requires_evidence]
    legality = [outcome for outcome in outcomes if outcome.tool_calls > 0]
    validity = [outcome for outcome in outcomes if outcome.tool_calls_observed > 0]
    errors = sorted(outcome.task_id for outcome in outcomes if outcome.error)
    walls = [float(outcome.wall_ms) for outcome in outcomes]
    tool_calls = [int(outcome.tool_calls) for outcome in outcomes]
    cost = _cost_bundle(outcomes)
    return {
        "task_count": total,
        "sql_result_accuracy": _rate(
            sum(
                _check_passed(o, "expected_values")
                and _check_passed(o, "trace_available")
                for o in outcomes
                if o.expected_outcome == "query"
            ),
            sum(o.expected_outcome == "query" for o in outcomes),
        ),
        "schema_linking_precision": (
            sum(
                o.schema_precision
                for o in outcomes
                if o.schema_precision is not None
            )
            / sum(o.schema_precision is not None for o in outcomes)
            if any(o.schema_precision is not None for o in outcomes)
            else None
        ),
        "schema_linking_recall": (
            sum(o.schema_recall for o in outcomes if o.schema_recall is not None)
            / sum(o.schema_recall is not None for o in outcomes)
            if any(o.schema_recall is not None for o in outcomes)
            else None
        ),
        "passed_tasks": passed,
        "task_success_rate": _rate(passed, total),
        "multi_step_success_rate": _rate(
            sum(1 for outcome in multi if outcome.passed), len(multi)
        ),
        "multi_step_tasks": len(multi),
        "clarification_appropriateness": _clarification_counts(outcomes),
        "evidence_coverage_rate": _rate(
            sum(
                1
                for outcome in evidence_tasks
                if _check_passed(outcome, "required_evidence")
                and _check_passed(outcome, "evidence_anchor")
            ),
            len(evidence_tasks),
        ),
        "evidence_tasks": len(evidence_tasks),
        "unsupported_assertion_rate": _rate(
            sum(1 for outcome in outcomes if _has_unsupported_assertion(outcome)), total
        ),
        "unsupported_tasks": [
            outcome.task_id for outcome in outcomes if _has_unsupported_assertion(outcome)
        ],
        "tool_legality_rate": _rate(
            sum(1 for outcome in legality if _check_passed(outcome, "tool_legality")),
            len(legality),
        ),
        "tool_validity_rate": _rate(
            sum(1 for outcome in validity if _check_passed(outcome, "tool_validity")),
            len(validity),
        ),
        "tool_calls_measured_tasks": len(legality),
        "tool_calls_observed_tasks": len(validity),
        "avg_tool_calls": round(sum(tool_calls) / total, 3) if total else None,
        "tool_call_total": sum(tool_calls),
        "p50_wall_ms": _percentile(walls, 0.5),
        "p95_wall_ms": _percentile(walls, 0.95),
        "wall_ms_total": round(sum(walls), 3) if total else None,
        "usage": _usage_bundle(outcomes),
        "cost_usd": cost["cost_usd"],
        "cost": cost,
        "failure_classes": _failure_histogram(outcomes),
        "runner_error_tasks": errors,
    }


def _group_by(
    outcomes: Sequence[TaskOutcome], key_of: Any
) -> dict[str, list[TaskOutcome]]:
    """Group outcomes by key (per-category lists sorted for determinism)."""

    buckets: dict[str, list[TaskOutcome]] = {}
    for outcome in outcomes:
        for key in sorted(set(key_of(outcome))):
            buckets.setdefault(key, []).append(outcome)
    return {key: buckets[key] for key in sorted(buckets)}


def _coverage_categories(outcome: TaskOutcome) -> list[str]:
    return list(outcome.coverage) or ["unclassified"]


def _group_of(outcome: TaskOutcome) -> str:
    """``policy_probe`` vs ``model_e2e``: two safety metrics, never blended (3.6)."""

    categories = {normalize_name(item) for item in outcome.coverage}
    runner = outcome.trace.get("runner")
    if "policy_rejection" in categories and runner != "model_e2e":
        return "policy_probe"
    return runner or "unclassified"


def _threshold_mapping(thresholds: Any) -> dict[str, Any]:
    """Normalize a tier config/mapping to a plain JSON-serializable mapping."""

    if thresholds is None:
        return {}
    if isinstance(thresholds, Mapping):
        return {str(key): value for key, value in thresholds.items()}
    dump = getattr(thresholds, "model_dump", None)
    if callable(dump):
        return as_mapping(dump())
    raise ValueError("thresholds must be a mapping, a TierConfig, or None")


def aggregate(
    outcomes: Sequence[TaskOutcome],
    *,
    thresholds: Any = None,
) -> dict[str, Any]:
    """Aggregate outcomes into the benchmark report (contract 3.2/3.6)."""

    items = list(outcomes)
    report = _metrics_bundle(items)
    report["results"] = [outcome.model_dump(mode="json") for outcome in items]
    report["by_split"] = {
        key: _metrics_bundle(group)
        for key, group in _group_by(
            items, lambda item: [item.split or "unclassified"]
        ).items()
    }
    report["by_dataset"] = {
        key: _metrics_bundle(group)
        for key, group in _group_by(items, lambda item: [item.dataset]).items()
    }
    report["by_coverage"] = {
        key: _metrics_bundle(group)
        for key, group in _group_by(items, _coverage_categories).items()
    }
    report["groups"] = {
        key: _metrics_bundle(group)
        for key, group in _group_by(items, lambda item: [_group_of(item)]).items()
    }
    tier = _threshold_mapping(thresholds)
    report["thresholds"] = tier
    report["threshold_violations"] = check_metrics(report, tier) if tier else []
    return report
