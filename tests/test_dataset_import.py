"""Dataset import tests (no Oracle needed): file checks, profiling, mapping and row validation.

Covers the required cases: valid CSV, valid XLSX, invalid format, empty dataset,
missing columns, duplicates, incorrect data types, large dataset.
Database-dependent cases (connection failure, rollback, backup/recovery after import,
FK integrity after recovery) are in test_integration_oracle.py.
"""
import json
from datetime import datetime

import pandas as pd
import pytest

from src.database.errors import AppError
from src.dataset import mapper, preview, validator

PERF_CSV = "StudentID,Age,Gender,StudyTimeWeekly,Absences,GPA,GradeClass,ParentalSupport\n" \
           "1001,17,1,19.8,7,2.93,2,2\n1002,18,0,15.4,0,3.04,1,1\n1003,15,0,4.2,26,0.11,4,2\n"


def write(tmp_path, name, content, binary=False):
    p = tmp_path / name
    (p.write_bytes if binary else p.write_text)(content)
    return p


def refs_empty():
    return {"fk_sets": {"STUDENT_ID": set(), "DEPT_ID": {1, 2}},
            "dept_lookup": {"ids": {1, 2}, "names": {"CSE": 1, "COMPUTER SCIENCE AND ENGINEERING": 1, "EEE": 2}},
            "existing_keys": []}


# 1. valid CSV
def test_valid_csv(tmp_path):
    p = write(tmp_path, "perf.csv", PERF_CSV)
    info = validator.check_file(p, "csv")
    assert info["detected_type"] == "CSV" and info["delimiter"] == ","
    df = preview.read_dataframe(p, "CSV", info["encoding"], info["delimiter"])
    prof = preview.profile(df)
    assert prof["total_rows"] == 3 and prof["total_columns"] == 8
    assert next(c for c in prof["columns"] if c["name"] == "GPA")["inferred_type"] == "decimal"
    assert df["StudentID"].iloc[0] == "1001"   # read as text


# 2. valid XLSX
def test_valid_xlsx(tmp_path):
    p = tmp_path / "perf.xlsx"
    pd.DataFrame({"StudentID": ["1", "2"], "GPA": ["3.1", "2.5"]}).to_excel(p, index=False)
    info = validator.check_file(p, "xlsx")
    assert info["detected_type"] == "XLSX"
    df = preview.read_dataframe(p, "XLSX")
    assert list(df.columns) == ["StudentID", "GPA"] and len(df) == 2


# 3. invalid format
def test_invalid_formats(tmp_path):
    with pytest.raises(AppError) as e:
        validator.check_file(write(tmp_path, "x.exe", "MZ"), "exe")
    assert e.value.code == "INVALID_FILE_TYPE"
    with pytest.raises(AppError) as e:
        validator.check_file(write(tmp_path, "fake.csv", b"MZ\x00\x00binary", binary=True), "csv")
    assert e.value.code == "INVALID_FILE_CONTENT"
    with pytest.raises(AppError) as e:
        validator.check_file(write(tmp_path, "fake.xlsx", "just text"), "xlsx")
    assert e.value.code == "INVALID_FILE_CONTENT"


# 4. empty dataset
def test_empty_file(tmp_path):
    with pytest.raises(AppError) as e:
        validator.check_file(write(tmp_path, "empty.csv", ""), "csv")
    assert e.value.code == "EMPTY_DATASET"
    p = write(tmp_path, "header.csv", "a,b\n")
    assert len(preview.read_dataframe(p, "CSV")) == 0


# 5. missing required columns -> INCOMPATIBLE (nothing is invented)
def test_missing_required_columns_incompatible():
    maps = mapper.suggest(["StudentID", "GPA", "Age"], "STUDENTS")
    comp = validator.compatibility("STUDENTS", maps)
    assert comp["status"] == "INCOMPATIBLE"
    assert "FULL_NAME" in comp["missing_required"] and "EMAIL" in comp["missing_required"]


def test_mapping_suggestions_for_performance_dataset():
    maps = {m["source_column"]: m for m in mapper.suggest(
        ["StudentID", "Age", "Gender", "StudyTimeWeekly", "Absences", "GPA", "GradeClass", "ParentalSupport"],
        "STUDENT_PERFORMANCE")}
    assert maps["StudentID"]["target_column"] == "EXTERNAL_REF"      # not our FK STUDENT_ID
    assert maps["GPA"]["target_column"] == "GPA" and maps["GPA"]["confidence"] == 1.0
    assert maps["StudyTimeWeekly"]["target_column"] == "STUDY_HOURS_WEEKLY"
    assert maps["ParentalSupport"]["target_column"] == "EXTRA_ATTRIBUTES"
    assert validator.compatibility("STUDENT_PERFORMANCE", list(maps.values()))["status"] != "INCOMPATIBLE"


