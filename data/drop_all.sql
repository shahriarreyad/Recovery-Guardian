-- =====================================================================
-- DANGER: drops every project object in the current schema.
-- Use only on a development/test schema. Run as ARG_OWNER.
-- Child tables first (reverse dependency order).
-- =====================================================================
DROP TABLE notification_log PURGE;
DROP TABLE notification_preferences PURGE;
DROP TABLE system_settings PURGE;
DROP TABLE system_alerts PURGE;
DROP TABLE data_change_log PURGE;
DROP TABLE audit_logs PURGE;
DROP TABLE recovery_logs PURGE;
DROP TABLE recovery_jobs PURGE;
DROP TABLE student_performance PURGE;
DROP TABLE payments PURGE;
DROP TABLE enrollments PURGE;
DROP TABLE courses PURGE;
DROP TABLE students PURGE;
DROP TABLE teachers PURGE;
DROP TABLE departments PURGE;
DROP TABLE dataset_import_errors PURGE;
DROP TABLE dataset_column_mappings PURGE;
DROP TABLE dataset_imports PURGE;
DROP TABLE dataset_files PURGE;
DROP TABLE backup_records PURGE;
DROP TABLE backup_metadata PURGE;
DROP TABLE backup_jobs PURGE;
DROP TABLE admin_users PURGE;
