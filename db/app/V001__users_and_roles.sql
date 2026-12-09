-- Downstream App database, owned by the C# app (ADR 0003). Users and their roles
-- are system-versioned so the app can answer "who had role X on date Z" (ADR 0004).
-- A role removal is a DELETE from user_roles; the history table keeps the old row.
SET XACT_ABORT ON;
BEGIN TRANSACTION;

CREATE TABLE dbo.users (
    id UNIQUEIDENTIFIER NOT NULL CONSTRAINT pk_users PRIMARY KEY,
    -- The provisioning client's id for the person (the hub sends the HR worker ID).
    external_id NVARCHAR(100) NULL,
    user_name NVARCHAR(256) NOT NULL CONSTRAINT uq_users_user_name UNIQUE,
    display_name NVARCHAR(256) NULL,
    given_name NVARCHAR(100) NULL,
    family_name NVARCHAR(100) NULL,
    email NVARCHAR(256) NULL,
    active BIT NOT NULL,
    created_at DATETIME2(3) NOT NULL,
    updated_at DATETIME2(3) NOT NULL,
    valid_from DATETIME2 GENERATED ALWAYS AS ROW START NOT NULL,
    valid_to DATETIME2 GENERATED ALWAYS AS ROW END NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = dbo.users_history));

-- One account per provisioned person. NULL is allowed for accounts created
-- inside the app itself, which is how orphans arise.
CREATE UNIQUE INDEX uq_users_external_id ON dbo.users (external_id) WHERE external_id IS NOT NULL;

CREATE TABLE dbo.user_roles (
    user_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT fk_user_roles_user REFERENCES dbo.users (id),
    role_name NVARCHAR(100) NOT NULL,
    granted_at DATETIME2(3) NOT NULL,
    valid_from DATETIME2 GENERATED ALWAYS AS ROW START NOT NULL,
    valid_to DATETIME2 GENERATED ALWAYS AS ROW END NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to),
    CONSTRAINT pk_user_roles PRIMARY KEY (user_id, role_name)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = dbo.user_roles_history));

CREATE INDEX ix_user_roles_role_name ON dbo.user_roles (role_name);

COMMIT TRANSACTION;
