"""Safe maths expressions of ``x`` for the maths scenes (``function_plot``; exported
by ``vidgen.api``).

A small whitelisted parser, not ``eval``: numbers, ``x``, the constants ``pi`` / ``e`` / ``tau``,
``+ - * / ^`` (``**`` too), brackets, implicit products (``2x``, ``3(x + 1)``, ``2 sin(x)``),
the functions in :data:`MATH_FUNCTIONS` and, through ``known``, functions defined before
(``g(x) = f(x) + 1``). :func:`parse_expression` compiles the text into a :class:`MathExpression`
that evaluates numpy arrays (``nan`` where the function is undefined). No manim, no vidgen.
"""

from __future__ import annotations

import difflib
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

import numpy as np

Evaluate = Callable[[np.ndarray], np.ndarray]


def _log(base: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda v: np.log(v) / math.log(base)


#: The functions an expression may call: name -> (number of arguments, numpy function).
MATH_FUNCTIONS: dict[str, tuple[int, Callable[..., np.ndarray]]] = {
    "sin": (1, np.sin), "cos": (1, np.cos), "tan": (1, np.tan),
    "asin": (1, np.arcsin), "acos": (1, np.arccos), "atan": (1, np.arctan),
    "sinh": (1, np.sinh), "cosh": (1, np.cosh), "tanh": (1, np.tanh),
    "exp": (1, np.exp), "ln": (1, np.log), "log": (1, np.log), "log10": (1, _log(10)), "log2": (1, _log(2)),
    "sqrt": (1, np.sqrt), "abs": (1, np.abs), "floor": (1, np.floor), "ceil": (1, np.ceil), "sign": (1, np.sign),
    "min": (2, np.minimum), "max": (2, np.maximum),
}
#: Named constants.
MATH_CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e, "tau": math.tau}
#: The variable.
VARIABLE = "x"
#: Every name an expression knows without being told (the variable, constants, functions): not
#: a name for a function of your own.
MATH_NAMES = frozenset({VARIABLE, *MATH_CONSTANTS, *MATH_FUNCTIONS})
#: Characters written in maths text that mean an ASCII operator or name.
_UNICODE = {"−": "-", "–": "-", "×": "*", "·": "*", "⋅": "*", "÷": "/", "π": " pi ", "τ": " tau ", "√": "sqrt",
            "²": "^2", "³": "^3"}
_TOKEN = re.compile(r"\s*(?:(?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|(?P<name>[A-Za-z_]\w*)|(?P<op>\*\*|[-+*/^(),]))")
#: A definition written as ``f(x) = ...`` or ``y = ...``.
_DEFINITION = re.compile(r"^\s*(?:(?P<name>[A-Za-z_]\w*)\s*\(\s*x\s*\)|y)\s*=(?P<body>.*)$", re.S)


@dataclass(frozen=True)
class MathExpression:
    """A parsed expression: its ``text`` as written, the ``names`` of other functions it calls,
    and :meth:`__call__` evaluating it on numbers or numpy arrays (``nan`` where undefined)."""

    text: str
    evaluate: Evaluate = field(repr=False, compare=False)
    names: tuple[str, ...] = ()

    def __call__(self, xs: np.ndarray | float) -> np.ndarray:
        """The values at ``xs`` (floats; ``nan`` where undefined or not finite)."""
        values = np.asarray(xs, dtype=float)
        with np.errstate(all="ignore"):
            out = np.asarray(self.evaluate(values), dtype=float)
        out = np.broadcast_to(out, values.shape).astype(float)
        out[~np.isfinite(out)] = np.nan
        return out

    def at(self, x: float) -> float:
        """The value at one ``x`` (``nan`` where undefined)."""
        return float(self(np.array([x]))[0])

    def slope(self, x: float, step: float = 1e-5) -> float:
        """The derivative at ``x`` (a central difference over ``step``; ``nan`` where undefined)."""
        values = self(np.array([x - step, x + step]))
        return float((values[1] - values[0]) / (2 * step))


#: Gauss-Lobatto nodes on -1..1 and their weights. They include both ends: a jump close to the
#: end of a panel would be missed by a rule without them.
_LEGENDRE = np.polynomial.legendre.Legendre.basis(7)
_NODES = np.array([-1.0, *_LEGENDRE.deriv().roots().real, 1.0])
_WEIGHTS = 2 / (7 * 8 * _LEGENDRE(_NODES) ** 2)
#: :func:`integral`: panels at the start, and the most panels that may still be open.
_PANELS, _MOST_OPEN = 64, 4000
#: Shares of the integral of |f|: a panel's error when it is done, a sum that is only float
#: noise, and the errors of the open panels (their root sum of squares) that make it unreliable.
_PANEL_ERROR, _NOISE, _UNRELIABLE = 1e-10, 1e-9, 3e-5


