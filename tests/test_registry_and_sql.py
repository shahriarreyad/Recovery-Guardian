"""Unit tests that need no database: value coercion, SQL splitting, schema/registry consistency."""
import re
from datetime import datetime
from pathlib import Path

import pytest

from src.database import table_registry as reg
from src.database.sqlfile import split_sql

ROOT = Path(__file__).resolve().parents[1]


def spec(**kw):
    base = reg.c("str")
    base.update(kw)
    return base


def test_int_coercion():
    assert reg.coerce_value(reg.c("int"), "12") == 12
    assert reg.coerce_value(reg.c("int"), "12.0") == 12
    with pytest.raises(reg.CoerceError) as e:
        reg.coerce_value(reg.c("int"), "12.5")
    assert e.value.code == "TYPE_MISMATCH"


def test_range_and_required():
    with pytest.raises(reg.CoerceError) as e:
        reg.coerce_value(reg.c("float", min=0, max=4), "4.5")
    assert e.value.code == "OUT_OF_RANGE"
    with pytest.raises(reg.CoerceError) as e:
        reg.coerce_value(reg.c("str", required=True), "  ")
    assert e.value.code == "REQUIRED_MISSING"
    assert reg.coerce_value(reg.c("enum", required=True, choices=["A"], default="A"), "") == "A"


def test_enum_case_insensitive_and_bad_value():
    s = reg.c("enum", choices=["ACTIVE", "DROPPED"])
    assert reg.coerce_value(s, "active") == "ACTIVE"
    with pytest.raises(reg.CoerceError) as e:
        reg.coerce_value(s, "gone")
    assert e.value.code == "BAD_ENUM"


def test_dates_with_order():
    d = reg.c("date")
    assert reg.coerce_value(d, "2024-03-05") == datetime(2024, 3, 5)
    assert reg.coerce_value(d, "05/03/2024", "DMY") == datetime(2024, 3, 5)
    assert reg.coerce_value(d, "03/05/2024", "MDY") == datetime(2024, 3, 5)
    with pytest.raises(reg.CoerceError):
        reg.coerce_value(d, "31/31/2024", "DMY")


def test_email_and_length():
    assert reg.coerce_value(spec(pattern="email", case="lower"), "A.B@Example.EDU") == "a.b@example.edu"
    with pytest.raises(reg.CoerceError):
        reg.coerce_value(spec(pattern="email"), "not-an-email")
    with pytest.raises(reg.CoerceError) as e:
        reg.coerce_value(spec(max_len=3), "abcd")
    assert e.value.code == "TOO_LONG"


def test_validate_record_students_dob_rule():
    clean, errors = reg.validate_record("STUDENTS", {
        "STUDENT_CODE": "221-15-00001", "DEPT_ID": 1, "FULL_NAME": "Test Student", "EMAIL": "t@example.edu",
        "ADMISSION_DATE": "2022-01-10", "DATE_OF_BIRTH": "2023-01-01"})
    assert "DATE_OF_BIRTH" in errors


def test_json_roundtrip():
    now = datetime(2025, 1, 2, 3, 4, 5, 123456)
    assert reg.from_json_value("timestamp", reg.to_json_value(now)) == now


def test_split_sql_handles_triggers():
    text = """-- comment
CREATE TABLE a (x NUMBER);
CREATE OR REPLACE TRIGGER t BEFORE INSERT ON a FOR EACH ROW
BEGIN
  :NEW.x := 1;
END;
/
INSERT INTO a VALUES (1);
"""
    stmts = split_sql(text)
    assert len(stmts) == 3
    assert stmts[0] == "CREATE TABLE a (x NUMBER)"
    assert stmts[1].endswith("END;")
    assert stmts[2] == "INSERT INTO a VALUES (1)"


def test_schema_file_parses():
    stmts = split_sql((ROOT / "data" / "schema.sql").read_text(encoding="utf-8"))
    tables = [s for s in stmts if s.upper().startswith("CREATE TABLE")]
    assert len(tables) == 23
    dropped = [s for s in split_sql((ROOT / "data" / "drop_all.sql").read_text(encoding="utf-8"))]
    assert len(dropped) == 23   # drop script covers every table
    assert sum(1 for s in stmts if "CREATE OR REPLACE TRIGGER" in s.upper()) == 15


def test_registry_matches_schema_columns():
    """Every registry column must exist in the DDL of its table (and vice versa)."""
    ddl = (ROOT / "data" / "schema.sql").read_text(encoding="utf-8")
    for table in reg.TABLE_ORDER:
        m = re.search(rf"CREATE TABLE {table.lower()} \((.*?)\n\);", ddl, re.S)
        assert m, table
        cols = {line.strip().split()[0].upper() for line in m.group(1).splitlines()
                if line.strip() and not line.strip().upper().startswith("CONSTRAINT")}
        assert cols == set(reg.column_names(table)), table
