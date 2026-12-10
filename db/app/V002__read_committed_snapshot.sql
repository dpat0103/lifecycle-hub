-- Readers see the last committed version of a row instead of waiting for writers,
-- so concurrent SCIM requests from the hub do not block or deadlock each other.
-- Azure SQL Database has this setting on by default; this matches it locally.
--
-- ALTER DATABASE cannot run inside a transaction. WITH ROLLBACK IMMEDIATE ends
-- other open connections, so run migrations with the app stopped.
ALTER DATABASE CURRENT SET READ_COMMITTED_SNAPSHOT ON WITH ROLLBACK IMMEDIATE;
