"""Diagnostic value assembly and evidence-anchored answer composition for AnalysisExecutor."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Sequence

from queryforge.domain.analysis.diagnostics import explain_change, leading_changes, reconcile_buckets
from queryforge.domain.semantic.periods import (
    baseline_day,
    label_date,
    period_label,
    require_complete_period,
)
from queryforge.domain.semantic.query_constraints import UnsupportedConstraint
from queryforge.domain.semantic.schemas import MetricTimeContract
from queryforge.orchestration.planner.executor_models import (
    DataAbsentError,
    UnsupportedAnalysisError,
    _ExecutionState,
    _calendar_position,
)
from queryforge.orchestration.planner.plan import PlanStep
from queryforge.orchestration.tools.specs import ToolContext, ToolDenied, ToolUnavailable


class _ExecutorDiagnosticsMixin:
    """Step-11 diagnostic value assembly and step-12 answer composition methods."""

    # Provided by AnalysisExecutor at runtime:
    analysis_request: Any
    registry: Any
    evidence_layer: bool
    _execute_tool: Any
    _tool_for: Any
    _error_for_observation: Any

    def _dispatch_computed(
        self,
        action: str,
        step: PlanStep,
        context: ToolContext,
        state: _ExecutionState,
    ) -> dict[str, Any]:
        """Assemble runtime values from governed results, then call the tool."""
        tool = self._tool_for(action)
        try:
            implemented = bool(self.registry.is_available(tool))
        except Exception:  # pragma: no cover - defensive
            implemented = False
        if not implemented:
            observation = self._execute_tool(
                tool, dict(step.inputs), context=context, step=step
            )
            if not observation.ok:
                raise self._error_for_observation(observation)
            return dict(observation.result or {})
        dataset = state.evidence_payload(step.inputs.get("dataset_kind") or "metric_value") or {}
        if (
            action in {"compare_periods", "calculate_contribution", "detect_anomaly"}
            and len(dataset.get("metrics", [])) > 1
        ):
            collections = {}
            for name in dataset["metrics"]:
                collections[name] = self._computed_payload(
                    action, step, context, state, {**dataset, "metric": name}
                )
            key = {
                "compare_periods": "comparisons",
                "calculate_contribution": "by_metric",
                "detect_anomaly": "by_metric",
            }[action]
            payload = {
                **collections[dataset["metrics"][0]],
                "metrics": dataset["metrics"],
                key: collections,
                "period_completeness": dataset.get("period_completeness", "unverified"),
            }
            if step.inputs.get("comparison_baseline"):
                payload["comparison_baseline"] = step.inputs["comparison_baseline"]
            return payload
        return self._computed_payload(action, step, context, state, dataset)

    def _computed_payload(
        self,
        action: str,
        step: PlanStep,
        context: ToolContext,
        state: _ExecutionState,
        dataset: dict[str, Any],
    ) -> dict[str, Any]:
        params = self._assemble_step11(action, step, state, dataset_override=dataset)
        reconciliation = params.pop("_reconciliation", None)
        observation = self._execute_tool(
            self._tool_for(action), params, context=context, step=step
        )
        if not observation.ok:
            raise self._error_for_observation(observation)
        payload = dict(observation.result or {})
        if action == "compare_periods" and step.inputs.get("comparison_baseline"):
            payload["comparison_baseline"] = step.inputs["comparison_baseline"]
            metadata = dataset.get("metric_contracts", {}).get(dataset.get("metric"), {})
            payload["period_completeness"] = (
                "complete"
                if (metadata.get("time") or {}).get("require_complete_periods")
                else "unverified"
            )
        if action == "calculate_contribution":
            if payload.get("undefined_reason") or not payload.get("residual_explained"):
                raise UnsupportedAnalysisError(
                    "unverified_reconciliation: contribution tool could not reconcile the total change"
                )
            if reconciliation:
                payload.update(
                    {key: value for key, value in reconciliation.items() if key != "buckets"}
                )
                payload["leaders"] = leading_changes(payload["contributions"])
                payload["source_evidence_ids"] = state.evidence_ids_for(
                    ["metric_value", "metric_totals", "period_comparison"]
                )
                payload["category_dimensions"] = [
                    bucket["dimensions"] for bucket in reconciliation["buckets"]
                ]
        payload.setdefault("method", payload.get("method"))
        payload.setdefault(
            "parameters",
            {
                "assembled": True,
                **{k: v for k, v in params.items() if k not in {"series", "buckets", "rows"}},
            },
        )
        return payload

    def _assemble_step11(
        self,
        action: str,
        step: PlanStep,
        state: _ExecutionState,
        *,
        dataset_override: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        knobs = dict(step.validation.get("knobs") or {})
        dataset = (
            dataset_override
            if dataset_override is not None
            else (state.evidence_payload("metric_value") or {})
        )
        resolution = state.evidence_payload("metric_resolution") or {}
        metric_kind = self._metric_kind(resolution)
        if action == "compare_periods":
            self._require_single_series_dimension(action, dataset)
            query_limit = (dataset.get("query_spec") or {}).get("limit")
            if step.inputs.get("comparison_baseline") and (
                dataset.get("truncated")
                or (query_limit and len(dataset.get("rows") or []) >= query_limit)
            ):
                raise UnsupportedAnalysisError(
                    "unsupported_baseline: bounded series cannot prove the latest period"
                )
            series = self._series(dataset)
            if len(series) < 2:
                raise DataAbsentError(
                    "data_absent: period comparison needs at least two ordered points"
                )
            self._require_ordered_time_series(
                action, [str(point["period"]) for point in series]
            )
            current, baseline = self._comparison_pair(
                series,
                step.inputs.get("comparison_baseline"),
                step.inputs.get("time_grain") or dataset.get("time_grain"),
                dataset=dataset,
            )
            return {
                "current": current["value"],
                "baseline": baseline["value"],
                "label": f"{baseline['period']} -> {current['period']}",
                "unit": (
                    dataset.get("metric_contracts", {}).get(dataset.get("metric"), {}) or {}
                ).get("unit"),
                "method": str(knobs.get("method") or "absolute_relative"),
            }
        if action == "drill_down":
            analysis = resolution.get("analysis") or {}
            if analysis.get("additivity_proof") == "unique_row_identity":
                checks = (state.evidence_payload("data_quality") or {}).get("checks", [])
                if not any(
                    c.get("check") == "grain_unique"
                    and c.get("status") == "ok"
                    and c.get("table") == resolution.get("table")
                    for c in checks
                ):
                    raise UnsupportedAnalysisError(
                        "unverified_additivity: row identity uniqueness was not proven"
                    )
            if analysis.get("additivity") == "non_additive" or any(
                dimension in analysis.get("non_additive_dimensions", [])
                for dimension in dataset.get("dimensions", [])
            ):
                raise UnsupportedAnalysisError(
                    "unsupported_additivity: bucket totals cannot be summed for this metric"
                )
            buckets = self._buckets(dataset)
            if not buckets:
                raise DataAbsentError("data_absent: no categorical buckets to drill into")
            params: dict[str, Any] = {
                "buckets": buckets,
                "total": sum(bucket["value"] for bucket in buckets),
                "max_categories": int(knobs.get("max_categories") or 10),
            }
            if knobs.get("min_sample") is not None:
                params["min_sample"] = knobs["min_sample"]
            if knobs.get("dimension"):
                params["dimension"] = knobs["dimension"]
            return params
        if action == "calculate_contribution":
            metadata = dataset.get("metric_contracts", {}).get(dataset.get("metric"), {})
            if metadata.get("additivity") != "additive":
                raise UnsupportedAnalysisError(
                    "unsupported_additivity: this metric cannot be decomposed by summing buckets"
                )
            if metadata.get("additivity_proof") == "unique_row_identity":
                spec = dataset.get("query_spec") or {}
                checks = list((state.evidence_payload("data_quality") or {}).get("checks", []))
                checks.extend(
                    c for audit in spec.get("grain_checks", []) for c in audit.get("checks", [])
                )
                sources = [table for table, _ in spec.get("source_grains", [])]
                if not sources or not all(
                    any(
                        c.get("check") == "grain_unique"
                        and c.get("status") == "ok"
                        and c.get("table") == table
                        for c in checks
                    )
                    for table in sources
                ):
                    raise UnsupportedAnalysisError(
                        "unverified_additivity: row identity uniqueness was not proven"
                    )
            totals = state.evidence_payload("metric_totals") or {}
            comparison = state.evidence_payload("period_comparison") or {}
            comparison = comparison.get("comparisons", {}).get(dataset.get("metric"), comparison)
            periods = str(comparison.get("label") or "").split(" -> ")
            if len(periods) != 2:
                raise UnsupportedAnalysisError(
                    "unverified_reconciliation: an independently compared pair is required"
                )
            try:
                contribution = reconcile_buckets(
                    dataset, totals, dataset["metric"], periods[1], periods[0]
                )
            except ValueError as exc:
                raise UnsupportedAnalysisError(str(exc)) from exc
            return {
                "buckets": [
                    {k: v for k, v in bucket.items() if k != "dimensions"}
                    for bucket in contribution["buckets"]
                ],
                "metric_kind": "additive",
                "expected_total_delta": contribution.get("expected_total_delta"),
                "additive": True,
                "_reconciliation": contribution,
                "unit": metadata.get("unit"),
            }
        if action == "detect_anomaly":
            self._require_single_series_dimension(action, dataset)
            query_limit = (dataset.get("query_spec") or {}).get("limit")
            if dataset.get("truncated") or (
                query_limit and len(dataset.get("rows") or []) >= query_limit
            ):
                raise UnsupportedAnalysisError("unverified_anomaly: bounded series")
            series = self._series(dataset)
            if self.analysis_request and self.analysis_request.diagnosis:
                # Only contiguous matched monthly observations form the scan.
                # A year-over-year baseline is not a seventh adjacent month.
                values = {p["period"]: p for p in series}
                periods = [self.analysis_request.time_range[:7]]
                for start, _ in self.analysis_request.diagnosis.history_ranges:
                    if start[:7] not in values:
                        break
                    periods.append(start[:7])
                series = [values[p] for p in reversed(periods) if p in values]
            if not series:
                raise DataAbsentError("data_absent: no ordered series to analyse")
            self._require_ordered_time_series(
                action, [str(point["period"]) for point in series]
            )
            return {
                "series": series,
                "method": str(knobs.get("method") or "baseline_deviation"),
                "min_points": int(knobs.get("min_points") or 4),
                "seasonality": str(knobs.get("seasonality") or "none"),
                "missing": str(knobs.get("missing") or "skip"),
                "threshold": float(knobs.get("threshold") or 2.0),
                "unit": dataset.get("metric_contracts", {})
                .get(dataset.get("metric"), {})
                .get("unit"),
            }
        if action == "render_chart":
            rows = list(dataset.get("rows") or [])
            columns = [str(column) for column in (dataset.get("columns") or [])]
            audit = {
                name + suffix
                for name in dataset.get("metrics", [])
                for suffix in ("__numerator", "__denominator")
            }
            indexes = [i for i, column in enumerate(columns) if column not in audit]
            rows = [[row[i] for i in indexes] for row in rows]
            columns = [columns[i] for i in indexes]
            if not rows or not columns:
                raise DataAbsentError("data_absent: no result rows to chart")
            return {
                "rows": rows,
                "columns": columns,
                "metric_kind": metric_kind,
                "grain": knobs.get("time_grain"),
            }
        raise ToolUnavailable(
            f"plan action {action!r} has no value assembly", tool=action
        )

    @staticmethod
    def _comparison_pair(
        series: list[dict[str, Any]],
        baseline: str | None,
        grain: str | None,
        dataset: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not baseline:
            return series[-1], series[-2]
        current = series[-1]
        label = str(current["period"])
        metadata = ((dataset or {}).get("metric_contracts") or {}).get(
            (dataset or {}).get("metric"), {}
        )
        temporal = (
            MetricTimeContract.model_validate(metadata["time"])
            if metadata.get("time")
            else None
        )
        if grain:
            try:
                requested = ((dataset or {}).get("query_spec") or {}).get(
                    "requested_ranges", []
                )
                if requested:
                    expected_current = period_label(
                        date.fromisoformat(max(span[1] for span in requested)),
                        grain,
                        temporal,
                    )
                    if label != expected_current:
                        raise DataAbsentError(
                            f"data_absent: requested current period {expected_current} is missing"
                        )
                require_complete_period(label, grain, temporal, requested)
                expected = period_label(
                    baseline_day(label_date(label), baseline, grain), grain, temporal
                )
                match = next(
                    (point for point in series if str(point["period"]) == expected), None
                )
                if match is None:
                    raise DataAbsentError(
                        f"data_absent: requested baseline {baseline!r} ({expected}) is missing"
                    )
                require_complete_period(expected, grain, temporal)
                return current, match
            except UnsupportedConstraint as exc:
                raise UnsupportedAnalysisError(str(exc)) from exc
        if not grain:
            grain = (
                "daily"
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", label)
                else "monthly"
                if re.fullmatch(r"\d{4}-\d{2}", label)
                else "quarterly"
                if re.fullmatch(r"\d{4}-Q[1-4]", label)
                else "yearly"
                if re.fullmatch(r"\d{4}", label)
                else None
            )
        position = _calendar_position(label)
        if grain is None or position is None or position[0] == 0:
            raise UnsupportedAnalysisError(
                "unsupported_baseline: dated calendar periods are required"
            )
        year, month = position
        expected = None
        if baseline in {"same_period_last_year", "previous_year"}:
            expected = str(year - 1) + label[4:]
        elif baseline in {"previous_period", "previous_month", "previous_quarter"}:
            if baseline == "previous_month" and grain != "monthly":
                raise UnsupportedAnalysisError(
                    "unsupported_baseline: previous_month requires monthly grain"
                )
            if baseline == "previous_quarter" and grain != "quarterly":
                raise UnsupportedAnalysisError(
                    "unsupported_baseline: previous_quarter requires quarterly grain"
                )
            if grain == "daily":
                expected = (date.fromisoformat(label) - timedelta(days=1)).isoformat()
            elif grain in {"monthly", "quarterly"}:
                previous = year * 12 + month - 1 - (3 if grain == "quarterly" else 1)
                previous_year, previous_month = divmod(previous, 12)
                expected = (
                    f"{previous_year:04d}-Q{previous_month // 3 + 1}"
                    if grain == "quarterly"
                    else f"{previous_year:04d}-{previous_month + 1:02d}"
                )
            elif grain == "yearly":
                expected = str(year - 1)
        else:
            raise UnsupportedAnalysisError(f"unsupported_baseline: {baseline!r}")
        match = next((point for point in series if str(point["period"]) == expected), None)
        if match is None:
            raise DataAbsentError(
                f"data_absent: requested baseline {baseline!r} ({expected}) is missing"
            )
        return current, match

    @staticmethod
    def _metric_kind(resolution: dict[str, Any]) -> str:
        aggregation = str(resolution.get("aggregation") or "sum").casefold()
        if aggregation in {"ratio", "average", "avg"}:
            return "ratio"
        if aggregation in {"count_distinct", "distinct"}:
            return "distinct"
        if (resolution.get("analysis") or {}).get("additivity") == "non_additive":
            return "distinct"
        return "additive"

    @classmethod
    def _require_single_series_dimension(
        cls, action: str, dataset: dict[str, Any]
    ) -> None:
        dimensions = [
            str(item) for item in (dataset.get("dimensions") or []) if str(item).strip()
        ]
        if len(dimensions) > 1:
            raise UnsupportedAnalysisError(
                f"unsupported_grain: {action} needs a single ordered dimension, "
                f"but the metric result is grouped by {dimensions}"
            )

    @classmethod
    def _require_ordered_time_series(
        cls, action: str, labels: Sequence[str]
    ) -> None:
        if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(label)) for label in labels):
            try:
                positions = [
                    date.fromisoformat(str(label)).toordinal() for label in labels
                ]
            except ValueError as exc:
                raise UnsupportedAnalysisError(
                    "unsupported_grain: invalid calendar date"
                ) from exc
            if all(current > previous for previous, current in zip(positions, positions[1:])):
                return
            raise UnsupportedAnalysisError(
                "unsupported_grain: daily series is not in time order"
            )
        positions = [_calendar_position(label) for label in labels]
        if any(position is None for position in positions):
            unlabelled = [
                str(label)
                for label, position in zip(labels, positions)
                if position is None
            ]
            raise UnsupportedAnalysisError(
                f"unsupported_grain: {action} needs a single ordered time "
                "dimension, but the series labels are not calendar periods: "
                f"{unlabelled[:4]}"
            )
        for previous, current in zip(positions, positions[1:]):
            if previous is None or current is None:  # pragma: no cover
                continue
            if current > previous:
                continue
            wrapped_month = (
                previous[0] == 0
                and current[0] == 0
                and current[1] == previous[1] % 12 + 1
            )
            if wrapped_month:
                continue
            raise UnsupportedAnalysisError(
                f"unsupported_grain: {action} needs a single ordered time "
                f"dimension, but the series is not in time order "
                f"({labels[0]!r} ... {labels[-1]!r})"
            )

    @classmethod
    def _series(cls, dataset: dict[str, Any]) -> list[dict[str, Any]]:
        """Ordered (period, value) points from a governed metric result."""
        columns = [str(column) for column in (dataset.get("columns") or [])]
        rows = list(dataset.get("rows") or [])
        if len(columns) < 2:
            return []
        value_index = (
            columns.index(dataset["metric"])
            if dataset.get("metric") in columns
            else cls._numeric_index(columns, rows)
        )
        if value_index is None:
            return []
        label_index = next(
            (index for index in range(len(columns)) if index != value_index), 0
        )
        series: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) <= value_index:
                continue
            value = row[value_index]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            series.append({"period": str(row[label_index]), "value": value})
        return series

    @classmethod
    def _buckets(cls, dataset: dict[str, Any]) -> list[dict[str, Any]]:
        series = cls._series(dataset)
        return [
            {"category": point["period"], "value": point["value"]}
            for point in series
            if point["value"] is not None
        ]

    @classmethod
    def _contribution_buckets(
        cls, dataset: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Per-category current/baseline pairs when the result carries both."""
        columns = [str(column) for column in (dataset.get("columns") or [])]
        rows = list(dataset.get("rows") or [])
        if len(columns) < 3 or not rows:
            return None
        numeric = [
            index
            for index in range(len(columns))
            if all(
                isinstance(row[index], (int, float)) and not isinstance(row[index], bool)
                for row in rows
                if isinstance(row, (list, tuple)) and len(row) > index
            )
        ]
        if len(numeric) < 2:
            return None
        baseline_index, current_index = numeric[0], numeric[1]
        label_index = next(
            index for index in range(len(columns)) if index not in numeric
        )
        buckets = [
            {
                "category": str(row[label_index]),
                "current": row[current_index],
                "baseline": row[baseline_index],
            }
            for row in rows
            if isinstance(row, (list, tuple)) and len(row) > max(numeric)
        ]
        if not buckets:
            return None
        return {
            "buckets": buckets,
            "expected_total_delta": sum(
                bucket["current"] - bucket["baseline"] for bucket in buckets
            ),
        }

    @staticmethod
    def _numeric_index(
        columns: list[str], rows: list[list[Any]]
    ) -> int | None:
        for index in range(len(columns)):
            values = [
                row[index]
                for row in rows
                if isinstance(row, (list, tuple)) and len(row) > index
            ]
            if values and all(
                isinstance(value, (int, float)) and not isinstance(value, bool)
                for value in values
            ):
                return index
        return None

    # ----------------------------------------------------- answer composition

    def _compose_answer(self, step: PlanStep, state: _ExecutionState) -> dict[str, Any]:
        required = list(state.plan.expected_evidence())
        for extra in (
            step.inputs.get("require_evidence")
            or step.validation.get("require_evidence")
            or []
        ):
            if str(extra) not in required:
                required.append(str(extra))
        missing = [kind for kind in required if kind not in state.evidence_by_kind]
        if missing:
            raise ValueError("missing_evidence: " + ", ".join(sorted(missing)))
        for kind in (
            step.inputs.get("require_outputs")
            or step.validation.get("require_outputs")
            or []
        ):
            if not state.evidence_payload(str(kind)):
                raise ValueError(f"missing_output: {kind}")
        metric_payload = state.evidence_payload("metric_value")
        obligations = step.inputs.get("require_request") or {}
        if obligations:
            actual = metric_payload or {}
            problems = []
            if not set(obligations.get("metric_ids") or []).issubset(
                actual.get("metrics") or [actual.get("metric")]
            ):
                problems.append("metrics")
            if not set(obligations.get("filters") or []).issubset(
                actual.get("filters") or []
            ):
                problems.append("filters")
            if obligations.get("dimensions") and (
                obligations["dimensions"] != actual.get("dimensions")
            ):
                problems.append("dimensions")
            spec = actual.get("query_spec") or {}
            if obligations.get("order_by") and (
                spec.get("order_by_key") != obligations["order_by"]
                or spec.get("order_direction") != obligations["order_direction"]
            ):
                problems.append("order_by")
            if not obligations.get("top_n") and (actual.get("truncated") or (
                spec.get("limit") and len(actual.get("rows") or []) >= spec["limit"]
            )):
                problems.append("truncated")
            if obligations.get("top_n") and (
                spec.get("limit") != obligations["top_n"] or actual.get("truncated")
                or len(actual.get("rows") or []) > obligations["top_n"]
            ):
                problems.append("top_n")
            baseline = obligations.get("comparison_baseline")
            if (
                baseline
                and (state.evidence_payload("period_comparison") or {}).get(
                    "comparison_baseline"
                )
                != baseline
            ):
                problems.append("comparison_baseline")
            if obligations.get("time_grain") and actual.get("time_grain") != obligations[
                "time_grain"
            ]:
                problems.append("time_grain")
            if obligations.get("time_range") and not actual.get("time_filter"):
                problems.append("time_range")
            if obligations.get("diagnosis"):
                contribution = state.evidence_payload("contribution") or {}
                delivered = set(
                    contribution.get("by_metric")
                    or ([actual.get("metric")] if contribution else [])
                )
                if not set(obligations.get("metric_ids") or []).issubset(
                    delivered
                ) or not state.evidence_payload("metric_totals"):
                    problems.append("diagnosis")
            if problems:
                raise ToolDenied(
                    "request_incomplete: " + ", ".join(problems), tool="compose_answer"
                )
        resolution = state.evidence_payload("metric_resolution") or {}
        quality = state.evidence_payload("data_quality") or {}
        findings: list[dict[str, Any]] = []
        if metric_payload:
            findings.append(
                {
                    "kind": "metric",
                    "metric": metric_payload.get("metric"),
                    "value": metric_payload.get("value"),
                    "rows": metric_payload.get("rows"),
                    "dimensions": metric_payload.get("dimensions"),
                    "degraded": bool(metric_payload.get("degraded")),
                }
            )
        if quality:
            findings.append({"kind": "data_quality", "status": quality.get("status")})
        if resolution:
            findings.append(
                {
                    "kind": "semantic",
                    "metric": resolution.get("metric"),
                    "aggregation": resolution.get("aggregation"),
                    "semantic_version": resolution.get("semantic_version"),
                }
            )
        answer = {
            "question": state.plan.question,
            "findings": findings,
            "metric": metric_payload.get("metric") if metric_payload else None,
            "metrics": (
                metric_payload.get("metrics", [metric_payload.get("metric")])
                if metric_payload
                else []
            ),
            "values": metric_payload.get("values", {}) if metric_payload else {},
            "columns": metric_payload.get("columns", []) if metric_payload else [],
            "metric_contracts": (
                metric_payload.get("metric_contracts", {}) if metric_payload else {}
            ),
            "ratio_components": (
                metric_payload.get("ratio_components", {}) if metric_payload else {}
            ),
            "period_completeness": (
                metric_payload.get("period_completeness", "unverified")
                if metric_payload
                else "unverified"
            ),
            "value": metric_payload.get("value") if metric_payload else None,
            "rows": metric_payload.get("rows") if metric_payload else None,
            "comparisons": (state.evidence_payload("period_comparison") or {}).get(
                "comparisons", {}
            ),
            "evidence_ids": state.evidence_ids_for(required),
            "limitations": self._limitations(metric_payload, quality),
            "degraded": bool(metric_payload and metric_payload.get("degraded")),
        }
        if obligations.get("label_only"):
            width = len(obligations["dimensions"])
            answer["columns"] = answer["columns"][:width]
            answer["rows"] = [row[:width] for row in answer["rows"]]
        for kind in ("period_comparison", "contribution", "anomaly"):
            computed = state.evidence_payload(kind) or {}
            parts = list(computed.get("by_metric", {}).values()) or [computed]
            for part in parts:
                answer["limitations"].extend(part.get("limitations") or [])
                if part.get("undefined_reason"):
                    answer["limitations"].append(f"{kind}: {part['undefined_reason']}")
        answer["limitations"] = list(dict.fromkeys(answer["limitations"]))
        contribution = state.evidence_payload("contribution")
        if contribution:
            answer["diagnosis"] = {
                "interpretation": "arithmetic_decomposition_not_causal_attribution",
                "comparison": state.evidence_payload("period_comparison"),
                "contributions": contribution.get("by_metric")
                or {answer["metric"]: contribution},
                "anomalies": (state.evidence_payload("anomaly") or {}).get("by_metric")
                or {answer["metric"]: state.evidence_payload("anomaly")},
                "quality": {
                    "status": quality.get("status"),
                    "counts": quality.get("counts"),
                    "time_checks": (
                        (metric_payload.get("query_spec") or {}).get("time_checks", [])
                        if metric_payload
                        else []
                    ),
                    "grain_checks": (
                        (metric_payload.get("query_spec") or {}).get("grain_checks", [])
                        if metric_payload
                        else []
                    ),
                },
                "period_completeness": answer["period_completeness"],
                "evidence_ids": state.evidence_ids_for(
                    [
                        "metric_value",
                        "metric_totals",
                        "data_quality",
                        "period_comparison",
                        "contribution",
                        "anomaly",
                    ]
                ),
            }
        autonomous = self.analysis_request and self.analysis_request.diagnosis
        if autonomous:
            if not contribution or not self.evidence_layer:
                raise ToolDenied("request_incomplete: diagnostic evidence", tool="compose_answer")
            diagnosis = answer["diagnosis"]
            diagnosis.update(explain_change(self.analysis_request, diagnosis, state.evidence_ids_for))
            diagnosis["evidence_ids"] = state.evidence_ids_for([
                "metric_resolution", "data_quality", "metric_value", "metric_totals",
                "period_comparison", "contribution", "anomaly",
            ])
        payload: dict[str, Any] = {"answer": answer, "required_evidence": required}
        evidence_layer = (
            self._final_answer(step, state, answer, required)
            if self.evidence_layer
            else None
        )
        if autonomous and (not evidence_layer or evidence_layer.get("validation_problems")
                           or (evidence_layer.get("final_answer") or {}).get("status") != "success"):
            raise ToolDenied("unverified_diagnosis: answer validation failed", tool="compose_answer")
        if evidence_layer is not None:
            payload.update(evidence_layer)
        state.answer = answer
        return payload

    def _final_answer(
        self,
        step: PlanStep,
        state: _ExecutionState,
        answer: dict[str, Any],
        required: list[str],
    ) -> dict[str, Any] | None:
        """Build the step-12 evidence-anchored answer alongside the legacy one."""
        try:
            from queryforge.domain.analysis.evidence import (
                AnswerComposer,
                Evidence,
                EvidenceStore,
                Finding,
                apply_validation,
                validate_answer,
            )
        except Exception:  # pragma: no cover
            return None

        store = EvidenceStore()
        for entry in state.evidence:
            evidence_id = str(entry.get("evidence_id"))
            if not evidence_id:
                continue
            try:
                store.add(
                    Evidence(
                        id=evidence_id,
                        kind=str(entry.get("kind") or "unknown"),
                        source=str(entry.get("step_id") or entry.get("producer") or "plan"),
                        method=(
                            (entry.get("payload") or {}).get("method")
                            if isinstance(entry.get("payload"), dict)
                            else None
                        ),
                        validation=(
                            {"status": (entry.get("payload") or {}).get("status")}
                            if isinstance(entry.get("payload"), dict)
                            and (entry.get("payload") or {}).get("status")
                            else None
                        ),
                        completeness=self._evidence_completeness(entry),
                        payload=entry.get("payload") or {},
                    )
                )
            except Exception:
                continue

        findings: list[Finding] = []
        metric_payload = state.evidence_payload("metric_value") or {}
        metric_ids = state.evidence_ids_for(["metric_value"])
        if metric_payload and metric_ids:
            findings.append(
                Finding(
                    kind="metric",
                    statement=(
                        f"{', '.join(metric_payload.get('metrics') or [metric_payload.get('metric')])} over "
                        f"{', '.join(metric_payload.get('dimensions') or []) or 'the full set'}"
                    ),
                    numbers=(
                        {name: None for name in metric_payload.get("values", {})}
                        if len(metric_payload.get("metrics", [])) > 1
                        else {}
                    ),
                    dimensions=[str(item) for item in metric_payload.get("dimensions") or []],
                    evidence_ids=metric_ids,
                    degraded=bool(metric_payload.get("degraded")),
                )
            )
        quality_payload = state.evidence_payload("data_quality") or {}
        quality_ids = state.evidence_ids_for(["data_quality"])
        if quality_payload and quality_ids:
            findings.append(
                Finding(
                    kind="data_quality",
                    statement=f"data quality checks: {quality_payload.get('status', 'unknown')}",
                    numbers={},
                    evidence_ids=quality_ids,
                    review_required=str(quality_payload.get("status")) == "warning",
                )
            )
        step11_findings = (
            (
                "period_comparison",
                "period_comparison",
                "period-over-period comparison",
                {"delta": None, "relative_change": None},
            ),
            ("drill_down", "drill_down", "dimension drill-down", {}),
            (
                "contribution",
                "contribution",
                "contribution breakdown",
                {"total_delta": None, "residual": None},
            ),
            ("anomaly", "anomaly", "anomaly detection", {}),
        )
        for kind, evidence_kind, label, numbers in step11_findings:
            evidence_ids = state.evidence_ids_for([evidence_kind])
            payload = state.evidence_payload(evidence_kind)
            if not payload or not evidence_ids:
                continue
            if evidence_kind == "period_comparison" and payload.get("comparisons"):
                numbers = {
                    f"comparisons.{name}.{key}": None
                    for name, comparison in payload["comparisons"].items()
                    for key in ("current", "baseline", "delta", "relative_change")
                    if isinstance(comparison.get(key), (int, float))
                }
            if evidence_kind == "contribution" and payload.get("by_metric"):
                numbers = {
                    f"by_metric.{name}.{key}": None
                    for name, _part in payload["by_metric"].items()
                    for key in (
                        "total_delta",
                        "residual",
                        "independent_current",
                        "independent_baseline",
                    )
                }
            findings.append(
                Finding(
                    kind=kind,
                    statement=label,
                    numbers=dict(numbers),
                    evidence_ids=evidence_ids,
                    degraded=bool(payload.get("degraded")),
                )
            )

        if self.analysis_request and self.analysis_request.diagnosis:
            findings = [Finding.model_validate(f) for f in answer["diagnosis"]["findings"]]

        charts: list[dict[str, Any]] = []
        chart_ids = state.evidence_ids_for(["chart"])
        chart_payload = state.evidence_payload("chart")
        if chart_payload and chart_ids:
            charts.append(
                {
                    "chart_type": chart_payload.get("chart_type"),
                    "spec": chart_payload.get("spec"),
                    "reason": chart_payload.get("reason"),
                    "evidence_ids": chart_ids,
                }
            )

        gaps = [kind for kind in required if kind not in state.evidence_by_kind]
        status = "success"
        if answer.get("degraded") or state.missing_evidence:
            status = "partial"
        if state.blocked_reason:
            status = "blocked"
        try:
            composer = AnswerComposer(store)
            final_answer = composer.compose(
                state.plan.question,
                findings,
                status=status,
                charts=charts,
                assumptions=self.analysis_request.assumptions if self.analysis_request else [],
                limitations=list(answer.get("limitations") or []),
                gaps=gaps,
                degraded=bool(answer.get("degraded")),
            )
            problems = validate_answer(final_answer, store)
            if problems:
                final_answer = apply_validation(final_answer, problems)
        except Exception as exc:
            return {"final_answer_error": str(exc)}
        return {
            "final_answer": final_answer.model_dump(mode="json"),
            "evidence": store.to_list(),
            "validation_problems": validate_answer(final_answer, store),
        }

    @staticmethod
    def _evidence_completeness(entry: dict[str, Any]) -> str | None:
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            return None
        if payload.get("truncated"):
            return "truncated"
        if payload.get("degraded"):
            return "degraded"
        return "complete"

    @staticmethod
    def _limitations(
        metric_payload: dict[str, Any] | None, quality: dict[str, Any] | None
    ) -> list[str]:
        limitations: list[str] = []
        if metric_payload is None:
            limitations.append("no metric evidence was produced")
        elif metric_payload.get("degraded"):
            limitations.append(
                "metric evidence is degraded: "
                + str(metric_payload.get("degraded_reason") or "bounded preview")
            )
        if (
            metric_payload
            and metric_payload.get("time_grain")
            and metric_payload.get("period_completeness") != "complete"
        ):
            limitations.append(
                "period completeness is unverified: no enforced ingestion coverage contract"
            )
        if quality:
            counts = quality.get("counts") or {}
            if counts.get("warning"):
                limitations.append("data quality reported warnings")
            if counts.get("unknown"):
                limitations.append("some data quality checks could not run (unknown)")
        elif metric_payload is not None:
            limitations.append("no data quality evidence was collected")
        return limitations


__all__ = ["_ExecutorDiagnosticsMixin"]
