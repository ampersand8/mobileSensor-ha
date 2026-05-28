"""Tests for the pure helpers in sensor.py."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.mobilesensor.sensor import (
    _extract_value,
    _parse_hms_to_seconds,
    _parse_iso_timestamp,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("42", 42.0),
        ("temperature: 23.5°C", 23.5),
        ("-7.3", -7.3),
        ("+1.5", 1.5),
        ("no digits here", None),
        ("", None),
        ("rev 2 v3", 2.0),  # first match wins
    ],
)
def test_extract_value(text: str, expected: float | None) -> None:
    assert _extract_value(text) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("00:00:10", 10),
        ("01:02:03", 3723),
        ("10:00", 600),
        ("", None),
        (None, None),
        ("garbage", None),
        ("1:2:3:4", None),
    ],
)
def test_parse_hms_to_seconds(value: str | None, expected: int | None) -> None:
    assert _parse_hms_to_seconds(value) == expected


def test_parse_iso_timestamp_naive_becomes_utc() -> None:
    assert _parse_iso_timestamp("2026-05-28T12:34:56") == datetime(
        2026, 5, 28, 12, 34, 56, tzinfo=UTC
    )


def test_parse_iso_timestamp_with_z_suffix() -> None:
    assert _parse_iso_timestamp("2026-05-28T12:34:56Z") == datetime(
        2026, 5, 28, 12, 34, 56, tzinfo=UTC
    )


def test_parse_iso_timestamp_invalid_returns_none() -> None:
    assert _parse_iso_timestamp("not a date") is None
    assert _parse_iso_timestamp(None) is None
    assert _parse_iso_timestamp("") is None