class Integral(NamedTuple):
    """What :func:`integral` found: the ``value``, and why it cannot be trusted (``problem``: the
    end of a sentence about the function, e.g. ``grows without bound near x = 0``)."""

    value: float
    problem: str | None = None


@np.errstate(all="ignore")
def integral(function: Evaluate, start: float, end: float) -> Integral:
    """The signed integral of ``function`` from ``start`` to ``end``. Panels are halved until
    both f and |f| settle, so jumps, steep parts and integrable singularities are summed
    correctly while the two sides of a pole cannot cancel. A singularity almost as strong as a
    pole (``abs(x)^-0.8``) is reported too: its value would be wrong in the third digit."""
    lo, hi = min(start, end), max(start, end)
    if lo == hi:
        return Integral(0.0)

    def sums(left: np.ndarray, width: float) -> np.ndarray:
        ys = function(left[:, None] + width * (_NODES + 1) / 2)
        lone = np.isnan(ys) & (np.isnan(ys).sum(axis=1, keepdims=True) == 1)   # a node exactly on a singularity
        ys = np.where(lone, np.nansum(ys, axis=1, keepdims=True) / (len(_NODES) - 1), ys)
        out = width / 2 * np.array([ys @ _WEIGHTS, np.abs(ys) @ _WEIGHTS])
        return np.where(np.isfinite(out), out, np.nan)

    width = (hi - lo) / _PANELS
    left = lo + width * np.arange(_PANELS)
    whole, done = sums(left, width), np.zeros(2)
    narrowest = 16 * np.finfo(float).eps * max(abs(lo), abs(hi))   # below it the nodes are one float (at most 43 halvings)
    while True:
        width /= 2
        halves = sums(np.column_stack([left, left + width]).ravel(), width).reshape(2, -1, 2)
        both = halves.sum(axis=2)
        error = np.abs(both - whole).max(axis=0)
        size = done[1] + np.nansum(both[1])
        is_open = ~(error <= _PANEL_ERROR * size)   # also where it is nan
        done += both[:, ~is_open].sum(axis=1)
        left, error, both, halves = left[is_open], error[is_open], both[:, is_open], halves[:, is_open]
        if not len(left) or 2 * len(left) > _MOST_OPEN or width < narrowest:
            break
        left, whole = np.column_stack([left, left + width]).ravel(), halves.reshape(2, -1)

    def near(k: int) -> str:
        return f"near x = {round(float(left[k]), 4 - math.floor(math.log10(hi - lo))) + 0.0:g}"

    if np.isnan(error).any():
        return Integral(math.nan, f"has no value {near(int(np.isnan(error).argmax()))}")
    value = float(done[0] + both[0].sum())
    problem = None
    if np.linalg.norm(error) > _UNRELIABLE * size:
        too_fast = 2 * len(left) > _MOST_OPEN
        problem = f"{'changes too fast' if too_fast else 'grows without bound'} {near(int(error.argmax()))}"
    if abs(value) <= _NOISE * size:
        value = 0.0
    return Integral(value if end >= start else -value, problem)


def slope_problem(function: MathExpression, x: float, span: float) -> str | None:
    """Why ``function`` has no slope at ``x`` (the end of a sentence about it, e.g. ``has a corner
    at x = 0``), else ``None``. The slopes to the left and to the right over 1e-4 to 1e-7 of
    ``span`` (the width of the plot) must show the problem at every step: a steep but smooth
    function settles at the small ones, and float noise is hidden at the large ones."""
    steps = span * np.array([1e-4, 1e-5, 1e-6, 1e-7])
    before, after, y = x - steps, x + steps, function.at(x)
    left, right = (y - function(before)) / (x - before), (function(after) - y) / (after - x)
    known = np.isfinite(left) & np.isfinite(right)
    if not known[2:].all():
        return f"has no value on one side of x = {x:g}"
    steepest, gap = np.maximum(np.abs(left), np.abs(right))[known], np.abs(right - left)[known]
    noise = 1e-14 * max(1.0, abs(y)) / steps[-1]

    def grows(values: np.ndarray, factor: float) -> bool:
        return bool(values[-1] > noise and (values[1:] > factor * values[:-1]).all())

    if grows(steepest, 8):
        return f"jumps at x = {x:g}"
    if grows(gap, 0.9) and (gap > 1e-3 * steepest).all():
        return f"has a corner at x = {x:g}"
    if grows(steepest, 1.2):
        return f"is vertical at x = {x:g}"
    return None


