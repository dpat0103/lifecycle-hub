-- Simulated HR system of record. HR owns this database; the hub only reads it.
-- worker is system-versioned (ADR 0004), so every past state of a worker can be
-- queried with FOR SYSTEM_TIME. version increments on every change and is what
-- the hub uses to order events per person (ADR 0006).
SET XACT_ABORT ON;
BEGIN TRANSACTION;

CREATE TABLE dbo.department (
    department_code NVARCHAR(10) NOT NULL CONSTRAINT pk_department PRIMARY KEY,
    name NVARCHAR(100) NOT NULL
);

CREATE TABLE dbo.job (
    job_code NVARCHAR(10) NOT NULL CONSTRAINT pk_job PRIMARY KEY,
    title NVARCHAR(100) NOT NULL
);

CREATE TABLE dbo.worker (
    worker_id NVARCHAR(20) NOT NULL CONSTRAINT pk_worker PRIMARY KEY,
    first_name NVARCHAR(100) NOT NULL,
    last_name NVARCHAR(100) NOT NULL,
    work_email NVARCHAR(256) NOT NULL CONSTRAINT uq_worker_work_email UNIQUE,
    department NVARCHAR(10) NOT NULL
        CONSTRAINT fk_worker_department REFERENCES dbo.department (department_code),
    job_code NVARCHAR(10) NOT NULL
        CONSTRAINT fk_worker_job REFERENCES dbo.job (job_code),
    manager_worker_id NVARCHAR(20) NULL
        CONSTRAINT fk_worker_manager REFERENCES dbo.worker (worker_id),
    employment_status NVARCHAR(20) NOT NULL
        CONSTRAINT ck_worker_employment_status CHECK (employment_status IN (N'active', N'leave', N'terminated')),
    start_date DATE NOT NULL,
    end_date DATE NULL,
    version INT NOT NULL CONSTRAINT df_worker_version DEFAULT 1
        CONSTRAINT ck_worker_version CHECK (version > 0),
    last_modified_at DATETIME2(3) NOT NULL CONSTRAINT df_worker_last_modified_at DEFAULT SYSUTCDATETIME(),
    valid_from DATETIME2 GENERATED ALWAYS AS ROW START HIDDEN NOT NULL,
    valid_to DATETIME2 GENERATED ALWAYS AS ROW END HIDDEN NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to),
    CONSTRAINT ck_worker_dates CHECK (end_date IS NULL OR end_date >= start_date),
    -- A terminated worker always has an end date; HR states when access must end.
    CONSTRAINT ck_worker_terminated_end_date CHECK (employment_status <> N'terminated' OR end_date IS NOT NULL)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = dbo.worker_history));

CREATE INDEX ix_worker_manager ON dbo.worker (manager_worker_id);

COMMIT TRANSACTION;