def test_normalize():
    assert mapper.normalize("StudentID") == "student_id"
    assert mapper.normalize("StudyTimeWeekly") == "study_time_weekly"
    assert mapper.normalize("Parental Education") == "parental_education"


def test_invalid_mapping_rejected():
    with pytest.raises(AppError):
        validator.validate_mappings("STUDENT_PERFORMANCE", [
            {"source_column": "a", "target_column": "GPA", "transform": "NONE"},
            {"source_column": "b", "target_column": "GPA", "transform": "NONE"}])
    with pytest.raises(AppError):
        validator.validate_mappings("STUDENTS", [{"source_column": "a", "target_column": "STUDENT_ID", "transform": "NONE"}])


def perf_maps():
    return mapper.suggest(["StudentID", "Age", "GPA", "ParentalSupport"], "STUDENT_PERFORMANCE")


# 6. duplicates in file
def test_duplicates_in_file():
    df = pd.DataFrame({"StudentID": ["1", "2", "1"], "Age": ["17", "18", "17"], "GPA": ["3", "3", "3"],
                       "ParentalSupport": ["1", "2", "1"]})
    valid, errors, _ = validator.validate_rows(df, perf_maps(), "STUDENT_PERFORMANCE", refs_empty(), 99)
    assert len(valid) == 2
    assert errors[0]["code"] == "DUP_IN_FILE" and errors[0]["row"] == 4


# 7. incorrect data types and ranges, with row numbers
def test_type_errors():
    df = pd.DataFrame({"StudentID": ["1", "2", "3"], "Age": ["abc", "17", "300"], "GPA": ["3.2", "x", "2"],
                       "ParentalSupport": ["", "", ""]})
    valid, errors, _ = validator.validate_rows(df, perf_maps(), "STUDENT_PERFORMANCE", refs_empty(), 5)
    codes = {(e["row"], e["code"]) for e in errors}
    assert (2, "TYPE_MISMATCH") in codes and (3, "TYPE_MISMATCH") in codes and (4, "OUT_OF_RANGE") in codes
    assert valid == []


def test_valid_rows_have_import_id_and_extra_json():
    df = pd.DataFrame({"StudentID": ["1"], "Age": ["17"], "GPA": ["2.93"], "ParentalSupport": ["2"]})
    valid, errors, _ = validator.validate_rows(df, perf_maps(), "STUDENT_PERFORMANCE", refs_empty(), 42)
    assert not errors
    rec = valid[0]
    assert rec["SOURCE_IMPORT_ID"] == 42 and rec["EXTERNAL_REF"] == "1" and rec["AGE"] == 17
    assert json.loads(rec["EXTRA_ATTRIBUTES"]) == {"ParentalSupport": "2"}


def test_students_lookup_dept_and_db_duplicates():
    df = pd.DataFrame({"code": ["S1", "S2", "S3"], "name": ["A B", "C D", "E F"],
                       "email": ["a@example.edu", "dup@example.edu", "e@example.edu"],
                       "department": ["CSE", "EEE", "Physics"], "admission_date": ["2022-01-10"] * 3})
    maps = [{"source_column": "code", "target_column": "STUDENT_CODE", "transform": "NONE"},
            {"source_column": "name", "target_column": "FULL_NAME", "transform": "NONE"},
            {"source_column": "email", "target_column": "EMAIL", "transform": "NONE"},
            {"source_column": "department", "target_column": "DEPT_ID", "transform": "LOOKUP_DEPT"},
            {"source_column": "admission_date", "target_column": "ADMISSION_DATE", "transform": "NONE"}]
    refs = refs_empty()
    refs["existing_keys"] = [(["EMAIL"], {("dup@example.edu",)})]
    valid, errors, dup_db = validator.validate_rows(df, maps, "STUDENTS", refs, 3)
    assert [v["DEPT_ID"] for v in valid] == [1]
    assert {e["code"] for e in errors} == {"DUP_IN_DB", "FK_NOT_FOUND"}
    assert dup_db == 1
    assert valid[0]["ADMISSION_DATE"] == datetime(2022, 1, 10)


# 8. large dataset (validation speed and correctness on 50k rows)
def test_large_dataset_validation():
    n = 50000
    df = pd.DataFrame({"StudentID": [str(i) for i in range(n)], "Age": ["18"] * n, "GPA": ["3.0"] * n,
                       "ParentalSupport": ["1"] * n})
    valid, errors, _ = validator.validate_rows(df, perf_maps(), "STUDENT_PERFORMANCE", refs_empty(), 1)
    assert len(valid) == n and not errors
