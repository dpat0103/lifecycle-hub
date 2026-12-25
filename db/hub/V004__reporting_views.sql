-- Reporting views: a star schema over the hub's tables, read by Power BI.
-- Definitions of every number are in docs/metrics.md. Views only rename, join and
-- classify; totals and averages belong in the report so they respond to filters.
--
-- Two "members" keep rows from disappearing in the report when a key is missing:
-- app_key 0 is the directory (its findings have no app) and person_key 0 is
-- "Unknown" (an orphan account belongs to nobody). Identity columns start at 1,
-- so 0 can never clash with a real row.
--
-- CREATE SCHEMA and CREATE VIEW must each start a batch, hence the GO lines. The
-- transaction spans them, and sqlcmd stops at the first error, so a failure
-- leaves nothing behind.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
GO

CREATE SCHEMA reporting;
GO

-- The moment the data describes: the end of the last successful reconciliation.
-- Ages are measured to this point rather than to the clock, so the report gives
-- the same answer each time it is opened on the same data.
CREATE VIEW reporting.report_info AS
SELECT COALESCE(
    (SELECT MAX(finished_at) FROM dbo.reconciliation_run WHERE status = N'succeeded'),
    SYSUTCDATETIME()) AS as_of;
GO

-- One row per day from the first month with data to the end of the as-of month.
CREATE VIEW reporting.dim_date AS
WITH bounds AS (
    SELECT
        DATEFROMPARTS(YEAR(first_at), MONTH(first_at), 1) AS first_day,
        EOMONTH(last_at) AS last_day
    FROM (
        SELECT MIN(at) AS first_at, MAX(at) AS last_at
        FROM (
            SELECT as_of AS at FROM reporting.report_info
            UNION ALL SELECT MIN(started_at) FROM dbo.reconciliation_run
            UNION ALL SELECT MIN(detected_at) FROM dbo.reconciliation_finding
            UNION ALL SELECT MIN(detected_at) FROM dbo.lifecycle_event
            UNION ALL SELECT MIN(created_at) FROM dbo.provisioning_operation
            UNION ALL SELECT MAX(started_at) FROM dbo.reconciliation_run
            UNION ALL SELECT MAX(detected_at) FROM dbo.reconciliation_finding
            UNION ALL SELECT MAX(resolved_at) FROM dbo.reconciliation_finding
            UNION ALL SELECT MAX(detected_at) FROM dbo.lifecycle_event
            UNION ALL SELECT MAX(created_at) FROM dbo.provisioning_operation
        ) AS moments
    ) AS span
)
SELECT
    d.date_key,
    YEAR(d.date_key) AS year_number,
    MONTH(d.date_key) AS month_number,
    DATEFROMPARTS(YEAR(d.date_key), MONTH(d.date_key), 1) AS month_start,
    FORMAT(d.date_key, N'MMM yyyy', N'en-US') AS month_label,
    YEAR(d.date_key) * 100 + MONTH(d.date_key) AS month_sort
FROM bounds
CROSS APPLY GENERATE_SERIES(0, DATEDIFF(DAY, first_day, last_day)) AS s
CROSS APPLY (SELECT DATEADD(DAY, s.value, first_day) AS date_key) AS d;
GO

CREATE VIEW reporting.dim_app AS
SELECT app_id AS app_key, display_name AS app_name, N'Connected app' AS app_kind FROM dbo.app
UNION ALL
SELECT 0, N'Directory', N'Directory';
GO

-- Department, job and status are the person's current ones (docs/metrics.md).
CREATE VIEW reporting.dim_person AS
SELECT
    person_id AS person_key,
    hr_worker_id AS worker_id,
    -- Names repeat, so the label carries the worker ID. Without it the report would
    -- show two people as one.
    CONCAT(given_name, N' ', family_name, N' (', hr_worker_id, N')') AS person_name,
    department,
    job_code,
    status AS employment_status
FROM dbo.person
UNION ALL
SELECT 0, N'Unknown', N'Unknown', N'Unknown', N'Unknown', N'unknown';
GO

