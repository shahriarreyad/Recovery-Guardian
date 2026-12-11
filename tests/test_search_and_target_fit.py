"""Database Explorer search SQL and dataset target/foreign-key mapping (no Oracle needed)."""
import pytest

from src.database import table_registry as reg
from src.database.errors import AppError
from src.database.repository import search_clause
from src.dataset import mapper

PERF_COLS = ["StudentID", "Age", "Gender", "StudyTimeWeekly", "Absences", "Attendance", "GPA", "GradeClass"]
PERF_SAMPLES = {"StudentID": ["E3-001", "E3-002"]}


# ---------------------------------------------------------------- search
def test_empty_query_has_no_clause():
    assert search_clause("STUDENTS", "   ") == (None, {})


def test_text_search_covers_all_text_columns_case_insensitive():
    sql, params = search_clause("STUDENTS", "riya")
    for col in ("STUDENT_CODE", "FULL_NAME", "EMAIL", "PHONE", "STATUS"):
        assert f"UPPER({col}) LIKE :q" in sql
    assert "TO_CHAR(ADMISSION_DATE, 'YYYY-MM-DD') LIKE :q" in sql
    assert params == {"q": "%RIYA%"}


def test_whole_number_matches_id_foreign_keys_and_import():
    sql, params = search_clause("STUDENTS", "5")
    assert "STUDENT_ID = :qid" in sql and "DEPT_ID = :qid" in sql and "SOURCE_IMPORT_ID = :qid" in sql
    assert params["qid"] == 5


def test_decimal_matches_float_columns():
    sql, params = search_clause("STUDENTS", "3.64")
    assert "CGPA = :qnum" in sql and params["qnum"] == 3.64


def test_like_wildcards_are_escaped_and_value_is_bound():
    sql, params = search_clause("STUDENTS", "50%_x' OR 1=1 --")
    assert "50" not in sql and "OR 1=1" not in sql      # user text never reaches the SQL string
    assert params["q"] == "%50\\%\\_X' OR 1=1 --%"
    assert "ESCAPE '\\'" in sql


def test_single_field_search():
    sql, params = search_clause("STUDENTS", "3", field="dept_id")
    assert sql == "DEPT_ID = :qv" and params == {"qv": 3}
    sql, params = search_clause("STUDENTS", "Example.EDU", field="EMAIL")
    assert sql.startswith("UPPER(EMAIL) LIKE :q") and params["q"] == "%EXAMPLE.EDU%"


def test_single_field_search_rejects_bad_input():
    with pytest.raises(AppError):
        search_clause("STUDENTS", "abc", field="DEPT_ID")          # number column, text query
    with pytest.raises(AppError):
        search_clause("STUDENTS", "x", field="DROP TABLE")         # not a registry column
    with pytest.raises(AppError):
        search_clause("STUDENT_PERFORMANCE", "x", field="EXTRA_ATTRIBUTES")  # JSON is not searchable


def test_metadata_exposes_search_columns():
    meta = {t["name"]: t for t in reg.public_metadata()}
    assert "PHONE" in meta["STUDENTS"]["search_columns"]
    assert meta["STUDENTS"]["id_columns"] == ["STUDENT_ID", "DEPT_ID", "SOURCE_IMPORT_ID"]


# ---------------------------------------------------------------- target fit
def test_performance_file_recommends_student_performance():
    fit = mapper.target_fit(PERF_COLS, reg.TABLE_ORDER, PERF_SAMPLES)
    assert fit[0]["table"] == "STUDENT_PERFORMANCE" and fit[0]["recommended"]
    assert fit[0]["matched"] == 8
    students = next(f for f in fit if f["table"] == "STUDENTS")
    assert not students["importable"]
    assert set(students["missing_required"]) == {"DEPT_ID", "FULL_NAME", "EMAIL", "ADMISSION_DATE"}


def test_nothing_recommended_when_no_table_fits():
    fit = mapper.target_fit(["foo", "bar"], ["STUDENTS", "COURSES"])
    assert not any(f["recommended"] for f in fit)


# ---------------------------------------------------------------- FK safety
def test_external_student_id_is_not_mapped_to_oracle_key():
    by_src = {m["source_column"]: m for m in mapper.suggest(PERF_COLS, "STUDENT_PERFORMANCE", PERF_SAMPLES)}
    assert by_src["StudentID"]["target_column"] == "EXTERNAL_REF"


def test_text_ids_never_map_to_numeric_foreign_key():
    m = mapper.suggest(["StudentID"], "ENROLLMENTS", PERF_SAMPLES)[0]
    assert m["target_column"] is None


def test_numeric_foreign_key_is_suggested_but_needs_review():
    m = mapper.suggest(["StudentID"], "PAYMENTS", {"StudentID": ["12", "40"]})[0]
    assert m["target_column"] == "STUDENT_ID"
    assert m["confidence"] < 0.9 and "fk_review" in m["method"]
