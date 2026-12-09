-- Hub database: the hub's view of people, its access policy, what it observed in
-- each app, and the record of everything it did. Tables whose history matters are
-- system-versioned (ADR 0004). Constraints enforce the invariants in AGENTS.md
-- Section 8 so a bug in code cannot quietly break them.
SET XACT_ABORT ON;
BEGIN TRANSACTION;

CREATE TABLE dbo.app (
    app_id INT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_app PRIMARY KEY,
    name NVARCHAR(100) NOT NULL CONSTRAINT uq_app_name UNIQUE,
    display_name NVARCHAR(200) NOT NULL,
    scim_base_url NVARCHAR(400) NOT NULL,
    -- Entra ID audience of the app's API registration (Phase 2). NULL locally.
    auth_audience NVARCHAR(400) NULL,
    is_active BIT NOT NULL CONSTRAINT df_app_is_active DEFAULT 1
);

-- The hub's last known HR state for each worker. Ingest updates a row in the same
-- transaction that records the event, so the next snapshot diff starts from it.
CREATE TABLE dbo.person (
    person_id INT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_person PRIMARY KEY,
    hr_worker_id NVARCHAR(20) NOT NULL CONSTRAINT uq_person_hr_worker_id UNIQUE,
    entra_object_id NVARCHAR(64) NULL,
    user_principal_name NVARCHAR(256) NOT NULL,
    given_name NVARCHAR(100) NOT NULL,
    family_name NVARCHAR(100) NOT NULL,
    status NVARCHAR(20) NOT NULL
        CONSTRAINT ck_person_status CHECK (status IN (N'active', N'leave', N'terminated')),
    department NVARCHAR(10) NOT NULL,
    job_code NVARCHAR(10) NOT NULL,
    hr_version INT NOT NULL,
    updated_at DATETIME2(3) NOT NULL CONSTRAINT df_person_updated_at DEFAULT SYSUTCDATETIME(),
    valid_from DATETIME2 GENERATED ALWAYS AS ROW START HIDDEN NOT NULL,
    valid_to DATETIME2 GENERATED ALWAYS AS ROW END HIDDEN NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = dbo.person_history));

CREATE INDEX ix_person_user_principal_name ON dbo.person (user_principal_name);

-- Access policy. A person holds the union of app_role from every active rule whose
-- department and job_code match (NULL matches anything). priority only orders the
-- result. Temporal, so changes to policy are auditable too.
CREATE TABLE dbo.role_mapping_rule (
    rule_id INT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_role_mapping_rule PRIMARY KEY,
    department NVARCHAR(10) NULL,
    job_code NVARCHAR(10) NULL,
    app_id INT NOT NULL CONSTRAINT fk_role_mapping_rule_app REFERENCES dbo.app (app_id),
    -- Role names are plain identifiers, so they are always safe inside a SCIM filter.
    app_role NVARCHAR(100) NOT NULL
        CONSTRAINT ck_role_mapping_rule_app_role CHECK (app_role <> N'' AND app_role NOT LIKE N'%[^A-Za-z0-9._-]%'),
    priority INT NOT NULL CONSTRAINT df_role_mapping_rule_priority DEFAULT 100,
    is_active BIT NOT NULL CONSTRAINT df_role_mapping_rule_is_active DEFAULT 1,
    valid_from DATETIME2 GENERATED ALWAYS AS ROW START HIDDEN NOT NULL,
    valid_to DATETIME2 GENERATED ALWAYS AS ROW END HIDDEN NOT NULL,
    PERIOD FOR SYSTEM_TIME (valid_from, valid_to)
)
WITH (SYSTEM_VERSIONING = ON (HISTORY_TABLE = dbo.role_mapping_rule_history));

CREATE INDEX ix_role_mapping_rule_app ON dbo.role_mapping_rule (app_id);

-- Observed state: what the hub last saw in each app. account_id is the account's
-- id inside the app (the SCIM resource id, not SCIM externalId, which carries the
-- HR worker ID). person_id is NULL for orphans.
CREATE TABLE dbo.app_account (
    app_account_id INT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_app_account PRIMARY KEY,
    app_id INT NOT NULL CONSTRAINT fk_app_account_app REFERENCES dbo.app (app_id),
    account_id NVARCHAR(100) NOT NULL,
    user_name NVARCHAR(256) NOT NULL,
    person_id INT NULL CONSTRAINT fk_app_account_person REFERENCES dbo.person (person_id),
    is_active BIT NOT NULL,
    roles NVARCHAR(MAX) NOT NULL CONSTRAINT df_app_account_roles DEFAULT N'[]'
        CONSTRAINT ck_app_account_roles_json CHECK (ISJSON(roles) = 1),
    last_seen_at DATETIME2(3) NOT NULL,
    CONSTRAINT uq_app_account_app_account UNIQUE (app_id, account_id)
);

