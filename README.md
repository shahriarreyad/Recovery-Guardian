# Oracle AI Recovery Guardian

## 🌐 [**Live Demo → recovery-guardian.onrender.com**](https://recovery-guardian.onrender.com)

[![Live Demo](https://img.shields.io/badge/LIVE%20DEMO-Open%20website-brightgreen?style=for-the-badge&logo=render)](https://recovery-guardian.onrender.com)

> Login: `shahriarreyad` / `11111111`. Runs on sample data (Demo Mode); changes are disabled.

**An Intelligent Database Backup, Anomaly Detection and Snapshot-Based Recovery Management System
(with an optional Oracle RMAN Point-in-Time Recovery extension).**
Database Management System course project (Section Re_A) - Department of CSE, Daffodil International University.
Team: Rahat Shahriar Reyad (232-15-691), Anirban Roy Chowdhury Protik (232-15-816).
Course teacher: Md. Hasanuzzaman Dipu, Assistant Professor.

## 🌐 Live Demo
**[https://recovery-guardian.onrender.com](https://recovery-guardian.onrender.com)**

Login: `shahriarreyad` / `11111111` (or click **Fill in demo login** on the sign-in page).

The online version runs in **Demo Mode**: a free static site on Render that uses sample data from
`data/seed_small.sql`, with no live Oracle database behind it. You can browse every page: dashboard,
Explorer, backups, recovery preview, alerts, audit log, AI assistant and dataset preview. Actions that
change data (backup, restore, import) are disabled and say so. To use the full system with Oracle,
run it locally (see *Run Live Demo* below). Details: [docs/DEMO_DEPLOY.md](https://github.com/shahriarreyad/Recovery-Guardian/blob/demo-site/docs/DEMO_DEPLOY.md).

## Project Overview
A web-based backup and recovery manager for an Oracle university database. It takes read-consistent
snapshot backups with SHA-256 integrity checks, tracks every data change with triggers, detects mass
deletions and other anomalies, previews exactly what a restore will change, and restores a verified
snapshot in one transaction. An AI assistant answers recovery questions from read-only metadata.

## Run Benchmark
```powershell
python scripts/run_experiments.py backup --runs 5 --label medium
python scripts/run_experiments.py restore --runs 3 --delete-pct 10 --label medium --i-understand   # test DB only
python scripts/run_experiments.py integrity --samples 20
python scripts/run_experiments.py anomaly
```

## Run Live Demo
```powershell
python app.py        # http://127.0.0.1:5000
```

## Results
Measured on AMD Ryzen 5 7535HS, 8 GB RAM, Oracle AI Database 26ai Free 23.26.3 (mean ± s.d.).

| Dataset | Records | Backup (ms) | File (KB) | Restore (ms) | Correct restores |
|---|---:|---:|---:|---:|---:|
| Small | 640 | 29.2 ± 9.3 | 15.9 | 219 ± 131 | 3/3 |
| Medium | 6,160 | 141.2 ± 8.1 | 138.3 | 1,093 ± 47 | 3/3 |
| Large | 60,460 | 1,900.6 ± 465.7 | 1,366.1 | 10,109 ± 233 | 3/3 |

| Evaluation | Result |
|---|---|
| Integrity verification (20 tampered copies) | 20/20 classified correctly |
| Mass-delete detection, default thresholds (50 rows, 5 %) | P 0.720 · R 0.600 · F1 0.655 |
| Mass-delete detection, tuned thresholds (20 rows, 1 %) | P 0.763 · R 0.967 · F1 0.853 |

Anomaly results use labelled synthetic windows (see [docs/experiments.md](docs/experiments.md)).

> **Honest scope.** The core system performs *application-level snapshot* backup and restore of
> the University tables. It is **not** Oracle physical backup or RMAN point-in-time recovery.
> True PITR is documented as a separate, optional lab in [docs/rman_pitr_lab.md](docs/rman_pitr_lab.md).

## Features

| Module | What it does |
|---|---|
| Authentication | scrypt password hashes, sessions, CSRF, roles (SUPER_ADMIN / DBA / VIEWER), lockout |
| Dashboard | live Oracle statistics, activity charts, backup outcomes, alerts, recoveries |
| Database Explorer | whitelist-driven CRUD with bind variables, FK-safe deletes, audit |
| Backup Management | read-consistent snapshots (`SET TRANSACTION READ ONLY`), JSONL.gz files, SHA-256, schedule, download |
| Integrity verification | VERIFIED / CORRUPTED / MISSING / VERIFY_FAILED, immutable checksums (trigger) |
| Recovery Preview & Restore | row-level diff, one-time token, typed confirmation + password, safety backup, single transaction, checksum + FK verification |
| Recovery Timeline | snapshots, alerts and recoveries on one axis; nearest valid snapshot for any timestamp |
| Anomaly Detection | trigger-based change log; mass delete/update, failed logins, backup failure streak, stale backup, change spike |
| AI Recovery Assistant | Gemini over read-only metadata; backend validation of every recommendation; offline fallback |
| Email notifications | SMTP or Resend; per-admin preferences; notification log |
| Dataset Management | manual CSV/XLSX upload, content validation, profiling, column mapping, validation, transactional import, revert |
| Audit trail | append-only log of every security-relevant action |

## Project structure

```
app.py                Flask entry point (serves frontend/ and the REST API)
config.py             environment configuration (.env)
data/                 users.sql, schema.sql, grants.sql, drop_all.sql, validation.sql, seed*.sql, dataset/
frontend/             11 HTML pages, css/, js/, vendor/chart.umd.min.js (Chart.js 4.4.1, offline)
src/api/              REST blueprints
src/auth/             authentication and role checks
src/database/         pool, error mapping, table registry (whitelist), repository, binds, SQL splitter
src/backup/           snapshot writer, integrity, scheduler
src/recovery/         preview (diff), restore, timeline
src/monitoring/       audit, alerts, anomaly rules, settings, dashboard
src/ai/               context builder, Gemini client, validator, fallback
src/dataset/          storage, validator, preview, mapper, importer
src/notifications/    mailer
scripts/              init_db, create_admin, generate_dataset, load_dataset, simulate_workload, run_experiments
tests/                unit tests (no DB) + destructive Oracle integration tests (opt-in)
docs/                 RMAN lab, experiments, dataset documentation
```

## Setup (Windows)

1. **Install Python 3.11+** from python.org (tick "Add python.exe to PATH").
2. **Install Oracle Database Free** (23ai/26ai, or 21c XE) for Windows. Remember the SYS/SYSTEM password.
   The pluggable database is usually `FREEPDB1` (21c XE: `XEPDB1`). Check with `lsnrctl status`.
3. **Create the database users** (edit the passwords first):
   ```powershell
   sql system@localhost:1521/FREEPDB1 "@data/users.sql"      # SQLcl, or use SQL Developer
   ```
4. **Python environment**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   copy .env.example .env      # then edit ORACLE_PASSWORD, SECRET_KEY, ...
   ```
5. **Create the schema, an admin and the dataset**
   ```powershell
   python scripts/init_db.py
   python scripts/create_admin.py --username admin --email you@example.com --role SUPER_ADMIN
   python scripts/generate_dataset.py --size medium --seed 42
   python scripts/load_dataset.py --size medium
   python scripts/init_db.py --validate
   ```
6. **Run**
   ```powershell
   python app.py      # open http://127.0.0.1:5000
   ```

### Level 2 hardening (least privilege)
Run `python scripts/init_db.py --grants`, then in `.env` set `ORACLE_USER=arg_app`,
`ORACLE_PASSWORD=<arg_app password>`, `ORACLE_SCHEMA=ARG_OWNER`. The app then has no DDL rights
and cannot update or delete audit logs. (`load_dataset.py` and `init_db.py` must still run as the owner.)

### Optional
* **Gemini:** set `GEMINI_API_KEY` (and optionally `GEMINI_MODEL`). Without a key the assistant uses the rule-based fallback.
* **Email:** `MAIL_PROVIDER=smtp` with a Gmail App Password, or `MAIL_PROVIDER=resend` with `RESEND_API_KEY`.
* **Demo:** `DEMO_MODE=true` enables the incident simulator on the Anomaly page (test database only).

## Tests

```powershell
pytest -q                                         # unit + API smoke tests, no Oracle needed
$env:ARG_TEST_ORACLE="1"; pytest tests/test_integration_oracle.py -v   # DESTRUCTIVE, test schema only
```

## Experiments
See [docs/experiments.md](docs/experiments.md). Never copy numbers into the report that you did not measure yourself.

## Security summary
Bind variables everywhere; table/column names only from `src/database/table_registry.py`; CSRF on
all state-changing requests; HttpOnly SameSite cookies; strict Content-Security-Policy; secrets only
in `.env`; backup and upload folders are never served; uploaded SQL is never executed; the AI has no
database access; every destructive operation requires explicit confirmation and creates a safety backup.

## Dataset credits
The University data is synthetic. External datasets must be downloaded manually and cited with their licences (see [docs/dataset.md](docs/dataset.md)).
