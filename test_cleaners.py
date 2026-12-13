from datetime import UTC, date, datetime

import pytest

from cleaners import (
    clean_amount_fen,
    clean_bool,
    clean_date,
    clean_enum,
    clean_enum_batch,
    clean_text,
    load_synonyms,
)

TABLE = load_synonyms()
TODAY = date(2026, 12, 13)


@pytest.mark.parametrize(
    "src,expected",
    [
        (1, "1900-01-01"),
        (32, "1900-02-01"),
        (59, "1900-02-28"),
        (61, "1900-03-01"),
        (62, "1900-03-02"),
        (367, "1901-01-01"),
        (25569, "1970-01-01"),
        (36526, "2000-01-01"),
        ("45292.5", "2024-01-01"),
        ("2024.2.29", "2024-02-29"),
        ("2024/02/29", "2024-02-29"),
        ("2024年2月29日", "2024-02-29"),
        ("20240229", "2024-02-29"),
        ("2024-2-9", "2024-02-09"),
        ("2024-02-29T23:30:00Z", "2024-03-01"),
        ("2024-02-29 17:00:00-03:00", "2024-03-01"),
        ("2024-01-01 22:04:00.123", "2024-01-01"),
        ("2024年3月1日 08:00", "2024-03-01"),
        (datetime(2024, 1, 1, 20, tzinfo=UTC), "2024-01-02"),
        (date(2024, 1, 2), "2024-01-02"),
    ],
)
def test_dates(src, expected):
    result = clean_date(src, today=TODAY)
    assert result.value == date.fromisoformat(expected) and result.precision == "day"


@pytest.mark.parametrize(
    "src",
    [
        0,
        60,
        "60.75",
        "2025.2.29",
        "2023-02-30",
        "20241301",
        "not a date",
        "2024-01-01 28:00",
    ],
)
def test_bad_dates(src):
    assert clean_date(src, today=TODAY).error == "DATE_INVALID"


@pytest.mark.parametrize("src", ["2024-01", "2024/1", "2024年1月", "2024.01"])
def test_month(src):
    r = clean_date(src, today=TODAY)
    assert (r.precision, r.value) == ("month", date(2024, 1, 1))


@pytest.mark.parametrize(
    "src,warning",
    [
        ("24-1-1", "DATE_AMBIGUOUS"),
        ("23/1", "DATE_AMBIGUOUS"),
        ("1999-12-31", "DATE_OUT_OF_RANGE"),
        ("2031-12-14", "DATE_OUT_OF_RANGE"),
    ],
)
def test_warning(src, warning):
    assert warning in clean_date(src, today=TODAY).warnings


@pytest.mark.parametrize(
    "src,fen",
    [
        ("1,234.56万", 1234560000),
        ("￥１，０００．０５万元", 1000050000),
        ("¥12元", 1200),
        ("2.005", 201),
        ("（1.995元）", -200),
        ("(¥0.005)", -1),
        ("１．２万元", 1200000),
        ("1,234元", 123400),
        ("-0.005", -1),
        ("0.004", 0),
        ("1万", 1000000),
        ("0", 0),
        (0, 0),
        ("  ", None),
        (None, None),
        ("1234567890123456.78", 123456789012345678),
    ],
)
def test_amount(src, fen):
    r = clean_amount_fen(src)
    assert r.error is None and r.value == fen
    assert r.value is None or type(r.value) is int


@pytest.mark.parametrize("src", ["5-7万元", "1万至3万", "¥2~3", "4到5", "1,200—3,000"])
def test_range(src):
    assert clean_amount_fen(src).error == "AMOUNT_RANGE"


@pytest.mark.parametrize(
    "src,val",
    [
        ("是", True),
        ("否", False),
        ("Y", True),
        ("n", False),
        ("√", True),
        ("×", False),
        ("有", True),
        ("无", False),
        (1, True),
        (0, False),
        ("１", True),
        ("0", False),
        ("", None),
        ("待定", None),
    ],
)
def test_bool(src, val):
    assert clean_bool(src).value is val


@pytest.mark.parametrize(
    "src,val",
    [
        ("在籍", "active"),
        ("ACTIVE", "active"),
        ("暂停", "suspended"),
        ("冻结", "suspended"),
        ("退出", "churned"),
        ("退会", "churned"),
        (" 待核对 ", None),
        (None, None),
    ],
)
def test_enum(src, val):
    assert clean_enum(src, "status", TABLE).value == val


def test_batch():
    r, summary = clean_enum_batch(
        ["正常", "无状态", "无状态 ", "  ", "未知"], "status", TABLE
    )
    assert r[0].value == "active" and r[0].warnings == ()
    assert all(r[i].warnings == ("ENUM_UNKNOWN",) for i in (1, 2, 4))
    assert r[3].value is None and r[3].warnings == ()
    assert summary == [
        {"field": "status", "value": "无状态", "count": 2},
        {"field": "status", "value": "未知", "count": 1},
    ]


@pytest.mark.parametrize(
    "src,val",
    [
        ("a\u200bb", "ab"),
        ("零\u200d宽", "零宽"),
        ("\ufeffA", "A"),
        ("a\xa0b", "ab"),
        ("a\r\nb", "ab"),
        ("a\u2060c", "ac"),
        (None, None),
        ("", ""),
    ],
)
def test_text(src, val):
    assert clean_text(src).value == val


def test_cut():
    assert clean_text("甲乙丙", limit=2).warnings == ("TEXT_TRUNCATED",)
    assert clean_text("甲乙丙", limit=2).value == "甲乙"
    assert clean_text("a\nb", single_line=False).value == "a\nb"
