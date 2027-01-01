"""Adapter implementations behind the canonical verb contract."""

from __future__ import annotations

from .base import Adapter
from .mock import MockAdapter

__all__ = ["Adapter", "MockAdapter"]
