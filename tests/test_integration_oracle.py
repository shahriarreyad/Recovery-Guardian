"""Integration tests against a REAL Oracle schema. DESTRUCTIVE: they delete and restore data.

Run only on a dedicated test schema:
    set ARG_TEST_ORACLE=1   (PowerShell: $env:ARG_TEST_ORACLE="1")
    pytest tests/test_integration_oracle.py -v
The schema must contain the project tables, a loaded dataset (small is fine) and one SUPER_ADMIN.
"""
import io
import os

import pytest

pytestmark = pytest.mark.skipif(os.getenv("ARG_TEST_ORACLE") != "1",
                                reason="set ARG_TEST_ORACLE=1 to run destructive Oracle integration tests")


@pytest.fixture(scope="module")
def admin():
    from src.database.pool import query_one
    a = query_one("SELECT admin_id, username, email, role FROM admin_users WHERE role = 'SUPER_ADMIN' "
                  "FETCH FIRST 1 ROWS ONLY")
    assert a, "create a SUPER_ADMIN first"
    return a


def _count(table):
    from src.database.pool import query_value
    return query_value(f"SELECT COUNT(*) FROM {table}")


def _restore(backup_id, admin):
    from src.database.pool import execute
    from src.recovery.preview import build_preview
    from src.recovery.restore import perform_restore
    p = build_preview(backup_id, admin)
    execute("UPDATE recovery_jobs SET status = 'RUNNING', started_at = SYSTIMESTAMP WHERE recovery_id = :r",
            {"r": p["recovery_id"]})
    return perform_restore(p["recovery_id"], backup_id, admin)


def test_backup_then_mass_delete_then_restore(admin):
    from src.backup.service import create_backup
    from src.database.pool import execute
    before = _count("ENROLLMENTS")
    b = create_backup("MANUAL", admin, "integration test")
    assert b["status"] == "SUCCESS" and len(b["sha256"]) == 64
    execute("DELETE FROM enrollments WHERE ROWNUM <= 50", client_id="APP:test")
    assert _count("ENROLLMENTS") == before - 50
    res = _restore(b["job_id"], admin)
    assert res["verification"]["checksums_match"] and res["verification"]["orphans"] == 0
    assert _count("ENROLLMENTS") == before


def test_data_changed_after_preview_is_refused(admin):
    from src.backup.service import create_backup
    from src.database.errors import AppError
    from src.database.pool import execute
    from src.recovery.preview import build_preview
    from src.recovery.restore import perform_restore
    b = create_backup("MANUAL", admin, "integration test 2")
    p = build_preview(b["job_id"], admin)
    execute("UPDATE students SET cgpa = cgpa WHERE ROWNUM = 1", client_id="APP:test")  # touches updated_at
    execute("UPDATE recovery_jobs SET status = 'RUNNING', started_at = SYSTIMESTAMP WHERE recovery_id = :r",
            {"r": p["recovery_id"]})
    with pytest.raises(AppError) as e:
        perform_restore(p["recovery_id"], b["job_id"], admin)
    assert e.value.code == "DATA_CHANGED_SINCE_PREVIEW"


def test_import_rollback_backup_and_recovery(admin):
    from werkzeug.datastructures import FileStorage
    from src.backup.service import create_backup
    from src.dataset import importer
    csv_text = "StudentID,Age,GPA\nIT1,17,3.1\nIT2,18,2.9\nIT3,abc,2.0\n"
    up = importer.upload(FileStorage(io.BytesIO(csv_text.encode()), filename="integration.csv"),
                         "integration test", None, admin)
    imp = importer.suggest_mapping(up["file_id"], "STUDENT_PERFORMANCE", "YMD", admin)["import"]
    v = importer.validate_import(imp["import_id"], admin)
    assert v["valid_rows"] == 2 and v["error_rows"] == 1

    before = _count("STUDENT_PERFORMANCE")
    r = importer.execute_import(imp["import_id"], "STRICT", True, admin)        # transaction rollback
    assert r["status"] == "ROLLED_BACK" and _count("STUDENT_PERFORMANCE") == before

    up2 = importer.upload(FileStorage(io.BytesIO((csv_text + "IT4,19,3.3\n").encode()), filename="integration2.csv"),
                          "integration test 2", None, admin)
    imp2 = importer.suggest_mapping(up2["file_id"], "STUDENT_PERFORMANCE", "YMD", admin)["import"]
    importer.validate_import(imp2["import_id"], admin)
    r2 = importer.execute_import(imp2["import_id"], "VALID_ROWS_ONLY", True, admin)
    assert r2["status"] == "PARTIAL" and r2["inserted_rows"] == 3
    after_import = _count("STUDENT_PERFORMANCE")

    b = create_backup("MANUAL", admin, "after import")                          # backup after import
    from src.database.pool import execute
    execute("DELETE FROM student_performance WHERE source_import_id = :i", {"i": imp2["import_id"]},
            client_id="APP:test")                                               # recovery after deletion
    res = _restore(b["job_id"], admin)
    assert _count("STUDENT_PERFORMANCE") == after_import
    assert res["verification"]["orphans"] == 0                                  # FK integrity after recovery


def test_connection_failure_is_reported_cleanly(monkeypatch):
    from src.database import pool
    from src.database.errors import AppError
    monkeypatch.setattr(pool, "_pool", None)
    monkeypatch.setattr(pool.Config, "ORACLE_DSN", "localhost:1/NOPE")
    with pytest.raises(AppError) as e:
        pool.query_value("SELECT 1 FROM dual")
    assert e.value.code == "DB_UNAVAILABLE"
    pool.close_pool()
