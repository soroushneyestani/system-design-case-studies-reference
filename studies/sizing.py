"""Evaluate dimensioned scenario formulas using rational arithmetic."""

import ast
from dataclasses import dataclass
from fractions import Fraction
import json
import math
import operator
import re


ZERO = (0, 0, 0)
BYTES = (1, 0, 0)
SECONDS = (0, 1, 0)
RATE = (0, -1, 0)
THROUGHPUT = (1, -1, 0)
CURRENCY = (0, 0, 1)
UNITS = {
    "count": (1, ZERO),
    "ratio": (1, ZERO),
    "%": (Fraction(1, 100), ZERO),
    "s": (1, SECONDS),
    "ms": (Fraction(1, 1000), SECONDS),
    "1/s": (1, RATE),
    "bytes": (1, BYTES),
    "kB": (1000, BYTES),
    "MB": (1000**2, BYTES),
    "GB": (1000**3, BYTES),
    "TB": (1000**4, BYTES),
    "bytes/s": (1, THROUGHPUT),
    "MB/s": (1000**2, THROUGHPUT),
    "USD": (1, CURRENCY),
    "USD/GB": (Fraction(1, 1000**3), (-1, 0, 1)),
    "USD/s": (1, (0, -1, 1)),
}
COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
           ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,63}")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+|/[1-9][0-9]*)?")
RESERVED = {"ceil", "min", "max"}


@dataclass(frozen=True)
class Quantity:
    value: Fraction
    dimension: tuple[int, int, int] = ZERO


def _number(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or len(value) > 60 or not NUMBER.fullmatch(value):
        raise ValueError(f"Expected an exact integer, decimal or fraction: {value!r}")
    return Fraction(value)


def _unit(name):
    if not isinstance(name, str) or name not in UNITS:
        raise ValueError(f"Unknown unit: {name!r}")
    return UNITS[name]


def _expression(formula):
    if not isinstance(formula, str) or not formula.strip() or len(formula) > 300:
        raise ValueError("Formula must be a nonempty string of up to 300 characters")
    try:
        return ast.parse(formula, mode="eval").body
    except SyntaxError as error:
        raise ValueError(f"Invalid formula: {formula!r}") from error


def _is_zero_literal(node):
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == 0


def _matching_dimension(pairs):
    dimensions = {item.dimension for node, item in pairs if not _is_zero_literal(node)}
    if len(dimensions) > 1:
        raise ValueError("Incompatible units in additive operation or comparison")
    return next(iter(dimensions), ZERO)


def _evaluate(node, values):
    if isinstance(node, ast.Name):
        if node.id not in values:
            raise ValueError(f"Unknown or forward-referenced variable: {node.id}")
        return values[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return Quantity(_number(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        item = _evaluate(node.operand, values)
        return Quantity(-item.value if isinstance(node.op, ast.USub) else item.value, item.dimension)
    if isinstance(node, ast.BinOp):
        left, right = _evaluate(node.left, values), _evaluate(node.right, values)
        operation = type(node.op)
        if operation in (ast.Add, ast.Sub):
            dim = _matching_dimension(((node.left, left), (node.right, right)))
            value = left.value + right.value if operation is ast.Add else left.value - right.value
            return Quantity(value, dim)
        if operation in (ast.Mult, ast.Div):
            direction = 1 if operation is ast.Mult else -1
            dim = tuple(a + direction * b for a, b in zip(left.dimension, right.dimension))
            if operation is ast.Div and right.value == 0:
                raise ValueError("Division by zero in sizing formula")
            value = left.value * right.value if operation is ast.Mult else left.value / right.value
            return Quantity(value, dim)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        method = node.func.id
        if method in RESERVED and node.args:
            args = [_evaluate(arg, values) for arg in node.args]
            dimension = _matching_dimension(tuple(zip(node.args, args)))
            if method == "ceil":
                if len(args) != 1 or dimension != ZERO:
                    raise ValueError("ceil requires one dimensionless argument")
                return Quantity(Fraction(math.ceil(args[0].value)))
            reducer = min if method == "min" else max
            return Quantity(reducer(item.value for item in args), dimension)
    raise ValueError(f"Unsupported sizing expression: {type(node).__name__}")


def _constraint(node, values):
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or type(node.ops[0]) not in COMPARE:
        raise ValueError("A constraint must be a single comparison")
    right_node = node.comparators[0]
    left, right = _evaluate(node.left, values), _evaluate(right_node, values)
    _matching_dimension(((node.left, left), (right_node, right)))
    return COMPARE[type(node.ops[0])](left.value, right.value)


def _shape(row, names, label):
    if not isinstance(row, dict) or row.keys() != set(names.split()):
        raise ValueError(f"Invalid fields for {label}. Expected {names}")


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonempty string")


def _identifier(name):
    if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in RESERVED:
        raise ValueError(f"Invalid or reserved variable name: {name!r}")


def _unique_pairs(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return row


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)


def calculate(model, *, verify_expected=True):
    """Return exact results in the fixture's declared units."""
    _shape(model, "id title inputs calculations constraints", "scenario")
    _text(model["id"], "Scenario ID")
    _text(model["title"], "Scenario title")
    if not isinstance(model["inputs"], dict) or not model["inputs"]:
        raise ValueError("Scenario must contain input units, values and meanings")
    if any(not isinstance(model[key], list) or not model[key] for key in ("calculations", "constraints")):
        raise ValueError("Scenario must contain calculations and constraints")
    values = {}
    for name, row in model["inputs"].items():
        _identifier(name)
        _shape(row, "value unit meaning", name)
        _text(row["meaning"], f"Meaning of {name}")
        factor, dimension = _unit(row["unit"])
        value = _number(row["value"])
        if value < 0 or row["unit"] == "%" and value > 100:
            raise ValueError(f"Invalid workload value for {name}: {row['value']}")
        values[name] = Quantity(value * factor, dimension)

    pending = []
    for row in model["constraints"]:
        _shape(row, "formula reason", "constraint")
        _text(row["reason"], "Constraint reason")
        node = _expression(row["formula"])
        names = {item.id for item in ast.walk(node) if isinstance(item, ast.Name)} - RESERVED
        if names <= values.keys():
            if not _constraint(node, values):
                raise ValueError(f"Constraint failed: {row['reason']} ({row['formula']})")
        else:
            pending.append((node, row))

    results = {}
    for row in model["calculations"]:
        _shape(row, "id formula unit expected", "calculation")
        name = row["id"]
        _identifier(name)
        if name in values:
            raise ValueError(f"Duplicate variable: {name}")
        factor, dimension = _unit(row["unit"])
        item = _evaluate(_expression(row["formula"]), values)
        if item.dimension != dimension:
            raise ValueError(f"Result unit does not match formula for {name}: {row['unit']}")
        values[name] = item
        results[name] = item.value / factor

    for node, row in pending:
        if not _constraint(node, values):
            raise ValueError(f"Constraint failed: {row['reason']} ({row['formula']})")
    if verify_expected:
        for row in model["calculations"]:
            value = results[row["id"]]
            if value != _number(row["expected"]):
                raise ValueError(f"Expected result mismatch for {row['id']}: computed {value} "
                                 f"{row['unit']}, expected {row['expected']}")
    return results