def split_definition(text: str) -> tuple[str | None, str]:
    """``("f", "x^2")`` for ``"f(x) = x^2"``, ``(None, "x^2")`` for ``"y = x^2"`` or ``"x^2"``."""
    match = _DEFINITION.match(text)
    if match is None:
        return None, text.strip()
    return match.group("name"), match.group("body").strip()


def _plain(text: str) -> str:
    for char, ascii_text in _UNICODE.items():
        text = text.replace(char, ascii_text)
    return text


def _tokens(text: str) -> list[tuple[str, str, int]]:
    """``(kind, text, column)`` tokens (kind ``num``, ``name``, ``op``, then ``end``)."""
    out: list[tuple[str, str, int]] = []
    pos = 0
    stripped = text.rstrip()
    while pos < len(stripped):
        match = _TOKEN.match(stripped, pos)
        if match is None or match.end() == pos:
            bad = stripped[pos:].lstrip()[:1]
            raise ValueError(f"{text!r}: unexpected {bad!r} at character {len(stripped) - len(stripped[pos:].lstrip()) + 1} (use numbers, x, + - * / ^, brackets and functions like sin(x))")
        kind = match.lastgroup or "op"
        out.append((kind, match.group(kind), match.start(kind) + 1))
        pos = match.end()
    out.append(("end", "", len(stripped) + 1))
    return out


def _found(text: str) -> str:
    return repr(text) if text else "the end"


