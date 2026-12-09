-- Departments and job codes of the simulated company. Job codes are shared across
-- departments, so a role can depend on the department, the job, or both.
SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO dbo.department (department_code, name) VALUES
    (N'ENG', N'Engineering'),
    (N'SAL', N'Sales'),
    (N'FIN', N'Finance'),
    (N'PPL', N'People'),
    (N'SUP', N'Customer Support'),
    (N'MKT', N'Marketing');

INSERT INTO dbo.job (job_code, title) VALUES
    (N'IC1', N'Associate'),
    (N'IC2', N'Professional'),
    (N'IC3', N'Senior Professional'),
    (N'MGR1', N'Manager'),
    (N'DIR1', N'Director');

COMMIT TRANSACTION;
