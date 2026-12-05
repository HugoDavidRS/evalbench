"""Formato de porcentajes compartido por la terminal y los reportes."""

from __future__ import annotations


def pct(x: float) -> str:
    return f"{x * 100:.1f} %"


def pp(x: float) -> str:
    return f"{x * 100:+.1f} pp"
