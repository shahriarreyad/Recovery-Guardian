"""Generic, whitelist-driven CRUD for the university tables (Database Explorer)."""
from src.database import table_registry as reg
from src.database.errors import AppError
from src.database.pool import get_connection, query_all, query_one, query_value, execute, insert_returning
from src.monitoring.audit import log_audit

MAX_PAGE_SIZE = 100


def _select_list(table):
    return ", ".join(reg.column_names(table))


def _jsonify_row(table, row):
    return {k.upper(): reg.to_json_value(v) for k, v in row.items()}


def _like_escape(text):
    """Escape LIKE wildcards so a user typing % or _ searches for that character."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _field_clause(table, field, q):
    """Search one chosen column: text/date -> contains, numbers -> exact value."""
    cols = reg.get_table(table)[1]["columns"]
    name = str(field).upper()
    if name not in cols or cols[name]["type"] in ("json", "timestamp"):
        raise AppError("VALIDATION_ERROR", f"Column '{field}' cannot be searched.", 422)
    typ = cols[name]["type"]
    if typ in ("int", "float"):
        try:
            num = int(q) if typ == "int" else float(q)
        except ValueError:
            raise AppError("VALIDATION_ERROR", f"Enter a number to search {name}.", 422)
        return f"{name} = :qv", {"qv": num}
    params = {"q": f"%{_like_escape(q.upper())}%"}
    if typ == "date":
        return f"TO_CHAR({name}, 'YYYY-MM-DD') LIKE :q ESCAPE '\\'", params
    return f"UPPER({name}) LIKE :q ESCAPE '\\'", params


def search_clause(table, q, field=None):
    """Build a case-insensitive search over every searchable column of a table.

    Returns (sql, params) or (None, {}) for an empty query. With field set,
    only that column is searched (see _field_clause).
    * text / enum columns  -> UPPER(col) LIKE '%Q%'
    * date columns         -> TO_CHAR(col, 'YYYY-MM-DD') LIKE '%Q%'  (e.g. "2001-03")
    * whole number query   -> also equals the primary key, foreign keys and the import id
    * decimal number query -> also equals decimal columns (e.g. CGPA 3.64)
    Column names come only from the registry; the query text is always a bind variable.
    """
    q = str(q or "").strip()[:100]
    if not q:
        return None, {}
    if field:
        return _field_clause(table, field, q)
    spec = reg.get_table(table)[1]
    cols = spec["columns"]
    params = {"q": f"%{_like_escape(q.upper())}%"}
    parts = []
    for name in reg.search_columns(table):
        if cols[name]["type"] == "date":
            parts.append(f"TO_CHAR({name}, 'YYYY-MM-DD') LIKE :q ESCAPE '\\'")
        else:
            parts.append(f"UPPER({name}) LIKE :q ESCAPE '\\'")
    if q.isdigit() and len(q) <= 12:
        params["qid"] = int(q)
        for name in reg.id_columns(table):
            parts.append(f"{name} = :qid")
    else:
        try:
            num = float(q)
        except ValueError:
            num = None
        if num is not None and "." in q:
            params["qnum"] = num
            for name, spec_col in cols.items():
                if spec_col["type"] == "float":
                    parts.append(f"{name} = :qnum")
    return "(" + " OR ".join(parts) + ")", params


def list_rows(table, page=1, size=20, q=None, sort=None, order="asc", import_id=None, field=None):
    table, meta = reg.get_table(table)
    page = max(1, int(page or 1))
    size = max(1, min(MAX_PAGE_SIZE, int(size or 20)))
    cols = reg.column_names(table)
    sort_col = (sort or meta["pk"]).upper()
    if sort_col not in cols:
        sort_col = meta["pk"]
    direction = "DESC" if str(order).lower() == "desc" else "ASC"

    where, params = [], {}
    clause, qparams = search_clause(table, q, field)
    if clause:
        where.append(clause)
        params.update(qparams)
    if import_id is not None:
        where.append("source_import_id = :imp")
        params["imp"] = int(import_id)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""

    total = query_value(f"SELECT COUNT(*) AS n FROM {table}{where_sql}", params)
    params_page = dict(params, off=(page - 1) * size, lim=size)
    rows = query_all(
        f"SELECT {_select_list(table)} FROM {table}{where_sql} "
        f"ORDER BY {sort_col} {direction}, {meta['pk']} "
        f"OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY", params_page)
    return {
        "table": table, "page": page, "size": size, "total": int(total or 0),
        "q": (str(q).strip()[:100] if q else ""),
        "rows": [_jsonify_row(table, r) for r in rows],
    }


def get_row(table, pk_value):
    table, meta = reg.get_table(table)
    row = query_one(f"SELECT {_select_list(table)} FROM {table} WHERE {meta['pk']} = :pk", {"pk": int(pk_value)})
    if not row:
        raise AppError("NOT_FOUND", f"{meta['label']} #{pk_value} not found.", 404)
    return _jsonify_row(table, row)


def insert_row(table, data, user):
    table, meta = reg.get_table(table)
    if not meta.get("allow_create", True):
        raise AppError("NOT_ALLOWED", f"{meta['label']} rows can only be created by a dataset import.", 403)
    clean, errors = reg.validate_record(table, data)
    if errors:
        raise AppError("VALIDATION_ERROR", "Some fields are invalid.", 422, fields=errors)
    cols = list(clean.keys())
    binds = {f"b{i}": clean[col] for i, col in enumerate(cols)}
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':b%d' % i for i in range(len(cols)))}) "
           f"RETURNING {meta['pk']} INTO :new_id")
    with get_connection(f"APP:{user['username']}") as conn:
        new_id = insert_returning(sql, binds, conn)
        conn.commit()
    log_audit(user, "RECORD_INSERT", "SUCCESS", target_table=table, target_id=new_id, affected_rows=1)
    return get_row(table, new_id)


def update_row(table, pk_value, data, user):
    table, meta = reg.get_table(table)
    clean, errors = reg.validate_record(table, data, partial=True)
    if errors:
        raise AppError("VALIDATION_ERROR", "Some fields are invalid.", 422, fields=errors)
    if not clean:
        raise AppError("VALIDATION_ERROR", "No editable fields were provided.", 422)
    sets = ", ".join(f"{col} = :b{i}" for i, col in enumerate(clean))
    binds = {f"b{i}": v for i, v in enumerate(clean.values())}
    binds["pk"] = int(pk_value)
    n = execute(f"UPDATE {table} SET {sets} WHERE {meta['pk']} = :pk", binds, client_id=f"APP:{user['username']}")
    if n == 0:
        raise AppError("NOT_FOUND", f"{meta['label']} #{pk_value} not found.", 404)
    log_audit(user, "RECORD_UPDATE", "SUCCESS", target_table=table, target_id=pk_value, affected_rows=n,
              details="fields=" + ",".join(clean.keys()))
    return get_row(table, pk_value)


def delete_row(table, pk_value, user):
    table, meta = reg.get_table(table)
    try:
        n = execute(f"DELETE FROM {table} WHERE {meta['pk']} = :pk", {"pk": int(pk_value)},
                    client_id=f"APP:{user['username']}")
    except AppError as err:
        log_audit(user, "RECORD_DELETE", "FAILED", target_table=table, target_id=pk_value, details=err.code)
        raise
    if n == 0:
        raise AppError("NOT_FOUND", f"{meta['label']} #{pk_value} not found.", 404)
    log_audit(user, "RECORD_DELETE", "SUCCESS", target_table=table, target_id=pk_value, affected_rows=n)
    return {"deleted": n}


def lookup(table, q=None, limit=50):
    """Small id/label list used by FK dropdowns and autocompletes."""
    table, meta = reg.get_table(table)
    limit = max(1, min(500, int(limit or 50)))
    label_sql = {
        "STUDENTS": "student_code || ' - ' || full_name",
        "TEACHERS": "full_name",
        "COURSES": "course_code || ' - ' || title",
        "DEPARTMENTS": "dept_code || ' - ' || dept_name",
    }.get(table, f"TO_CHAR({meta['pk']})")
    params, where = {"lim": limit}, ""
    if q:
        where = f" WHERE UPPER({label_sql}) LIKE :q"
        params["q"] = f"%{str(q).strip()[:60].upper()}%"
        if str(q).strip().isdigit():
            where += f" OR {meta['pk']} = :qid"
            params["qid"] = int(str(q).strip())
    rows = query_all(f"SELECT {meta['pk']} AS id, {label_sql} AS label FROM {table}{where} "
                     f"ORDER BY 2 FETCH FIRST :lim ROWS ONLY", params)
    return rows


def table_counts(conn=None):
    sql = " UNION ALL ".join(f"SELECT '{t}' AS table_name, COUNT(*) AS n FROM {t}" for t in reg.TABLE_ORDER)
    rows = query_all(sql, conn=conn)
    return {r["table_name"]: int(r["n"]) for r in rows}
