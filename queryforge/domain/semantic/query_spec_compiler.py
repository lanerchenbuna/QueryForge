"""Deterministic compilation of governed semantic metrics across SQL dialects."""

from __future__ import annotations

import re
from typing import Any, Literal

import sqlglot
from pydantic import BaseModel, ConfigDict, Field
from sqlglot import exp

from queryforge.domain.semantic.model import SemanticModelLoader
from queryforge.domain.semantic.periods import (
    bucket_sql,
    calendar_sql,
    comparison_context,
    invalid_time_sql,
    time_contract,
)
from queryforge.domain.semantic.query_constraints import bind_filters, literal_predicate
from queryforge.domain.semantic.schemas import (
    MetricMatch,
    ResolvedJoinPath,
    SemanticModelContext,
)
from queryforge.domain.semantic.sql_ast_index import (
    _parse_expression,
    dialect_for_context,
    normalize_dialect,
)


DEFAULT_QUERY_LIMIT = 100


class QuerySpec(BaseModel):
    """Deterministic compiled query over a compatible governed population."""

    model_config = ConfigDict(extra="forbid")

    metric_name: str
    metric_names: list[str] = Field(default_factory=list)
    user_filters: list[str] = Field(default_factory=list)
    time_grain: str | None = None
    aggregation: Literal["count", "sum", "ratio"]
    base_table: str
    measure_expression: str
    default_filters: list[str] = Field(default_factory=list)
    time_field: str | None = None
    time_filter: str | None = None
    joins: list[str] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    order_by: list[str] = Field(default_factory=list)
    limit: int = DEFAULT_QUERY_LIMIT
    sql: str
    explanation: str
    tables_used: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)

    def to_candidate(self, index: int = 0) -> dict[str, Any]:
        return {
            "candidate_index": index,
            "sql": self.sql,
            "explanation": self.explanation,
            "tables_used": list(self.tables_used),
            "generated_by": "query_spec",
            "query_spec": {
                "metric": self.metric_name,
                "aggregation": self.aggregation,
                "base_table": self.base_table,
                "default_filters": list(self.default_filters),
                "time_filter": self.time_filter,
                "user_filters": self.user_filters,
                "time_grain": self.time_grain,
                "order_by": self.order_by,
                "limit": self.limit,
                "group_by": list(self.group_by),
            },
        }


