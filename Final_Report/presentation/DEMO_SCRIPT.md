# Oracle AI Recovery Guardian (ARG): 5-Minute Live Demo Script

All values below were read from the live Oracle database (`localhost:1521/FREEPDB1`, Oracle 23.26.4)
and the project code on **2026-12-10 at about 02:40**.
Anything marked **CHECK LIVE** changes during the demo. Read it from the screen and don't memorise it.

App URL: **http://127.0.0.1:8765**. Sign in as **shahriarreyad** (SUPER_ADMIN). You will need this password again for the restore.

---

## 0. Before you start (do this 10 minutes before)

| # | Do this | Why |
|---|---|---|
| 1 | Start the app: `.\venv\Scripts\python.exe app.py` and open http://127.0.0.1:8765 | Port 8765 comes from `.env` (not 5000 as the README says). |
| 2 | **Backups → Schedule → "Backup every (minutes, 0 = off)"**. It is currently **1**. Set it to **0** (or 60) and click **Save**. | A scheduled snapshot is taken **every minute** right now. During the demo, IDs would jump and the timeline would fill with dots. Set it back afterwards if you want. |
| 3 | **Backups → Create a manual backup**, label `Before live demo` → **Create backup**. Check it shows SUCCESS / VERIFIED. | This is your safety net if anything goes wrong. |
| 4 | Keep `data\dataset\sample_student_performance.csv` ready in the file picker. | This is the import file (section 3). |
| 5 | **Do not resolve alert #13.** | The AI answer ("Backup #24") is based on this open incident. |
| 6 | Leave `DEMO_MODE=false`. The demo below does **not** use the incident simulator. | The simulator deletes real rows. You don't need it: the real incident from 29 Nov is already in the database. |
| 7 | **Never restore Backup #24 live.** Only preview it. | #24 is from 29 Nov. Restoring it would roll back every change since then, including today's imports, in all seven tables. |
| 8 | If you rehearse first: afterwards, open **Dataset Management → Uploaded Datasets** and delete the rehearsal file. Then restore its "Before dataset import #…" backup. | The app refuses to upload the exact same file twice (SHA-256 duplicate check). |

---

## 1. The 5-minute speaking script

### Part 1: Introduction and Dashboard (0:00 to 0:30)

**A. PAGE:** Dashboard
**B. ACTION:** Stay on the page. Move the mouse over the cards, then "Records per table".
**C. SAY:**
> "Good morning. This is Oracle AI Recovery Guardian.
> It protects a university database in Oracle 26ai.
> If data is deleted by mistake, it helps us find the problem, choose a safe backup and restore it.
> The workflow is: backup, monitor, detect, recommend, preview, restore, verify and audit.
> It protects seven tables: departments, teachers, students, courses, enrollments, payments and student performance.
> Right now they hold about six thousand two hundred records."

