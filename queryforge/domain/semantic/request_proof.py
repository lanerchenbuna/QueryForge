"""Small AST proofs used by SemanticSQLValidator for bound business requests."""

from datetime import date, timedelta

from sqlglot import exp


def conjuncts(node):
    """Only AND can provide an independent mandatory predicate."""
    if node is None:
        return []
    node = node.unnest()
    if isinstance(node, exp.And):
        return conjuncts(node.this) + conjuncts(node.expression)
    return [node]


def physical(node, index, scope):
    """Compare predicates and projections by resolved columns, preserving literals."""
    def resolve(item):
        if isinstance(item, exp.Column):
            sources = index.resolve_column(scope, item)
            if len(sources) == 1:
                table, column = next(iter(sources))
                return exp.column(column, table=table)
        return item

    return node.transform(resolve)


def mandatory_predicates(index, scope):
    lineage = index.scope_lineage(scope)
    return {
        physical(term, index, owner)
        for owner, kind, expression in index.predicates
        if kind == "where" and id(owner) in lineage
        for term in conjuncts(expression)
    }


def consume_window(predicates, expected, ranges):
    """Remove one exact calendar window. Preserve additional restrictions for review."""
    if expected in predicates:
        predicates.remove(expected)
        return True
    if len(ranges) != 1 or not isinstance(expected, exp.Between):
        return False
    start, end = ranges[0]
    field = expected.this
    low, high = expected.args["low"], expected.args["high"]
    if start == end:
        point = exp.EQ(this=field.copy(), expression=low.copy())
        if point in predicates:
            predicates.remove(point)
            return True
    lower = exp.GTE(this=field.copy(), expression=low.copy())
    if lower not in predicates:
        return False
    upper = [exp.LTE(this=field.copy(), expression=high.copy())]
    if end != "9999-12-31":
        following = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
        literal = exp.Literal.string(following) if high.is_string else exp.Literal.number(following.replace("-", ""))
        upper.append(exp.LT(this=field.copy(), expression=literal))
    for bound in upper:
        if bound in predicates:
            predicates.difference_update({lower, bound})
            return True
    return False


def projected_expression(node, root):
    """Resolve an unambiguous output alias or a positive positional reference."""
    if isinstance(node, exp.Column) and not node.table:
        aliases = [p.this for p in root.selects if p.alias and p.alias.casefold() == node.name.casefold()]
        if len(aliases) == 1:
            return aliases[0]
    if isinstance(node, exp.Literal) and node.is_int and len(node.this) <= 5:
        position = int(node.this)
        if 1 <= position <= len(root.selects):
            return root.selects[position - 1].unalias()
    return node


def join_keys(root, resolve):
    """A join predicate must be exactly the declared equality, in either order."""
    keys = []
    for join in root.args.get("joins") or []:
        on = join.args.get("on")
        if (not isinstance(on, exp.EQ) or join.side or join.kind not in ("", "INNER")
                or not isinstance(join.this, exp.Table)):
            return None
        keys.append((join.this.name, frozenset([resolve(on.this), resolve(on.expression)])))
    return keys