CREATE INDEX ix_app_account_person ON dbo.app_account (person_id);

-- One run of HR ingest over one source (the HR database or one nightly file).
CREATE TABLE dbo.hr_ingest_batch (
    batch_id UNIQUEIDENTIFIER NOT NULL CONSTRAINT pk_hr_ingest_batch PRIMARY KEY,
    source NVARCHAR(20) NOT NULL
        CONSTRAINT ck_hr_ingest_batch_source CHECK (source IN (N'hr_database', N'hr_file')),
    source_name NVARCHAR(400) NOT NULL,
    status NVARCHAR(20) NOT NULL
        CONSTRAINT ck_hr_ingest_batch_status CHECK (status IN (N'running', N'succeeded', N'failed')),
    started_at DATETIME2(3) NOT NULL CONSTRAINT df_hr_ingest_batch_started_at DEFAULT SYSUTCDATETIME(),
    finished_at DATETIME2(3) NULL,
    rows_read INT NOT NULL CONSTRAINT df_hr_ingest_batch_rows_read DEFAULT 0,
    rows_rejected INT NOT NULL CONSTRAINT df_hr_ingest_batch_rows_rejected DEFAULT 0,
    events_created INT NOT NULL CONSTRAINT df_hr_ingest_batch_events_created DEFAULT 0,
    error NVARCHAR(2000) NULL
);

CREATE INDEX ix_hr_ingest_batch_started_at ON dbo.hr_ingest_batch (started_at DESC);

-- Quarantine: one bad row never blocks the batch (AGENTS.md Section 8).
CREATE TABLE dbo.hr_ingest_rejection (
    rejection_id BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_hr_ingest_rejection PRIMARY KEY,
    batch_id UNIQUEIDENTIFIER NOT NULL
        CONSTRAINT fk_hr_ingest_rejection_batch REFERENCES dbo.hr_ingest_batch (batch_id),
    row_number INT NOT NULL,
    hr_worker_id NVARCHAR(100) NULL,
    raw_row NVARCHAR(MAX) NOT NULL,
    reason NVARCHAR(1000) NOT NULL,
    received_at DATETIME2(3) NOT NULL CONSTRAINT df_hr_ingest_rejection_received_at DEFAULT SYSUTCDATETIME()
);

CREATE INDEX ix_hr_ingest_rejection_batch ON dbo.hr_ingest_rejection (batch_id);

-- One detected HR change. The unique idempotency key (ADR 0007) means the same
-- change seen twice, for example through the database and the nightly file, is
-- recorded once. published_at stays NULL until Service Bus accepts the message,
-- so an event recorded but not yet published is retried rather than lost.
CREATE TABLE dbo.lifecycle_event (
    event_id BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_lifecycle_event PRIMARY KEY,
    person_id INT NOT NULL CONSTRAINT fk_lifecycle_event_person REFERENCES dbo.person (person_id),
    event_type NVARCHAR(20) NOT NULL
        CONSTRAINT ck_lifecycle_event_type CHECK (event_type IN (N'joiner', N'mover', N'leaver', N'rehire')),
    source NVARCHAR(20) NOT NULL
        CONSTRAINT ck_lifecycle_event_source CHECK (source IN (N'hr_database', N'hr_file')),
    batch_id UNIQUEIDENTIFIER NOT NULL
        CONSTRAINT fk_lifecycle_event_batch REFERENCES dbo.hr_ingest_batch (batch_id),
    hr_version INT NOT NULL,
    detected_at DATETIME2(3) NOT NULL CONSTRAINT df_lifecycle_event_detected_at DEFAULT SYSUTCDATETIME(),
    payload NVARCHAR(MAX) NOT NULL CONSTRAINT ck_lifecycle_event_payload_json CHECK (ISJSON(payload) = 1),
    idempotency_key NVARCHAR(200) NOT NULL CONSTRAINT uq_lifecycle_event_idempotency_key UNIQUE,
    correlation_id UNIQUEIDENTIFIER NOT NULL,
    published_at DATETIME2(3) NULL
);

