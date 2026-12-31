"""Reconcile category changes with independently queried period totals."""
from __future__ import annotations

import json
import math
from typing import Any

from .analysis_tools import numbers_close


def reconcile_buckets(dataset: dict[str, Any], totals: dict[str, Any], metric: str,
                      current_period: str, baseline_period: str) -> dict[str, Any]:
    """Prove both period populations before decomposing their difference.

    Empty category buckets are zero only with enforced ingestion coverage and
    complete, unbounded query results. Independently queried totals also catch
    rows lost at dimension joins, even when those losses cancel in the delta.
    """
    if any(source.get("truncated") or (
        (source.get("query_spec") or {}).get("limit")
        and len(source.get("rows", [])) >= source["query_spec"]["limit"]
    ) for source in (dataset, totals)):
        raise ValueError("unverified_reconciliation: bounded results cannot prove all categories")
    metadata = dataset.get("metric_contracts", {}).get(metric, {})
    if metadata.get("additivity") != "additive" or any(
        ref in metadata.get("non_additive_dimensions", []) for ref in dataset.get("dimensions", [])
    ):
        raise ValueError("unsupported_additivity: category deltas require an additive metric")
    if (dataset.get("filters") != totals.get("filters")
            or metadata != totals.get("metric_contracts", {}).get(metric)
            or dataset.get("time_grain") != totals.get("time_grain")
            or dataset.get("time_filter") != totals.get("time_filter")):
        raise ValueError("unverified_reconciliation: totals and buckets have different populations")
    dimensions = dataset.get("dimensions", [])
    if len(dimensions) < 2 or totals.get("dimensions") != dimensions[:1]:
        raise ValueError("unsupported_grain: need one time dimension followed by category dimensions")
    def measure(row, columns):
        value = row[columns.index(metric)]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("unverified_measure: category values must be finite numbers")
        return value
    total_values = {}
    for row in totals.get("rows", []):
        period = str(row[0])
        if period in total_values:
            raise ValueError("unverified_reconciliation: duplicate total period")
        total_values[period] = measure(row, totals["columns"])
    if current_period not in total_values or baseline_period not in total_values:
        raise ValueError("data_absent: independent current or baseline total is missing")
    by_category = {}
    for row in dataset.get("rows", []):
        period = str(row[0])
        if period not in {current_period, baseline_period}:
            continue
        key_values = list(row[1:len(dimensions)])
        key = json.dumps(key_values, ensure_ascii=False, separators=(",", ":"))
        group = by_category.setdefault(key, {"dimensions": dict(zip(dimensions[1:], key_values)), "periods": {}})
        if period in group["periods"]:
            raise ValueError("unverified_reconciliation: duplicate category-period key")
        group["periods"][period] = measure(row, dataset["columns"])
    if not by_category:
        raise ValueError("data_absent: no category values for the requested periods")
    complete = dataset.get("period_completeness") == totals.get("period_completeness") == "complete"
    buckets, empty_buckets = [], []
    for key, group in sorted(by_category.items()):
        for period in (current_period, baseline_period):
            if period not in group["periods"]:
                if not complete:
                    raise ValueError("unverified_empty_bucket: missing category period without complete coverage")
                group["periods"][period] = 0
                empty_buckets.append({"category": key, "period": period, "reason": "empty_bucket_in_complete_population"})
        buckets.append({"category": key, "current": group["periods"][current_period],
                        "baseline": group["periods"][baseline_period], "dimensions": group["dimensions"]})
    current = math.fsum(bucket["current"] for bucket in buckets)
    baseline = math.fsum(bucket["baseline"] for bucket in buckets)
    if not (numbers_close(current, total_values[current_period]) and numbers_close(baseline, total_values[baseline_period])):
        raise ValueError("unverified_reconciliation: category sums disagree with independent period totals")
    return {"buckets": buckets, "current_period": current_period, "baseline_period": baseline_period,
            "independent_current": total_values[current_period], "independent_baseline": total_values[baseline_period],
            "bucket_current_total": current, "bucket_baseline_total": baseline,
            "residual_current": current - total_values[current_period],
            "residual_baseline": baseline - total_values[baseline_period],
            "expected_total_delta": total_values[current_period] - total_values[baseline_period],
            "empty_buckets": empty_buckets}


def leading_changes(items):
    """Keep the largest movements in both directions, including zero-net cases."""
    leaders = {}
    for item in items:
        side = item["direction"]
        if side != "flat" and (side not in leaders or abs(item["delta"]) > abs(leaders[side]["delta"])):
            leaders[side] = item
    return leaders


