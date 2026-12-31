"""Bind explicit business constraints once, before generating or choosing SQL."""

from __future__ import annotations

import re
from typing import Any

from queryforge.domain.analysis.request import (
    AnalysisRequest, detect_comparison_baseline, detect_time_grain, detect_time_range,
    is_high_impact_ambiguity, without_baseline,
)
from queryforge.domain.semantic import MetricMatch, SemanticModelContext, SemanticModelLoader
from queryforge.domain.semantic.query_constraints import (
    UnsupportedConstraint, bind_filters, extract_filters,
)
from queryforge.domain.semantic.natural_filters import natural_filters
from queryforge.domain.semantic.query_spec_compiler import QuerySpecCompiler
from queryforge.domain.semantic.request_contract import measure_intent

_GROUP = re.compile(
    r"\b(?:by|per)\s+(?:the\s+)?(.+?)"
    r"(?=\s+(?:in|for|during|between|from|with|over|vs|versus|compared?|where|by|per|"
    r"excluding|without|except|top|bottom|limit|order(?:ed)?|sort(?:ed)?|asc(?:ending)?|desc(?:ending)?|"
    r"daily|weekly|monthly|quarterly|yearly|last|this|return|Q\d+|\d{4})\b|[?;。？]|\.(?:\s|$)|$)"
    r"|(?:按照?|依照|根据)\s*(.+?)(?=统计|汇总|分组|分析|查看|计算|排序|前\d|[，。？]|\s|$)",
    re.I,
)
_SORT = re.compile(
    r"\b(?:order|sort)(?:ed)?\s+by\s+(.+?)"
    r"(?=\s+(?:asc(?:ending)?|desc(?:ending)?|limit|top|bottom)\b|[,?.;]|$)", re.I,
)
_RANK = re.compile(r"\b(top|bottom|limit)\s*(-?\d+)\b|([前后])\s*(\d+)\s*[名个]?", re.I)
_EXTREME = re.compile(r"\b(highest|lowest|largest|smallest)\b|最高|最低", re.I)
_PERIOD = re.compile(r"day|week|month|quarter|year|天|日|周|月|季度?|年", re.I)


def _normal(text: str) -> str:
    return " ".join(text.casefold().replace("_", " ").replace(".", " ").split())


def _dimension(model, term: str, metrics) -> str | None:
    candidates = set()
    for entity in model.entities:
        for dim in entity.dimensions:
            ref = f"{entity.name}.{dim.name}"
            names = [dim.name, dim.column, ref, *dim.synonyms]
            if _normal(term) in {_normal(name) for name in names}:
                candidates.add(ref)
    allowed = {ref for ref in candidates if all(ref in m.allowed_dimensions for m in metrics)}
    choices = allowed or candidates
    return next(iter(choices)) if len(choices) == 1 else None


def _ranking(text: str, request: AnalysisRequest, metrics, model) -> None:
    rank = _RANK.search(text)
    extreme = _EXTREME.search(text)
    sort = _SORT.search(text)
    asc = bool(re.search(r"\basc(?:ending)?\b|升序", text, re.I))
    desc = bool(re.search(r"\bdesc(?:ending)?\b|降序", text, re.I))
    if (not rank and re.search(r"\b(?:top|bottom|limit)\b", text, re.I)) or len(_SORT.findall(text)) > 1:
        request.unresolved_questions.append("unsupported_rank: specify one ordering and a numeric limit")
        return
    if not (rank or extreme or sort or asc or desc):
        return
    if len(_RANK.findall(text)) > 1 or re.search(r"\bwith ties\b|含并列|包括并列", text, re.I):
        request.unresolved_questions.append("unsupported_rank: specify a single fixed result count")
        return
    word = None
    if rank:
        count = rank[2] or rank[4]
        if len(count) > 4 or not 1 <= int(count) <= 1000:
            request.unresolved_questions.append("unsupported_rank: specify a count from 1 to 1000")
            return
        request.top_n = int(count)
        word = (rank[1] or rank[3]).casefold()
        asc = asc or word in {"bottom", "后"}
        desc = desc or word in {"top", "前"}
    if extreme:
        request.top_n = request.top_n or 1
        lowest = extreme.group().casefold() in {"lowest", "smallest", "最低"}
        asc = asc or lowest
        desc = desc or not lowest
    if not request.dimensions or len(metrics) != 1 or request.comparison_baseline or (asc and desc):
        request.unresolved_questions.append("unsupported_rank: specify one metric, grouping and direction")
        return
    metric = metrics[0]
    key = metric.name
    if word == "limit" and not (sort or asc or desc):
        key = request.dimensions[0]
    if sort and _normal(sort[1]) not in {_normal(n) for n in [key, *metric.synonyms]}:
        key = _dimension(model, sort[1], metrics)
        if key not in request.dimensions:
            request.unresolved_questions.append("unsupported_sort:" + sort[1])
            return
    request.order_by = key
    request.order_direction = "desc" if desc else "asc"
    label = re.search(r"\breturn only (?:the )?([\w.]+?)\s*[.?]?$|(?:仅返回|只返回)\s*([\w.]+?)列?[。？]?$", text, re.I)
    if label:
        reference = _dimension(model, label[1] or label[2], metrics)
        if request.dimensions == [reference] and key == metric.name:
            request.label_only = True
        else:
            request.unresolved_questions.append("unsupported_rank: confirm the requested output column")


