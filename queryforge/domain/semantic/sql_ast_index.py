"""AST indexing, dialect normalization, and result types for semantic SQL validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import sqlglot
from pydantic import BaseModel, ConfigDict, Field
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope


RULE_METRIC_EXPRESSION = "metric_expression"
RULE_DEFAULT_FILTER = "default_filter"
RULE_TIME_FILTER = "time_filter"
RULE_JOIN_KEY = "join_key"
RULE_FANOUT = "fanout"
RULE_GRAIN = "grain"
RULE_UNKNOWN_TABLE_OR_COLUMN = "unknown_table_or_column"

PASSED = "passed"
VIOLATION = "violation"
UNSUPPORTED = "unsupported"

_AGGREGATE_FUNCTIONS = {"SUM", "COUNT", "AVG", "MIN", "MAX", "TOTAL"}


_DIALECT_DISPLAY_NAMES = {
    "sqlite": "SQLite",
    "duckdb": "DuckDB",
    "postgres": "PostgreSQL",
}


def normalize_dialect(dialect: str | None) -> str:
    """Canonical SQLGlot dialect identifier for QueryForge backends."""
    lowered = (dialect or "sqlite").strip().casefold()
    if lowered in {"postgresql", "pg"}:
        return "postgres"
    return lowered or "sqlite"


def dialect_display_name(dialect: str | None) -> str:
    """Human-readable engine/dialect label used in prompts and diagnostics."""
    normalized = normalize_dialect(dialect)
    return _DIALECT_DISPLAY_NAMES.get(normalized, normalized.upper())


def dialect_for_context(context: Any) -> str:
    """Read the active SQL dialect from a workflow context when available."""
    task_context = getattr(context, "task_context", None)
    if isinstance(task_context, dict):
        raw = task_context.get("sql_dialect")
        if isinstance(raw, str) and raw.strip():
            return normalize_dialect(raw)
    raw_attr = getattr(context, "sql_dialect", None)
    if isinstance(raw_attr, str) and raw_attr.strip():
        return normalize_dialect(raw_attr)
    return "sqlite"


def normalize_sql_signature(sql: str | None, *, dialect: str = "sqlite") -> str:
    """Canonical, dialect-normalized signature used for dedup and cycle detection."""
    text = (sql or "").strip()
    if not text:
        return ""
    target = normalize_dialect(dialect)
    try:
        parsed = sqlglot.parse_one(text, read=target)
    except Exception:
        return " ".join(text.rstrip(";").casefold().split())
    if parsed is None:
        return ""
    try:
        return parsed.sql(dialect=target).casefold()
    except Exception:
        return " ".join(text.rstrip(";").casefold().split())


def _parse_expression(
    fragment: str, *, dialect: str = "sqlite"
) -> exp.Expression | None:
    """Parse a declarative expression fragment (never the user SQL) into an AST."""
    text = (fragment or "").strip()
    if not text:
        return None
    target = normalize_dialect(dialect)
    for candidate_dialect in dict.fromkeys((target, "sqlite")):
        try:
            parsed = sqlglot.parse_one(f"SELECT {text}", read=candidate_dialect)
            if isinstance(parsed, exp.Select) and parsed.expressions:
                return parsed.expressions[0]
        except Exception:
            pass
        try:
            return sqlglot.parse_one(text, read=candidate_dialect)
        except Exception:
            pass
    return None


def _literal_value(node: exp.Expression | None) -> tuple[str, Any] | None:
    """Return ``(kind, value)`` for integer/boolean/string literals."""
    if node is None:
        return None
    if isinstance(node, exp.Boolean):
        return ("bool", bool(node.this))
    if isinstance(node, exp.Literal):
        if node.is_int:
            try:
                return ("int", int(node.this))
            except (TypeError, ValueError):
                return None
        return ("str", str(node.this))
    return None


def _date_bound_literal(node: exp.Expression | None) -> tuple[str, Any] | None:
    """Extract a comparable literal from bare or DATE/TIMESTAMP-cast bounds."""
    current = node
    while isinstance(current, (exp.Paren, exp.Cast, exp.TryCast)):
        current = current.this
    return _literal_value(current)


def _literal_matches(expected: tuple[str, Any], actual: tuple[str, Any]) -> bool:
    if expected[0] in {"int", "bool"} and actual[0] in {"int", "bool"}:
        return int(expected[1]) == int(actual[1])
    if expected[0] == actual[0]:
        return expected[1] == actual[1]
    return False


@dataclass(frozen=True)
class _Aggregate:
    """One aggregate observed in SQL, with resolved physical columns."""

    function: str
    columns: frozenset[tuple[str, str]] = frozenset()
    distinct: bool = False
    star: bool = False


@dataclass
class _MetricAggregateRequirement:
    function: str
    column: tuple[str, str] | None
    distinct: bool
    star: bool

    def describe(self) -> str:
        if self.star:
            return f"{self.function}(*)"
        column = f"{self.column[0]}.{self.column[1]}" if self.column else "?"
        if self.distinct:
            return f"{self.function}(DISTINCT {column})"
        return f"{self.function}({column})"


class SemanticValidationResult(BaseModel):
    """Outcome of one business-semantic validation run."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["passed", "violation", "unsupported"] = PASSED
    violations: list[dict[str, str]] = Field(default_factory=list)
    unsupported_reason: str | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)

    @property
    def rule_names(self) -> list[str]:
        names: list[str] = []
        for violation in self.violations:
            rule = violation.get("rule")
            if rule and rule not in names:
                names.append(rule)
        return names

    @property
    def ok(self) -> bool:
        return self.status != VIOLATION

    def error_message(self) -> str:
        details = "; ".join(
            violation.get("detail", "") for violation in self.violations
        )
        return (
            "Semantic SQL validation failed ("
            + ", ".join(self.rule_names)
            + f"): {details}"
        )

    def summary(self) -> str:
        if self.status == VIOLATION:
            return self.error_message()
        if self.status == UNSUPPORTED:
            return f"Semantic SQL validation unsupported: {self.unsupported_reason}"
        return "Semantic SQL validation passed."