CREATE INDEX ix_lifecycle_event_person ON dbo.lifecycle_event (person_id, hr_version);
CREATE INDEX ix_lifecycle_event_correlation ON dbo.lifecycle_event (correlation_id);
CREATE INDEX ix_lifecycle_event_unpublished ON dbo.lifecycle_event (event_id) WHERE published_at IS NULL;

-- What the hub did, or tried to do, in one app. Operations from events are unique
-- per (event, app), so a redelivered event can never create a second operation.
-- Reconciliation remediations have no event and are linked to their finding instead.
CREATE TABLE dbo.provisioning_operation (
    operation_id BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_provisioning_operation PRIMARY KEY,
    origin NVARCHAR(20) NOT NULL
        CONSTRAINT ck_provisioning_operation_origin CHECK (origin IN (N'event', N'reconciliation')),
    event_id BIGINT NULL CONSTRAINT fk_provisioning_operation_event REFERENCES dbo.lifecycle_event (event_id),
    app_id INT NOT NULL CONSTRAINT fk_provisioning_operation_app REFERENCES dbo.app (app_id),
    person_id INT NULL CONSTRAINT fk_provisioning_operation_person REFERENCES dbo.person (person_id),
    hr_version INT NULL,
    action NVARCHAR(20) NULL
        CONSTRAINT ck_provisioning_operation_action
        CHECK (action IN (N'create', N'update_roles', N'deactivate', N'reactivate', N'no_change')),
    status NVARCHAR(20) NOT NULL
        CONSTRAINT ck_provisioning_operation_status
        CHECK (status IN (N'pending', N'succeeded', N'failed', N'dead_lettered', N'skipped')),
    attempt_count INT NOT NULL CONSTRAINT df_provisioning_operation_attempt_count DEFAULT 0,
    last_error NVARCHAR(2000) NULL,
    detail NVARCHAR(MAX) NULL CONSTRAINT ck_provisioning_operation_detail_json CHECK (detail IS NULL OR ISJSON(detail) = 1),
    correlation_id UNIQUEIDENTIFIER NOT NULL,
    created_at DATETIME2(3) NOT NULL CONSTRAINT df_provisioning_operation_created_at DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2(3) NOT NULL CONSTRAINT df_provisioning_operation_updated_at DEFAULT SYSUTCDATETIME(),
    completed_at DATETIME2(3) NULL,
    -- An operation from an event always carries the person and HR version, so the
    -- ordering check (ADR 0006) can see it.
    CONSTRAINT ck_provisioning_operation_event_origin CHECK (
        (origin = N'event' AND event_id IS NOT NULL AND person_id IS NOT NULL AND hr_version IS NOT NULL)
        OR (origin = N'reconciliation' AND event_id IS NULL))
);

CREATE UNIQUE INDEX uq_provisioning_operation_event_app
    ON dbo.provisioning_operation (event_id, app_id) WHERE event_id IS NOT NULL;
-- Supports the ordering check: the highest version applied per person and app.
CREATE INDEX ix_provisioning_operation_person_app
    ON dbo.provisioning_operation (person_id, app_id, status, hr_version);
CREATE INDEX ix_provisioning_operation_correlation ON dbo.provisioning_operation (correlation_id);
CREATE INDEX ix_provisioning_operation_status ON dbo.provisioning_operation (status, updated_at DESC);

CREATE TABLE dbo.reconciliation_run (
    run_id INT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_reconciliation_run PRIMARY KEY,
    trigger_source NVARCHAR(20) NOT NULL
        CONSTRAINT ck_reconciliation_run_trigger CHECK (trigger_source IN (N'timer', N'manual')),
    status NVARCHAR(20) NOT NULL
        CONSTRAINT ck_reconciliation_run_status CHECK (status IN (N'running', N'succeeded', N'failed')),
    correlation_id UNIQUEIDENTIFIER NOT NULL,
    started_at DATETIME2(3) NOT NULL CONSTRAINT df_reconciliation_run_started_at DEFAULT SYSUTCDATETIME(),
    finished_at DATETIME2(3) NULL,
    orphan_account_count INT NOT NULL CONSTRAINT df_reconciliation_run_orphan DEFAULT 0,
    leaver_active_count INT NOT NULL CONSTRAINT df_reconciliation_run_leaver DEFAULT 0,
    role_drift_count INT NOT NULL CONSTRAINT df_reconciliation_run_drift DEFAULT 0,
    missing_account_count INT NOT NULL CONSTRAINT df_reconciliation_run_missing DEFAULT 0,
    directory_mismatch_count INT NOT NULL CONSTRAINT df_reconciliation_run_directory DEFAULT 0,
    error NVARCHAR(2000) NULL
);