def explain_change(request, diagnosis, ids_for):
    """Derive auditable findings from the compared pair and reconciled groups."""
    metric = request.metric_ids[0]
    change = request.diagnosis
    pair = diagnosis["comparison"]
    parts = diagnosis["contributions"][metric]
    scan = diagnosis["anomalies"][metric]
    if not scan or not pair or not parts.get("residual_explained"):
        raise ValueError("Incomplete diagnostic evidence")
    expected = change.baseline_range[0][:7] + " -> " + request.time_range[:7]
    if (pair.get("label") != expected
            or not numbers_close(pair["current"], parts["independent_current"])
            or not numbers_close(pair["baseline"], parts["independent_baseline"])
            or not numbers_close(pair["delta"], parts["total_delta"])):
        raise ValueError("Comparison disagrees with independent totals")
    delta = pair["delta"]
    direction = "decrease" if delta < 0 else "increase" if delta > 0 else "flat"
    confirmed = None if change.expected_direction == "unknown" else change.expected_direction == direction
    findings, next_steps = [], []

    def add(kind, statement, fields, sources):
        ids = ids_for(sources)
        if not ids:
            raise ValueError("Missing diagnostic evidence")
        findings.append(dict(kind=kind, statement=statement, numbers=fields, evidence_ids=ids))

    prefix = "基于已观测数据，" if diagnosis["period_completeness"] != "complete" else ""
    label = {"increase": "上升", "decrease": "下降", "flat": "持平"}[direction]
    definition = request.metric_definitions[metric]
    filters = [*definition["default_filters"], *(f["expression"] for f in request.filters)]
    scope = "，筛选 " + "、".join(filters) if filters else ""
    sentence = (
        f"{prefix}{metric} 按 {definition['expression']} 计算{scope}。"
        f"本期 {request.time_range.replace('..', ' 至 ')} 为 {pair['current']:,.2f}，"
        f"基期 {' 至 '.join(change.baseline_range)} 为 {pair['baseline']:,.2f}，"
        f"实际{label}"
    )
    if delta:
        sentence += f" {abs(delta):,.2f}"
    numbers = {key: pair[key] for key in ("current", "baseline", "delta")}
    if pair["percent_change"] is not None:
        numbers["percent_change"] = pair["percent_change"]
        sentence += f"（{pair['percent_change']:+.2f}%）"
    else:
        sentence += "，基期为零，变化率无定义"
    if confirmed is False:
        sentence += "，与提问中的变化方向不符"
    add("comparison", sentence + "。", numbers, ["metric_resolution", "period_comparison", "metric_totals"])

    dimension = "、".join(request.dimensions[1:])
    for side in (["increase", "decrease"] if delta > 0 else ["decrease", "increase"]):
        item = parts["leaders"].get(side)
        if not item:
            continue
        key = "、".join("未标注" if v is None else str(v) for v in json.loads(item["category"]))
        action = "减少" if side == "decrease" else "增加"
        offset = "，抵消了部分变化" if item["offsetting"] else ""
        fields = {f"leaders.{side}.{k}": item[k] for k in ("current", "baseline", "delta")}
        add("driver", f"按 {dimension} 拆解，{key} {action} {abs(item['delta']):,.2f}{offset}。",
            fields, ["contribution"])
        if not next_steps:
            next_steps.append({
                "question": f"保持相同口径和两期范围，逐日核对 {dimension} 中 {key} 的变化，差额集中在哪些日期？",
                "reason": f"该组是{action}金额最大的分组。",
                "dimensions": dict(zip(request.dimensions[1:], json.loads(item["category"]))),
                "evidence_ids": ids_for(["contribution", "period_comparison"]),
                "evidence_field": f"leaders.{side}.delta",
            })
    add("reconciliation", "两期分组金额均与独立总量对账通过。贡献拆解只说明差额分布，无法证明业务因果。",
        {k: parts[k] for k in ("residual_current", "residual_baseline", "residual")},
        ["contribution", "metric_totals", "metric_value"])

    point = next((p for p in scan.get("points", []) if p["period"] == request.time_range[:7]), None)
    flagged = point["is_anomaly"] if point and scan["state"] in {"ok", "constant_series"} else None
    if flagged is None:
        message = "可比历史不足，无法判断本期是否异常。"
        suggestion = "补充相同统计口径的历史月份后，重新检查本期是否异常。"
    elif flagged:
        message = "本期触发历史偏差阈值。"
        suggestion = "逐日核查本期数据入库完整性，是否存在延迟或重复记录？"
    else:
        message = "本期未触发历史偏差阈值。"
        suggestion = "逐月复查同一分组，变化是否持续？"
    add("anomaly", message, {"observed_n": scan["observed_n"]}, ["anomaly", "metric_totals"])
    next_steps.append(dict(question=suggestion, reason=message, evidence_ids=ids_for(["anomaly"]),
                           evidence_field="state"))
    for step in next_steps:
        add("next_step", "建议" + step["question"], {}, ["anomaly"] if step["evidence_field"] == "state"
            else ["contribution", "period_comparison"])
    return dict(
        metric=metric, definition=definition, dimensions=request.dimensions[1:],
        current_range=request.time_range, baseline_range=change.baseline_range,
        observed_direction=direction, premise_confirmed=confirmed, current_is_anomaly=flagged,
        next_steps=next_steps, findings=findings, summary="".join(f["statement"] for f in findings),
    )
