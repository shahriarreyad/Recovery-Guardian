-- =====================================================================
-- Oracle AI Recovery Guardian - database users
-- Run as SYSTEM, connected to the PLUGGABLE database (FREEPDB1 / XEPDB1),
-- NOT the CDB root. Example (SQL*Plus / SQLcl):
--   sql system/<password>@localhost:1521/FREEPDB1 @data/users.sql
-- Change the passwords before running.
-- =====================================================================

-- Schema owner: owns all tables, triggers and sequences. Used for setup.
CREATE USER arg_owner IDENTIFIED BY "ArgOwner#2026" DEFAULT TABLESPACE users QUOTA UNLIMITED ON users;
GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE TRIGGER, CREATE VIEW, CREATE PROCEDURE TO arg_owner;

-- Application account (Level 2 least privilege). Receives only object grants
-- from data/grants.sql. Has no DDL rights.
CREATE USER arg_app IDENTIFIED BY "ArgApp#2026";
GRANT CREATE SESSION TO arg_app;

-- Optional: isolated test schema for destructive integration tests.
-- CREATE USER arg_test IDENTIFIED BY "ArgTest#2026" DEFAULT TABLESPACE users QUOTA UNLIMITED ON users;
-- GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE TRIGGER, CREATE VIEW, CREATE PROCEDURE TO arg_test;