-- A finding stays one row while it keeps being detected: run_id is the run that
-- first saw it and last_seen_run_id the latest. subject_key identifies what it is
-- about (an HR worker ID, or an app account ID for orphans).
CREATE TABLE dbo.reconciliation_finding (
    finding_id BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_reconciliation_finding PRIMARY KEY,
    run_id INT NOT NULL CONSTRAINT fk_reconciliation_finding_run REFERENCES dbo.reconciliation_run (run_id),
    last_seen_run_id INT NOT NULL
        CONSTRAINT fk_reconciliation_finding_last_seen_run REFERENCES dbo.reconciliation_run (run_id),
    finding_type NVARCHAR(30) NOT NULL
        CONSTRAINT ck_reconciliation_finding_type CHECK (finding_type IN
            (N'orphan_account', N'leaver_active', N'role_drift', N'missing_account', N'directory_mismatch')),
    subject_key NVARCHAR(200) NOT NULL,
    person_id INT NULL CONSTRAINT fk_reconciliation_finding_person REFERENCES dbo.person (person_id),
    app_id INT NULL CONSTRAINT fk_reconciliation_finding_app REFERENCES dbo.app (app_id),
    details NVARCHAR(MAX) NOT NULL CONSTRAINT ck_reconciliation_finding_details_json CHECK (ISJSON(details) = 1),
    resolution NVARCHAR(20) NOT NULL
        CONSTRAINT ck_reconciliation_finding_resolution CHECK (resolution IN
            (N'open', N'auto_remediated', N'manually_resolved', N'accepted')),
    detected_at DATETIME2(3) NOT NULL CONSTRAINT df_reconciliation_finding_detected_at DEFAULT SYSUTCDATETIME(),
    resolved_at DATETIME2(3) NULL,
    resolution_note NVARCHAR(500) NULL
);

CREATE INDEX ix_reconciliation_finding_key
    ON dbo.reconciliation_finding (finding_type, subject_key, app_id, resolution);
CREATE INDEX ix_reconciliation_finding_resolution ON dbo.reconciliation_finding (resolution, detected_at DESC);
-- Two overlapping runs can never open the same finding twice. app_id is NULL for
-- directory findings, and SQL Server treats NULLs as equal in a unique index.
CREATE UNIQUE INDEX uq_reconciliation_finding_open
    ON dbo.reconciliation_finding (finding_type, subject_key, app_id) WHERE resolution = N'open';

-- Append-only audit trail. No foreign keys on purpose: writing the audit record
-- must never fail because of the state of another table.
CREATE TABLE dbo.audit_entry (
    audit_id BIGINT IDENTITY(1, 1) NOT NULL CONSTRAINT pk_audit_entry PRIMARY KEY,
    occurred_at DATETIME2(3) NOT NULL CONSTRAINT df_audit_entry_occurred_at DEFAULT SYSUTCDATETIME(),
    correlation_id UNIQUEIDENTIFIER NULL,
    component NVARCHAR(50) NOT NULL,
    action NVARCHAR(100) NOT NULL,
    person_id INT NULL,
    app_id INT NULL,
    event_id BIGINT NULL,
    details NVARCHAR(MAX) NULL CONSTRAINT ck_audit_entry_details_json CHECK (details IS NULL OR ISJSON(details) = 1)
);

CREATE INDEX ix_audit_entry_correlation ON dbo.audit_entry (correlation_id, occurred_at);
CREATE INDEX ix_audit_entry_occurred_at ON dbo.audit_entry (occurred_at DESC);
-- The audit writer records each event's delivery once, however often it arrives.
CREATE UNIQUE INDEX uq_audit_entry_event_delivery
    ON dbo.audit_entry (event_id, component, action)
    WHERE component = N'audit-writer' AND event_id IS NOT NULL;

COMMIT TRANSACTION;
