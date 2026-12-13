"""Regression checks for formats that are easy to mix up."""

import json
from datetime import date
from decimal import Decimal

import pytest

from cleaners import (
    clean_amount_fen,
    clean_date,
    clean_enum,
    clean_enum_batch,
    clean_text,
    load_synonyms,
)


@pytest.mark.parametrize(
    "source,expected",
    [
        ("20241231T21:00:00Z", date(2025, 1, 1)),
        ("2025年1月1日00:05:00+09:00", date(2024, 12, 31)),
        ("2024/2/29 23:00:00-06:00", date(2024, 3, 1)),
        (Decimal("45292.99"), date(2024, 1, 1)),
        (Decimal("24.01"), date(1900, 1, 24)),
    ],
)
def test_date_conversions(source, expected):
    result = clean_date(source, today=date(2024, 1, 1))
    assert result.value == expected
    assert result.precision == "day"


def test_ambiguous_month():
    result = clean_date("24.01", today=date(2024, 1, 1))
    assert result.value == date(2024, 1, 1)
    assert result.precision == "month"
    assert result.warnings == ("DATE_AMBIGUOUS",)


@pytest.mark.parametrize(
    "source,expected",
    [
        ("1999-12-31", True),
        ("2000-01-01", False),
        ("2029-02-28", False),
        ("2029-03-01", True),
    ],
)
def test_window_from_leap_day(source, expected):
    result = clean_date(source, today=date(2024, 2, 29))
    assert ("DATE_OUT_OF_RANGE" in result.warnings) is expected


@pytest.mark.parametrize(
    "source,expected",
    [
        ("(1,000)元", -100000),
        ("（１，０００．０５）万元", -1000050000),
        (Decimal("1.005"), 101),
        (Decimal("-0.005"), -1),
        (Decimal("1E-7"), 0),
        (" -￥ 0.005 元 ", -1),
        ("0.0000005万", 1),
    ],
)
def test_currency_cases(source, expected):
    result = clean_amount_fen(source)
    assert result.error is None and result.value == expected
    assert type(result.value) is int


@pytest.mark.parametrize(
    "source",
    [
        "1 2",
        "1,23.45元",
        "¥¥12",
        "(-12)",
        "1万元元",
        True,
        Decimal("NaN"),
        Decimal("Infinity"),
        1.1,
    ],
)
def test_invalid_amount(source):
    result = clean_amount_fen(source)
    assert result.error == "AMOUNT_INVALID" and result.value is None


def test_ambiguity_never_leaks_between_fields_or_batches():
    table = load_synonyms()
    assert clean_enum("升级", "tier", table).value == "plus"
    _, counts = clean_enum_batch(["升级", " 升级 "], "status", table)
    assert counts == [{"field": "status", "value": "升级", "count": 2}]
    _, other = clean_enum_batch(["升级"], "tier", table)
    assert other == []
    _, next_batch = clean_enum_batch(["升级"], "status", table)
    assert next_batch[0]["count"] == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"status": {"a": ["Foo"], "b": ["ＦＯＯ"]}},
        {"status": {"a": "text"}},
        {"status": {"a": [" "]}},
    ],
)
def test_bad_config(tmp_path, bad):
    path = tmp_path / "config.yaml"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        load_synonyms(path)


def test_strip_before_counting():
    result = clean_text("\ufeff甲\u200b乙\xa0\r\n丙", limit=2)
    assert result.value == "甲乙" and result.warnings == ("TEXT_TRUNCATED",)
    assert clean_text("甲乙", limit=2).warnings == ()
    assert clean_text("甲", limit=0).value == ""
    with pytest.raises(ValueError):
        clean_text("甲", limit=-1)
