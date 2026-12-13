"""Field parsers. Python 3.11+. No network or persistence."""

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import NamedTuple
from unicodedata import normalize
from zoneinfo import ZoneInfo

SH = ZoneInfo("Asia/Shanghai")
DEFAULT_SYNONYMS = Path(__file__).with_name("synonyms.yaml")


class Result(NamedTuple):
    value: object
    warnings: tuple[str, ...] = ()
    error: str | None = None
    precision: str | None = None


def _norm(raw):
    return "" if raw is None else normalize("NFKC", str(raw)).strip()


def clean_date(raw, *, today=None):
    """Return a Shanghai calendar date, preserving month-only precision."""
    text = _norm(raw)
    if not text:
        return Result(None)
    today = today or datetime.now(SH).date()
    precision = "day"
    warnings = []
    try:
        if isinstance(raw, datetime):
            d = raw.astimezone(SH).date() if raw.tzinfo else raw.date()
        elif isinstance(raw, date):
            d = raw
        elif re.fullmatch(r"\d{8}(?:[T\s].+)?", text):
            if len(text) == 8:
                d = datetime.strptime(text, "%Y%m%d").date()
            else:
                stamp = datetime.fromisoformat(text)
                d = stamp.astimezone(SH).date() if stamp.tzinfo else stamp.date()
        elif re.fullmatch(r"\d+(?:\.\d+)?", text) and not (
            isinstance(raw, str)
            and re.fullmatch(
                r"(?:(?:19|20|21)\d{2}\.\d{1,2}|\d{2}\.(?:0[1-9]|1[0-2]))", text
            )
        ):
            serial = int(Decimal(text))
            # Excel's serial 60 has no matching Gregorian date.
            if serial <= 0 or serial == 60:
                return Result(None, error="DATE_INVALID")
            d = date(1899, 12, 31) + timedelta(days=serial - int(serial > 60))
        else:
            clean = re.sub(r"日(?=\d{2}:)", "日 ", text)
            mt = re.fullmatch(
                r"(\d{2}|\d{4})年(\d{1,2})月(?:(\d{1,2})日)?(?:[T\s]+(.+))?", clean
            ) or re.fullmatch(
                r"(\d{2}|\d{4})[-./](\d{1,2})(?:[-./](\d{1,2}))?(?:[T\s]+(.+))?", clean
            )
            if not mt:
                raise ValueError("date syntax")
            y, m, day, clock = mt.groups()
            if len(y) == 2:
                warnings.append("DATE_AMBIGUOUS")
                y = "20" + y
            if day is None:
                if clock:
                    raise ValueError("month precision with time")
                precision = "month"
            d = date(int(y), int(m), int(day or "1"))
            if clock:
                dt = datetime.fromisoformat(d.isoformat() + "T" + clock)
                d = (dt.astimezone(SH) if dt.tzinfo else dt.replace(tzinfo=SH)).date()
        try:
            upper = today.replace(year=today.year + 5)
        except ValueError:
            upper = today.replace(year=today.year + 5, day=28)
        if not date(2000, 1, 1) <= d <= upper:
            warnings.append("DATE_OUT_OF_RANGE")
        return Result(d, tuple(warnings), precision=precision)
    except (ValueError, OverflowError, InvalidOperation):
        return Result(None, tuple(warnings), "DATE_INVALID")


def clean_amount_fen(raw):
    """Convert an exact input to integer fen. Reject inexact input types."""
    if raw is None:
        return Result(None)
    if isinstance(raw, Decimal):
        if not raw.is_finite() or raw.adjusted() > 4096:
            return Result(None, error="AMOUNT_INVALID")
        if raw.is_zero() or raw.adjusted() < -3:
            return Result(0)
        raw = format(raw, "f")
    if not isinstance(raw, (int, str)) or isinstance(raw, bool):
        return Result(None, error="AMOUNT_INVALID")
    text = _norm(raw)
    if re.search(r"\d\s+\d", text):
        return Result(None, error="AMOUNT_INVALID")
    s = re.sub(r"\s+", "", text)
    if not s:
        return Result(None)
    if re.search(r"\d(?:万元|元|万)?(?:[~～—–至到-])", s):
        return Result(None, error="AMOUNT_RANGE")
    s = re.sub(r"^\(([^()]+)\)(万元|万|元)$", r"(\1\2)", s)
    parens = s.startswith("(") and s.endswith(")")
    if parens:
        s = s[1:-1]
    if s.count("¥") > 1:
        return Result(None, error="AMOUNT_INVALID")
    s = s.removeprefix("¥")
    mt = re.fullmatch(
        r"([+-]?)¥?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(万元|万|元)?", s
    )
    if not mt:
        return Result(None, error="AMOUNT_INVALID")
    sign, number, unit = mt.groups()
    if sign and parens:
        return Result(None, error="AMOUNT_INVALID")
    with localcontext() as ctx:
        ctx.prec = max(28, len(number) + 9)
        scale = Decimal(1000000 if unit in ("万", "万元") else 100)
        amount = Decimal(number.replace(",", "")) * scale
        fen = int(amount.to_integral_value(rounding=ROUND_HALF_UP))
        return Result(-fen if sign == "-" or parens else fen)


def load_synonyms(path=DEFAULT_SYNONYMS):
    """Read a YAML 1.2 configuration written in its JSON-compatible subset."""
    config = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict):
        raise TypeError("expected a field mapping")
    table = {}
    for field, rows in config.items():
        if not isinstance(rows, dict):
            raise TypeError(f"expected a synonym mapping for {field}")
        table[field] = {}
        for key, aliases in rows.items():
            if not isinstance(aliases, list) or any(
                not isinstance(a, str) or not _norm(a) for a in aliases
            ):
                raise ValueError(
                    f"expected a list of non-empty aliases for {field}.{key}"
                )
            for word in (key, *aliases):
                norm = _norm(word).casefold()
                if table[field].setdefault(norm, key) != key:
                    raise ValueError(f"conflicting synonyms for {field}: {word}")
    return table


def clean_enum(raw, field, table, *, unknown=None):
    s = _norm(raw)
    if not s:
        return Result(None)
    value = table[field].get(s.casefold())
    if value is None:
        if unknown is not None:
            unknown[field, s] += 1
        return Result(None, ("ENUM_UNKNOWN",))
    return Result(value)


def clean_enum_batch(values, field, table):
    """Count unknown values within this field and batch only."""
    unknown = Counter()
    results = [clean_enum(v, field, table, unknown=unknown) for v in values]
    return results, [
        {"field": f, "value": v, "count": n} for (f, v), n in sorted(unknown.items())
    ]


def clean_bool(raw):
    s = _norm(raw).casefold()
    if s in ("是", "y", "√", "有", "1", "true"):
        return Result(True)
    if s in ("否", "n", "×", "无", "0", "false"):
        return Result(False)
    return Result(None, () if not s else ("BOOL_UNKNOWN",))


def clean_text(raw, *, limit=None, single_line=True):
    if raw is None:
        return Result(None)
    if limit is not None and limit < 0:
        raise ValueError("limit must be nonnegative")
    s = re.sub(r"[\ufeff\u200b-\u200d\u2060\u00a0]", "", str(raw))
    if single_line:
        s = re.sub(r"[\r\n\u2028\u2029]+", "", s)
    if limit is not None and len(s) > limit:
        return Result(s[:limit], ("TEXT_TRUNCATED",))
    return Result(s)
