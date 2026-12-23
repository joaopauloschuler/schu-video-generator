"""Distributions known only inside a window ``[lo, hi]``: the probability of the window and the
maximum-likelihood parameters of the values in it, for the distribution given that a value lies
in the window (truncated normal, exponential and Poisson). A limit may be infinite: that side is
not cut. Probabilities are returned as logarithms and never as differences of two CDFs, so a
window far in a tail keeps its precision."""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import cache

import numpy as np

from vidgen.errors import VidgenError

_LOG_ROOT_TAU = 0.5 * math.log(2.0 * math.pi)
_NEWTON_STEPS = 100


def _too_flat(kind: str, lo: float, hi: float) -> VidgenError:
    span = f"above {lo:g}" if hi == math.inf else f"below {hi:g}" if lo == -math.inf else f"between {lo:g} and {hi:g}"
    return VidgenError(f"the values {span} do not determine {kind}: they fall off too little there; widen the range (range, bin_range)")


@cache
def _quadrature() -> tuple[np.ndarray, np.ndarray]:
    """Gauss–Legendre nodes and weights on [0, 1]."""
    x, w = np.polynomial.legendre.leggauss(120)
    return (x + 1.0) / 2.0, w / 2.0


# ----- normal -----------------------------------------------------------------------------------


def _normal_window(mu: float, sigma: float, lo: float, hi: float) -> tuple[float, np.ndarray, np.ndarray]:
    """log P(lo ≤ X ≤ hi), and points with probabilities (sum 1) that integrate over the
    truncated normal. The density is taken relative to its largest value in the window, over
    the part where it is above e⁻⁵⁰ of it."""
    top = min(max(mu, lo), hi)
    away = abs(top - mu)
    reach = 100.0 * sigma**2 / (math.hypot(away, 10.0 * sigma) + away)
    a, b = max(lo, top - reach), min(hi, top + reach)
    nodes, weights = _quadrature()
    x = a + (b - a) * nodes
    p = weights * np.exp(-(x - top) * (x + top - 2.0 * mu) / (2.0 * sigma**2))
    mass = float(p.sum())
    log_p = -0.5 * (away / sigma) ** 2 + math.log(mass * (b - a) / sigma) - _LOG_ROOT_TAU
    return log_p, x, p / mass


def normal_log_probability(mu: float, sigma: float, lo: float, hi: float) -> float:
    """log P(lo ≤ X ≤ hi) of a normal distribution."""
    return 0.0 if lo == -math.inf and hi == math.inf else _normal_window(mu, sigma, lo, hi)[0]


