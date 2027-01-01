"""JSON in and out for everything that touches the wire or the journal.

A thin layer over the standard library. It exists so every caller gets the same strict rules:

* output is compact UTF-8 bytes, and always valid JSON: NaN and infinities become ``null``;
* input that is not strict JSON (``NaN``, numbers that overflow, bad UTF-8, unpaired surrogates, absurd
  nesting) raises :class:`JSONDecodeError`, never some other exception that a reader loop would not catch.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime, time
from enum import Enum
from json import JSONDecodeError
from typing import Any

__all__ = ["JSONDecodeError", "dumps", "loads"]

_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")


def dumps(
    obj: Any,
    *,
    default: Callable[[Any], Any] | None = None,
    sort_keys: bool = False,
    indent: int | None = None,
) -> bytes:
    """Encode ``obj``. ``default`` handles types that are neither JSON nor in :func:`_native`."""

    def fallback(value: Any) -> Any:
        native = _native(value)
        if native is not value:
            return native
        if default is not None:
            return default(value)
        raise TypeError(f"Type is not JSON serializable: {type(value).__name__}")

    def encode(value: Any) -> str:
        return json.dumps(
            value,
            default=fallback,
            sort_keys=sort_keys,
            indent=indent,
            separators=(",", ":") if indent is None else (",", ": "),
            ensure_ascii=False,
            allow_nan=False,
        )

    try:
        text = encode(obj)
    except ValueError:  # a non-finite float somewhere; rare, so only then pay for the walk
        text = encode(_finite(obj, fallback))
    return text.encode()


def loads(data: str | bytes | bytearray) -> Any:
    """Decode strict JSON. Every malformed input raises :class:`JSONDecodeError`."""
    try:
        text = data if isinstance(data, str) else data.decode()
    except UnicodeDecodeError as exc:
        raise JSONDecodeError("invalid UTF-8", "", 0) from exc
    try:
        value = json.loads(text, parse_constant=_reject_constant, parse_float=_parse_float)
        if _SURROGATE_ESCAPE.search(text):
            json.dumps(value, ensure_ascii=False).encode()  # raises on an unpaired surrogate
    except JSONDecodeError:
        raise
    except (ValueError, RecursionError) as exc:
        raise JSONDecodeError(str(exc) or type(exc).__name__, text, 0) from exc
    return value


def _native(value: Any) -> Any:
    """Types written in their natural form without the caller asking; anything else comes back unchanged."""
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
    return value


def _finite(value: Any, fallback: Callable[[Any], Any]) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if value is None or isinstance(value, str | int):
        return value
    if isinstance(value, dict):
        return {k: _finite(v, fallback) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_finite(v, fallback) for v in value]
    return _finite(fallback(value), fallback)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def _parse_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("number out of range")
    return value
