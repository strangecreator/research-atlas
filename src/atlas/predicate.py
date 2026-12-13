"""A small arithmetic language for selecting measurements. Only evaluate the operators listed here."""

import ast
import operator
from decimal import Decimal, localcontext


class InvalidCondition(ValueError):
    pass


ARITHMETIC = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
COMPARISONS = {
    ast.Lt: operator.lt,
    ast.Gt: operator.gt,
    ast.Eq: operator.eq,
    ast.LtE: operator.le,
    ast.GtE: operator.ge,
    ast.NotEq: operator.ne,
}


def compile_condition(expression: str, names: set[str]):
    """Validate all branches before applying the same condition to each aligned column."""
    if len(expression) > 400:
        raise InvalidCondition("Use a shorter condition.")

    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, RecursionError, ValueError) as error:
        raise InvalidCondition("Use a comparison of the selected rows.") from error

    if sum(1 for _ in ast.walk(tree)) > 100:
        raise InvalidCondition("The condition is too complex.")

    used = set()

    def number(node):
        if isinstance(node, ast.Name) and node.id in names:
            used.add(node.id)
            return lambda values: values[node.id]

        if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
            literal = ast.get_source_segment(expression, node)
            if len(literal) <= 16 and literal.replace(".", "", 1).isdecimal():
                value = Decimal(literal)
                return lambda _: value

        if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
            op = ARITHMETIC[type(node.op)]
            left = number(node.left)
            right = number(node.right)
            return lambda values: op(left(values), right(values))

        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            sign = 1 if isinstance(node.op, ast.UAdd) else -1
            term = number(node.operand)
            return lambda values: sign * term(values)

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "abs":
            if len(node.args) == 1 and not node.keywords:
                arg = number(node.args[0])
                return lambda values: abs(arg(values))

        raise InvalidCondition("Use row identifiers, decimal numbers, +, -, *, / and abs().")

    def boolean(node):
        if isinstance(node, ast.Compare) and all(type(op) in COMPARISONS for op in node.ops):
            expressions = [number(term) for term in (node.left, *node.comparators)]
            ops = [COMPARISONS[type(op)] for op in node.ops]

            def compare(values):
                results = [term(values) for term in expressions]
                return all(op(results[i], results[i + 1]) for i, op in enumerate(ops))

            return compare

        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            tests = [boolean(term) for term in node.values]
            combine = all if isinstance(node.op, ast.And) else any
            return lambda values: combine(test(values) for test in tests)

        raise InvalidCondition("Use comparisons joined by 'and' or 'or'.")

    predicate = boolean(tree.body)

    if used != names:
        raise InvalidCondition("Declare exactly the rows used by the condition.")

    def evaluate(values):
        with localcontext() as context:
            context.prec = 48
            return predicate(values)

    return evaluate