def bind_request(question: str, context: SemanticModelContext | None, *, intent: str,
                 dialect: str = "sqlite", date_expressions: tuple[str, ...] = ()) -> tuple[AnalysisRequest, list[MetricMatch]]:
    request = AnalysisRequest(intent=intent, output="structured_analysis" if intent == "analyze" else None)
    problems = request.unresolved_questions
    try:
        text, filters = extract_filters(question, dialect=dialect)
    except UnsupportedConstraint as exc:
        problems.append(f"unsupported_filter: {exc}")
        text, filters = question, []
    if (re.search(r"\bQ\d+\b|第[一二三四1-4]季度", text, re.I)
            and not re.search(r"(?:19|20)\d{2}", text)):
        problems.append("unsupported_time_window: specify a year for the quarter")
    grain = detect_time_grain(text)
    baseline = detect_comparison_baseline(text)
    if grain is None and baseline:
        if baseline == "previous_month" or re.search(r"\bmom\b", text, re.I):
            grain = "monthly"
        elif baseline == "previous_quarter" or re.search(r"\bqoq\b", text, re.I):
            grain = "quarterly"
        elif baseline == "previous_year":
            grain = "yearly"
        elif baseline in {"previous_period", "same_period_last_year"}:
            problems.append("unsupported_comparison: specify the calendar grain for this baseline")
    request.time_range = detect_time_range(text)
    request.time_grain = grain
    request.comparison_baseline = baseline
    # Remove only spans the calendar parser actually resolved. Partially
    # understood windows and unknown slices must survive for clarification.
    remaining = without_baseline(text) if intent == "diagnose" else text
    for expression in sorted(date_expressions, key=len, reverse=True):
        remaining = re.sub(
            (r"(?:\b(?:from|between|for|in|on|during)\s+|从|自)?" if re.search(
                r"\b(?:through|to|until|till|and)\b|[~—–至到]| - ", expression, re.I
            ) else r"(?:\b(?:for|in|on|during)\s+)?") + re.escape(expression),
            " ", remaining, count=1, flags=re.I,
        )
    body = measure_intent(_SORT.sub(" ", remaining))
    # Exclude dimension words such as 'sales channel' from metric synonyms.
    terms = []

    def grouping(match):
        phrase = (match[1] or match[2]).strip(" ,")
        if (context and SemanticModelLoader.match_metrics(context.model, phrase)
                and re.search(r"\b(?:top|bottom)\s+\d+\s+[\w ]+$", body[:match.start()], re.I)):
            return match.group()
        terms.extend(re.split(r"\s*(?:,|、|和|\band\b)\s*", phrase, flags=re.I))
        return " "

    measures = _GROUP.sub(grouping, body)
    matches = SemanticModelLoader.match_metrics(context.model, measures) if context else []
    metrics = [m.metric for m in matches]
    request.metric_ids = [m.name for m in metrics]
    request.metric_definitions = request.definitions_for(metrics)
    if metrics:
        calendars = {m.analysis.time.timezone if m.analysis and m.analysis.time else "UTC" for m in metrics}
        if len(calendars) == 1:
            request.timezone = next(iter(calendars))
        model = context.model
        if intent == "ask_sql":
            problems.extend(is_high_impact_ambiguity(text, request))
        try:
            slice_text = measures
            if intent == "diagnose":
                for match in matches:
                    slice_text = re.sub(
                        r"\b(drop|decline|decrease|increase|change|growth|rise|fall)\s+in\s+(?="
                        + re.escape(match.matched_term) + r"\b)", r"\1 ", slice_text, flags=re.I,
                    )
            filters.extend(natural_filters(slice_text, model, metrics, dialect=dialect))
            if filters:
                filters = bind_filters(model, metrics, filters, dialect=dialect)
        except UnsupportedConstraint as exc:
            problems.append(f"unsupported_filter: {exc}")
        if re.search(r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
                     r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
                     r"Q\d+|fiscal|ytd|mtd|rolling|trailing|first half|second half|(?:next|past|this|last)\s+\d*\s*"
                     r"(?:days?|months?|years?|weeks?|quarters?))\b|"
                     r"\d+\s*(?:月|日|号|季度)|[一二三四五六七八九十]+月|最近|截至|以来|之前|之后|"
                     r"[上中下]旬|[上下]半[年月]|第\s*[一二三四五六七八九十\d]+\s*[周天日]|月初|月底|月末",
                     body, re.I):
            problems.append("unsupported_time_window: specify exact calendar dates")
        unchecked = measures
        for match in matches:
            unchecked = re.sub(re.escape(match.matched_term), " ", unchecked, flags=re.I)
        if re.search(r"\b(?:gross|adjusted|average|avg|median|percentile|standard deviation|moving average|cumulative|"
                     r"subscription|advertising|ad|recurring|profit|margin)\b|"
                     r"平均|中位数|分位数|移动平均|累计|毛收入|含税|税后", unchecked, re.I):
            problems.append("unsupported_metric: confirm the requested calculation")
        # A second, unknown measure must never disappear behind the first match.
        head = re.split(r"\b(?:in|for|between|from|during|vs|compared?|return)\b|[?。]", measures, 1, flags=re.I)[0]
        parts = re.split(r"\s+(?:and|plus)\s+|[,、和]", head, flags=re.I)
        if len(parts) > 1:
            for part in parts:
                if part.strip() and not SemanticModelLoader.match_metrics(model, part):
                    problems.append("unsupported_metric:" + part.strip())
        if len({m.matched_term.casefold() for m in matches}) != len(matches):
            problems.append("ambiguous_metric_definition")
        ranked_group = re.search(
            r"\b(?:top|bottom)\s+\d+\s+([\w ]+?)\s+by\b"
            r"|\bwhich\s+([\w ]+?)\s+(?:had|has|with|generated|recorded|is)\b", body, re.I)
        if ranked_group and not terms and (_RANK.search(body) or _EXTREME.search(body)):
            terms.append((ranked_group[1] or ranked_group[2]).removesuffix("s"))
        for term in terms:
            if _PERIOD.fullmatch(term):
                period = detect_time_grain(f"by {term}") or detect_time_grain(f"按{term}")
                if grain and period and grain != period:
                    problems.append("unsupported_time_grain: conflicting requested grains")
                grain = request.time_grain = grain or period
                continue
            if not term or term.casefold() == "time":
                continue
            ref = _dimension(model, term, metrics)
            if not ref:
                problems.append("unsupported_breakdown:" + term)
            elif ref not in request.dimensions:
                request.dimensions.append(ref)
        # A named comparison can require calendar labels even if the
        # comparison itself still needs clarification.
        if grain or (baseline and re.search(r"\bprevious month\b", text, re.I)):
            ref = shared_time_dimension_ref(context, metrics, grain)
            if ref and ref not in request.dimensions:
                request.dimensions.insert(0, ref)
            elif not ref:
                problems.append("unsupported_time_grain:" + str(grain))
        _ranking(text, request, metrics, model)
    request.filters = [{"expression": f} for f in filters]
    if problems:
        request.status = "blocked"
    return request, matches


