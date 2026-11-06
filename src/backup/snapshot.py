"""Snapshot file format + canonical row hashing (shared by backup, verify, restore).

File: backup_<job>_<timestamp>.jsonl.gz
  line 1 : {"type":"header","backup_id":..,"schema_version":..,"created_at":..,"tables":[..]}
  line n : {"t":"<TABLE>","r":{<COLUMN>: <value>, ...}}
Dates/timestamps are ISO-8601 strings. Keys are sorted so the same data
always produces exactly the same bytes and therefore the same checksum.
"""
import gzip
import hashlib
import json

from src.database import table_registry as reg

FETCH_BATCH = 1000


def canonical_line(row_dict):
    return json.dumps(row_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def row_to_record(table, row_tuple):
    cols = reg.column_names(table)
    return {col: reg.to_json_value(val) for col, val in zip(cols, row_tuple)}


def row_hash(record):
    return hashlib.sha256(canonical_line(record).encode("utf-8")).hexdigest()


def select_sql(table):
    meta = reg.TABLES[table]
    return f"SELECT {', '.join(reg.column_names(table))} FROM {table} ORDER BY {meta['pk']}"


def iter_table(cursor, table):
    """Yield canonical records of a live table in primary-key order."""
    cursor.arraysize = FETCH_BATCH
    cursor.execute(select_sql(table))
    while True:
        rows = cursor.fetchmany(FETCH_BATCH)
        if not rows:
            break
        for r in rows:
            yield row_to_record(table, r)


def table_checksum_live(cursor, table):
    """(row_count, sha256) of a live table, computed exactly like during backup."""
    h = hashlib.sha256()
    n = 0
    for rec in iter_table(cursor, table):
        h.update(canonical_line(rec).encode("utf-8") + b"\n")
        n += 1
    return n, h.hexdigest()


def live_index(cursor, table):
    """{pk: (row_hash, record)} for preview diffs."""
    pk = reg.TABLES[table]["pk"]
    return {rec[pk]: (row_hash(rec), rec) for rec in iter_table(cursor, table)}


def sha256_file(path, chunk=65536):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def read_snapshot(path):
    """Return (header, {table: [records in file order]}). Raises ValueError on bad format."""
    tables = {t: [] for t in reg.TABLE_ORDER}
    header = None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for i, line in enumerate(f):
            obj = json.loads(line)
            if i == 0:
                if obj.get("type") != "header":
                    raise ValueError("Backup file has no header line")
                header = obj
                continue
            t = obj.get("t")
            if t not in tables:
                raise ValueError(f"Backup file contains unknown table {t!r}")
            tables[t].append(obj["r"])
    if header is None:
        raise ValueError("Backup file is empty")
    return header, tables


def checksum_records(records):
    h = hashlib.sha256()
    for rec in records:
        h.update(canonical_line(rec).encode("utf-8") + b"\n")
    return h.hexdigest()
