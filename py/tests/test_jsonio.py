"""The JSON layer: strict in, always valid out."""

from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import UTC, date, datetime
from enum import Enum, StrEnum
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from susq import jsonio


class Side(StrEnum):
    YES = "yes"


class Level(Enum):
    LOW = 1


@dataclasses.dataclass(slots=True)
class Fill:
    price: float
    when: datetime


_scalars = st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False)
_text = st.text(st.characters(exclude_categories=["Cs"]))
_json = st.recursive(
    _scalars | _text, lambda inner: st.lists(inner) | st.dictionaries(_text, inner), max_leaves=20
)


@given(_json)
def test_round_trips(value: Any) -> None:
    assert jsonio.loads(jsonio.dumps(value)) == value
    assert jsonio.loads(jsonio.dumps(value, indent=2, sort_keys=True)) == value


def test_output_is_compact_utf8_bytes() -> None:
    assert jsonio.dumps({"b": [1, 2.5], "a": "é"}) == '{"b":[1,2.5],"a":"é"}'.encode()
    assert jsonio.dumps({"b": 1, "a": 2}, sort_keys=True) == b'{"a":2,"b":1}'
    assert jsonio.dumps({"a": [1]}, indent=2) == b'{\n  "a": [\n    1\n  ]\n}'


def test_non_finite_numbers_become_null() -> None:
    nan, inf = float("nan"), float("inf")
    when = datetime(2026, 10, 1, tzinfo=UTC)
    value = {"mid": nan, "levels": (inf, 1.5), "fill": Fill(-inf, when), "other": {1}}
    assert json.loads(jsonio.dumps(value, default=str)) == {
        "mid": None,
        "levels": [None, 1.5],
        "fill": {"price": None, "when": "2026-10-01T00:00:00+00:00"},
        "other": "{1}",
    }


def test_native_types_win_over_the_callers_default() -> None:
    uid = uuid.UUID(int=1)
    value = [datetime(2026, 10, 1, 9, 30, tzinfo=UTC), date(2026, 10, 1), uid, Side.YES, Level.LOW]
    assert jsonio.loads(jsonio.dumps(value, default=str)) == [
        "2026-10-01T09:30:00+00:00",
        "2026-10-01",
        str(uid),
        "yes",
        1,
    ]


def test_unknown_types_need_a_default() -> None:
    with pytest.raises(TypeError, match="set"):
        jsonio.dumps({"x": {1}})
    assert jsonio.dumps({"x": {1}}, default=list) == b'{"x":[1]}'


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{",
        "[1,]",
        "NaN",
        "[-Infinity]",
        "[1e999]",
        r'"\ud800"',
        "\ufeff{}",
        "9" * 5000,
        "[" * 200_000 + "]" * 200_000,
        b'"\xff"',
    ],
    ids=lambda bad: ascii(bad[:12]),
)
def test_every_malformed_input_raises_the_one_error(bad: str | bytes) -> None:
    with pytest.raises(jsonio.JSONDecodeError):
        jsonio.loads(bad)


def test_paired_surrogates_are_fine() -> None:
    assert jsonio.loads(r'"\ud83d\ude00"') == "\U0001f600"
