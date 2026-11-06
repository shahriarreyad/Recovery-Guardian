"""Generate REAL operational activity against Oracle (so triggers write real logs).

    python scripts/simulate_workload.py --ops 200 --seed 7                # normal inserts/updates/deletes
    python scripts/simulate_workload.py --incident mass_delete --count 300
    python scripts/simulate_workload.py --incident mass_update --count 250
    python scripts/simulate_workload.py --failed-logins 6 --base-url http://127.0.0.1:5000
Use only on a development/test database.
"""
import argparse
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database.errors import AppError  # noqa: E402
from src.database.pool import get_connection  # noqa: E402

CLIENT = "APP:simulator"


def normal_ops(n, seed, delay):
    rng = random.Random(seed)
    done = {"insert_enrollment": 0, "update_student": 0, "update_payment": 0, "delete_enrollment": 0,
            "insert_payment": 0, "skipped": 0}
    with get_connection(CLIENT) as conn:
        cur = conn.cursor()
        students = [r[0] for r in cur.execute("SELECT student_id FROM students").fetchall()]
        courses = [r[0] for r in cur.execute("SELECT course_id FROM courses").fetchall()]
        if not students or not courses:
            print("Load a dataset first.")
            return done
        for _ in range(n):
            op = rng.choices(list(done)[:-1], weights=[30, 30, 15, 10, 15])[0]
            try:
                if op == "insert_enrollment":
                    sid, cid = rng.choice(students), rng.choice(courses)
                    adm = cur.execute("SELECT admission_date FROM students WHERE student_id = :s", {"s": sid}).fetchone()[0]
                    cur.execute("""INSERT INTO enrollments (student_id, course_id, semester, enrolled_on)
                                   VALUES (:s, :c, 'Fall 2025', :d)""",
                                {"s": sid, "c": cid, "d": max(adm, datetime(2025, 9, 15))})
                elif op == "update_student":
                    cur.execute("UPDATE students SET cgpa = :g WHERE student_id = :s",
                                {"g": round(rng.uniform(2.0, 4.0), 2), "s": rng.choice(students)})
                elif op == "update_payment":
                    cur.execute("""UPDATE payments SET status = 'PAID' WHERE payment_id =
                                     (SELECT MIN(payment_id) FROM payments WHERE status = 'PENDING')""")
                elif op == "delete_enrollment":
                    cur.execute("""DELETE FROM enrollments WHERE enrollment_id =
                                     (SELECT MAX(enrollment_id) FROM enrollments WHERE semester = 'Fall 2025')""")
                else:
                    sid = rng.choice(students)
                    adm = cur.execute("SELECT admission_date FROM students WHERE student_id = :s", {"s": sid}).fetchone()[0]
                    cur.execute("""INSERT INTO payments (student_id, amount, payment_date, payment_type, method, status,
                                                         reference_no)
                                   VALUES (:s, :a, :d, 'EXAM', 'BKASH', 'PAID', :r)""",
                                {"s": sid, "a": round(rng.uniform(1500, 5000), 2),
                                 "d": max(adm, datetime.now() - timedelta(days=rng.randint(0, 30))),
                                 "r": f"SIM{int(time.time() * 1000)}{rng.randint(100, 999)}"})
                conn.commit()
                done[op] += 1
            except Exception:
                conn.rollback()
                done["skipped"] += 1   # e.g. unique enrollment collision - expected occasionally
            if delay:
                time.sleep(delay)
    return done


def incident(kind, count):
    with get_connection(CLIENT) as conn:
        cur = conn.cursor()
        if kind == "mass_delete":
            cur.execute("""DELETE FROM enrollments WHERE enrollment_id IN (
                             SELECT enrollment_id FROM (SELECT enrollment_id FROM enrollments ORDER BY DBMS_RANDOM.VALUE)
                              WHERE ROWNUM <= :n)""", {"n": count})
        else:
            cur.execute("""UPDATE payments SET status = 'REFUNDED' WHERE payment_id IN (
                             SELECT payment_id FROM (SELECT payment_id FROM payments ORDER BY DBMS_RANDOM.VALUE)
                              WHERE ROWNUM <= :n)""", {"n": count})
        n = cur.rowcount
        conn.commit()
    return n


def failed_logins(n, base_url):
    import requests
    s = requests.Session()
    token = s.get(f"{base_url}/api/auth/csrf", timeout=10).json()["data"]["csrf_token"]
    codes = []
    for i in range(n):
        r = s.post(f"{base_url}/api/auth/login", json={"username": "admin", "password": f"wrong-{i}"},
                   headers={"X-CSRF-Token": token}, timeout=10)
        codes.append(r.status_code)
    return codes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ops", type=int, default=0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between normal operations")
    ap.add_argument("--incident", choices=["mass_delete", "mass_update"])
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--failed-logins", type=int, default=0)
    ap.add_argument("--base-url", default="http://127.0.0.1:5000")
    args = ap.parse_args()
    try:
        if args.ops:
            print("normal operations:", normal_ops(args.ops, args.seed, args.delay))
        if args.incident:
            print(f"{args.incident}: {incident(args.incident, args.count)} rows affected")
        if args.failed_logins:
            print("failed login HTTP codes:", failed_logins(args.failed_logins, args.base_url))
    except AppError as err:
        print("Error:", err.message)
        sys.exit(1)
    if not (args.ops or args.incident or args.failed_logins):
        ap.print_help()


if __name__ == "__main__":
    main()
