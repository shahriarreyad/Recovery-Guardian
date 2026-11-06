"""Create (or drop) the project schema in Oracle.

Run as the schema owner (ORACLE_USER=arg_owner, ORACLE_SCHEMA empty in .env):
    python scripts/init_db.py                 # create schema from data/schema.sql
    python scripts/init_db.py --drop --yes    # DANGER: drop all project tables first
    python scripts/init_db.py --grants        # apply data/grants.sql (Level 2, ARG_APP)
    python scripts/init_db.py --validate      # run data/validation.sql and print results
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import oracledb  # noqa: E402

from config import Config  # noqa: E402
from src.database.sqlfile import split_sql  # noqa: E402


def connect():
    try:
        return oracledb.connect(user=Config.ORACLE_USER, password=Config.ORACLE_PASSWORD, dsn=Config.ORACLE_DSN)
    except oracledb.Error as exc:
        print(f"Cannot connect to {Config.ORACLE_DSN} as {Config.ORACLE_USER}: {exc}")
        print("Check that Oracle is running (lsnrctl status) and that .env points to the PDB (e.g. FREEPDB1).")
        sys.exit(1)


def run_file(conn, path, ignore_codes=(), stop_on_error=True, show_results=False):
    statements = split_sql(Path(path).read_text(encoding="utf-8"))
    ok = failed = 0
    with conn.cursor() as cur:
        for stmt in statements:
            first = " ".join(stmt.split())[:90]
            try:
                cur.execute(stmt)
                ok += 1
                if show_results and cur.description:
                    cols = [d[0] for d in cur.description]
                    rows = cur.fetchall()
                    print("\n" + " | ".join(cols))
                    print("-" * min(100, len(" | ".join(cols)) + 10))
                    for r in rows:
                        print(" | ".join("" if v is None else str(v) for v in r))
            except oracledb.Error as exc:
                code = getattr(exc.args[0], "full_code", "")
                if code in ignore_codes:
                    continue
                failed += 1
                print(f"\nFAILED: {first}\n  -> {exc}")
                if code == "ORA-00955":
                    print("  Hint: objects already exist. Use --drop --yes to recreate (deletes all data).")
                if stop_on_error:
                    conn.rollback()
                    print(f"Stopped after {ok} successful statement(s).")
                    sys.exit(1)
    conn.commit()
    return ok, failed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--drop", action="store_true", help="drop all project tables first (destroys data)")
    ap.add_argument("--yes", action="store_true", help="confirm --drop")
    ap.add_argument("--grants", action="store_true", help="apply data/grants.sql only")
    ap.add_argument("--validate", action="store_true", help="run data/validation.sql only")
    args = ap.parse_args()

    if Config.ORACLE_SCHEMA:
        print("ORACLE_SCHEMA is set. Run this script as the schema owner with ORACLE_SCHEMA empty.")
        sys.exit(1)
    conn = connect()
    print(f"Connected to {Config.ORACLE_DSN} as {Config.ORACLE_USER} (server {conn.version})")

    if args.validate:
        run_file(conn, ROOT / "data" / "validation.sql", show_results=True)
        return
    if args.grants:
        ok, _ = run_file(conn, ROOT / "data" / "grants.sql")
        print(f"Applied {ok} grant(s) to ARG_APP.")
        return
    if args.drop:
        if not args.yes:
            print("--drop deletes every project table and all data. Add --yes to confirm.")
            sys.exit(1)
        ok, _ = run_file(conn, ROOT / "data" / "drop_all.sql", ignore_codes=("ORA-00942",), stop_on_error=False)
        print(f"Dropped {ok} table(s).")
    ok, _ = run_file(conn, ROOT / "data" / "schema.sql")
    print(f"Schema created: {ok} statement(s) executed.")
    print("Next: python scripts/create_admin.py --username admin --email you@example.com --role SUPER_ADMIN")


if __name__ == "__main__":
    main()
