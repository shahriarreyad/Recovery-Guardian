# Level 3 (optional): True Oracle Point-in-Time Recovery with RMAN

> **Run this ONLY on a separate virtual machine / test instance.** Database PITR rewinds the
> *whole* database (or PDB). Everything done after the target time is lost. The Flask app never
> runs these commands; they are executed by hand by a DBA.

## 1. How it differs from the project's snapshot recovery

| | Application snapshot (core project) | RMAN PITR (this lab) |
|---|---|---|
| What is saved | Rows of 7 application tables (logical JSON) | Datafiles, control file, archived redo logs (physical) |
| Recovery points | Only stored snapshots | Any time/SCN covered by backup + archived redo |
| Scope | Application tables only | Whole database or PDB |
| Privileges | Normal schema DML | SYSDBA / SYSBACKUP, OS access |
| Risk | Single transaction, rolled back on error | Instance restart, `OPEN RESETLOGS` |

## 2. Requirements and limitations

* **Edition:** RMAN and ARCHIVELOG mode are available in Oracle Database Free/XE and
  Enterprise Edition. Some features (e.g. `RECOVER TABLE`, Flashback Database) are tied to
  specific editions/options - check the *Licensing Information* guide for your exact version
  before relying on them.
* **Privileges:** connect as `SYSDBA` (or `SYSBACKUP`) on the database server, e.g. `rman target /`.
* **Disk:** archived redo logs grow continuously. Size the Fast Recovery Area and monitor it;
  a full FRA can stall the database.

## 3. Enable ARCHIVELOG mode (requires a restart)

```sql
-- SQL*Plus as SYSDBA on the CDB
SHUTDOWN IMMEDIATE;
STARTUP MOUNT;
ALTER DATABASE ARCHIVELOG;
ALTER DATABASE OPEN;
ALTER SYSTEM SET db_recovery_file_dest_size = 10G SCOPE=BOTH;
ALTER SYSTEM SET db_recovery_file_dest = 'C:\oracle\fra' SCOPE=BOTH;
ARCHIVE LOG LIST;   -- should show "Archive Mode"
```

## 4. Take a backup

```text
rman target /
RMAN> BACKUP DATABASE PLUS ARCHIVELOG;
RMAN> LIST BACKUP SUMMARY;
```

## 5. Experiment: recover to a point in time

1. Note the time: `SELECT TO_CHAR(SYSDATE,'YYYY-MM-DD HH24:MI:SS') FROM dual;`
2. Make a change you want to undo (e.g. delete rows in a test table), `COMMIT`.
3. Run PITR to the noted time:

```text
RMAN> SHUTDOWN IMMEDIATE;
RMAN> STARTUP MOUNT;
RMAN> RUN {
        SET UNTIL TIME "TO_DATE('2026-11-06 14:30:00','YYYY-MM-DD HH24:MI:SS')";
        RESTORE DATABASE;
        RECOVER DATABASE;
      }
RMAN> ALTER DATABASE OPEN RESETLOGS;
```

4. Verify the deleted rows are back, then take a fresh full backup (a new incarnation starts after RESETLOGS).

## 6. Read-only integration with the app (optional)

Grant a read-only account access to RMAN history and show it on a dashboard card:

```sql
GRANT SELECT_CATALOG_ROLE TO arg_readonly;
SELECT session_key, input_type, status, start_time, end_time, output_bytes_display
  FROM v$rman_backup_job_details ORDER BY start_time DESC;
```

Record screenshots and timings in the report as a *separate* experiment, clearly labelled as
RMAN PITR, so it is never confused with the application's snapshot recovery.
