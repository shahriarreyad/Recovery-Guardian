-- =====================================================================
-- Least-privilege grants for ARG_APP (Level 2). Run as ARG_OWNER after schema.sql.
-- Then set in .env:  ORACLE_USER=arg_app  ORACLE_SCHEMA=ARG_OWNER
-- ARG_APP gets NO DDL rights, cannot UPDATE/DELETE audit logs and
-- cannot change backup checksums (trigger trg_bm_protect).
-- =====================================================================

-- University data: full DML (CRUD, import, restore)
GRANT SELECT, INSERT, UPDATE, DELETE ON departments TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON teachers TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON students TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON courses TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON enrollments TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON payments TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON student_performance TO arg_app;

-- Backup / recovery metadata: no DELETE
GRANT SELECT, INSERT, UPDATE ON backup_jobs TO arg_app;
GRANT SELECT, INSERT, UPDATE ON backup_metadata TO arg_app;
GRANT SELECT, INSERT ON backup_records TO arg_app;
GRANT SELECT, INSERT, UPDATE ON recovery_jobs TO arg_app;
GRANT SELECT, INSERT ON recovery_logs TO arg_app;

-- Dataset management (DELETE only on draft mappings/errors)
GRANT SELECT, INSERT, UPDATE ON dataset_files TO arg_app;
GRANT SELECT, INSERT, UPDATE ON dataset_imports TO arg_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON dataset_column_mappings TO arg_app;
GRANT SELECT, INSERT, DELETE ON dataset_import_errors TO arg_app;

-- Monitoring: append-only audit; change log is written by triggers (owner rights)
GRANT SELECT, INSERT ON audit_logs TO arg_app;
GRANT SELECT ON data_change_log TO arg_app;
GRANT SELECT, INSERT, UPDATE ON system_alerts TO arg_app;
GRANT SELECT, UPDATE ON system_settings TO arg_app;
GRANT SELECT, INSERT, UPDATE ON notification_preferences TO arg_app;
GRANT SELECT, INSERT ON notification_log TO arg_app;
GRANT SELECT, UPDATE ON admin_users TO arg_app;