def time_dimension_ref(
    model_context: SemanticModelContext, metric: Any, entity: Any, grain: str | None = None,
) -> str | None:
    """Resolve the metric's own time field or its governed calendar join."""
    if entity is None:
        return None
    time_field = getattr(metric, "time_field", None)
    if not time_field or "." not in str(time_field):
        return None
    column = str(time_field).partition(".")[2]
    for dimension in getattr(entity, "dimensions", []):
        if dimension.column == column:
            return f"{entity.name}.{dimension.name}"
    period = {"daily": "date", "weekly": "date", "quarterly": "quarter", "yearly": "year"}.get(grain, "month")
    for candidate in model_context.model.entities:
        dimension = next((d for d in candidate.dimensions if d.name == period), None)
        if dimension is None:
            continue
        path = SemanticModelLoader.resolve_join_path(model_context.model, entity.name, candidate.name)
        if path is None or not path.safe:
            continue
        direct = QuerySpecCompiler._direct_time_join(
            model_context, base_table=entity.table, metric_time_field=metric.time_field,
            dimension_entity=candidate, join_paths=[path],
        )
        if direct is not None:
            return f"{candidate.name}.{dimension.name}"
    return None


def shared_time_dimension_ref(context, metrics, grain):
    entities = {e.name: e for e in context.model.entities}
    references = [time_dimension_ref(context, m, entities[m.entity], grain) for m in metrics]
    if len(set(references)) == 1:
        return references[0]
    common = set.intersection(*(set(m.allowed_dimensions) for m in metrics))
    for reference in sorted(common):
        entity_name, _, dimension_name = reference.partition(".")
        target = entities[entity_name]
        if dimension_name not in {"date", "month", "quarter", "year"}:
            continue
        if all(QuerySpecCompiler._direct_time_join(
            context, base_table=entities[m.entity].table, metric_time_field=m.time_field,
            dimension_entity=target, join_paths=[SemanticModelLoader.resolve_join_path(context.model, m.entity, target.name)],
        ) for m in metrics):
            return reference
    return None

