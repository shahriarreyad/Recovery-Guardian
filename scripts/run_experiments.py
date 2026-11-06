"""Academic experiments. Every number is MEASURED; results go to docs/results/*.csv.

    python scripts/run_experiments.py backup --runs 10 --label medium
    python scripts/run_experiments.py restore --runs 5 --delete-pct 10 --label medium --i-understand
    python scripts/run_experiments.py integrity --samples 20
    python scripts/run_experiments.py anomaly --tune-seeds 1 2 3 --test-seeds 4 5 6
    python scripts/run_experiments.py ai --questions docs/ai_eval_questions.json
Run backup/restore experiments ONLY on a test database.
"""
import argparse
import csv
import json
import math
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RESULTS = ROOT / "docs" / "results"


def write_csv(name, rows):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / name
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"-> {path}")
    return path


def env_info():
    return {"python": platform.python_version(), "os": platform.platform(), "cpu": platform.processor(),
            "timestamp": datetime.now().isoformat(timespec="seconds")}


def mean_std(values):
    return (round(statistics.mean(values), 2), round(statistics.stdev(values), 2) if len(values) > 1 else 0.0)


# ---------------------------------------------------------------------------
def exp_backup(args):
    from src.backup.service import create_backup
    rows = []
    for i in range(args.runs):
        r = create_backup("MANUAL", None, f"Experiment {args.label} run {i + 1}")
        rows.append({"label": args.label, "run": i + 1, "backup_id": r["job_id"], "records": r["total_records"],
                     "duration_ms": r["duration_ms"], "file_size_bytes": r["file_size_bytes"]})
        print(rows[-1])
    write_csv(f"backup_{args.label}.csv", rows)
    m, s = mean_std([r["duration_ms"] for r in rows])
    print(f"backup duration: mean {m} ms, std {s} ms over {len(rows)} runs; env {env_info()}")


def exp_restore(args):
    if not args.i_understand:
        print("This experiment deletes and restores data. Add --i-understand (test database only).")
        sys.exit(1)
    from src.backup.service import create_backup
    from src.database.pool import execute, query_one
    from src.recovery.preview import build_preview
    from src.recovery.restore import perform_restore
    admin = query_one("SELECT admin_id, username, email, role FROM admin_users WHERE role = 'SUPER_ADMIN' "
                      "ORDER BY admin_id FETCH FIRST 1 ROWS ONLY")
    if not admin:
        print("Create a SUPER_ADMIN first (scripts/create_admin.py).")
        sys.exit(1)
    rows = []
    for i in range(args.runs):
        b = create_backup("MANUAL", admin, f"Restore experiment {args.label} run {i + 1}")
        deleted = execute(f"""DELETE FROM enrollments WHERE enrollment_id IN (
                               SELECT enrollment_id FROM (SELECT enrollment_id FROM enrollments ORDER BY DBMS_RANDOM.VALUE)
                                WHERE ROWNUM <= (SELECT CEIL(COUNT(*) * :p / 100) FROM enrollments))""",
                          {"p": args.delete_pct}, client_id="APP:experiment")
        t0 = time.perf_counter()
        p = build_preview(b["job_id"], admin)
        preview_ms = int((time.perf_counter() - t0) * 1000)
        execute("UPDATE recovery_jobs SET status = 'RUNNING', started_at = SYSTIMESTAMP WHERE recovery_id = :r",
                {"r": p["recovery_id"]})
        res = perform_restore(p["recovery_id"], b["job_id"], admin, safety_backup=not args.no_safety_backup)
        rows.append({"label": args.label, "run": i + 1, "backup_id": b["job_id"], "records": b["total_records"],
                     "rows_deleted_before_restore": deleted, "preview_ms": preview_ms,
                     "restore_ms": res["duration_ms"], "checksums_match": res["verification"]["checksums_match"],
                     "orphans_after": res["verification"]["orphans"],
                     "rows_inserted": res["rows_inserted"]})
        print(rows[-1])
    write_csv(f"restore_{args.label}.csv", rows)
    ok = sum(1 for r in rows if r["checksums_match"] and r["orphans_after"] == 0)
    m, s = mean_std([r["restore_ms"] for r in rows])
    print(f"correct restores: {ok}/{len(rows)}; restore mean {m} ms (std {s})")


