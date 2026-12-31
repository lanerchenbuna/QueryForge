"""Resolve a monthly change question against the published semantic model."""
from __future__ import annotations

import re
from datetime import date

from queryforge.domain.analysis.binding import bind_request, time_dimension_ref
from queryforge.domain.analysis.request import AnalysisRequest, BASELINE_RULES, ChangeDiagnosis
from queryforge.domain.semantic import SemanticModelLoader
from queryforge.domain.semantic.periods import month_shift, period_bounds, time_contract
from queryforge.domain.semantic.query_constraints import extract_filters, UnsupportedConstraint
from queryforge.domain.semantic.query_spec_compiler import QuerySpecCompiler


_WHY = re.compile(r"为什么|为何|怎么回事|原因|归因|分析一下|诊断|解释|怎么会|什么导致|什么引起|哪些因素|\b(?:why|explain|diagnose|what (?:drove|caused|explains)|drivers? (?:of|behind)|reasons? for)\b", re.I)
_DOWN = re.compile(r"下降|下滑|下跌|减少|降低|跌|降了|\b(?:drops?|dropped|fall(?:ing)?|fell|lower|shrank|shrink|declin(?:e|ed)|decreas(?:e|ed)|down)\b", re.I)
_UP = re.compile(r"增长|上涨|上升|增加|涨了|\b(?:rise|rose|grow(?:th|ing)?|grew|higher|increas(?:e|ed)|up)\b", re.I)
_CHANGE = re.compile(r"变化|变动|波动|变了|\b(?:change[ds]?|fluctuation)\b", re.I)


def normalize_change_baseline(text: str) -> str:
    """Only a monthly diagnostic has an implicit grain for a previous-month comparison."""
    return re.sub(
        r"\b(vs\.?|versus|compared?\s+(?:to|with))\s+(?:the\s+)?(?:previous|prior)\s+(month|year)\b",
        r"\1 last \2", text, flags=re.I,
    )


def is_change_question(question: str) -> bool:
    text = re.sub(r"'(?:[^']|'')*'", " ", question)
    return bool(_WHY.search(text) and any(p.search(text) for p in (_DOWN, _UP, _CHANGE)))


def _block(request, message):
    request.status = "blocked"
    request.unresolved_questions.append(message)
    return request


def _category(context, metric, metadata, request):
    """Prefer a local categorical field. Never add a join outside an allowed path."""
    entities = {e.name: e for e in context.model.entities}
    candidates = []
    for ref in metric.allowed_dimensions:
        owner, _, name = ref.partition(".")
        target = entities.get(owner)
        if not target or ref in metadata["non_additive_dimensions"]:
            continue
        dim = next((d for d in target.dimensions if d.name == name), None)
        if not dim or dim.column in target.hidden_columns or dim.column in target.primary_key:
            continue
        if (f"{target.table}.{dim.column}" == metric.time_field
                or re.search(r"(^|_)(?:date|day|week|month|quarter|year|time|id|key|amount|price|count|name)(_|$)", name)):
            continue
        if any(f"{target.table}.{dim.column}" in item["expression"] for item in request.filters):
            continue
        local = owner == metric.entity
        if not local:
            path = SemanticModelLoader.resolve_join_path(context.model, metric.entity, owner)
            if not path or not path.safe:
                continue
        preferred = bool(re.search(r"channel|category|region|segment|plan|device|format|渠道|分类|地区", name))
        candidates.append((not preferred, not local, ref))
    return min(candidates)[2] if candidates else None