CREATE VIEW reporting.fact_finding AS
SELECT
    f.finding_id,
    COALESCE(f.app_id, 0) AS app_key,
    COALESCE(f.person_id, 0) AS person_key,
    f.subject_key,
    CASE f.finding_type
        WHEN N'orphan_account' THEN N'Orphan account'
        WHEN N'leaver_active' THEN N'Leaver still active'
        WHEN N'role_drift' THEN N'Role drift'
        WHEN N'missing_account' THEN N'Missing account'
        WHEN N'directory_mismatch' THEN N'Directory mismatch'
    END AS finding_type,
    CASE f.resolution
        WHEN N'open' THEN N'Open'
        WHEN N'auto_remediated' THEN N'Fixed automatically'
        WHEN N'manually_resolved' THEN N'Closed later'
        WHEN N'accepted' THEN N'Accepted'
    END AS finding_status,
    f.detected_at,
    CAST(f.detected_at AS DATE) AS detected_date,
    f.resolved_at,
    CAST(f.resolved_at AS DATE) AS resolved_date,
    -- Accepting a finding also sets resolved_at, but nothing was fixed, so it has
    -- no time to resolve.
    CASE WHEN f.resolution IN (N'auto_remediated', N'manually_resolved')
        THEN CAST(DATEDIFF_BIG(SECOND, f.detected_at, f.resolved_at) / 86400.0 AS FLOAT)
    END AS days_to_resolve,
    CASE WHEN f.resolution = N'open' THEN age.days END AS age_days,
    CASE
        WHEN f.resolution <> N'open' THEN NULL
        WHEN age.days <= 7 THEN N'0 to 7 days'
        WHEN age.days <= 30 THEN N'8 to 30 days'
        ELSE N'Over 30 days'
    END AS age_band,
    CASE
        WHEN f.resolution <> N'open' THEN NULL
        WHEN age.days <= 7 THEN 1
        WHEN age.days <= 30 THEN 2
        ELSE 3
    END AS age_band_sort,
    CASE f.finding_type
        WHEN N'role_drift' THEN CONCAT_WS(N'; ',
            N'Unexpected: ' + (SELECT STRING_AGG(value, N', ') FROM OPENJSON(f.details, N'$.unexpected_roles')),
            N'Missing: ' + (SELECT STRING_AGG(value, N', ') FROM OPENJSON(f.details, N'$.missing_roles')))
        WHEN N'missing_account' THEN JSON_VALUE(f.details, N'$.reason')
        WHEN N'directory_mismatch' THEN JSON_VALUE(f.details, N'$.problem')
        ELSE N'Account: ' + JSON_VALUE(f.details, N'$.user_name')
    END AS summary,
    f.resolution_note,
    CAST(r.correlation_id AS NVARCHAR(36)) AS correlation_id
FROM dbo.reconciliation_finding AS f
JOIN dbo.reconciliation_run AS r ON r.run_id = f.run_id
CROSS JOIN reporting.report_info AS i
-- Whole 24-hour days. A finding newer than the last successful run is 0 days old.
CROSS APPLY (SELECT CASE WHEN f.detected_at >= i.as_of THEN 0
    ELSE CAST(DATEDIFF_BIG(SECOND, f.detected_at, i.as_of) / 86400 AS INT) END AS days) AS age;
GO

CREATE VIEW reporting.fact_reconciliation_run AS
SELECT
    run_id,
    status AS run_status,
    trigger_source,
    started_at,
    CAST(started_at AS DATE) AS started_date,
    finished_at,
    error,
    CAST(correlation_id AS NVARCHAR(36)) AS correlation_id
FROM dbo.reconciliation_run;
GO

CREATE VIEW reporting.fact_provisioning_operation AS
SELECT
    operation_id,
    event_id,
    app_id AS app_key,
    COALESCE(person_id, 0) AS person_key,
    CASE origin WHEN N'event' THEN N'HR change' ELSE N'Reconciliation fix' END AS origin,
    CASE action
        WHEN N'create' THEN N'Create account'
        WHEN N'update_roles' THEN N'Update roles'
        WHEN N'deactivate' THEN N'Deactivate'
        WHEN N'reactivate' THEN N'Reactivate'
        WHEN N'no_change' THEN N'No change'
        ELSE N'Not applied'
    END AS action,
    CASE status
        WHEN N'pending' THEN N'Pending'
        WHEN N'succeeded' THEN N'Succeeded'
        WHEN N'failed' THEN N'Failed'
        WHEN N'dead_lettered' THEN N'Dead-lettered'
        WHEN N'skipped' THEN N'Skipped'
    END AS operation_status,
    CAST(CASE WHEN status IN (N'failed', N'dead_lettered') THEN 1 ELSE 0 END AS INT) AS is_failed,
    attempt_count,
    last_error,
    created_at,
    CAST(created_at AS DATE) AS created_date,
    completed_at,
    CAST(correlation_id AS NVARCHAR(36)) AS correlation_id
FROM dbo.provisioning_operation;
GO

CREATE VIEW reporting.fact_lifecycle_event AS
SELECT
    event_id,
    person_id AS person_key,
    CASE event_type
        WHEN N'joiner' THEN N'Joiner'
        WHEN N'mover' THEN N'Mover'
        WHEN N'leaver' THEN N'Leaver'
        WHEN N'rehire' THEN N'Rehire'
    END AS event_type,
    CASE source WHEN N'hr_database' THEN N'HR database' ELSE N'HR file' END AS source,
    detected_at,
    CAST(detected_at AS DATE) AS detected_date,
    CAST(correlation_id AS NVARCHAR(36)) AS correlation_id
FROM dbo.lifecycle_event;
GO

-- Who holds what now, as the hub last saw it. One row per account and role; an
-- account with no roles keeps one row, so it is still counted as an account.
CREATE VIEW reporting.fact_account_role AS
SELECT
    a.app_account_id AS account_key,
    a.app_id AS app_key,
    COALESCE(a.person_id, 0) AS person_key,
    a.user_name,
    CASE WHEN a.is_active = 1 THEN N'Active' ELSE N'Inactive' END AS account_status,
    CAST(r.value AS NVARCHAR(100)) AS role_name,
    a.last_seen_at
FROM dbo.app_account AS a
OUTER APPLY OPENJSON(a.roles) AS r;
GO

-- The report's login belongs to this role (ADR 0027). The views and the tables
-- share an owner, so SELECT on the views is enough: no access to dbo is granted.
CREATE ROLE reporting_reader;
GRANT SELECT ON SCHEMA::reporting TO reporting_reader;
GO

COMMIT TRANSACTION;
GO
