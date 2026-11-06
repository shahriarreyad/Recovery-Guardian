import gzip
import json

from src.backup import snapshot as snap
from src.backup.integrity import verify_file
from src.database import table_registry as reg
from src.recovery.preview import compute_diff


def _write_snapshot(path, tables):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"type": "header", "backup_id": 1, "schema_version": reg.SCHEMA_VERSION}) + "\n")
        for t, rows in tables.items():
            for r in rows:
                f.write(json.dumps({"t": t, "r": r}) + "\n")


def test_checksum_detects_single_byte_change(tmp_path):
    p = tmp_path / "b.jsonl.gz"
    _write_snapshot(p, {"DEPARTMENTS": [{"DEPT_ID": 1, "DEPT_CODE": "CSE"}]})
    sha = snap.sha256_file(p)
    assert verify_file(p, sha)[0] == "VERIFIED"
    data = bytearray(p.read_bytes())
    data[len(data) // 2] ^= 0x01
    p.write_bytes(bytes(data))
    assert verify_file(p, sha)[0] == "CORRUPTED"
    p.unlink()
    assert verify_file(p, sha)[0] == "MISSING"


def test_read_snapshot_and_table_checksum(tmp_path):
    p = tmp_path / "b.jsonl.gz"
    rows = [{"DEPT_ID": 1, "DEPT_CODE": "CSE"}, {"DEPT_ID": 2, "DEPT_CODE": "EEE"}]
    _write_snapshot(p, {"DEPARTMENTS": rows})
    header, tables = snap.read_snapshot(p)
    assert header["backup_id"] == 1
    assert tables["DEPARTMENTS"] == rows
    assert snap.checksum_records(rows) == snap.checksum_records([dict(r) for r in rows])
    assert snap.checksum_records(rows) != snap.checksum_records(rows[::-1])  # order matters


def test_canonical_line_is_key_order_independent():
    assert snap.canonical_line({"B": 1, "A": 2}) == snap.canonical_line({"A": 2, "B": 1})


def _state(table_rows):
    state = {}
    for t in reg.TABLE_ORDER:
        pk = reg.TABLES[t]["pk"]
        recs = table_rows.get(t, [])
        state[t] = {"index": {r[pk]: (snap.row_hash(r), r) for r in recs}, "count": len(recs), "checksum": ""}
    return state


def test_compute_diff_insert_delete_update():
    backup = {"ENROLLMENTS": [{"ENROLLMENT_ID": 1, "GRADE": "A"}, {"ENROLLMENT_ID": 2, "GRADE": "B"}]}
    live = _state({"ENROLLMENTS": [{"ENROLLMENT_ID": 2, "GRADE": "C"}, {"ENROLLMENT_ID": 3, "GRADE": "A",
                                                                         "SOURCE_IMPORT_ID": 7}]})
    changes, samples, imported = compute_diff(backup, live)
    enr = next(c for c in changes if c["table"] == "ENROLLMENTS")
    assert (enr["to_insert"], enr["to_delete"], enr["to_update"]) == (1, 1, 1)
    assert samples["ENROLLMENTS"]["insert"][0]["ENROLLMENT_ID"] == 1
    assert imported == {7: 1}
