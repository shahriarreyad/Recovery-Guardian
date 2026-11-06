# Dataset documentation

## 1. Synthetic University dataset (`scripts/generate_dataset.py`)

* **Fully fictional.** Names are random combinations of common Bangladeshi first/last names;
  emails use the reserved domain `example.edu`; phone numbers are random.
* **Reproducible:** `random.Random(seed)` + `Faker.seed_instance(seed)`; the same seed always
  produces identical files.
* **Sizes**

| Size | Departments | Teachers | Students | Courses | Enrollments | Payments |
|---|---|---|---|---|---|---|
| small | 5 | 15 | 100 | 20 | 300 | 200 |
| medium | 10 | 50 | 1,000 | 100 | 3,000 | 2,000 |
| large | 10 | 150 | 10,000 | 300 | 30,000 | 20,000 |

* **Rules enforced while generating** (and re-checked by `check_integrity()` and `data/validation.sql`):
  parents generated before children; course teacher from the same department; enrollment
  `(student, course, semester)` unique; enrollment and payment dates never before admission;
  date of birth before admission; CGPA 2.00-4.00 (normal distribution, mean 3.25).
* **Distributions:** designation, grade, payment type/method/status use fixed weights listed at
  the top of the script. Fall 2025 enrollments have no grade (semester in progress).

## 2. External datasets (manual download)

Download them yourself, read their licence and cite them in the report. Do **not** assume the
column names below - always check the Preview step after uploading.

| Source | Where | Suggested target |
|---|---|---|
| Oracle sample schemas | github.com/oracle-samples/db-sample-schemas | Install via the guided SQL workflow (separate schema), never through upload |
| Students Performance dataset | kaggle.com/datasets/rabieelkharoua/students-performance-dataset | `STUDENT_PERFORMANCE` |
| Bangladesh student academic performance | data.mendeley.com/datasets/dc3797vf3t | `STUDENT_PERFORMANCE` (inspect columns first) |
| Student performance and clustering | kaggle.com/dsv/13489035 | `STUDENT_PERFORMANCE` |

Performance datasets usually contain no names/emails, so they cannot go into `STUDENTS`
without inventing data. `STUDENT_PERFORMANCE` stores their measurable columns, keeps the
dataset's own id in `EXTERNAL_REF`, and can keep unmatched columns as JSON in
`EXTRA_ATTRIBUTES`.

## 3. Operational logs

* Live activity: `scripts/simulate_workload.py` performs real DML, so triggers write real
  `DATA_CHANGE_LOG` rows.
* Evaluation: `scripts/run_experiments.py anomaly` writes labelled synthetic windows to
  `data/dataset/eval/` (seeds 1-3 tuning, 4-6 testing).