class _Parser:
    """Recursive descent over the tokens; each rule returns a numpy closure."""

    def __init__(self, text: str, known: Mapping[str, MathExpression], slots: Mapping[str, int] | None = None, values: list[float] | None = None,
                 variable: str | None = VARIABLE) -> None:
        self.text, self.known = text, known
        self.tokens = _tokens(_plain(text))
        self.i = 0
        self.called: list[str] = []
        self.slots = dict(slots or {})   # parameter name -> index into values (a model's parameters)
        self.values = values if values is not None else []
        self.used: set[str] = set()
        self.variable = variable   # None: every name is a slot (a system of named variables)

    def peek(self) -> tuple[str, str, int]:
        return self.tokens[self.i]

    def take(self) -> tuple[str, str, int]:
        token = self.tokens[self.i]
        self.i += 1
        return token

    def fail(self, message: str) -> ValueError:
        return ValueError(f"{self.text!r}: {message}")

    def expect(self, op: str) -> None:
        kind, text, col = self.take()
        if (kind, text) != ("op", op):
            raise self.fail(f"expected {op!r} at character {col}, found {_found(text)}")

    def parse(self) -> Evaluate:
        if self.peek()[0] == "end":
            raise self.fail("the expression is empty")
        tree = self.sum()
        kind, text, col = self.peek()
        if kind != "end":
            raise self.fail(f"unexpected {text!r} at character {col}")
        return tree

    def sum(self) -> Evaluate:
        left = self.product()
        while self.peek()[:2] in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            right = self.product()
            left = (lambda a, b: lambda v: a(v) + b(v))(left, right) if op == "+" else (lambda a, b: lambda v: a(v) - b(v))(left, right)
        return left

    def _starts_factor(self) -> bool:
        kind, text, _ = self.peek()
        return kind in ("num", "name") or (kind, text) == ("op", "(")

    def product(self) -> Evaluate:
        left = self.unary()
        while True:
            kind, text, _ = self.peek()
            if (kind, text) in (("op", "*"), ("op", "/")):
                self.take()
                right = self.unary()
            elif self._starts_factor():  # an implicit product: 2x, 3(x + 1), x sin(x)
                text = "*"
                right = self.power()
            else:
                return left
            left = (lambda a, b: lambda v: a(v) * b(v))(left, right) if text == "*" else (lambda a, b: lambda v: a(v) / b(v))(left, right)

    def unary(self) -> Evaluate:
        if self.peek()[:2] == ("op", "-"):
            self.take()
            inner = self.unary()
            return lambda v: -inner(v)
        if self.peek()[:2] == ("op", "+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self) -> Evaluate:
        base = self.atom()
        if self.peek()[:2] in (("op", "^"), ("op", "**")):
            self.take()
            exponent = self.unary()  # right-associative; 2^-x
            return lambda v: np.power(base(v), exponent(v))
        return base

    def atom(self) -> Evaluate:
        kind, text, col = self.take()
        if kind == "num":
            value = float(text)
            return lambda v: np.full_like(v, value)
        if kind == "op" and text == "(":
            inner = self.sum()
            self.expect(")")
            return inner
        if kind == "name":
            return self.name(text, col)
        raise self.fail(f"expected a number, x, a function or '(' at character {col}, found {_found(text)}")

    def name(self, text: str, col: int) -> Evaluate:
        if self.variable is not None and text == self.variable:
            return lambda v: v
        if text in self.slots:
            index, values = self.slots[text], self.values
            self.used.add(text)
            return lambda v: np.full_like(v, values[index])
        if text in MATH_CONSTANTS:
            value = MATH_CONSTANTS[text]
            return lambda v: np.full_like(v, value)
        if text in MATH_FUNCTIONS or text in self.known:
            if self.peek()[:2] != ("op", "("):
                raise self.fail(f"{text} needs its argument in brackets: {text}(x)")
            self.take()
            args = [self.sum()]
            while self.peek()[:2] == ("op", ","):
                self.take()
                args.append(self.sum())
            self.expect(")")
            if text in self.known:
                if len(args) != 1:
                    raise self.fail(f"{text} takes one argument, got {len(args)}")
                self.called.append(text)
                inner, function = args[0], self.known[text]
                return lambda v: function(inner(v))
            count, numpy_function = MATH_FUNCTIONS[text]
            if len(args) != count:
                raise self.fail(f"{text} takes {count} argument{'s' if count > 1 else ''}, got {len(args)}")
            return (lambda f, a: lambda v: f(*(g(v) for g in a)))(numpy_function, args)
        names = [*([self.variable] if self.variable else []), *self.slots, *MATH_CONSTANTS, *MATH_FUNCTIONS, *self.known]
        close = difflib.get_close_matches(text, names, n=3, cutoff=0.6)
        hint = f" (did you mean {', '.join(close)}?)" if close else ""
        known = f"; functions defined before: {', '.join(self.known)}" if self.known else ""
        if self.variable is None:
            raise self.fail(f"unknown name {text!r} at character {col}{hint}; the names here are {', '.join(self.slots) or 'none'}, "
                            f"constants pi, e, tau, functions {', '.join(MATH_FUNCTIONS)}")
        params = f"; parameters {', '.join(self.slots)}" if self.slots else ""
        raise self.fail(f"unknown name {text!r} at character {col}{hint}; the variable is x{params}, constants pi, e, tau, functions {', '.join(MATH_FUNCTIONS)}{known}")


def parse_expression(text: str, known: Mapping[str, MathExpression] | None = None) -> MathExpression:
    """Compile ``text`` (an expression of ``x``) into an :class:`MathExpression`; ``known`` are the
    functions it may call by name. Raises ``ValueError`` naming the problem and where it is."""
    parser = _Parser(text, known or {})
    evaluate = parser.parse()
    return MathExpression(text.strip(), evaluate, tuple(dict.fromkeys(parser.called)))


_PARAMETER = re.compile(r"^[A-Za-z_]\w*$")


@dataclass(frozen=True)
class ModelExpression:
    """An expression of ``x`` and named ``parameters`` (a model to fit, e.g. ``a*exp(-x/tau) +
    c``): :meth:`__call__` evaluates it at ``xs`` for parameter ``values`` given in the order of
    ``parameters`` (``nan`` where undefined)."""

    text: str
    parameters: tuple[str, ...]
    evaluate: Evaluate = field(repr=False, compare=False)
    values: list[float] = field(repr=False, compare=False)

    def __call__(self, xs: np.ndarray | float, values: Sequence[float]) -> np.ndarray:
        """The model's values at ``xs`` for the parameter ``values``."""
        if len(values) != len(self.parameters):
            raise ValueError(f"{self.text!r} has {len(self.parameters)} parameters, got {len(values)} values")
        self.values[:] = [float(v) for v in values]
        x = np.asarray(xs, dtype=float)
        with np.errstate(all="ignore"):
            out = np.asarray(self.evaluate(x), dtype=float)
        out = np.broadcast_to(out, x.shape).astype(float)
        out[~np.isfinite(out)] = np.nan
        return out


def parse_model(text: str, parameters: Sequence[str]) -> ModelExpression:
    """Compile ``text``, an expression of ``x`` and the named ``parameters`` (identifiers other
    than ``x`` and the function names; a parameter may take a constant's name, e.g. ``tau``,
    which then means the parameter) into a :class:`ModelExpression`. Raises ``ValueError`` for a
    bad expression, a bad or repeated parameter name, or a parameter the expression does not
    use."""
    names = list(parameters)
    for name in names:
        if not _PARAMETER.match(name):
            raise ValueError(f"parameter name {name!r} is not a name (letters, digits, _)")
        if name == VARIABLE or name in MATH_FUNCTIONS:
            raise ValueError(f"parameter name {name!r} is taken (x is the variable; functions: {', '.join(MATH_FUNCTIONS)})")
        if names.count(name) > 1:
            raise ValueError(f"parameter {name!r} is named twice")
    values: list[float] = [0.0] * len(names)
    parser = _Parser(text, {}, {n: i for i, n in enumerate(names)}, values)
    evaluate = parser.parse()
    unused = [n for n in names if n not in parser.used]
    if unused:
        raise ValueError(f"{text.strip()!r}: the parameter{'s' if len(unused) > 1 else ''} {', '.join(unused)} {'are' if len(unused) > 1 else 'is'} not in the expression")
    return ModelExpression(text.strip(), tuple(names), evaluate, values)


@dataclass(frozen=True)
class SystemExpression:
    """An expression of several named variables (a right-hand side of a differential equation,
    ``-k*x - c*v``): :meth:`__call__` evaluates it for ``values`` given in the order of
    ``names`` (numbers, or equal-length arrays for many states at once); ``used`` are the names
    it reads."""

    text: str
    names: tuple[str, ...]
    used: frozenset[str]
    evaluate: Evaluate = field(repr=False, compare=False)
    values: list = field(repr=False, compare=False)

    def __call__(self, values: Sequence[float | np.ndarray]) -> np.ndarray:
        """The value(s) for ``values`` (``nan`` where undefined)."""
        if len(values) != len(self.names):
            raise ValueError(f"{self.text!r} has {len(self.names)} names, got {len(values)} values")
        self.values[:] = [np.asarray(v, dtype=float) for v in values]
        shape = np.broadcast_shapes(*(np.shape(v) for v in self.values)) if self.values else ()
        base = np.zeros(shape if shape else (1,))
        with np.errstate(all="ignore"):
            out = np.asarray(self.evaluate(base), dtype=float)
        out = np.broadcast_to(out, base.shape).astype(float)
        out[~np.isfinite(out)] = np.nan
        return out if shape else out[:1]

    def scalar(self, values: Sequence[float]) -> float:
        """The value for plain numbers, fast (for integrators; may be ``inf`` or ``nan``; call
        it inside ``np.errstate`` to silence warnings)."""
        self.values[:] = values
        return float(self.evaluate(_ONE)[0])


_ONE = np.zeros(1)


def parse_system(text: str, names: Sequence[str]) -> SystemExpression:
    """Compile ``text``, an expression of the named variables ``names`` (state variables,
    parameters, time; a name may take a constant's name, e.g. ``e``, which then means the
    variable; ``x`` is an ordinary name here), into a :class:`SystemExpression`. Raises
    ``ValueError`` for a bad expression or an unknown name (with did-you-mean)."""
    names = list(names)
    for name in names:
        if not _PARAMETER.match(name):
            raise ValueError(f"name {name!r} is not a name (letters, digits, _)")
        if name in MATH_FUNCTIONS:
            raise ValueError(f"name {name!r} is taken by a function ({', '.join(MATH_FUNCTIONS)})")
    values: list = [0.0] * len(names)
    parser = _Parser(text, {}, {n: i for i, n in enumerate(names)}, values, variable=None)
    evaluate = parser.parse()
    return SystemExpression(text.strip(), tuple(names), frozenset(parser.used), evaluate, values)


_SUPERSCRIPTS = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "()")
#: A complete integer exponent, bare or in brackets: not the start of ``2.5``, ``1e3`` or ``3^2``.
_INTEGER_EXPONENT = re.compile(r"\^(\(-?\d+\)|-?\d+)(?!\d|\.\d|\^|\.?[eE][+-]?\d)")


def pretty_expression(text: str) -> str:
    """``text`` as maths reads in a label: ``x^2`` -> ``x²`` (integer exponents only), ``*`` -> ``·``
    (dropped before a letter or a bracket after a number: ``2*x`` -> ``2x``), ``pi`` -> ``π``,
    ``sqrt`` -> ``√``, ``-`` -> ``−``."""
    out = re.sub(r"\s*\*\*\s*|\s*\^\s*", "^", text.strip())
    for name, symbol in (("pi", "π"), ("tau", "τ"), ("sqrt", "√")):   # first: in "π²" the ² is a word character
        out = re.sub(rf"\b{name}\b", symbol, out)
    out = _INTEGER_EXPONENT.sub(lambda m: m.group(1).translate(_SUPERSCRIPTS), out)
    out = re.sub(r"(\d)\s*\*\s*(?=[^\W\d_]|[√(])", r"\1", out)
    out = re.sub(r"\s*\*\s*", "·", out)
    return out.replace("-", "−")