def fit_normal(values: np.ndarray, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
    """``([μ, σ], covariance)``. Newton's method in the natural parameters (μ/σ², −1/2σ²), where
    the likelihood is concave, on values standardised by their own mean and SD; refused when the
    second one is not negative by more than its standard error."""
    centre, spread = float(values.mean()), float(values.std())
    if spread <= 0:
        raise VidgenError("a normal fit needs values that differ")
    a, b = (lo - centre) / spread, (hi - centre) / spread

    def loss(theta: np.ndarray) -> float:
        """−log-likelihood per value (their mean is 0 and their variance 1)."""
        if theta[1] >= 0:
            return math.inf
        mu, sigma = _mean_and_sd(theta)
        return (mu**2 + 1.0) / (2.0 * sigma**2) + math.log(sigma) + _normal_window(mu, sigma, a, b)[0]

    theta = np.array([0.0, -0.5])
    for _ in range(_NEWTON_STEPS):
        mu, sigma = _mean_and_sd(theta)
        _, x, p = _normal_window(mu, sigma, a, b)
        moments = np.array([p @ x, p @ x**2])
        deviations = np.array([x - moments[0], x**2 - moments[1]])
        information = (deviations * p) @ deviations.T
        gradient = np.array([0.0, 1.0]) - moments
        try:
            step = np.linalg.solve(information, gradient)
        except np.linalg.LinAlgError:
            break
        decrement = float(gradient @ step)
        if not math.isfinite(decrement):
            break
        if decrement < 1e-20:
            covariance = np.linalg.inv(information) / len(values)
            if -theta[1] <= math.sqrt(covariance[1, 1]):
                break
            jacobian = np.array([[sigma**2, 2.0 * mu * sigma**2], [0.0, sigma**3]])
            return np.array([centre + spread * mu, spread * sigma]), spread**2 * jacobian @ covariance @ jacobian.T
        size = 1.0
        if decrement > 1e-9:   # below, the loss changes by less than its round-off
            start = loss(theta)
            while size > 1e-9 and loss(theta + size * step) > start - 1e-4 * size * decrement:
                size /= 2.0
        theta = theta + size * step
        if theta[1] >= 0:
            break
    raise _too_flat("a normal distribution", lo, hi)


def _mean_and_sd(theta: np.ndarray) -> tuple[float, float]:
    return float(-theta[0] / (2.0 * theta[1])), float(1.0 / math.sqrt(-2.0 * theta[1]))


# ----- exponential ------------------------------------------------------------------------------


def exponential_log_probability(rate: float, lo: float, hi: float) -> float:
    """log P(lo ≤ X ≤ hi) of an exponential distribution (0 for the whole half line)."""
    lo = max(lo, 0.0)
    if hi <= lo:
        return -math.inf
    return -rate * lo + (0.0 if hi == math.inf else math.log(-math.expm1(-rate * (hi - lo))))


def fit_exponential(values: np.ndarray, lo: float, hi: float) -> tuple[float, float]:
    """``(λ, standard error)``: 1 / (mean − lo) without an upper cut; with one, the λ whose
    truncated mean is the values', refused when λ is not above its standard error."""
    lo = max(lo, 0.0)
    n, excess = len(values), float(values.mean()) - lo
    if excess <= 0:
        raise VidgenError(f"an exponential fit needs values above {lo:g}")
    if hi == math.inf:
        return 1.0 / excess, 1.0 / excess / math.sqrt(n)
    width = hi - lo
    share = excess / width
    if share >= 0.5:
        raise _too_flat("an exponential distribution", lo, hi)
    # u = λ × width; the truncated mean is width × (1/u − 1/(eᵘ − 1)), falling from width/2
    u = _bisect(lambda u: share - 1.0 / u - math.exp(-u) / math.expm1(-u), 1e-4, 1.0 / share)
    information = 1.0 / u**2 - math.exp(-u) / math.expm1(-u) ** 2
    if information <= 0 or u * math.sqrt(n * information) <= 1.0:
        raise _too_flat("an exponential distribution", lo, hi)
    return u / width, 1.0 / (width * math.sqrt(n * information))


# ----- Poisson ----------------------------------------------------------------------------------


def poisson_log_pmf(k: np.ndarray, mu: float) -> np.ndarray:
    """log P(K = k) at whole numbers k ≥ 0."""
    log_factorial = np.vectorize(lambda v: math.lgamma(v + 1.0))(k) if k.size else k
    return k * math.log(max(mu, 1e-300)) - mu - log_factorial


def _poisson_window(mu: float, lo: float, hi: float) -> tuple[float, np.ndarray, np.ndarray]:
    """log P(lo ≤ K ≤ hi), the whole numbers of the window and their probabilities in it."""
    first = max(math.ceil(lo - 1e-9), 0) if lo > 0 else 0
    if hi == math.inf:   # far enough above both the mean and the window's low end to leave nothing out
        high = max(mu, first)
        last = math.ceil(high + 12.0 * math.sqrt(high)) + 60
    else:
        last = math.floor(hi + 1e-9)
    k = np.arange(first, last + 1, dtype=float)
    log_p = poisson_log_pmf(k, mu)
    peak = float(log_p.max())
    p = np.exp(log_p - peak)
    mass = float(p.sum())
    return peak + math.log(mass), k, p / mass


def poisson_log_probability(mu: float, lo: float, hi: float) -> float:
    """log P(lo ≤ K ≤ hi) of a Poisson distribution over whole numbers."""
    return 0.0 if lo <= 0 and hi == math.inf else _poisson_window(mu, lo, hi)[0]


def fit_poisson(values: np.ndarray, lo: float, hi: float) -> tuple[float, float]:
    """``(μ, standard error)``: the μ whose truncated mean is the values'; refused when every
    value sits at one end of the window."""
    mean = float(values.mean())
    first = math.ceil(max(lo, 0.0) - 1e-9)
    if mean <= first or (hi < math.inf and mean >= math.floor(hi + 1e-9)):
        raise VidgenError(f"a Poisson fit cannot tell μ: every value in the range is {mean:g}, at its end; widen the range (range, bin_range)")

    def excess(log_mu: float) -> float:
        _, k, p = _poisson_window(math.exp(log_mu), lo, hi)
        return float(p @ k) - mean

    low = high = math.log(mean)
    while excess(low) > 0:
        low -= 1.0
    while excess(high) < 0:
        high += 1.0
    mu = math.exp(_bisect(excess, low, high))
    _, k, p = _poisson_window(mu, lo, hi)
    variance = float(p @ (k - mean) ** 2)
    return mu, mu / math.sqrt(len(values) * variance)


def _bisect(rising: Callable[[float], float], low: float, high: float) -> float:
    """The zero of a rising function between ``low`` and ``high`` (the nearer end without one)."""
    for _ in range(200):
        middle = (low + high) / 2.0
        if not low < middle < high:
            break
        if rising(middle) < 0:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


__all__ = [
    "exponential_log_probability", "fit_exponential", "fit_normal", "fit_poisson",
    "normal_log_probability", "poisson_log_pmf", "poisson_log_probability",
]