def exp_integrity(args):
    """Corrupts COPIES of real backup files in a temp folder - real backups are never touched."""
    from src.backup.integrity import verify_file
    from src.backup.service import backup_path
    from src.database.pool import query_all
    rng = random.Random(args.seed)
    rows = query_all("""SELECT j.job_id, m.file_name, m.sha256 FROM backup_jobs j JOIN backup_metadata m ON m.job_id = j.job_id
                         WHERE j.status = 'SUCCESS' AND m.integrity_status = 'VERIFIED'
                         ORDER BY j.job_id DESC FETCH FIRST :n ROWS ONLY""", {"n": args.samples})
    if not rows:
        print("No verified backups available.")
        sys.exit(1)
    tmp = Path(tempfile.mkdtemp(prefix="arg_integrity_"))
    results = []
    try:
        for r in rows:
            src = backup_path(r["file_name"])
            dst = tmp / r["file_name"]
            shutil.copyfile(src, dst)
            action = rng.choice(["intact", "flip_byte", "truncate", "delete"])
            if action == "flip_byte":
                data = bytearray(dst.read_bytes())
                pos = rng.randrange(len(data))
                data[pos] ^= 0x01
                dst.write_bytes(bytes(data))
            elif action == "truncate":
                data = dst.read_bytes()
                dst.write_bytes(data[: max(1, len(data) - rng.randint(1, 64))])
            elif action == "delete":
                dst.unlink()
            status, _, _ = verify_file(dst, r["sha256"])
            expected = {"intact": "VERIFIED", "flip_byte": "CORRUPTED", "truncate": "CORRUPTED", "delete": "MISSING"}[action]
            results.append({"backup_id": r["job_id"], "tampering": action, "expected": expected, "detected": status,
                            "correct": status == expected})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    write_csv("integrity.csv", results)
    print(f"correct classifications: {sum(r['correct'] for r in results)}/{len(results)}")


# ---------------------------------------------------------------------------
def _poisson(rng, lam):
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= L:
            return k - 1


def synthetic_windows(seed, days=14, window_min=5):
    """Labelled 5-minute windows of DELETE counts per table.

    normal          : Poisson background deletes (label 0)
    planned_bulk    : legitimate maintenance deletes of 60-250 rows (label 0) -> expected false positives
    accidental_mass : accidental deletes of 80-800 rows (label 1)
    small_incident  : harmful deletes of 20-60 rows (label 1) -> some expected false negatives
    """
    rng = random.Random(seed)
    sizes = {"ENROLLMENTS": 3000, "PAYMENTS": 2000, "STUDENTS": 1000}
    n_windows = days * 24 * 60 // window_min
    rows = []
    special = {}
    for kind, count, label in (("planned_bulk", 3, 0), ("accidental_mass", 6, 1), ("small_incident", 4, 1)):
        for _ in range(count):
            special[(rng.randrange(n_windows), rng.choice(list(sizes)))] = (kind, label)
    for w in range(n_windows):
        hour = (w * window_min // 60) % 24
        lam = 0.4 if 8 <= hour <= 20 else 0.05
        for table, size in sizes.items():
            n = _poisson(rng, lam)
            kind, label = "normal", 0
            if (w, table) in special:
                kind, label = special[(w, table)]
                n += {"planned_bulk": rng.randint(60, 250), "accidental_mass": rng.randint(80, 800),
                      "small_incident": rng.randint(20, 60)}[kind]
            rows.append({"seed": seed, "window": w, "table": table, "table_size": size, "deletes": n,
                         "kind": kind, "label": label})
    return rows


def evaluate(rows, min_rows, pct):
    from src.monitoring.anomaly import rule_mass_change
    tp = fp = fn = tn = 0
    for r in rows:
        flagged = bool(rule_mass_change({r["table"]: r["deletes"]}, {r["table"]: r["table_size"] + r["deletes"]},
                                        min_rows, pct))
        if flagged and r["label"]:
            tp += 1
        elif flagged:
            fp += 1
        elif r["label"]:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 3)}


