from datetime import date

from cleaners import (
    clean_amount_fen,
    clean_bool,
    clean_date,
    clean_enum_batch,
    clean_text,
    load_synonyms,
)

assert clean_date(61).value == date(1900, 3, 1)
assert clean_amount_fen("1,234.56万").value == 1234560000
assert clean_bool("√").value is True
assert clean_text("\ufeff甲\n乙").value == "甲乙"
rows, unknown = clean_enum_batch(["正常", "待核", "待核"], "status", load_synonyms())
assert rows[0].value == "active" and rows[1].warnings == ("ENUM_UNKNOWN",)
assert unknown == [{"field": "status", "value": "待核", "count": 2}]
print("5/5 OK")