def bind_change(question: str, context, *, date_expressions: tuple[str, ...] = ()) -> AnalysisRequest:
    """Translate only known business words and keep literal filter values intact."""
    try:
        text, filters = extract_filters(question)
    except UnsupportedConstraint as exc:
        return _block(AnalysisRequest(intent="diagnose"), f"unsupported_filter: {exc}")
    original = text
    text = normalize_change_baseline(text)
    if re.search(r"\d+(?:\.\d+)?\s*[%％]|百分之", text):
        return _block(AnalysisRequest(intent="diagnose"), "请先核对两期实际变化率，再解释差额。")
    comparisons = {label for label, rule in BASELINE_RULES if rule.search(text)}
    if (_DOWN.search(text) and _UP.search(text)) or re.search(r"\b(?:didn[’']t|not|never)\b|并未|没有|未曾", text, re.I):
        return _block(AnalysisRequest(intent="diagnose"), "请确认要解释的变化方向，或直接询问变化情况。")
    if (comparisons & {"previous_month", "previous_period"} and
            comparisons & {"previous_year", "same_period_last_year"}) or re.search(
                r"\b(?:qoq|week over week|quarter over quarter|(?:previous|last|prior) (?:day|week|run))\b|季环比|周环比", text, re.I):
        return _block(AnalysisRequest(intent="diagnose"), "请只选择月环比或月同比进行诊断。")
    if context and not SemanticModelLoader.match_metrics(context.model, text):
        for term, label in (("订阅收入", "subscription revenue"), ("广告收入", "ad revenue"),
                            ("净收入", "net revenue"), ("营收", "revenue"), ("收入", "revenue")):
            if term in text:
                # A generic "revenue" synonym cannot prove an ad or subscription measure.
                declared = [m for m in context.model.metrics
                            if label in {n.replace("_", " ").casefold() for n in [m.name, *m.synonyms]}]
                if len(declared) != 1:
                    return _block(AnalysisRequest(intent="diagnose"), f"请确认“{term}”对应的指标定义。")
                text = text.replace(term, f" {label} ")
                break
    # Move a Chinese prefix after the measure so the grouping phrase ends cleanly.
    groups = []

    def group(match):
        groups.append({"渠道": "channel", "地区": "region", "品类": "category"}[match[1]])
        return " "

    text = re.sub(r"按(渠道|地区|品类)(?:拆解|分析|分组)?", group, text)
    if groups:
        text = text.rstrip("？?。. ") + " by " + " and ".join(groups)
    # A year-over-year baseline describes a comparison, not a yearly bucket.
    if not re.search(r"\b(?:daily|weekly|quarterly|yearly|monthly)\b|按[天日周季年月]", text, re.I):
        text = "monthly " + text
    if filters:
        text += " where " + filters[0]
    request, matches = bind_request(text, context, intent="diagnose", date_expressions=date_expressions)
    request.output = "change_diagnosis"
    request.diagnosis = ChangeDiagnosis(expected_direction=(
        "decrease" if _DOWN.search(original) else "increase" if _UP.search(original) else "unknown"
    ))
    if request.is_blocked:
        return request
    if len(matches) != 1:
        choices = [m.name for m in context.model.metrics
                   if any(re.search(r"revenue|收入|营收", s, re.I) for s in [m.name, *m.synonyms])] if context else []
        return _block(request, "请确认要分析的单一指标" + ("，可选 " + "、".join(choices) if choices else "。"))
    metric = matches[0].metric
    entity = next(e for e in context.model.entities if e.name == metric.entity)
    metadata = QuerySpecCompiler._analysis_metadata(metric, entity)
    if metadata["additivity"] != "additive":
        return _block(request, "该指标不能直接按类别相加，请选择可加指标。")
    if request.time_grain != "monthly" or request.order_by:
        return _block(request, "请指定一个自然月并保留全部分组用于对账。")
    if not request.comparison_baseline:
        request.comparison_baseline = "previous_month"
        request.assumptions.append("默认与上月同期比较。")
    if request.comparison_baseline not in {"previous_month", "previous_period", "same_period_last_year", "previous_year"}:
        return _block(request, "请确认按上月同期还是去年同期比较。")
    time_ref = time_dimension_ref(context, metric, entity, "monthly")
    if not time_ref or time_ref not in metric.allowed_dimensions:
        return _block(request, "指标缺少可用的月度时间维度。")
    categories = [r for r in request.dimensions if r != time_ref]
    if not categories:
        selected = _category(context, metric, metadata, request)
        if not selected:
            return _block(request, "请指定一个允许按该指标拆解的分类维度。")
        categories = [selected]
        request.diagnosis.automatic_dimension = True
        request.assumptions.append(f"自动选取 {selected} 拆解，优先选择允许的业务分类维度。")
    if any(r not in metric.allowed_dimensions or r in metadata["non_additive_dimensions"] for r in categories):
        return _block(request, "该维度不支持此指标的加法拆解。")
    request.dimensions = [time_ref, *categories]
    return request


def comparison_windows(request, metric, start: date, end: date):
    """Keep the target interval separate from historical observations."""
    diagnosis = request.diagnosis
    full = period_bounds(start, "monthly")[1] == end
    if start.day != 1 or (start.year, start.month) != (end.year, end.month):
        raise ValueError("请指定一个自然月或从月初开始的月内区间。")
    contract = time_contract(metric)
    if contract and contract.require_complete_periods and not full:
        raise ValueError("该指标要求完整月份，请选择已结束且数据完整的月份。")

    def span(months):
        first = month_shift(start, -months)
        last = period_bounds(first, "monthly")[1] if full else month_shift(end, -months)
        return first.isoformat(), last.isoformat()

    offset = 12 if request.comparison_baseline in {"same_period_last_year", "previous_year"} else 1
    diagnosis.baseline_range = span(offset)
    diagnosis.history_ranges = []
    for months in range(1, 7):
        window = span(months)
        if contract and contract.require_complete_periods and window[0] < contract.coverage_start:
            break
        diagnosis.history_ranges.append(window)
    if not full:
        request.assumptions.append("各月取月初到相同日，较短月份截至月末。")
    return list(dict.fromkeys([diagnosis.baseline_range, *diagnosis.history_ranges]))
