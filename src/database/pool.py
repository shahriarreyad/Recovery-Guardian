"""Oracle connection pool (python-oracledb Thin mode, no Instant Client needed)."""
import logging
import threading
from contextlib import contextmanager

import oracledb

from config import Config
from src.database.errors import AppError, map_oracle_error

log = logging.getLogger(__name__)

# CLOBs come back as plain str, which keeps JSON handling simple.
oracledb.defaults.fetch_lobs = False

_pool = None
_lock = threading.Lock()


def _session_init(conn, requested_tag):
    if Config.ORACLE_SCHEMA:
        with conn.cursor() as cur:
            # Identifier already validated in config.py (cannot be bound)
            cur.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {Config.ORACLE_SCHEMA}")


def _create_pool():
    return oracledb.create_pool(
        user=Config.ORACLE_USER,
        password=Config.ORACLE_PASSWORD,
        dsn=Config.ORACLE_DSN,
        min=1, max=10, increment=1,
        session_callback=_session_init,
        getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
        wait_timeout=10000,
    )


def get_pool():
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                try:
                    _pool = _create_pool()
                    log.info("Oracle pool created for %s", Config.ORACLE_DSN)
                except oracledb.Error as exc:
                    raise map_oracle_error(exc) from exc
    return _pool


def close_pool():
    global _pool
    if _pool is not None:
        try:
            _pool.close(force=True)
        finally:
            _pool = None


@contextmanager
def get_connection(client_id="APP"):
    """Acquire a pooled connection. Anything not committed is rolled back.

    client_id is stored in CLIENT_IDENTIFIER so the change-log triggers know
    who made a change ("APP:<user>", "IMPORT:<id>", "ARG_RESTORE:<id>").
    """
    try:
        conn = get_pool().acquire()
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc
    try:
        conn.client_identifier = (client_id or "APP")[:64]
        yield conn
    finally:
        try:
            conn.rollback()
        except oracledb.Error:
            pass
        try:
            get_pool().release(conn)
        except Exception:
            pass


def dict_rows(cursor):
    """Make the cursor return dict rows with lowercase keys."""
    cols = [d[0].lower() for d in cursor.description]
    cursor.rowfactory = lambda *row: dict(zip(cols, row))
    return cursor


def query_all(sql, params=None, client_id="APP", conn=None):
    def run(c):
        with c.cursor() as cur:
            cur.execute(sql, params or {})
            if cur.description is None:
                return []
            dict_rows(cur)
            return cur.fetchall()
    try:
        if conn is not None:
            return run(conn)
        with get_connection(client_id) as c:
            return run(c)
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc


def query_one(sql, params=None, client_id="APP", conn=None):
    rows = query_all(sql, params, client_id, conn)
    return rows[0] if rows else None


def query_value(sql, params=None, client_id="APP", conn=None):
    row = query_one(sql, params, client_id, conn)
    return next(iter(row.values())) if row else None


def execute(sql, params=None, client_id="APP", conn=None, commit=True):
    """Run one DML statement and return rowcount."""
    try:
        if conn is not None:
            with conn.cursor() as cur:
                cur.execute(sql, params or {})
                n = cur.rowcount
            if commit:
                conn.commit()
            return n
        with get_connection(client_id) as c:
            with c.cursor() as cur:
                cur.execute(sql, params or {})
                n = cur.rowcount
            if commit:
                c.commit()
            return n
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc


def insert_returning(sql, params, conn, id_type=int):
    """Execute "INSERT ... RETURNING x INTO :new_id" and return the new id."""
    try:
        with conn.cursor() as cur:
            out = cur.var(id_type)
            p = dict(params)
            p["new_id"] = out
            cur.execute(sql, p)
            val = out.getvalue()
            return val[0] if isinstance(val, list) else val
    except oracledb.Error as exc:
        raise map_oracle_error(exc) from exc


def health_check():
    try:
        with get_connection("APP:health") as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM dual")
                cur.fetchone()
            return {"connected": True, "server_version": conn.version, "dsn": Config.ORACLE_DSN}
    except AppError as err:
        return {"connected": False, "error": err.message, "dsn": Config.ORACLE_DSN}


def ensure_app_error(func):
    """Decorator: convert stray oracledb errors to AppError."""
    def wrapper(*a, **kw):
        try:
            return func(*a, **kw)
        except oracledb.Error as exc:
            raise map_oracle_error(exc) from exc
    wrapper.__name__ = func.__name__
    wrapper.__doc__ = func.__doc__
    return wrapper
