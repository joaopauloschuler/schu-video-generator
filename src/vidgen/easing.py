"""Easing curves shared by the scene types."""

from __future__ import annotations


def smoothstep(x: float) -> float:
    """3x² − 2x³ on 0..1 (clamped): eases in and out, flat at both ends."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def smooth_window(t: float, a: float, b: float) -> float:
    """0 before ``a``, 1 after ``b``, eased between (:func:`smoothstep`); a step at ``b`` when ``a`` is not before it."""
    return smoothstep((t - a) / (b - a)) if b > a else float(t >= b)


__all__ = ["smooth_window", "smoothstep"]