class QuerySpecCompiler:
    """Compile sum/count/ratio metrics into a deterministic governed SQL query."""

    @classmethod
    def for_context(
        cls,
        context: Any,
        *,
        limit: int = DEFAULT_QUERY_LIMIT,
        dialect: str | None = None,
    ) -> QuerySpec | None:
        semantic_model = getattr(context, "semantic_model", None)
        metric_matches = list(getattr(context, "metric_matches", None) or [])
        if semantic_model is None or not metric_matches:
            return None
        request = getattr(context, "analysis_request", None)
        if request and not request.matches_execution(metric_matches, getattr(context, "date_context", None)):
            return None
        resolved_dialect = normalize_dialect(dialect or dialect_for_context(context))
        return cls.compile(
            semantic_model=semantic_model,
            metric_matches=metric_matches,
            metric_join_paths=list(getattr(context, "metric_join_paths", None) or []),
            requested_dimensions=request.dimensions if request else list(
                getattr(context, "metric_requested_dimensions", None) or []
            ),
            date_context=getattr(context, "date_context", None),
            limit=request.top_n if request and request.top_n else limit,
            user_filters=[item["expression"] for item in request.filters] if request else [],
            time_grain=request.time_grain if request else None,
            comparison_baseline=request.comparison_baseline if request else None,
            order_by_key=request.order_by if request else None,
            order_direction=request.order_direction if request else None,
            label_only=request.label_only if request else False,
            dialect=resolved_dialect,
        )

    @classmethod
    def compile(
        cls,
        *,
        semantic_model: SemanticModelContext,
        metric_matches: list[MetricMatch],
        metric_join_paths: list[ResolvedJoinPath] | None = None,
        requested_dimensions: list[str] | None = None,
        date_context: Any | None = None,
        limit: int = DEFAULT_QUERY_LIMIT,
        user_filters: list[str] | None = None,
        time_grain: str | None = None,
        comparison_baseline: str | None = None,
        order_by_key: str | None = None,
        order_direction: str | None = None,
        label_only: bool = False,
        dialect: str = "sqlite",
    ) -> QuerySpec | None:
        if not metric_matches:
            return None
        target_dialect = normalize_dialect(dialect)
        model = semantic_model.model
        entities_by_name = {entity.name: entity for entity in model.entities}
        first = metric_matches[0]
        metric = first.metric
        metrics = [match.metric for match in metric_matches]
        if order_by_key or order_direction or label_only:
            if (len(metrics) != 1 or not requested_dimensions or order_direction not in {"asc", "desc"}
                    or order_by_key not in [metric.name, *requested_dimensions] or not 1 <= limit <= 1000):
                return None
        if len(metrics) > 1:
            return cls._compile_separate_metrics(
                semantic_model,
                metric_matches,
                metric_join_paths or [],
                requested_dimensions or [],
                date_context,
                limit,
                user_filters or [],
                time_grain,
                comparison_baseline,
                target_dialect,
            )
        entity = entities_by_name.get(metric.entity)
        if entity is None:
            return None
        base_table = entity.table
        used_tables = [base_table]
        joins: list[str] = []
        seen_join_tables: set[str] = set()
        group_by: list[str] = []
        group_projections: list[str] = []
        order_by: list[str] = []
        bucketed_time = False
        time_dimension = None
        bound_filters = bind_filters(
            model, metrics, user_filters or [], dialect=target_dialect
        )
        filter_dimensions = []
        for predicate in bound_filters:
            for column in literal_predicate(predicate, dialect=target_dialect).find_all(
                exp.Column
            ):
                if column.table != base_table:
                    owner = next(
                        (e for e in model.entities if e.table == column.table), None
                    )
                    if owner:
                        dimension = next(
                            (
                                d
                                for d in owner.dimensions
                                if d.column == column.name
                            ),
                            None,
                        )
                        if dimension:
                            filter_dimensions.append(f"{owner.name}.{dimension.name}")
        join_keys = []
        contract = time_contract(metric)
        for reference in dict.fromkeys([*(requested_dimensions or []), *filter_dimensions]):
            if (
                time_grain
                and metric.analysis
                and metric.analysis.additivity == "semi_additive"
                and reference in metric.analysis.non_additive_dimensions
            ):
                return None
            if metric.allowed_dimensions and reference not in metric.allowed_dimensions:
                return None
            entity_name, separator, dimension_name = reference.partition(".")
            dimension_entity = entities_by_name.get(entity_name)
            if not separator or dimension_entity is None:
                return None
            dimension = next(
                (
                    item
                    for item in dimension_entity.dimensions
                    if item.name == dimension_name
                ),
                None,
            )
            if dimension is None:
                return None
            dimension_path = cls._resolve_path(
                semantic_model, metric.entity, entity_name, metric_join_paths or []
            )
            direct = (
                cls._direct_time_join(
                    semantic_model,
                    base_table=base_table,
                    metric_time_field=metric.time_field,
                    dimension_entity=dimension_entity,
                    join_paths=[dimension_path] if dimension_path else [],
                )
                if dimension_entity.table != base_table
                else None
            )
            grouping = f"{dimension_entity.table}.{dimension.column}"
            is_time = grouping == metric.time_field or (
                direct is not None
                and dimension.name in {"date", "month", "quarter", "year"}
            )
            if time_grain and is_time:
                grouping = bucket_sql(
                    metric.time_field, time_grain, contract, dialect=target_dialect
                )
                if grouping is None:
                    return None
                bucketed_time = True
                if reference in (requested_dimensions or []):
                    time_dimension = reference
            if reference in (requested_dimensions or []):
                group_by.append(grouping)
                group_projections.append(
                    f"{grouping} AS {cls._alias(reference)}"
                    if time_grain and is_time
                    else grouping
                )
            ordering = cls._natural_order_column(dimension_entity, dimension)
            if reference in (requested_dimensions or []):
                order_by.append(
                    f"{dimension_entity.table}.{ordering}"
                    if ordering and not (time_grain and is_time)
                    else grouping
                )
            if dimension_entity.table == base_table:
                continue
            if direct is not None:
                if dimension_entity.table not in seen_join_tables:
                    joins.append(direct)
                    seen_join_tables.add(dimension_entity.table)
                    join_keys.append((dimension_entity.table, direct.rsplit(".", 1)[-1]))
                if dimension_entity.table not in used_tables:
                    used_tables.append(dimension_entity.table)
                continue
            path = cls._resolve_time_aware_path(
                semantic_model,
                metric_entity=metric.entity,
                dimension_entity=entity_name,
                metric_time_field=metric.time_field,
                join_paths=metric_join_paths or [],
            )
            if path is None:
                return None
            for step in path.steps:
                if step.to_table in {base_table, *seen_join_tables}:
                    continue
                seen_join_tables.add(step.to_table)
                join_keys.append((step.to_table, step.to_column))
                joins.append(
                    f"JOIN {step.to_table} ON {step.from_table}.{step.from_column} = "
                    f"{step.to_table}.{step.to_column}"
                )
                if step.to_table not in used_tables:
                    used_tables.append(step.to_table)

        if time_grain and not bucketed_time:
            return None
        time_field = metric.time_field
        expanded_dates = comparison_context(
            date_context, comparison_baseline, time_grain, contract
        )
        time_filter = cls._time_filter(
            time_field, expanded_dates, contract, dialect=target_dialect
        )
        where_clauses = [*metric.default_filters, *bound_filters]
        if time_filter:
            where_clauses.append(time_filter)
        statement = "SELECT "
        projections = list(group_projections)
        if not label_only:
            projections.append(f"{metric.expression} AS {cls._alias(metric.name)}")
        statement += ", ".join(projections)
        if metric.ratio and not label_only:
            statement += (
                f", {metric.ratio.numerator} AS {cls._alias(metric.name + '__numerator')}"
                f", {metric.ratio.denominator} AS {cls._alias(metric.name + '__denominator')}"
            )
        statement += f" FROM {base_table}"
        if joins:
            statement += " " + " ".join(joins)
        if where_clauses:
            statement += " WHERE " + " AND ".join(
                f"({item})" for item in where_clauses
            )
        if group_by:
            statement += " GROUP BY " + ", ".join(group_by)
            if order_by_key:
                key = metric.expression if label_only else cls._alias(metric.name)
                if order_by_key != metric.name:
                    key = group_by[requested_dimensions.index(order_by_key)]
                order_by = [f"{key} {order_direction.upper()}", *(g for g in group_by if g != key)]
            statement += " ORDER BY " + ", ".join(order_by or group_by)
        if limit and limit > 0:
            statement += f" LIMIT {int(limit)}"
        return QuerySpec(
            metric_name=metric.name,
            metric_names=[m.name for m in metrics],
            user_filters=bound_filters,
            time_grain=time_grain,
            aggregation=metric.aggregation,
            base_table=base_table,
            measure_expression=metric.expression,
            default_filters=list(metric.default_filters),
            time_field=time_field,
            time_filter=time_filter,
            joins=joins,
            group_by=group_by,
            order_by=order_by or list(group_by),
            limit=int(limit),
            sql=statement,
            explanation=(
                f"Deterministic QuerySpec compilation of governed metric "
                f"{metric.name!r} ({metric.aggregation}) over {base_table}."
            ),
            tables_used=used_tables,
            evidence={
                "metric": metric.name,
                "metrics": [m.name for m in metrics],
                "user_filters": bound_filters,
                "time_grain": time_grain,
                "time_dimension": time_dimension,
                "aggregation": metric.aggregation,
                "default_filters": list(metric.default_filters),
                "time_field": time_field,
                "time_filter": time_filter,
                "group_by": group_by,
                "order_by": order_by or list(group_by),
                "order_by_key": order_by_key,
                "order_direction": order_direction,
                "joins": joins,
                "limit": int(limit),
                "join_keys": join_keys,
                "source_grains": (
                    [(base_table, entity.effective_grain)]
                    if entity.effective_grain
                    else []
                ),
                "time_validations": (
                    [
                        f"SELECT COUNT(*) AS invalid_dates FROM {base_table} WHERE "
                        f"{invalid_time_sql(metric.time_field, contract, dialect=target_dialect)} LIMIT 1"
                    ]
                    if contract
                    else []
                ),
                "metric_contracts": {
                    metric.name: cls._analysis_metadata(
                        metric, entity, dialect=target_dialect
                    )
                },
                "ratio_components": (
                    {metric.name: metric.ratio.model_dump()} if metric.ratio else {}
                ),
                "requested_ranges": [
                    (r.start_date, r.end_date)
                    for r in (date_context.ranges if date_context else [])
                ],
                "query_ranges": [
                    (r.start_date, r.end_date)
                    for r in (expanded_dates.ranges if expanded_dates else [])
                ],
            },
        )

    @staticmethod
    def _analysis_metadata(metric, entity=None, *, dialect: str = "sqlite"):
        inferred = (
            "non_additive"
            if metric.aggregation == "ratio"
            or re.search(r"\bDISTINCT\b", metric.expression, re.I)
            else "additive"
        )
        proof = None
        if (
            not metric.analysis
            and entity
            and entity.primary_key == entity.effective_grain
            and len(entity.primary_key) == 1
        ):
            measure = _parse_expression(metric.expression, dialect=dialect)
            if (
                isinstance(measure, exp.Count)
                and isinstance(measure.this, exp.Distinct)
                and len(measure.this.expressions) == 1
            ):
                column = measure.this.expressions[0]
                if isinstance(column, exp.Column) and (
                    column.table,
                    column.name,
                ) == (entity.table, entity.primary_key[0]):
                    inferred, proof = "additive", "unique_row_identity"
        return {
            "unit": metric.analysis.unit if metric.analysis else None,
            "additivity": metric.analysis.additivity if metric.analysis else inferred,
            "additivity_proof": proof,
            "non_additive_dimensions": (
                metric.analysis.non_additive_dimensions if metric.analysis else []
            ),
            "time": time_contract(metric).model_dump() if time_contract(metric) else None,
            "population_filters": list(metric.default_filters),
        }

    @classmethod
    def _compile_separate_metrics(
        cls,
        context,
        matches,
        paths,
        dimensions,
        dates,
        limit,
        filters,
        grain,
        baseline,
        dialect: str = "sqlite",
    ):
        """Union the aggregate key domain, then join one row per grain/key."""
        target_dialect = normalize_dialect(dialect)
        bound = bind_filters(
            context.model,
            [match.metric for match in matches],
            filters,
            dialect=target_dialect,
        )
        specs = [
            cls.compile(
                semantic_model=context,
                metric_matches=[match],
                metric_join_paths=paths,
                requested_dimensions=dimensions,
                date_context=dates,
                limit=0,
                user_filters=bound,
                time_grain=grain,
                comparison_baseline=baseline,
                dialect=target_dialect,
            )
            for match in matches
        ]
        if any(spec is None for spec in specs):
            return None
        keys = [f"_qf_g{i}" for i in range(len(dimensions))] or ["_qf_scalar"]
        names = [f"_qf_metric_{i}" for i in range(len(specs))]
        null_safe_op = "IS" if target_dialect == "sqlite" else "IS NOT DISTINCT FROM"
        ctes, key_queries, selects, joins = [], [], [], []
        for name, spec in zip(names, specs):
            assert spec is not None
            tree = sqlglot.parse_one(spec.sql, read=target_dialect)
            projections = list(tree.expressions)
            if dimensions:
                projections[: len(dimensions)] = [
                    exp.alias_(projection, key)
                    for projection, key in zip(projections, keys)
                ]
            else:
                projections.insert(0, exp.alias_(exp.Literal.number(1), keys[0]))
            tree.set("expressions", projections)
            tree.set("order", None)
            ctes.append(f"{name} AS ({tree.sql(dialect=target_dialect)})")
            key_queries.append(f"SELECT {', '.join(keys)} FROM {name}")
            selects.append(
                f"{name}.{cls._alias(spec.metric_name)} AS {cls._alias(spec.metric_name)}"
            )
            metric = next(
                match.metric for match in matches if match.metric.name == spec.metric_name
            )
            if metric.ratio:
                selects.extend(
                    f"{name}.{cls._alias(metric.name + suffix)} AS {cls._alias(metric.name + suffix)}"
                    for suffix in ("__numerator", "__denominator")
                )
            joins.append(
                f"LEFT JOIN {name} ON "
                + " AND ".join(f"_qf_keys.{key} {null_safe_op} {name}.{key}" for key in keys)
            )
        ctes.append("_qf_keys AS (" + " UNION ".join(key_queries) + ")")
        group_selects = [
            f"_qf_keys.{key} AS {cls._alias(reference)}"
            for key, reference in zip(keys, dimensions)
        ]
        sql = (
            "WITH "
            + ", ".join(ctes)
            + " SELECT "
            + ", ".join(group_selects + selects)
            + " FROM _qf_keys "
            + " ".join(joins)
        )
        if dimensions:
            sql += " ORDER BY " + ", ".join(f"_qf_keys.{key}" for key in keys)
        if limit > 0:
            sql += f" LIMIT {int(limit)}"
        assert specs[0] is not None
        return specs[0].model_copy(
            update={
                "metric_names": [match.metric.name for match in matches],
                "user_filters": bound,
                "limit": limit,
                "sql": sql,
                "tables_used": list(
                    dict.fromkeys(
                        table
                        for spec in specs
                        if spec is not None
                        for table in spec.tables_used
                    )
                ),
                "explanation": "Independently aggregate each governed population, then join at the requested grain.",
                "evidence": {
                    "metric_ctes": names,
                    "join_keys": list(
                        dict.fromkeys(
                            tuple(key)
                            for spec in specs
                            if spec is not None
                            for key in spec.evidence["join_keys"]
                        )
                    ),
                    "time_validations": list(
                        dict.fromkeys(
                            validation_sql
                            for spec in specs
                            if spec is not None
                            for validation_sql in spec.evidence["time_validations"]
                        )
                    ),
                    "source_grains": [
                        (spec.base_table, spec.evidence["source_grains"][0][1])
                        for spec in specs
                        if spec is not None and spec.evidence["source_grains"]
                    ],
                    "metric_contracts": {
                        name: metadata
                        for spec in specs
                        if spec is not None
                        for name, metadata in spec.evidence["metric_contracts"].items()
                    },
                    "ratio_components": {
                        match.metric.name: match.metric.ratio.model_dump()
                        for match in matches
                        if match.metric.ratio
                    },
                    "requested_ranges": specs[0].evidence["requested_ranges"],
                    "query_ranges": specs[0].evidence["query_ranges"],
                    "time_dimension": specs[0].evidence.get("time_dimension"),
                    "metric_queries": {
                        spec.metric_name: spec.sql
                        for spec in specs
                        if spec is not None
                    },
                },
            }
        )

    @staticmethod
    def _time_bucket(
        reference: str, grain: str, *, dialect: str = "sqlite"
    ) -> str | None:
        return bucket_sql(reference, grain, dialect=dialect)

    @staticmethod
    def _natural_order_column(dimension_entity: Any, dimension: Any) -> str | None:
        columns = {
            str(getattr(item, "column", "") or ""): str(getattr(item, "name", "") or "")
            for item in getattr(dimension_entity, "dimensions", ())
        }
        name = str(getattr(dimension, "name", "") or "")
        if f"{name}_number" in columns.values():
            return next(
                column for column, label in columns.items() if label == f"{name}_number"
            )
        if name in {"month", "quarter", "day_of_week"} and "full_date" in columns:
            return "full_date"
        return None

    @classmethod
    def _direct_time_join(
        cls,
        semantic_model: SemanticModelContext,
        *,
        base_table: str,
        metric_time_field: str | None,
        dimension_entity: Any,
        join_paths: list[ResolvedJoinPath],
    ) -> str | None:
        if not metric_time_field:
            return None
        period_names = {
            "date",
            "full_date",
            "month",
            "month_number",
            "quarter",
            "year",
            "week",
            "day_of_week",
            "weekend",
        }
        if not {
            str(getattr(item, "name", "") or "")
            for item in getattr(dimension_entity, "dimensions", ())
        } & period_names:
            return None
        table, separator, column = str(metric_time_field).partition(".")
        if not separator or table != base_table or not column:
            return None
        key: str | None = None
        for path in join_paths:
            if getattr(path, "to_entity", None) != getattr(
                dimension_entity, "name", None
            ):
                continue
            steps = list(getattr(path, "steps", ()) or ())
            if steps and getattr(steps[-1], "to_table", None) == dimension_entity.table:
                key = str(getattr(steps[-1], "to_column", "") or "")
        if not key:
            return None
        known_columns = {
            getattr(item, "column", None)
            for item in getattr(dimension_entity, "dimensions", ())
        } | {str(item) for item in getattr(dimension_entity, "primary_key", ()) or ()}
        if key not in known_columns:
            return None
        return (
            f"JOIN {dimension_entity.table} ON {base_table}.{column} = "
            f"{dimension_entity.table}.{key}"
        )

    @classmethod
    def _resolve_time_aware_path(
        cls,
        semantic_model: SemanticModelContext,
        *,
        metric_entity: str,
        dimension_entity: str,
        metric_time_field: str | None,
        join_paths: list[ResolvedJoinPath],
    ) -> ResolvedJoinPath | None:
        column = (
            str(metric_time_field).partition(".")[2] if metric_time_field else ""
        )
        if column:
            for candidate in getattr(semantic_model.model, "join_paths", ()) or ():
                if (
                    getattr(candidate, "from_entity", None) != metric_entity
                    or getattr(candidate, "to_entity", None) != dimension_entity
                ):
                    continue
                steps = list(getattr(candidate, "steps", ()) or ())
                if steps and getattr(steps[0], "from_column", None) == column:
                    return candidate
        return cls._resolve_path(
            semantic_model, metric_entity, dimension_entity, join_paths
        )

    @staticmethod
    def _resolve_path(
        semantic_model: SemanticModelContext,
        from_entity: str,
        to_entity: str,
        join_paths: list[ResolvedJoinPath],
    ) -> ResolvedJoinPath | None:
        for path in join_paths:
            if path.to_entity == to_entity and path.from_entity == from_entity:
                return path
        path = SemanticModelLoader.resolve_join_path(
            semantic_model.model, from_entity, to_entity
        )
        if path is None or not path.safe:
            return None
        return path

    @staticmethod
    def _time_filter(
        time_field: str | None,
        date_context: Any | None,
        contract=None,
        *,
        dialect: str = "sqlite",
    ) -> str | None:
        if not time_field:
            return None
        ranges = [
            (getattr(item, "start_date", None), getattr(item, "end_date", None))
            for item in (getattr(date_context, "ranges", None) or [])
        ]
        clauses: list[str] = []
        date_key = time_field.casefold().endswith("_key")
        field = (
            time_field
            if date_key
            else calendar_sql(time_field, contract, dialect=dialect)
        )
        for start, end in ranges:
            if not isinstance(start, str) or not isinstance(end, str):
                continue
            clauses.append(
                f"{field} BETWEEN {QuerySpecCompiler._time_literal(time_field, start)}"
                f" AND {QuerySpecCompiler._time_literal(time_field, end)}"
            )
        if not clauses:
            return None
        if len(clauses) == 1:
            return clauses[0]
        return " OR ".join(f"({clause})" for clause in clauses)

    @staticmethod
    def _time_literal(time_field: str, iso_date: str) -> str:
        if time_field.casefold().endswith("_key"):
            digits = iso_date.replace("-", "").replace("/", "")
            if digits.isdigit():
                return digits
        return "'" + iso_date.replace("'", "''") + "'"

    @staticmethod
    def _alias(name: str) -> str:
        if name and (name[0].isalpha() or name[0] == "_") and all(
            character.isalnum() or character == "_" for character in name
        ):
            return name
        return '"' + name.replace('"', '""') + '"'