class _AstIndex:
    """Scope-aware column/table index over one parsed SQL statement.

    All lookups go through SQLGlot scopes/nodes; there is no regex search over the
    SQL text, so aliases, CTEs, and nested subqueries resolve to real tables.
    """

    def __init__(self, root: exp.Expression, table_columns: dict[str, set[str]]) -> None:
        self.root = root
        self.table_columns = table_columns
        self.scopes: list[Scope] = list(traverse_scope(root))
        self.scope_by_expression = {id(scope.expression): scope for scope in self.scopes}
        from queryforge.domain.semantic.output_lineage import output_dependencies
        self.output_nodes = output_dependencies(root, self.scope_by_expression)
        self.cte_names = {
            cte.alias_or_name.casefold()
            for cte in root.find_all(exp.CTE)
            if cte.alias_or_name
        }
        self.referenced_tables: list[str] = sorted(
            {
                table.name
                for table in root.find_all(exp.Table)
                if table.name and table.name.casefold() not in self.cte_names
            }
        )
        self.column_facts: list[tuple[Scope, exp.Column, set[tuple[str, str]]]] = []
        self.unresolved_columns: list[tuple[Scope, exp.Column]] = []
        self.unknown_qualifiers: set[str] = set()
        self.predicates: list[tuple[Scope, str, exp.Expression]] = []
        self.joins_without_on: list[tuple[Scope, exp.Join]] = []
        self.group_by_columns: list[tuple[Scope, exp.Column]] = []
        self._collect()

    def _collect(self) -> None:
        seen_columns: set[int] = set()
        for scope in self.scopes:
            expression = scope.expression
            if isinstance(expression, exp.Select):
                where = expression.args.get("where")
                if where is not None:
                    self.predicates.append((scope, "where", where.this))
                having = expression.args.get("having")
                if having is not None:
                    self.predicates.append((scope, "having", having.this))
                for join in expression.args.get("joins") or []:
                    on = join.args.get("on")
                    if on is None or (isinstance(on, exp.Boolean) and bool(on.this)):
                        self.joins_without_on.append((scope, join))
                    else:
                        self.predicates.append((scope, "join_on", on))
                group = expression.args.get("group")
                if group is not None:
                    for column in group.find_all(exp.Column):
                        self.group_by_columns.append((scope, column))
            for column in scope.columns:
                if id(column) in seen_columns:
                    continue
                seen_columns.add(id(column))
                if isinstance(column.this, exp.Star):
                    continue
                tables = self.resolve_column(scope, column)
                if tables:
                    self.column_facts.append((scope, column, tables))
                else:
                    self.unresolved_columns.append((scope, column))

    @staticmethod
    def _source_for(scope: Scope, name: str) -> Any:
        source = scope.sources.get(name)
        if source is not None:
            return source
        lowered = name.casefold()
        for key, value in scope.sources.items():
            if key.casefold() == lowered:
                return value
        return None

    def resolve_column(
        self, scope: Scope, column: exp.Column, _depth: int = 0
    ) -> set[tuple[str, str]]:
        name = column.name
        if not name or _depth > 8:
            return set()
        table_ref = column.table
        if table_ref:
            source = self._source_for(scope, table_ref)
            if source is None:
                self.unknown_qualifiers.add(table_ref)
                return set()
            return self._resolve_source(source, name, _depth)
        return self._resolve_unqualified(scope, name, _depth)

    def _resolve_source(
        self, source: Any, column_name: str, depth: int
    ) -> set[tuple[str, str]]:
        if isinstance(source, Scope):
            if depth > 8 or not isinstance(source.expression, exp.Select):
                return set()
            resolved = set()
            for index, projection in enumerate(source.expression.selects):
                label = source.outer_columns[index] if source.outer_columns else projection.alias_or_name
                if projection.is_star:
                    resolved |= self._resolve_unqualified(source, column_name, depth + 1)
                elif label.casefold() == column_name.casefold():
                    for column in projection.find_all(exp.Column):
                        resolved |= self.resolve_column(source, column, depth + 1)
            return resolved
        if isinstance(source, exp.Table):
            return {(source.name, column_name)}
        return set()

    def _resolve_unqualified(
        self, scope: Scope, column_name: str, depth: int
    ) -> set[tuple[str, str]]:
        if depth > 8:
            return set()
        resolved: set[tuple[str, str]] = set()
        for _, source in scope.selected_sources.values():
            resolved |= self._resolve_source(source, column_name, depth + 1)
        return resolved

    def scope_of(self, node: exp.Expression | None) -> Scope | None:
        if node is None:
            return None
        current = node
        while current is not None:
            scope = self.scope_by_expression.get(id(current))
            if scope is not None:
                return scope
            current = current.parent
        return None

    def scope_key(self, scope: Scope | None) -> str:
        if scope is None:
            return "unknown"
        if scope.is_cte:
            for cte in self.root.find_all(exp.CTE):
                if cte.alias_or_name and scope.expression is cte.this:
                    return f"cte:{cte.alias_or_name}"
        if scope.is_subquery:
            return f"subquery:{id(scope.expression)}"
        return "root"

    @staticmethod
    def _referenced_source_names(scope: Scope) -> set[str]:
        names: set[str] = set()
        expression = scope.expression
        if expression is None:
            return names
        for table in expression.find_all(exp.Table):
            if table.name:
                names.add(table.name.casefold())
            if table.alias:
                names.add(table.alias.casefold())
        for subquery in expression.find_all(exp.Subquery):
            if subquery.alias:
                names.add(subquery.alias.casefold())
        return names

    def scope_lineage(self, scope: Scope | None) -> set[int]:
        if scope is None:
            return set()
        lineage: set[int] = set()
        stack = [scope]
        while stack:
            current = stack.pop()
            if id(current) in lineage:
                continue
            lineage.add(id(current))
            referenced = self._referenced_source_names(current)
            for name, source in current.sources.items():
                if not isinstance(source, Scope):
                    continue
                if name.casefold() not in referenced:
                    continue
                stack.append(source)
        return lineage

    def output_aliases(self) -> set[str]:
        aliases: set[str] = set()
        for scope in self.scopes:
            expression = scope.expression
            if not isinstance(expression, exp.Select):
                continue
            for select in expression.selects:
                name = select.alias_or_name
                if name:
                    aliases.add(name.casefold())
        return aliases

    def aggregates(self) -> list[tuple[exp.Expression, _Aggregate]]:
        observed: list[tuple[exp.Expression, _Aggregate]] = []
        seen: set[int] = set()
        for scope in self.scopes:
            expression = scope.expression
            if not isinstance(expression, (exp.Select, exp.Union)):
                continue
            for aggregate in expression.find_all(exp.AggFunc):
                if id(aggregate) not in self.output_nodes:
                    continue
                if id(aggregate) in seen:
                    continue
                seen.add(id(aggregate))
                own_scope = self.scope_of(aggregate) or scope
                argument = aggregate.this
                columns = {
                    resolved
                    for column in (
                        argument.find_all(exp.Column)
                        if isinstance(argument, exp.Expression)
                        else []
                    )
                    for resolved in self.resolve_column(own_scope, column)
                }
                observed.append(
                    (
                        aggregate,
                        _Aggregate(
                            function=(aggregate.sql_name() or "").upper(),
                            columns=frozenset(columns),
                            distinct=isinstance(argument, exp.Distinct),
                            star=isinstance(argument, exp.Star)
                            or (
                                isinstance(argument, exp.Distinct)
                                and isinstance(argument.this, exp.Star)
                            ),
                        ),
                    )
                )
        return observed


def _operator_symbol(comparison: Any) -> str:
    """``gte``/``gt``/``lte``/``lt``/``eq`` for one comparison node."""
    for name, symbol in (
        ("GTE", "gte"),
        ("GT", "gt"),
        ("LTE", "lte"),
        ("LT", "lt"),
        ("EQ", "eq"),
    ):
        node_type = getattr(exp, name, None)
        if node_type is not None and isinstance(comparison, node_type):
            return symbol
    return "unknown"


def _digits(value: Any) -> str:
    """Comparable digit form: ``2024-01-01`` and ``20240101`` both become digits."""
    return "".join(char for char in str(value) if char.isdigit())
