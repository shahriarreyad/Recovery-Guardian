"""Automatic column mapping suggestions (exact -> synonym -> fuzzy).

Suggestions are only suggestions: every mapping is shown to the admin with
its confidence and can be changed before validation/import.
"""
import re
from difflib import SequenceMatcher

from src.database import table_registry as reg

FUZZY_THRESHOLD = 0.75

# target column -> normalized source names that mean the same thing
SYNONYMS = {
    "FULL_NAME": ["name", "student_name", "full_name", "fullname", "teacher_name", "studentname"],
    "EMAIL": ["email", "email_address", "mail", "e_mail"],
    "PHONE": ["phone", "mobile", "contact", "phone_number", "mobile_no"],
    "CGPA": ["gpa", "cgpa", "cumulative_gpa", "c_gpa"],
    "GPA": ["gpa", "cgpa", "grade_point_average"],
    "DEPT_ID": ["department", "dept", "department_name", "dept_name", "department_id", "dept_id", "dept_code"],
    "STUDENT_CODE": ["student_code", "roll", "roll_no", "student_id", "studentid", "student_no", "id"],
    "EXTERNAL_REF": ["student_id", "studentid", "id", "roll", "roll_no", "student_no", "sl", "serial"],
    "AGE": ["age"],
    "GENDER": ["gender", "sex"],
    "STUDY_HOURS_WEEKLY": ["study_time_weekly", "study_hours", "weekly_study_hours", "study_time",
                           "study_hours_weekly", "studytime", "hours_studied"],
    "ABSENCES": ["absences", "absent_days", "absence", "days_absent"],
    "ATTENDANCE_PCT": ["attendance", "attendance_percentage", "attendance_pct", "attendance_rate"],
    "GRADE_CLASS": ["grade_class", "grade", "class", "performance_class", "result_class"],
    "DATE_OF_BIRTH": ["dob", "date_of_birth", "birth_date", "birthdate"],
    "ADMISSION_DATE": ["admission_date", "enrollment_date", "admitted_on", "admission"],
    "DEPT_CODE": ["dept_code", "department_code", "code"],
    "DEPT_NAME": ["dept_name", "department_name", "department", "name"],
    "ESTABLISHED_YEAR": ["established", "established_year", "year_established", "founded"],
    "COURSE_CODE": ["course_code", "code", "course_id", "subject_code"],
    "TITLE": ["title", "course_title", "course_name", "subject"],
    "CREDITS": ["credits", "credit", "credit_hours"],
    "SEMESTER": ["semester", "term", "session"],
    "AMOUNT": ["amount", "paid_amount", "payment_amount", "fee"],
    "PAYMENT_DATE": ["payment_date", "paid_on", "date"],
    "REFERENCE_NO": ["reference_no", "reference", "ref", "transaction_id", "txn_id"],
}

# In STUDENT_PERFORMANCE an external "StudentID" is a reference, not our FK.
TABLE_EXCLUSIONS = {"STUDENT_PERFORMANCE": {"STUDENT_ID"}}


def normalize(name):
    s = str(name).strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", s)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", s)
    s = re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()
    return re.sub(r"_+", "_", s)


def _targets(table):
    excl = TABLE_EXCLUSIONS.get(table, set())
    return [k for k, v in reg.TABLES[table]["columns"].items()
            if not v["readonly"] and k not in excl and k != "EXTRA_ATTRIBUTES"]


def _transform_for(table, target, sample_values):
    if target == "DEPT_ID":
        values = [str(v).strip() for v in sample_values if str(v).strip()]
        return "NONE" if values and all(v.isdigit() for v in values) else "LOOKUP_DEPT"
    if table == "STUDENTS" and target == "GENDER":
        return "GENDER_CODE"
    return "NONE"


def suggest(source_columns, table, samples=None):
    """Return [{source_column, target_column, transform, confidence, method}]."""
    samples = samples or {}
    targets = _targets(table)
    used, result = set(), []
    norm_targets = {t: normalize(t) for t in targets}

    for src in source_columns:
        n = normalize(src)
        best, conf, method = None, 0.0, None
        for t in targets:                                  # 1. exact
            if t not in used and norm_targets[t] == n:
                best, conf, method = t, 1.0, "exact"
                break
        if not best:                                       # 2. synonym
            for t in targets:
                if t not in used and n in SYNONYMS.get(t, []):
                    best, conf, method = t, 0.9, "synonym"
                    break
        if not best:                                       # 3. fuzzy
            for t in targets:
                if t in used:
                    continue
                ratio = SequenceMatcher(None, n, norm_targets[t]).ratio()
                if ratio >= FUZZY_THRESHOLD and ratio > conf:
                    best, conf, method = t, round(ratio * 0.85, 2), "fuzzy"
        if best:
            used.add(best)
            tr = _transform_for(table, best, samples.get(src, []))
            result.append({"source_column": src, "target_column": best, "transform": tr,
                           "confidence": round(conf, 2), "method": method, "is_user_modified": "N"})
        elif table == "STUDENT_PERFORMANCE":
            # Keep unmatched columns as JSON rather than dropping them (admin can switch to ignore).
            result.append({"source_column": src, "target_column": "EXTRA_ATTRIBUTES", "transform": "TO_JSON_EXTRA",
                           "confidence": 0.5, "method": "extra", "is_user_modified": "N"})
        else:
            result.append({"source_column": src, "target_column": None, "transform": "NONE",
                           "confidence": 0.0, "method": "none", "is_user_modified": "N"})
    return result


def target_columns(table):
    """Importable columns of a target table (shown in the mapping dropdowns)."""
    specs = reg.TABLES[table]["columns"]
    return [{"name": k, "type": v["type"], "required": v["required"] and v.get("default") is None,
             "max_len": v.get("max_len"), "choices": v.get("choices"), "fk": v.get("fk"),
             "min": v.get("min"), "max": v.get("max")}
            for k, v in specs.items() if not v["readonly"]]