def exp_anomaly(args):
    tune = [r for s in args.tune_seeds for r in synthetic_windows(s)]
    test = [r for s in args.test_seeds for r in synthetic_windows(s)]
    out_dir = ROOT / "data" / "dataset" / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in (("tune", tune), ("test", test)):
        with open(out_dir / f"anomaly_windows_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    grid = []
    for min_rows in (20, 30, 50, 75, 100):
        for pct in (1, 2, 5, 10):
            grid.append({"min_rows": min_rows, "pct": pct, **evaluate(tune, min_rows, pct)})
    best = max(grid, key=lambda g: (g["f1"], g["precision"]))
    write_csv("anomaly_tuning_grid.csv", grid)
    test_res = {"min_rows": best["min_rows"], "pct": best["pct"], **evaluate(test, best["min_rows"], best["pct"])}
    default_res = {"min_rows": 50, "pct": 5, **evaluate(test, 50, 5)}
    write_csv("anomaly_test.csv", [dict(test_res, setting="tuned"), dict(default_res, setting="default")])
    print("best on tuning seeds:", best)
    print("tuned thresholds on test seeds:", test_res)
    print("default thresholds on test seeds:", default_res)
    print("Note: synthetic data - report it as such; see docs/experiments.md.")


def exp_ai(args):
    from src.ai import context_builder, gemini_client, validator
    if not gemini_client.available():
        print("GEMINI_API_KEY is not set - AI evaluation needs the real API.")
        sys.exit(1)
    questions = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    ctx = context_builder.build_context()
    expected = validator.recommend()["backup_id"]
    rows = []
    for q in questions:
        try:
            ai = gemini_client.ask(q["question"], ctx)
            rec = ai.get("recommended_backup_id")
            err = ""
        except Exception as exc:
            rec, err = None, type(exc).__name__
        check = validator.validate(rec)
        rows.append({"id": q["id"], "type": q["type"], "question": q["question"], "ai_backup_id": rec,
                     "backend_backup_id": expected,
                     "match": (rec == expected) if q["type"] == "recommendation" else "",
                     "overridden": "overridden_ai_suggestion" in check, "error": err})
        print(rows[-1])
        time.sleep(args.delay)
    write_csv("ai_eval.csv", rows)
    rec_rows = [r for r in rows if r["type"] == "recommendation"]
    if rec_rows:
        print(f"recommendation match: {sum(1 for r in rec_rows if r['match'])}/{len(rec_rows)}; "
              f"overridden: {sum(1 for r in rows if r['overridden'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup"); b.add_argument("--runs", type=int, default=10); b.add_argument("--label", default="medium")
    r = sub.add_parser("restore"); r.add_argument("--runs", type=int, default=5); r.add_argument("--label", default="medium")
    r.add_argument("--delete-pct", type=float, default=10); r.add_argument("--i-understand", action="store_true")
    r.add_argument("--no-safety-backup", action="store_true")
    i = sub.add_parser("integrity"); i.add_argument("--samples", type=int, default=20); i.add_argument("--seed", type=int, default=11)
    a = sub.add_parser("anomaly"); a.add_argument("--tune-seeds", type=int, nargs="+", default=[1, 2, 3])
    a.add_argument("--test-seeds", type=int, nargs="+", default=[4, 5, 6])
    q = sub.add_parser("ai"); q.add_argument("--questions", default=str(ROOT / "docs" / "ai_eval_questions.json"))
    q.add_argument("--delay", type=float, default=4.0)
    args = ap.parse_args()
    {"backup": exp_backup, "restore": exp_restore, "integrity": exp_integrity,
     "anomaly": exp_anomaly, "ai": exp_ai}[args.cmd](args)


if __name__ == "__main__":
    main()
