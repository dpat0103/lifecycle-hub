-- The Downstream App and the access policy for it. The SCIM base URL is the local
-- one; deployments to Azure set their own (Phase 2).
SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO dbo.app (name, display_name, scim_base_url, auth_audience)
VALUES (N'downstream-app', N'Downstream App', N'http://localhost:5281/scim/v2', NULL);

DECLARE @app_id INT = SCOPE_IDENTITY();

INSERT INTO dbo.role_mapping_rule (department, job_code, app_id, app_role, priority) VALUES
    (NULL,   NULL,   @app_id, N'app.user',          10),  -- everyone employed
    (N'ENG', NULL,   @app_id, N'deploy.engineer',   20),
    (N'SUP', NULL,   @app_id, N'tickets.agent',     20),
    (N'SUP', N'MGR1', @app_id, N'tickets.admin',    30),
    (N'SUP', N'DIR1', @app_id, N'tickets.admin',    30),
    (N'SAL', NULL,   @app_id, N'crm.user',          20),
    (N'MKT', NULL,   @app_id, N'crm.user',          20),
    (N'SAL', NULL,   @app_id, N'reports.viewer',    40),
    (N'MKT', NULL,   @app_id, N'reports.viewer',    40),
    (N'FIN', NULL,   @app_id, N'reports.viewer',    40),
    (N'FIN', NULL,   @app_id, N'reports.editor',    41),
    (NULL,   N'MGR1', @app_id, N'approvals.manager', 50),
    (NULL,   N'DIR1', @app_id, N'approvals.manager', 50);

COMMIT TRANSACTION;
