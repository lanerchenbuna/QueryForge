"""AST-level business-semantic validation for governed NL2SQL across dialects.

AST indexing helpers live in :mod:`queryforge.domain.semantic.sql_ast_index` and
deterministic metric compilation lives in
:mod:`queryforge.domain.semantic.query_spec_compiler`. Public symbols remain
re-exported here so existing imports continue working without change.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import Scope

from queryforge.domain.analysis import AnalysisRequest
from queryforge.domain.semantic.request_proof import (
    conjuncts, consume_window, join_keys, mandatory_predicates, physical, projected_expression,
)
from queryforge.domain.semantic.model import SemanticModelLoader
from queryforge.domain.semantic.periods import comparison_context, time_contract
from queryforge.domain.semantic.query_constraints import UnsupportedConstraint, bind_filters, require_filter_predicates
from queryforge.domain.semantic.query_spec_compiler import DEFAULT_QUERY_LIMIT, QuerySpec, QuerySpecCompiler
from queryforge.domain.semantic.schemas import (
    MetricMatch,
    ResolvedJoinPath,
    SemanticEntity,
    SemanticMetric,
    SemanticModelContext,
)
from queryforge.domain.semantic.sql_ast_index import (
    PASSED,
    RULE_DEFAULT_FILTER,
    RULE_FANOUT,
    RULE_GRAIN,
    RULE_JOIN_KEY,
    RULE_METRIC_EXPRESSION,
    RULE_TIME_FILTER,
    RULE_UNKNOWN_TABLE_OR_COLUMN,
    UNSUPPORTED,
    VIOLATION,
    SemanticValidationResult,
    _Aggregate,
    _AstIndex,
    _MetricAggregateRequirement,
    _literal_matches,
    _literal_value,
    _parse_expression,
    dialect_display_name,
    dialect_for_context,
    normalize_dialect,
    normalize_sql_signature,
)

_FLOAT_CAST_TYPES = {
    exp.DataType.Type.FLOAT,
    exp.DataType.Type.DOUBLE,
    exp.DataType.Type.DECIMAL,
}


class SemanticSQLValidator:
    """Prove that generated SQL honours the governed semantic contract."""

    def __init__(
        self,
        semantic_model: SemanticModelContext,
        metric_matches: list[MetricMatch],
        *,
        metric_join_paths: list[ResolvedJoinPath] | None = None,
        requested_dimensions: list[str] | None = None,
        date_context: Any | None = None,
        time_grain: str | None = None,
        comparison_baseline: str | None = None,
        user_filters: list[str] | None = None,
        request: AnalysisRequest | None = None,
        non_null_columns: set[tuple[str, str]] | None = None,
        unique_columns: set[tuple[str, str]] | None = None,
        null_filter_terms: tuple[str, ...] = (),
        dialect: str = "sqlite",
    ) -> None:
        self.dialect = normalize_dialect(dialect)
        self.semantic_model = semantic_model
        self.metric_matches = list(metric_matches)
        self.metric_join_paths = list(metric_join_paths or [])
        self.request = request
        self.requested_dimensions = list(request.dimensions if request else requested_dimensions or [])
        self.date_context = date_context
        self.time_grain = request.time_grain if request else time_grain
        self.comparison_baseline = request.comparison_baseline if request else comparison_baseline
        self.user_filters = [f["expression"] for f in request.filters] if request else user_filters or []
        self.non_null_columns = set(non_null_columns or [])
        self.unique_columns = set(unique_columns or [])
        self.null_filter_terms = null_filter_terms
        self.model = semantic_model.model
        self.entities_by_name: dict[str, SemanticEntity] = {
            entity.name: entity for entity in self.model.entities
        }
        self.entities_by_table: dict[str, SemanticEntity] = {
            entity.table: entity for entity in self.model.entities
        }
        self.table_columns: dict[str, set[str]] = {
            entity.table: self._entity_columns(entity) for entity in self.model.entities
        }
        for metric in self.model.metrics:
            for expression in [
                metric.expression,
                *metric.default_filters,
                *([metric.time_field] if metric.time_field else []),
            ]:
                parsed_expr = _parse_expression(expression, dialect=self.dialect)
                if parsed_expr is None:
                    continue
                for column in parsed_expr.find_all(exp.Column):
                    if column.table in self.table_columns:
                        self.table_columns[column.table].add(column.name)
        for relationship in self.model.relationships:
            for reference in (relationship.from_ref, relationship.to_ref):
                entity_name, _, column = reference.partition(".")
                owner = self.entities_by_name.get(entity_name)
                if owner:
                    self.table_columns[owner.table].add(column)

    @classmethod
    def for_context(
        cls, context: Any, *, dialect: str | None = None
    ) -> "SemanticSQLValidator | None":
        """Build a validator from a workflow context, or ``None`` when ungoverned."""
        semantic_model = getattr(context, "semantic_model", None)
        metric_matches = list(getattr(context, "metric_matches", None) or [])
        if semantic_model is None or not metric_matches:
            return None
        from queryforge.domain.semantic.request_contract import null_filter_terms

        resolved_dialect = normalize_dialect(dialect or dialect_for_context(context))
        return cls(
            semantic_model,
            metric_matches,
            null_filter_terms=null_filter_terms(getattr(context.task, "question", "")),
            metric_join_paths=list(getattr(context, "metric_join_paths", None) or []),
            requested_dimensions=list(
                getattr(context, "metric_requested_dimensions", None) or []
            ),
            date_context=getattr(context, "date_context", None),
            time_grain=getattr(context, "time_grain", None),
            request=getattr(context, "analysis_request", None),
            non_null_columns={
                (schema.table_name, column.name)
                for schema in (getattr(context, "relevant_tables", None) or [])
                for column in schema.columns
                if not column.nullable
            },
            unique_columns={
                (schema.table_name, column.name)
                for schema in (getattr(context, "relevant_tables", None) or [])
                for column in schema.columns
                if column.primary_key
                and not column.nullable
                and sum(item.primary_key for item in schema.columns) == 1
            },
            dialect=resolved_dialect,
        )

    @staticmethod
    def _entity_columns(entity: SemanticEntity) -> set[str]:
        return {
            *entity.expected_columns,
            *entity.primary_key,
            *entity.grain,
            *entity.hidden_columns,
            *(dimension.column for dimension in entity.dimensions),
        }

    def validate(self, sql: str) -> SemanticValidationResult:
        evidence: dict[str, Any] = {
            "metrics_checked": [match.metric.name for match in self.metric_matches],
            "tables_found": [],
            "columns_found": [],
            "join_keys_verified": [],
            "default_filters": [],
            "metric_aggregates": [],
            "group_by": [],
            "time_filter": None,
        }
        if not self.metric_matches:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason="no governed metric is matched for this request",
                evidence=evidence,
            )
        text = (sql or "").strip()
        if not text:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason="SQL text is empty",
                evidence=evidence,
            )
        label = dialect_display_name(self.dialect)
        try:
            statements = [
                statement
                for statement in sqlglot.parse(text, read=self.dialect)
                if statement is not None
            ]
        except Exception as exc:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason=f"{label} SQL could not be parsed: {exc}",
                evidence=evidence,
            )
        if len(statements) != 1:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason=(
                    f"exactly one {label} statement is required for semantic "
                    f"validation, found {len(statements)}"
                ),
                evidence=evidence,
            )
        root = statements[0]
        if self.request:
            if not self.request.matches_execution(self.metric_matches, self.date_context):
                return SemanticValidationResult(
                    status=UNSUPPORTED, unsupported_reason="unresolved or inconsistent analysis request",
                    evidence=evidence,
                )
            evidence["request"] = self.request.model_dump(mode="json")
        if isinstance(root, exp.Select) and any(
            cte.alias.startswith("_qf_metric_") for cte in root.find_all(exp.CTE)
        ):
            return self._validate_separate_metrics(root, evidence)

        unsupported = self._unsupported_shape(root)
        if unsupported is not None:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason=unsupported,
                evidence=evidence,
            )

        index = _AstIndex(root, self.table_columns)
        if self.request and (not isinstance(root, exp.Select) or len(index.scopes) != 1
                             or len(self.metric_matches) != 1):
            return SemanticValidationResult(
                status=UNSUPPORTED, unsupported_reason="unproven derived or multi-metric request scope",
                evidence=evidence,
            )
        if self.request and self.request.label_only and root.args.get("order"):
            # A ranked label can depend on an aggregate outside the projection.
            # Only the first ordering expression qualifies and must itself be proved.
            first = root.args["order"].expressions[0].this
            index.output_nodes.update(id(node) for node in first.walk())

        evidence["tables_found"] = list(index.referenced_tables)
        evidence["columns_found"] = sorted(
            {
                f"{table}.{column}"
                for _, _, resolved in index.column_facts
                for table, column in resolved
            }
        )
        violations: list[dict[str, str]] = []
        self._check_unknown_schema(index, violations, evidence)
        measure_nodes = self._check_metric_expressions(index, violations, evidence)
        self._check_requested_null_filters(index, violations)
        self._check_default_filters(index, violations, evidence, measure_nodes)
        self._check_predicates(index, violations, evidence)
        self._check_join_keys(index, violations, evidence)
        self._check_fanout(index, violations, evidence)
        if self.request:
            self._check_bound_result(index, violations, evidence)
        else:
            self._check_grain(index, violations, evidence)

        if violations:
            return SemanticValidationResult(
                status=VIOLATION, violations=violations, evidence=evidence
            )
        return SemanticValidationResult(status=PASSED, evidence=evidence)

    def _validate_separate_metrics(self, root, evidence):
        """Prove the aggregate join wrapper and validate every fact scope."""
        try:
            if self.request and (self.request.order_by or self.request.top_n or self.request.label_only):
                raise ValueError("ranked multi-metric wrappers cannot be verified")
            limit = (
                int(root.args["limit"].expression.this)
                if root.args.get("limit")
                else 0
            )
            if self.request and self.request.dimensions and root.args.get("limit"):
                if limit < DEFAULT_QUERY_LIMIT:
                    raise ValueError("unrequested truncation of the aggregate join")
                evidence["row_cap"] = limit
            expected = QuerySpecCompiler.compile(
                semantic_model=self.semantic_model,
                metric_matches=self.metric_matches,
                metric_join_paths=self.metric_join_paths,
                requested_dimensions=self.requested_dimensions,
                date_context=self.date_context,
                limit=limit,
                time_grain=self.time_grain,
                comparison_baseline=self.comparison_baseline,
                user_filters=self.user_filters,
                dialect=self.dialect,
            )
            if expected is None or len(self.metric_matches) < 2:
                raise ValueError(
                    "independent metric scopes cannot be compiled for the requested grain"
                )
            oracle = sqlglot.parse_one(expected.sql, read=self.dialect)
            observed_ctes = {cte.alias: cte for cte in root.find_all(exp.CTE)}
            expected_ctes = {cte.alias: cte for cte in oracle.find_all(exp.CTE)}
            names = expected.evidence["metric_ctes"]
            if set(observed_ctes) != set(expected_ctes):
                raise ValueError("unexpected or missing aggregate/key scope")
            observed_wrapper, expected_wrapper = root.copy(), oracle.copy()
            for wrapper in (observed_wrapper, expected_wrapper):
                for cte in wrapper.find_all(exp.CTE):
                    if cte.alias in names:
                        cte.set("this", sqlglot.parse_one("SELECT 0"))
            if observed_wrapper != expected_wrapper:
                raise ValueError(
                    "aggregate wrapper does not preserve one row per requested key and every measure"
                )
            for name, match in zip(names, self.metric_matches):
                branch, branch_oracle = (
                    observed_ctes[name].this,
                    expected_ctes[name].this,
                )
                if (
                    branch.expressions != branch_oracle.expressions
                    or branch.args.get("group") != branch_oracle.args.get("group")
                    or branch.args.get("from_") != branch_oracle.args.get("from_")
                    or branch.args.get("joins") != branch_oracle.args.get("joins")
                    or branch.args.get("where") != branch_oracle.args.get("where")
                    or branch.args.get("limit")
                    or branch.args.get("distinct")
                    or branch.args.get("having")
                ):
                    raise ValueError(
                        f"{name}: changed measure, grouping, or incomplete aggregate population"
                    )
                branch_sql = branch.sql(dialect=self.dialect)
                require_filter_predicates(
                    branch_sql, match.metric.default_filters, dialect=self.dialect
                )
                require_filter_predicates(
                    branch_sql, expected.user_filters, dialect=self.dialect
                )
                validator = SemanticSQLValidator(
                    self.semantic_model,
                    [match],
                    date_context=comparison_context(
                        self.date_context,
                        self.comparison_baseline,
                        self.time_grain,
                        time_contract(match.metric),
                    ),
                    dialect=self.dialect,
                )
                result = validator.validate(branch_sql)
                if result.status != PASSED:
                    return result
                evidence.setdefault("metric_scopes", {})[match.metric.name] = (
                    result.evidence
                )
            return SemanticValidationResult(status=PASSED, evidence=evidence)
        except Exception as exc:
            return SemanticValidationResult(
                status=UNSUPPORTED,
                unsupported_reason=f"unverified aggregate join: {exc}",
                evidence=evidence,
            )

    def _unsupported_shape(self, root: exp.Expression) -> str | None:
        for _ in root.find_all(exp.Lateral):
            return "LATERAL joins are outside supported validation coverage"
        for with_clause in root.find_all(exp.With):
            if with_clause.args.get("recursive"):
                return "recursive CTEs are outside supported validation coverage"
        if next(root.find_all(exp.Union), None) is not None:
            return "set operations (UNION/INTERSECT/EXCEPT) are outside supported coverage"
        for window in root.find_all(exp.Window):
            if next(window.find_all(exp.AggFunc), None) is not None:
                return (
                    "window functions over aggregates are outside supported "
                    "metric validation coverage"
                )
        for aggregate in root.find_all(exp.AggFunc):
            if any(
                nested is not aggregate
                for nested in aggregate.find_all(exp.AggFunc)
            ):
                return "nested aggregate expressions are outside supported coverage"
            argument = aggregate.this
            if isinstance(argument, exp.Expression) and (
                next(argument.find_all(exp.Subquery), None) is not None
            ):
                return "aggregates over subqueries are outside supported coverage"
        return None

    @staticmethod
    def _add_violation(
        violations: list[dict[str, str]], rule: str, detail: str
    ) -> None:
        candidate = {"rule": rule, "detail": detail}
        if candidate not in violations:
            violations.append(candidate)

    def _check_unknown_schema(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
    ) -> None:
        model_tables = set(self.table_columns)
        unknown_tables = [
            table for table in index.referenced_tables if table not in model_tables
        ]
        for table in unknown_tables:
            self._add_violation(
                violations,
                RULE_UNKNOWN_TABLE_OR_COLUMN,
                f"table {table!r} is not part of the semantic model's visible "
                "physical schema",
            )
        if unknown_tables:
            return
        aliases = index.output_aliases()
        for _scope, _column, resolved in index.column_facts:
            for table, name in sorted(resolved):
                if table in model_tables and name not in self.table_columns[table]:
                    self._add_violation(
                        violations,
                        RULE_UNKNOWN_TABLE_OR_COLUMN,
                        f"column {table}.{name} is not visible in the semantic "
                        "model's physical schema",
                    )
        for _scope, column in index.unresolved_columns:
            if column.name.casefold() in aliases:
                continue
            if index.unknown_qualifiers:
                continue
            self._add_violation(
                violations,
                RULE_UNKNOWN_TABLE_OR_COLUMN,
                f"column reference {column.sql()} cannot be resolved to a visible "
                "physical table",
            )

    def _metric_requirements(
        self, metric: SemanticMetric, base_table: str
    ) -> tuple[list[_MetricAggregateRequirement], set[tuple[str, str]], bool]:
        expression = _parse_expression(metric.expression, dialect=self.dialect)
        requirements: list[_MetricAggregateRequirement] = []
        columns: set[tuple[str, str]] = set()
        has_division = False
        if expression is None:
            return requirements, columns, has_division
        for column in expression.find_all(exp.Column):
            columns.add((column.table or base_table, column.name))
        for aggregate in expression.find_all(exp.AggFunc):
            argument = aggregate.this
            if isinstance(argument, exp.Distinct):
                argument = (
                    argument.expressions[0] if len(argument.expressions) == 1 else None
                )
            if isinstance(argument, exp.Star):
                requirements.append(
                    _MetricAggregateRequirement(
                        function=(aggregate.sql_name() or "").upper(),
                        column=None,
                        distinct=isinstance(aggregate.this, exp.Distinct),
                        star=True,
                    )
                )
                continue
            column_refs = [
                (column.table or base_table, column.name)
                for column in (
                    argument.find_all(exp.Column)
                    if isinstance(argument, exp.Expression)
                    else []
                )
            ]
            primary = column_refs[0] if column_refs else None
            requirements.append(
                _MetricAggregateRequirement(
                    function=(aggregate.sql_name() or "").upper(),
                    column=primary,
                    distinct=isinstance(aggregate.this, exp.Distinct),
                    star=False,
                )
            )
        has_division = next(expression.find_all(exp.Div), None) is not None
        return requirements, columns, has_division

    @staticmethod
    def _aggregate_satisfies(
        requirement: _MetricAggregateRequirement, observed: _Aggregate
    ) -> bool:
        if requirement.function == "COUNT":
            if observed.function != "COUNT":
                return False
            if requirement.distinct and not observed.distinct:
                return False
            if not requirement.distinct and observed.distinct:
                return False
            if requirement.star:
                return observed.star or bool(observed.columns)
            if requirement.column is None:
                return False
            return requirement.column in observed.columns
        if observed.function != requirement.function:
            return False
        if requirement.column is None:
            return not observed.columns
        return requirement.column in observed.columns

    @staticmethod
    def _average_equivalence(
        requirement: _MetricAggregateRequirement, observed: _Aggregate
    ) -> bool:
        """SUM(x)/COUNT(*) ratio metrics accept the equivalent AVG(x) shape."""
        if requirement.function != "SUM" or requirement.column is None:
            return False
        return (
            observed.function == "AVG"
            and not observed.distinct
            and requirement.column in observed.columns
        )

    def _check_metric_expressions(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
    ) -> list[exp.Expression]:
        observed = index.aggregates()
        measure_nodes: list[exp.Expression] = []
        sql_has_division = any(
            id(node) in index.output_nodes for node in index.root.find_all(exp.Div)
        )

        for match in self.metric_matches:
            metric = match.metric
            base_entity = self.entities_by_name.get(metric.entity)
            if base_entity is None:
                continue
            base_table = base_entity.table
            requirements, columns, has_division = self._metric_requirements(
                metric, base_table
            )
            star_proofs = {
                requirement.column: node
                for requirement in requirements
                if requirement.function == "COUNT"
                and requirement.distinct
                and requirement.column in self.unique_columns
                for node, aggregate in observed
                if aggregate.function == "COUNT"
                and aggregate.star
                and not aggregate.distinct
                and self._single_physical_source(index, node) == {base_table}
            }
            missing_columns = sorted(
                f"{table}.{column}"
                for table, column in columns
                if (table, column) not in star_proofs
                if not any(
                    (table, column) in resolved and id(node) in index.output_nodes
                    for _, node, resolved in index.column_facts
                )
            )
            if missing_columns:
                self._add_violation(
                    violations,
                    RULE_METRIC_EXPRESSION,
                    f"metric {metric.name!r} requires physical column(s) "
                    + ", ".join(missing_columns)
                    + " which the SQL never references",
                )
            ratio_avg_equivalence = (
                metric.aggregation == "ratio"
                and len(
                    [
                        item
                        for item in requirements
                        if item.function == "SUM" and item.column is not None
                    ]
                )
                == 1
                and any(
                    item.function == "COUNT" and item.star for item in requirements
                )
            )
            avg_equivalence = ratio_avg_equivalence and any(
                self._average_equivalence(requirement, aggregate)
                for requirement in requirements
                if requirement.function == "SUM" and requirement.column is not None
                for _node, aggregate in observed
            )
            if metric.ratio:
                proof = self._declared_ratio_proof(index, metric)
                avg_equivalence = proof == "average"
                if proof is None:
                    self._add_violation(
                        violations,
                        RULE_METRIC_EXPRESSION,
                        f"metric {metric.name!r} declared ratio numerator, denominator, scale and numeric division cannot be verified",
                    )
                evidence.setdefault("ratio_components", {})[metric.name] = (
                    proof or "unverified"
                )
            matched_any = True
            for requirement in requirements:
                matched = [
                    (node, aggregate)
                    for node, aggregate in observed
                    if self._aggregate_satisfies(requirement, aggregate)
                ]
                if not matched and requirement.column in star_proofs:
                    node = star_proofs[requirement.column]
                    matched = [
                        (
                            node,
                            next(
                                aggregate
                                for item, aggregate in observed
                                if item is node
                            ),
                        )
                    ]
                if not matched and avg_equivalence:
                    continue
                if not matched:
                    matched_any = False
                    self._add_violation(
                        violations,
                        RULE_METRIC_EXPRESSION,
                        f"metric {metric.name!r} requires aggregation "
                        f"{requirement.describe()} which the SQL does not compute",
                    )
                    continue
                for node, _aggregate in matched:
                    if id(node) not in {id(item) for item in measure_nodes}:
                        measure_nodes.append(node)
            if has_division and not sql_has_division and not avg_equivalence:
                matched_any = False
                self._add_violation(
                    violations,
                    RULE_METRIC_EXPRESSION,
                    f"metric {metric.name!r} is a ratio but the SQL computes no "
                    "division between its aggregates",
                )
            evidence["metric_aggregates"].append(
                {
                    "metric": metric.name,
                    "aggregation": metric.aggregation,
                    "required": [item.describe() for item in requirements],
                    "status": "matched" if matched_any else "unmet",
                }
            )
        return measure_nodes

    def _check_requested_null_filters(self, index, violations):
        for term in self.null_filter_terms:
            for match in self.metric_matches:
                entity = self.entities_by_name[match.metric.entity]
                names = [
                    name
                    for name in self.table_columns[entity.table]
                    if name.casefold() == term.casefold()
                    or name.casefold().endswith("_" + term.casefold())
                ]
                lineage = index.scope_lineage(
                    self._metric_scope(index, match.metric, entity.table)
                )
                proved = len(names) == 1 and any(
                    isinstance(predicate, exp.Is)
                    and isinstance(predicate.expression, exp.Null)
                    and isinstance(predicate.this, exp.Column)
                    and index.resolve_column(scope, predicate.this)
                    == {(entity.table, names[0])}
                    for scope, kind, expression in index.predicates
                    if kind == "where" and id(scope) in lineage
                    for predicate in conjuncts(expression)
                )
                if not proved:
                    self._add_violation(
                        violations,
                        RULE_METRIC_EXPRESSION,
                        f"requested NULL {term} filter cannot be verified for metric {match.metric.name!r}",
                    )

    @staticmethod
    def _single_physical_source(index, node):
        scope = index.scope_of(node)
        if scope is None:
            return set()
        sources = [source for _, source in scope.selected_sources.values()]
        if len(sources) != 1 or any(
            not isinstance(source, exp.Table) for source in sources
        ):
            return set()
        return {source.name for source in sources}

    @classmethod
    def _ratio_signature(cls, value, index=None, scope=None, *, normalize_float_cast: bool = False):
        """Exact math, permitting aliases, parentheses and neutral multiplication."""
        if isinstance(value, (exp.Alias, exp.Paren)):
            return cls._ratio_signature(
                value.this, index, scope, normalize_float_cast=normalize_float_cast
            )
        if (
            normalize_float_cast
            and isinstance(value, exp.Cast)
            and isinstance(value.to, exp.DataType)
            and value.to.this in _FLOAT_CAST_TYPES
        ):
            return (
                "float_cast",
                cls._ratio_signature(
                    value.this, index, scope, normalize_float_cast=True
                ),
            )
        if isinstance(value, exp.Column):
            if scope is not None:
                sources = (
                    [scope.sources.get(value.table)]
                    if value.table
                    else list(scope.sources.values())
                )
                if any(isinstance(source, Scope) for source in sources):
                    return ("unverified_derived_column", value.sql())
                resolved = index.resolve_column(scope, value)
                if len(resolved) == 1:
                    return ("column", *next(iter(resolved)))
                return ("unresolved_column", value.sql())
            return ("column", value.table, value.name)
        if isinstance(value, exp.Literal):
            return (
                "literal",
                value.is_string,
                value.this if value.is_string else Decimal(value.this),
            )
        if isinstance(value, exp.Mul):
            for literal, other in (
                (value.this, value.expression),
                (value.expression, value.this),
            ):
                if (
                    isinstance(literal, exp.Literal)
                    and not literal.is_string
                    and Decimal(literal.this) == 1
                ):
                    return cls._ratio_signature(
                        other, index, scope, normalize_float_cast=normalize_float_cast
                    )
        if isinstance(value, exp.Expression):
            return (
                value.key,
                tuple(
                    (
                        key,
                        cls._ratio_signature(
                            item,
                            index,
                            scope,
                            normalize_float_cast=normalize_float_cast,
                        ),
                    )
                    for key, item in sorted(value.args.items())
                    if item is not None
                ),
            )
        if isinstance(value, list):
            return tuple(
                cls._ratio_signature(
                    item, index, scope, normalize_float_cast=normalize_float_cast
                )
                for item in value
            )
        return value

    def _declared_ratio_proof(self, index, metric):
        flex_cast = self.dialect in {"duckdb", "postgres"}
        parsed_metric = _parse_expression(metric.expression, dialect=self.dialect)
        expected = {
            "direct": self._ratio_signature(
                parsed_metric, normalize_float_cast=flex_cast
            )
        }
        numerator = _parse_expression(metric.ratio.numerator, dialect=self.dialect)
        denominator = _parse_expression(metric.ratio.denominator, dialect=self.dialect)
        if (
            isinstance(numerator, exp.Sum)
            and isinstance(numerator.this, exp.Column)
            and isinstance(denominator, exp.Count)
        ):
            column = numerator.this
            same_population = (
                isinstance(denominator.this, exp.Column)
                and denominator.this == column
            ) or (
                isinstance(denominator.this, exp.Star)
                and (column.table, column.name) in self.non_null_columns
            )
            if same_population:
                expected["average"] = self._ratio_signature(
                    _parse_expression(
                        f"AVG({column.sql(dialect=self.dialect)}) * {metric.ratio.scale}",
                        dialect=self.dialect,
                    ),
                    normalize_float_cast=flex_cast,
                )
        for projection in index.root.selects:
            if id(projection) not in index.output_nodes:
                continue
            scope = index.scope_of(projection)
            while isinstance(projection, (exp.Alias, exp.Paren)):
                projection = projection.this
            if isinstance(projection, exp.Round):
                decimals = projection.args.get("decimals")
                if decimals is None or (
                    isinstance(decimals, exp.Literal)
                    and decimals.is_int
                    and 0 <= int(decimals.this) <= 15
                ):
                    projection = projection.this
            signature = self._ratio_signature(
                projection, index, scope, normalize_float_cast=flex_cast
            )
            for proof, reference in expected.items():
                if signature == reference:
                    return proof
        return None

    def _default_filter_expectations(
        self, raw_filter: str, base_table: str
    ) -> tuple[list[tuple[str, str]] | None, tuple[str, Any] | None] | None:
        node = _parse_expression(raw_filter, dialect=self.dialect)
        if node is None:
            return None
        columns = [
            (column.table or base_table, column.name)
            for column in node.find_all(exp.Column)
        ]
        if isinstance(node, exp.EQ):
            left, right = node.this, node.expression
            left_columns = list(left.find_all(exp.Column))
            right_columns = list(right.find_all(exp.Column))
            if len(left_columns) == 1 and not right_columns:
                literal = _literal_value(right)
                if literal is not None:
                    column = left_columns[0]
                    return (
                        [(column.table or base_table, column.name)],
                        literal,
                    )
            if len(right_columns) == 1 and not left_columns:
                literal = _literal_value(left)
                if literal is not None:
                    column = right_columns[0]
                    return (
                        [(column.table or base_table, column.name)],
                        literal,
                    )
        return (columns or None, None)

    def _check_default_filters(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
        measure_nodes: list[exp.Expression],
    ) -> None:
        measure_node_ids = {id(item) for item in measure_nodes}
        for match in self.metric_matches:
            metric = match.metric
            base_entity = self.entities_by_name.get(metric.entity)
            if base_entity is None or not metric.default_filters:
                continue
            base_table = base_entity.table
            lineage = index.scope_lineage(
                self._metric_scope(index, metric, base_table)
            )
            for raw_filter in metric.default_filters:
                expected = self._default_filter_expectations(raw_filter, base_table)
                if expected is None:
                    self._add_violation(
                        violations,
                        RULE_DEFAULT_FILTER,
                        f"metric {metric.name!r} default filter {raw_filter!r} "
                        "could not be interpreted as a declarative predicate",
                    )
                    continue
                columns, literal = expected
                if not columns:
                    self._add_violation(
                        violations,
                        RULE_DEFAULT_FILTER,
                        f"metric {metric.name!r} default filter {raw_filter!r} "
                        "references no column, so its presence in the SQL cannot "
                        "be verified",
                    )
                    record: dict[str, Any] = {
                        "metric": metric.name,
                        "filter": raw_filter,
                        "status": "unverifiable_no_column",
                    }
                    evidence["default_filters"].append(record)
                    continue
                record = {
                    "metric": metric.name,
                    "filter": raw_filter,
                    "status": "missing",
                }
                comparisons = self._filter_comparisons(
                    index, columns, lineage, measure_node_ids
                )
                if literal is not None:
                    satisfied = [
                        observed
                        for observed, _ in comparisons
                        if _literal_matches(literal, observed)
                    ]
                    conflicting = [
                        observed
                        for observed, _ in comparisons
                        if not _literal_matches(literal, observed)
                    ]
                    if satisfied:
                        record["status"] = "value_checked"
                    elif conflicting:
                        self._add_violation(
                            violations,
                            RULE_DEFAULT_FILTER,
                            f"metric {metric.name!r} default filter {raw_filter!r} is "
                            f"violated: the SQL compares "
                            f"{columns[0][0]}.{columns[0][1]} to a different literal",
                        )
                        record["status"] = "value_conflict"
                    else:
                        self._check_filter_presence(
                            index,
                            violations,
                            record,
                            metric,
                            raw_filter,
                            columns,
                            lineage,
                            measure_nodes,
                        )
                else:
                    self._check_filter_presence(
                        index,
                        violations,
                        record,
                        metric,
                        raw_filter,
                        columns,
                        lineage,
                        measure_nodes,
                    )
                evidence["default_filters"].append(record)

    def _metric_scope(
        self, index: _AstIndex, metric: SemanticMetric, base_table: str
    ) -> Scope | None:
        requirements, _, _ = self._metric_requirements(metric, base_table)
        wanted = {item.column for item in requirements if item.column is not None}
        for node, aggregate in index.aggregates():
            if wanted and (wanted & set(aggregate.columns)):
                return index.scope_of(node)
            if (
                aggregate.function == "COUNT"
                and aggregate.star
                and self._single_physical_source(index, node) == {base_table}
            ):
                return index.scope_of(node)
        return index.scopes[-1] if index.scopes else None

    def _filter_comparisons(
        self,
        index: _AstIndex,
        columns: list[tuple[str, str]],
        lineage: set[int],
        measure_node_ids: set[int],
    ) -> list[tuple[tuple[str, Any], bool]]:
        wanted = set(columns)
        results: list[tuple[tuple[str, Any], bool]] = []
        for comparison in index.root.find_all(exp.EQ):
            left, right = comparison.this, comparison.expression
            left_columns = list(left.find_all(exp.Column))
            right_columns = list(right.find_all(exp.Column))
            if bool(left_columns) == bool(right_columns):
                continue
            column = left_columns[0] if left_columns else right_columns[0]
            literal = _literal_value(right if left_columns else left)
            if literal is None:
                continue
            scope = index.scope_of(comparison)
            if scope is None:
                continue
            resolved = index.resolve_column(scope, column)
            if not (resolved & wanted):
                continue
            if not self._filter_is_effective(
                index, comparison, scope, lineage, measure_node_ids
            ):
                continue
            results.append((literal, True))
        return results

    @staticmethod
    def _filter_is_effective(
        index: _AstIndex,
        comparison: exp.Expression,
        scope: Scope,
        lineage: set[int],
        measure_node_ids: set[int],
    ) -> bool:
        current: exp.Expression | None = comparison.parent
        while current is not None:
            if isinstance(current, (exp.Where, exp.Having, exp.Join)):
                return not lineage or id(scope) in lineage
            if id(current) in measure_node_ids:
                return True
            current = current.parent
        return False

    def _check_filter_presence(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        record: dict[str, Any],
        metric: SemanticMetric,
        raw_filter: str,
        columns: list[tuple[str, str]],
        lineage: set[int],
        measure_nodes: list[exp.Expression],
    ) -> None:
        wanted = set(columns)
        present = False
        for scope, _kind, predicate in index.predicates:
            if lineage and id(scope) not in lineage:
                continue
            for column in predicate.find_all(exp.Column):
                if index.resolve_column(scope, column) & wanted:
                    present = True
                    break
            if present:
                break
        if not present:
            for node in measure_nodes:
                for column in node.find_all(exp.Column):
                    parent_scope = index.scope_of(node)
                    if parent_scope is None:
                        break
                    if index.resolve_column(parent_scope, column) & wanted:
                        present = True
                        break
                if present:
                    break
        if present:
            record["status"] = "presence_checked"
            return
        record["status"] = "missing"
        rendered = ", ".join(f"{table}.{column}" for table, column in wanted)
        self._add_violation(
            violations,
            RULE_DEFAULT_FILTER,
            f"metric {metric.name!r} default filter {raw_filter!r} is missing: no "
            f"effective predicate references {rendered}",
        )

    def _check_predicates(self, index, violations, evidence):
        """Prove mandatory predicates inside the population feeding the measure."""
        try:
            filters = bind_filters(self.model, [m.metric for m in self.metric_matches],
                                   self.user_filters, dialect=self.dialect) if self.user_filters else []
        except UnsupportedConstraint as exc:
            self._add_violation(violations, "user_filter", str(exc))
            return
        for match in self.metric_matches:
            metric = match.metric
            base = self.entities_by_name[metric.entity].table
            scope = self._metric_scope(index, metric, base)
            observed = mandatory_predicates(index, scope)
            required = set()
            for raw in [*filters, *metric.default_filters]:
                predicate = _parse_expression(raw, dialect=self.dialect)
                if predicate is None:
                    self._add_violation(violations, "user_filter", "Cannot parse required filter")
                    continue
                for column in predicate.find_all(exp.Column):
                    if not column.table:
                        column.set("table", exp.to_identifier(base))
                terms = set(conjuncts(predicate))
                if not terms <= observed and (self.request or raw in filters):
                    rule = "user_filter" if raw in filters else RULE_DEFAULT_FILTER
                    self._add_violation(violations, rule, f"Missing mandatory predicate {raw!r}")
                required.update(terms)
            remaining = observed - required
            contract = time_contract(metric)
            dates = comparison_context(self.date_context, self.comparison_baseline, self.time_grain, contract)
            ranges = [(span.start_date, span.end_date) for span in getattr(dates, "ranges", [])]
            if ranges:
                window = QuerySpecCompiler._time_filter(metric.time_field, dates, contract, dialect=self.dialect)
                expected = _parse_expression(window, dialect=self.dialect) if window else None
                verified = expected is not None and consume_window(remaining, expected, ranges)
                # PostgreSQL DATE literals on a native date column are equivalent
                # to the compiled civil-day range with the default calendar.
                if (not verified and self.dialect == "postgres" and not contract
                        and metric.time_field and len(ranges) == 1):
                    start, end = ranges[0]
                    typed = _parse_expression(
                        f"{metric.time_field} BETWEEN DATE '{start}' AND DATE '{end}'",
                        dialect=self.dialect,
                    )
                    if typed in remaining:
                        remaining.remove(typed)
                        verified = True
                if not verified or any(
                    f"{c.table}.{c.name}" == metric.time_field
                    for term in remaining for c in term.find_all(exp.Column)
                ):
                    self._add_violation(violations, RULE_TIME_FILTER,
                                        f"Expected the exact calendar window {window!r} for {metric.name}")
                    verified = False
                evidence["time_filter"] = {
                    "metric": metric.name, "time_field": metric.time_field,
                    "status": "boundary_checked" if verified else "unverified",
                    "resolved_ranges": [{"start": a, "end": b} for a, b in ranges],
                }
            if self.request and remaining:
                self._add_violation(violations, "user_filter", "SQL contains unrequested restrictions")
            if filters:
                evidence["user_filters"] = filters

    def _check_bound_result(self, index, violations, evidence):
        """Compare the final result with governed expressions, independently of model scores."""
        request = self.request
        root, scope = index.root, index.scopes[-1]
        metric = self.metric_matches[0].metric
        try:
            spec = QuerySpecCompiler.compile(
                semantic_model=self.semantic_model, metric_matches=self.metric_matches,
                requested_dimensions=self.requested_dimensions, metric_join_paths=self.metric_join_paths,
                user_filters=self.user_filters, time_grain=self.time_grain,
                date_context=self.date_context, comparison_baseline=self.comparison_baseline,
                dialect=self.dialect,
            )
        except UnsupportedConstraint:
            spec = None
        if not spec:
            self._add_violation(violations, RULE_GRAIN, "Cannot prove the requested grouping")
            return

        def resolved(node):
            return physical(node.unalias().unnest(), index, scope)

        oracle = sqlglot.parse_one(spec.sql, read=self.dialect)
        source = root.args.get("from_")
        if (not source or source.this.name != spec.base_table or
                join_keys(root, resolved) != join_keys(oracle, lambda node: node)):
            self._add_violation(violations, RULE_JOIN_KEY, "Sources or join conditions differ from the governed path")
        if any(root.args.get(k) for k in ("having", "qualify", "offset", "distinct")):
            self._add_violation(violations, RULE_GRAIN, "Unrequested result restriction")
        group = root.args.get("group")
        actual = [resolved(projected_expression(g, root)) for g in group.expressions] if group else []
        expected = [_parse_expression(g, dialect=self.dialect) for g in spec.group_by]
        projections = [resolved(p) for p in root.selects]
        if (set(actual) != set(expected) or len(actual) != len(expected)
                or not set(expected) <= set(projections)):
            self._add_violation(violations, RULE_GRAIN, "Grouping and projected dimensions must match the requested grain")
        evidence["group_by"] = [g.sql(dialect=self.dialect) for g in actual]
        evidence["measure_indices"] = [i for i, node in enumerate(projections) if node not in expected]
        order = root.args.get("order")
        first = order.expressions[0] if order else None
        key = resolved(projected_expression(first.this, root)) if first else None
        measure = _parse_expression(metric.expression, dialect=self.dialect)

        def matches_measure(node, *, presentation=False):
            if presentation and isinstance(node, exp.Round):
                decimals = node.args.get("decimals")
                if decimals is None or (isinstance(decimals, exp.Literal) and decimals.is_int
                                        and len(decimals.this) <= 2 and 0 <= int(decimals.this) <= 15):
                    node = node.this
            if (self.dialect in {"duckdb", "postgres"} and isinstance(node, exp.Cast)
                    and node.to.this in {exp.DataType.Type.FLOAT, exp.DataType.Type.DOUBLE}):
                node = node.this
            if self._ratio_signature(node) == self._ratio_signature(measure):
                return True
            if (isinstance(node, exp.Count) and isinstance(node.this, exp.Star)
                    and isinstance(measure, exp.Count) and isinstance(measure.this, exp.Distinct)
                    and len(measure.this.expressions) == 1 and not root.args.get("joins")):
                column = measure.this.expressions[0]
                return isinstance(column, exp.Column) and (column.table, column.name) in self.unique_columns
            return False

        values = [p for p in projections if p not in expected]
        if request.label_only:
            valid = not values and request.order_by == metric.name and matches_measure(key)
        else:
            valid = len(values) == 1 and matches_measure(values[0], presentation=True)
            if metric.ratio:
                valid = valid or (len(values) == 1 and self._declared_ratio_proof(index, metric))
                valid = valid or values == [p.unalias() for p in oracle.selects[len(expected):]]
        if not valid or len(projections) != len(expected) + len(values):
            self._add_violation(violations, RULE_METRIC_EXPRESSION,
                                f"Final projection does not prove {metric.name} = {metric.expression}")
        if request.order_by:
            if request.order_by == metric.name:
                correct_key = matches_measure(key)
            else:
                correct_key = (request.order_by in self.requested_dimensions and
                               key == expected[self.requested_dimensions.index(request.order_by)])
            if (not first or not correct_key
                    or bool(first.args.get("desc")) != (request.order_direction == "desc")):
                self._add_violation(violations, "order_by", "Missing or incorrect primary ordering")
            evidence["ordering"] = [request.order_by, request.order_direction]
        limit = root.args.get("limit")
        count = limit.expression if limit else None
        if request.top_n is not None and (
            not isinstance(count, exp.Literal) or not count.is_int or count.this != str(request.top_n)
        ):
            self._add_violation(violations, "top_n", f"Expected LIMIT {request.top_n}")
        if request.top_n is None and expected and limit:
            # The bounded compiler may add an operational cap. Hitting it is
            # checked separately on the actual result, never inferred as Top N.
            if not isinstance(count, exp.Literal) or not count.is_int or len(count.this) > 9:
                self._add_violation(violations, "top_n", "Unverifiable result bound")
            else:
                evidence["row_cap"] = int(count.this)
                if evidence["row_cap"] < spec.limit:
                    self._add_violation(violations, "top_n", "Unrequested truncation of grouped results")

    def _check_join_keys(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
    ) -> None:
        used_tables = set(index.referenced_tables)
        for path in self.metric_join_paths:
            required = {table for table in path.tables}
            missing = sorted(required - used_tables)
            if missing:
                self._add_violation(
                    violations,
                    RULE_JOIN_KEY,
                    "Join Path contract violation: SQL omitted required table(s) "
                    + ", ".join(missing),
                )
                continue
            for step in path.steps:
                if step.from_table == step.to_table:
                    continue
                if self._join_equality_present(
                    index,
                    step.from_table,
                    step.from_column,
                    step.to_table,
                    step.to_column,
                ):
                    evidence["join_keys_verified"].append(
                        f"{step.from_table}.{step.from_column} = "
                        f"{step.to_table}.{step.to_column}"
                    )
                    continue
                self._add_violation(
                    violations,
                    RULE_JOIN_KEY,
                    f"join key mismatch for relationship {step.relationship!r}: the SQL "
                    f"must equate {step.from_table}.{step.from_column} with "
                    f"{step.to_table}.{step.to_column}",
                )
        for _scope, join in index.joins_without_on:
            joined = join.this
            table_name = joined.name if isinstance(joined, exp.Table) else None
            if table_name is None:
                continue
            governed = {
                table
                for path in self.metric_join_paths
                for table in path.tables
                if table != table_name
            }
            if governed & used_tables:
                self._add_violation(
                    violations,
                    RULE_JOIN_KEY,
                    f"cross join detected: {table_name!r} is joined without an ON "
                    "equality to the governed tables "
                    + ", ".join(sorted(governed & used_tables)),
                )

    def _join_equality_present(
        self,
        index: _AstIndex,
        left_table: str,
        left_column: str,
        right_table: str,
        right_column: str,
    ) -> bool:
        for scope, _kind, predicate in index.predicates:
            for comparison in predicate.find_all(exp.EQ):
                sides = [
                    side
                    for side in (comparison.this, comparison.expression)
                    if side is not None
                ]
                resolutions: list[set[tuple[str, str]]] = []
                for side in sides:
                    columns = list(side.find_all(exp.Column))
                    if len(columns) != 1:
                        resolutions.append(set())
                        continue
                    resolutions.append(index.resolve_column(scope, columns[0]))
                if len(resolutions) != 2:
                    continue
                if (
                    {(left_table, left_column)} & resolutions[0]
                    and {(right_table, right_column)} & resolutions[1]
                ) or (
                    {(right_table, right_column)} & resolutions[0]
                    and {(left_table, left_column)} & resolutions[1]
                ):
                    return True
        return False

    def _check_fanout(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
    ) -> None:
        for match in self.metric_matches:
            base_entity = self.entities_by_name.get(match.metric.entity)
            if base_entity is None:
                continue
            metric_scope = self._metric_scope(index, match.metric, base_entity.table)
            lineage = index.scope_lineage(metric_scope)
            used_tables = {
                source.name
                for scope in index.scopes
                if id(scope) in lineage
                for _, source in scope.selected_sources.values()
                if isinstance(source, exp.Table)
            }
            governed_tables = {base_entity.table} | {
                table
                for path in self.metric_join_paths
                if path.from_entity == match.metric.entity
                for table in path.tables
            }
            for table in sorted(used_tables - governed_tables):
                joined_entity = self.entities_by_table.get(table)
                if joined_entity is None:
                    continue
                diagnostic = SemanticModelLoader.resolve_join_path(
                    self.model,
                    match.metric.entity,
                    joined_entity.name,
                    include_undeclared=True,
                )
                if diagnostic is not None and not diagnostic.safe:
                    self._add_violation(
                        violations,
                        RULE_FANOUT,
                        f"Fan-out execution guard blocked metric "
                        f"{match.metric.name!r} from joining {table!r}: "
                        + "; ".join(diagnostic.fanout_steps),
                    )
                    evidence.setdefault("fanout", []).append(table)

    def _check_grain(
        self,
        index: _AstIndex,
        violations: list[dict[str, str]],
        evidence: dict[str, Any],
    ) -> None:
        active_lineage = (
            set().union(
                *(
                    index.scope_lineage(
                        self._metric_scope(
                            index,
                            match.metric,
                            self.entities_by_name[match.metric.entity].table,
                        )
                    )
                    for match in self.metric_matches
                )
            )
            if self.metric_matches
            else set()
        )
        grouped = {
            resolved
            for scope, column in index.group_by_columns
            if id(scope) in active_lineage
            for resolved in index.resolve_column(scope, column)
        }
        evidence["group_by"] = sorted(
            f"{table}.{column}" for table, column in grouped
        )
        for reference in self.requested_dimensions:
            entity_name, separator, dimension_name = reference.partition(".")
            entity = self.entities_by_name.get(entity_name)
            if not separator or entity is None:
                continue
            dimension = next(
                (
                    item
                    for item in entity.dimensions
                    if item.name == dimension_name
                ),
                None,
            )
            if dimension is None:
                continue
            expected = (entity.table, dimension.column)
            if expected not in grouped:
                self._add_violation(
                    violations,
                    RULE_GRAIN,
                    f"GROUP BY is missing requested dimension {reference!r} "
                    f"({entity.table}.{dimension.column})",
                )


__all__ = [
    "PASSED",
    "RULE_DEFAULT_FILTER",
    "RULE_FANOUT",
    "RULE_GRAIN",
    "RULE_JOIN_KEY",
    "RULE_METRIC_EXPRESSION",
    "RULE_TIME_FILTER",
    "RULE_UNKNOWN_TABLE_OR_COLUMN",
    "UNSUPPORTED",
    "VIOLATION",
    "QuerySpec",
    "QuerySpecCompiler",
    "SemanticSQLValidator",
    "SemanticValidationResult",
    "dialect_for_context",
    "normalize_dialect",
    "normalize_sql_signature",
]