**D. POINT AT:** Database connected · Total records **6,191** (CHECK LIVE) · Records per table: Students 1,001, Enrollments 3,000, Payments 2,000 · Backup outcomes · Active alerts (top one: #13 Mass deletion on ENROLLMENTS).
**E. TIME:** 30 s

---

### Part 2: Dataset Management (0:30 to 1:30)

**A. PAGE:** Dataset Management → tab "Upload & Import"
**B. ACTION:**
1. Choose `sample_student_performance.csv` → **Upload & preview**.
2. "Oracle target table" → **STUDENT_PERFORMANCE** → **Suggest column mapping →**
3. Show the mapping → **Save mapping & validate →**
4. Show the validation result (197 valid, 3 errors).
5. Import mode is already **VALID_ROWS_ONLY** (STRICT is disabled because of errors). Tick the confirmation box → **Import into Oracle** → **Import**.

**C. SAY:**
> "Now I will import real data from a CSV file.
> This file has two hundred student performance records.
> It has no names or emails, so it does not belong in the STUDENTS table.
> It belongs in STUDENT_PERFORMANCE.
> The system suggests the column mapping automatically.
> StudentID goes to EXTERNAL_REF. It is the dataset's own ID, not our Oracle student key.
> Columns with no matching Oracle column are kept as JSON.
> Now validation. One hundred ninety-seven rows are valid. Three are rejected:
> one age is the text 'abc', one GPA is 7.5, and one student ID appears twice.
> I import only the valid rows.
> Before importing, the system takes a safety backup automatically.
> The import runs in one transaction.
> Note: this imports into an existing table. It never creates new tables."

**D. POINT AT:** 200 rows · mapping confidence · the 3 error rows (row 19, 60, 122) · result "Inserted **197** row(s)… Safety backup **#N**". **Write down N. You need it in Part 7.** (CHECK LIVE)

**Quick verify (5 s):** **Database Explorer** → table STUDENT_PERFORMANCE → search `SP0001` → the row appears. Row count is now **227** (30 + 197).
> "And here are the new records in Oracle."

**E. TIME:** 60 s

---

### Part 3: Backup Management (1:30 to 2:00)

**A. PAGE:** Backups
**B. ACTION:** Label `After import` → **Create backup**. Point at the new row in Backup history.
**C. SAY:**
> "Now a manual backup.
> A snapshot copies all seven tables at the same moment.
> We back them up together because they are linked by foreign keys. A restore must be consistent.
> The file gets a SHA-256 checksum.
> If the file changes, the status becomes CORRUPTED. If it is deleted, MISSING. If the backup could not be written, FAILED.
> Only a VERIFIED backup is safe to restore.
> So we always take a backup before any risky operation."

**D. POINT AT:** new backup ID (CHECK LIVE), type MANUAL, status SUCCESS, integrity **VERIFIED**, records **6,388** (6,191 + 197, CHECK LIVE). Also point at the 4 FAILED rows from the fault-injection tests (#13, #14, #21, #22).
**E. TIME:** 30 s

---

### Part 4: Anomaly Detection (2:00 to 2:40)

**A. PAGE:** Anomalies
**B. ACTION:** Show "Detection rules", then the Alerts list. Click alert **#11** (or #13).
**C. SAY:**
> "The anomaly scanner runs automatically every minute. It has six rules.
> Mass delete: more than fifty rows, or five percent of a table, in five minutes.
> Mass update: more than one hundred rows, or ten percent.
> Failed login: five failures in ten minutes.
> Backup fail streak: two failed backups in a row.
> Stale backup: no successful backup for twenty-four hours.
> Change spike: unusual activity compared with the last seven days.
> Here is a real incident. Three hundred enrollment rows were deleted at once.
> The threshold was one hundred fifty, five percent of three thousand. So the system raised a critical alert.
> Planned imports and restores are excluded, so our import did not trigger an alert."

**D. POINT AT:** Alert **#11**: MASS_DELETE, CRITICAL, ENROLLMENTS, metric **300**, threshold **150**, window 2026-11-29 23:21:13. Also #12 FAILED_LOGIN (`tc_lock`, 6 ≥ 5) and #5/#10 BACKUP_FAIL_STREAK (2 = 2), if time allows.
**E. TIME:** 40 s

---

### Part 5: Recovery Timeline (2:40 to 3:25)

**A. PAGE:** Recovery Timeline
**B. ACTION:**
1. From `2026-11-29 23:15` → To `2026-11-29 23:25` → **Apply**.
2. Point at the red alert dots at 23:21–23:22.
3. Timestamp `2026-11-29 23:21:30` → **Find nearest snapshot**.
4. Scroll to **Changes since that snapshot**.

**C. SAY:**
> "This is the recovery timeline. Time goes from left to right.
> It shows three things: snapshots, alerts and recoveries.
> Green snapshots are verified. Amber are not yet verified. Red ones failed or are corrupted.
> Here, at 23:21, is the mass delete alert.
> I pick a time just after the incident, 23:21:30, and click Find nearest snapshot.
> It returns Backup 24, taken at 23:21:10. That is twenty seconds before the damage.
> It always picks the nearest valid snapshot at or before the time I chose.
> The next snapshot, at 23:21:59, has only 5,863 records. It was taken after the damage, so it is not a good choice.
> Below, we see what changed since Backup 24, including three hundred deletes on ENROLLMENTS.
> One important point: we restore stored snapshots only.
> We cannot restore to any second we like. That needs Oracle RMAN and archived redo logs, which is a separate lab."

**D. POINT AT:** Backup **#24** "Recovery point before incident" · 23:21:10 · **6,163** records · VERIFIED · "after" = #25 PRE_RESTORE with **5,863** records (= 300 fewer) · red dots for #21/#22 FAILED · recoveries #24, #25 (rolled back), #27 (success) · Changes since: ENROLLMENTS D **300**; totals 312 deletes, 5 updates, **40** inserts before your import (about **237** after it, CHECK LIVE).
**E. TIME:** 45 s

---

### Part 6: AI Recovery Assistant (3:25 to 3:55)

**A. PAGE:** AI Assistant
**B. ACTION:** Type `Which verified snapshot is suitable for recovery?` → **Ask**.
**C. SAY:**
> "Now I ask the assistant in plain English.
> First, a context builder collects backup and alert summaries. These are metadata only, never student data.
> Today it runs in offline rule-based mode, because no Gemini key is configured.
> With a key, Gemini writes the answer, but the backend still checks it.
> It recommends Backup 24. That is the latest verified snapshot before open incident 13.
> The AI cannot run SQL and it cannot restore anything.
> It only recommends. An administrator must preview and confirm."

**D. POINT AT:** mode **fallback** / confidence **RULE_BASED** · answer text: *"Recommended recovery point: Backup #24 - latest usable snapshot taken before open incident #13 (MASS_DELETE). Open Recovery Preview to review the changes before confirming."*
**E. TIME:** 30 s

---

### Part 7: Recovery Preview and Restore (3:55 to 4:40)

**A. PAGE:** Recovery Preview
**B. ACTION (safe live restore):**
1. Successful backup → choose the **"Before dataset import #…"** backup from Part 2 (ID **N**, CHECK LIVE). **Not #24.**
2. **Generate preview**. Show STUDENT_PERFORMANCE: − Delete **197**, all other tables 0.
3. **↺ Restore Backup #N…** → type `RESTORE N` → enter your password → **Restore now**.

**C. SAY:**
> "Before any restore, we preview it.
> Green rows will be re-inserted, red rows deleted, yellow rows reverted.
> The preview reads data only. It changes nothing.
> I am restoring the backup taken just before my import. It will remove the 197 imported rows.
> I must type the exact text and enter my password again.
> First, the system takes a PRE_RESTORE safety backup automatically.
> Then it locks the seven tables and runs everything in one transaction.
> It deletes in child-to-parent order and inserts in parent-to-child order, so foreign keys stay valid.
> At the end it compares checksums with the snapshot.
> If anything does not match, it rolls back. If everything matches, it commits.
> The database is now exactly as it was before the import."

**D. POINT AT:** preview countdown "Preview valid 9:xx" (10-minute token) · result: Deleted **~6,388** and inserted **~6,191** rows in about 1–2 s (CHECK LIVE) · verification **PASSED** · Recovery history shows the new PRE_RESTORE safety backup.

**If you prefer not to restore live:** preview Backup **#24** instead and **stop at the confirm dialog**. Say: "In a real incident I would confirm here."

**E. TIME:** 45 s

---

### Part 8: Audit Logs and Conclusion (4:40 to 5:00)

**A. PAGE:** Audit Logs
**B. ACTION:** Show the top rows: RECOVERY_EXECUTE, RECOVERY_PREVIEW, AI_QUERY, BACKUP_CREATE, DATASET_IMPORT…
**C. SAY:**
> "Every important action is recorded here: who did it, when, and the result.
> That gives full accountability.
> To conclude: Recovery Guardian backs up, watches for danger, recommends a safe snapshot, and restores it safely, with a human always in control.
> Thank you."

**D. POINT AT:** your own actions from the last 5 minutes at the top of the list, and the total count (293 before the demo, CHECK LIVE).
**E. TIME:** 20 s

---

## 2. Page-by-page checklist (tick as you go)

- [ ] **Dashboard**: total records 6,191 · 7 tables · active alert #13
- [ ] **Dataset Management**: upload `sample_student_performance.csv` → STUDENT_PERFORMANCE → suggest mapping → validate (197 / 3) → VALID_ROWS_ONLY → tick box → Import → **note safety backup #N**
- [ ] **Database Explorer**: STUDENT_PERFORMANCE → search `SP0001` → 227 rows
- [ ] **Backups**: create `After import` → SUCCESS / VERIFIED / 6,388 records
- [ ] **Anomalies**: 6 rules · alert #11 (300 vs 150)
- [ ] **Recovery Timeline**: 2026-11-29 23:15 → 23:25 · timestamp 23:21:30 · nearest = #24
- [ ] **AI Assistant**: question → "Backup #24 … incident #13" · mode fallback
- [ ] **Recovery Preview**: backup #N → preview (−197) → `RESTORE N` + password → PASSED
- [ ] **Audit Logs**: show recent actions → conclusion
- [ ] Afterwards: set the backup schedule back if you want it

---

## 3. The CSV file to use

**File:** `data/dataset/sample_student_performance.csv` (200 data rows, 10 columns, UTF-8, comma-separated)

**Why this file:**
- It has **never been uploaded**. `demo_upload.csv` was already uploaded as file #21 / import #22, so the app would refuse it with *"This exact file was already uploaded"*.
- It matches STUDENT_PERFORMANCE automatically. All 8 measurable columns map with high confidence.
- It contains exactly 3 bad rows, so you can show validation **and** a successful import of 197 rows.

**Target table:** **STUDENT_PERFORMANCE**, not STUDENTS. STUDENTS needs name, email and department, and this file has none of them. An earlier attempt to import into STUDENTS (import #42) failed. STUDENT_PERFORMANCE's `STUDENT_ID` foreign key is deliberately excluded from auto-mapping, so `SP0001`-style IDs never collide with Oracle keys.

**Mapping (what the app suggests, verified by running the real mapper):**

| CSV column | Oracle column | Method / confidence |
|---|---|---|
| StudentID | EXTERNAL_REF | synonym, 0.9 |
| Age | AGE | exact, 1.0 |
| Gender | GENDER | exact, 1.0 |
| StudyTimeWeekly | STUDY_HOURS_WEEKLY | synonym, 0.9 |
| Absences | ABSENCES | exact, 1.0 |
| Attendance | ATTENDANCE_PCT | synonym, 0.9 |
| GPA | GPA | exact, 1.0 |
| GradeClass | GRADE_CLASS | exact, 1.0 |
| ParentalSupport | EXTRA_ATTRIBUTES (JSON) | extra, 0.5 |
| Extracurricular | EXTRA_ATTRIBUTES (JSON) | extra, 0.5 |

The date format setting does not matter here (the file has no date columns).

**Validation checks applied:** file type/encoding/delimiter detection; duplicate-file check (SHA-256); type conversion; Oracle CHECK ranges (age 5–100, study hours 0–168, absences ≥ 0, attendance 0–100, GPA 0–5); foreign keys; duplicates inside the file; duplicates already in Oracle.

**Expected result (the real validator was run read-only against the live DB):**

| Row (line no.) | StudentID | Error |
|---|---|---|
| 19 | SP0018 | TYPE_MISMATCH: AGE 'abc' is not a whole number |
| 60 | SP0059 | OUT_OF_RANGE: GPA 7.5 is above the maximum 5 |
| 122 | SP0120 | DUP_IN_FILE: duplicate of row 121 |

→ **197 valid, 3 errors.** STRICT would import nothing (rolled back). **VALID_ROWS_ONLY** inserts 197, and the status becomes **PARTIAL**. A PRE_IMPORT safety backup is created first. The rows are excluded from anomaly detection (session `IMPORT:`).

**Verify:** Database Explorer → STUDENT_PERFORMANCE → search `SP0001`, or search the import ID number (it matches SOURCE_IMPORT_ID and lists all 197 rows). Table count: 30 → **227**.

**Optional "bad file" mention:** `demo_upload.csv` has 2 invalid rows (DEMO013 age 3, DEMO014 GPA 6.50), but it is already uploaded. Mention it from the Import History tab (import #22: 15 rows, 13 inserted, PARTIAL). Don't re-upload it.

---

## 4. Real values to show

**Table counts (before demo):** DEPARTMENTS 11 · TEACHERS 49 · STUDENTS 1,001 · COURSES 100 · ENROLLMENTS 3,000 · PAYMENTS 2,000 · STUDENT_PERFORMANCE 30 · **Total 6,191**

**Backups:** 99 jobs at 02:38 (95 SUCCESS, all VERIFIED; 4 FAILED: #13, #14, #21, #22 from fault-injection tests). The total grows every minute until you turn the schedule off, so the dashboard number is **CHECK LIVE**.

| Backup | Type | Time | Records | Status |
|---|---|---|---|---|
| #24 | MANUAL "Recovery point before incident" | 2026-11-29 23:21:10 | 6,163 | VERIFIED: **the AI's recommendation** |
| #25 | PRE_RESTORE "Safety backup before recovery #25" | 2026-11-29 23:21:59 | 5,863 | VERIFIED (captured the damaged state) |
| #77 | MANUAL "Before Demo" | 2026-12-10 01:24:41 | 6,180 | VERIFIED |
| latest | SCHEDULED | every minute | 6,191 | VERIFIED (CHECK LIVE) |

**Alerts:**

| ID | Rule | Detail | Status |
|---|---|---|---|
| #11 | MASS_DELETE | 300 rows from ENROLLMENTS in 5 min, threshold 150 (5% of 3,000), window 2026-11-29 23:21:13, detected 23:21:54 | ACKNOWLEDGED |
| #13 | MASS_DELETE | same incident re-detected at 23:22:02 (threshold 165) | **OPEN**: shown on dashboard, used by AI |
| #12 | FAILED_LOGIN | `tc_lock`: 6 attempts in 10 min, threshold 5 | OPEN |
| #5, #10 | BACKUP_FAIL_STREAK | 2 consecutive failed backups (#13–14, #21–22) | ACK / RESOLVED |
| #26, #46 | STALE_BACKUP | no successful backup in 24 h (07 Dec, 10 Dec 00:41) | OPEN |
| none | MASS_UPDATE, CHANGE_SPIKE | rules active, never triggered | |

Other alerts in the list: BACKUP_CORRUPTED (#1, #6) / missing (#2, #7) and BACKUP_FAILED (#3, #4, #8, #9) from the integrity tests.

**Thresholds (live settings):** window 5 min · mass delete max(50 rows, 5%) · mass update max(100 rows, 10%) · failed login 5 in 10 min · fail streak 2 · stale 24 h · spike mean + 3σ of previous 7 days' hourly counts, min 20 changes, needs 24 h of history · login lockout 5 attempts / 15 min.

**Recoveries:** #27 restored Backup #24 on 2026-11-29 23:22:01: 6,163 rows inserted, 1,425 ms, verification PASSED. #25 ROLLED_BACK (a deliberate test of rollback). #24 restored #10, PASSED.

**Timeline (2026-11-29 23:15 → 23:25):** timestamp 23:21:30 → before = **#24** (23:21:10, 6,163, VERIFIED), after = #25 (23:21:59, 5,863). Changes since #24: 300 ENROLLMENTS deletes; overall 312 D / 5 U / 40 I before your import. Note: there are no amber (unverified) snapshots right now, because all 95 successful backups are VERIFIED.

**AI:** mode **fallback** (GEMINI_API_KEY is empty), confidence RULE_BASED, answer cites Backup #24 and incident #13.

**Audit:** 293 entries before the demo (top: BACKUP_CREATE 98, BACKUP_VERIFY 60, LOGIN_OK 34, RECOVERY_EXECUTE 16, AI_QUERY 16).

---

## 5. Emergency 3-minute version

Skip the Explorer check, the Part 3 manual backup, and the live restore.

1. **Dashboard (20 s):** "Recovery Guardian protects seven university tables in Oracle: about 6,200 records. Backup, monitor, detect, recommend, preview, restore, verify, audit."
2. **Dataset Management (40 s):** upload `sample_student_performance.csv` → STUDENT_PERFORMANCE → mapping → validate. "197 valid, 3 rejected: bad age, GPA 7.5, duplicate ID." Import VALID_ROWS_ONLY. "A safety backup was taken first; one transaction."
3. **Anomalies (25 s):** "Six rules, scanned every minute. Here, 300 enrollment rows were deleted; the threshold was 150, so a critical alert fired."
4. **Timeline (35 s):** set 23:15–23:25 on 29 Nov, timestamp 23:21:30 → Find nearest snapshot. "Backup 24, verified, 20 seconds before the damage. Only stored snapshots, not any second: that would need RMAN."
5. **AI Assistant (20 s):** ask the question. "Rule-based mode. It recommends Backup 24. It cannot run SQL or restore; a human decides."
6. **Recovery Preview (25 s):** preview Backup #24, show green/red/yellow, open the restore dialog and **cancel**. "Typed confirmation, password, safety backup, one transaction, checksum check."
7. **Close (15 s):** Audit Logs. "Every action is recorded. Thank you."
