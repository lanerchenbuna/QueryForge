"""Resolve natural slices only against declared semantic columns and values."""
from __future__ import annotations

import re

from sqlglot import exp

from .query_constraints import UnsupportedConstraint, _normalize_dialect
from .schemas import SemanticMetric, SemanticModel


_NULL = re.compile(
    r"\b(?:have|has|with)\s+(?:a\s+)?(?P<neg>non[- ]?)?NULL\s+(?P<name>\w+)\b", re.I,
)
_MONTH = re.compile(r"\b(?:in|for|during)\s+calendar\s+month\s+(\d{1,2})(?!\w|\.\d)", re.I)
_SLICE = re.compile(
    r"(?P<op>\b(?:excluding|exclude|except|without|for|in|only)\s+|排除|不含|不包括|只统计)\s*"
    r"(?:the\s+)?(?P<value>'(?:[^']|'')+'|[a-z][a-z0-9_-]*)"
    r"(?:(?:\s+)(?P<dim>[a-z_]+)(?!\w)|\s*(?P<cn_dim>渠道|区域|地区))?"
    r"(?=\s*(?:[,.?，。？)）]|$|的|按|渠道|(?:by|in|during|from|for|where|top|bottom)\b))", re.I,
)
_UNBOUND = re.compile(
    r"\b(?:excluding|exclude|except|without|only|for|with|in|from|during|between|since|before|after|"
    r"until|through|unless|outside|having|above|below|over|under|greater than|less than|on|weekends?|weekdays?|"
    r"null|filtered|matching|at least|at most|calendar month)\b|[<>=]|"
    r"排除|不含|除外|但不|除了|仅包含|不包括|仅限|只统计|仅统计|大于|小于|高于|低于|等于|超过|不少于|至少|至多|为空|非空",
    re.I,
)


def natural_filters(
    text: str, model: SemanticModel, metrics: list[SemanticMetric], *, dialect: str,
) -> list[str]:
    """The caller masks resolved dates and strips explicit predicates and output labels."""
    target = _normalize_dialect(dialect)
    predicates = []
    allowed = set.intersection(*(set(m.allowed_dimensions) for m in metrics))
    dimensions = [(entity, dim) for entity in model.entities for dim in entity.dimensions
                  if f"{entity.name}.{dim.name}" in allowed and dim.column not in entity.hidden_columns]

    def resolve_null(match):
        term = match["name"].casefold()
        candidates = {
            (e.table, column) for e in model.entities if all(m.entity == e.name for m in metrics)
            for column in [*e.expected_columns, *(d.column for d in e.dimensions)]
            if column not in e.hidden_columns and (
                column.casefold() == term or column.casefold().endswith("_" + term)
                or any(d.column == column and d.name.casefold() == term for d in e.dimensions)
            )
        }
        if len(candidates) != 1:
            raise UnsupportedConstraint(f"specify one available column for NULL {term}")
        table, column = candidates.pop()
        predicate = exp.column(column, table=table).is_(exp.Null())
        predicates.append(exp.not_(predicate) if match["neg"] else predicate)
        return " "

    def resolve_month(match):
        choices = [(e, d) for e, d in dimensions if e.name == "calendar" and d.name == "month_number"]
        number = int(match[1])
        if len(choices) != 1 or not 1 <= number <= 12:
            raise UnsupportedConstraint("specify a year and month or allow calendar.month_number")
        entity, dim = choices[0]
        predicates.append(exp.column(dim.column, table=entity.table).eq(number))
        return " "

    def resolve_slice(match):
        value = match["value"]
        if value.startswith("'"):
            value = value[1:-1].replace("''", "'")
        name = (match["dim"] or match.groupdict().get("cn_dim") or "").casefold()
        choices = set()
        for entity, dim in dimensions:
            if name and name not in {s.casefold() for s in [dim.name, dim.column, *dim.synonyms]}:
                continue
            # An unnamed value must come from an authored vocabulary. A named
            # slice ("for the Fan plan") already declares the target dimension.
            values = dim.filter_values or ([value] if name and match["op"].strip().lower() == "for" else [])
            for item in values:
                if item.casefold() == value.casefold():
                    choices.add((entity.table, dim.column, item))
        if len(choices) != 1:
            raise UnsupportedConstraint(f"specify the column and literal for {match.group().strip()!r}")
        table, column, value = choices.pop()
        field = exp.column(column, table=table)
        exclude = match["op"].strip().casefold() in {"excluding", "exclude", "except", "without", "排除", "不含", "不包括"}
        predicates.append(field.neq(value) if exclude else field.eq(value))
        return " "

    text = re.sub(r"\breturn only (?:the )?[\w.]+?\s*[.?]?$", " ", text, flags=re.I)
    text = _NULL.sub(resolve_null, text)
    text = _MONTH.sub(resolve_month, text)
    text = re.sub(r"\b(year|month|quarter)[ -]over[ -]\1\b|\bover (?:time|all (?:stored )?dates)\b", " ", text, flags=re.I)
    text = _SLICE.sub(resolve_slice, text)
    # Compact Chinese labels often have no intervening whitespace.
    text = re.sub(r"(?P<op>)(?P<value>[a-z][a-z0-9_-]*)\s*(?P<dim>渠道|区域|地区)", resolve_slice, text, flags=re.I)
    if re.search(r"渠道|区域|地区|门店|仅限|周末|工作日|节假日", text):
        raise UnsupportedConstraint("请明确筛选字段和取值，或使用按维度分组。")
    for _, dim in dimensions:
        for item in dim.filter_values or ():
            if item and re.search(rf"(?<![a-z0-9_]){re.escape(item)}(?![a-z0-9_])", text, re.I):
                raise UnsupportedConstraint(f"confirm how {item!r} restricts the result")
    if predicates and re.search(r"\b(?:or|not)\b|或者|或是|不是|除了", text, re.I):
        raise UnsupportedConstraint("use an explicit predicate for negation or alternatives")
    leftover = _UNBOUND.search(text)
    if leftover:
        raise UnsupportedConstraint(f"clarify the condition near {leftover.group()!r} using a literal comparison")
    return [predicate.sql(dialect=target) for predicate in predicates]
