# Glossary

Terms used in this project, explained in plain language.

**Joiner, mover, leaver:** the three moments in an employee's lifecycle that change what access they need. A joiner is a new hire, a mover changes department or role, and a leaver leaves the company.

**System of record:** the system whose data is treated as the truth. Here, the HR system is the system of record for who works here, in which department and in what job.

**Directory:** the central list of user accounts a company uses to sign in, here Microsoft Entra ID.

**Provisioning and deprovisioning:** creating or updating an account and its access in an application, and removing or disabling it.

**SCIM (System for Cross-domain Identity Management):** a public standard API for creating, updating and disabling user accounts in an application, so different systems can manage accounts the same way.

**Drift:** when a system no longer matches what it should be, for example a former employee whose account is still active in an app.

**Orphan account:** an account in an application that does not belong to anyone in the HR system.

**Reconciliation:** a scheduled check that compares every system against the expected state and records any differences, as a safety net for changes the normal flow missed.

**Event:** a message that says something happened, such as "this person left the company."

**Message broker (Azure Service Bus):** a service that holds events and delivers them to the parts of the system that need them, even if one of those parts is temporarily down.

**Idempotent:** an operation that has the same result whether it runs once or several times. This matters because messages can be delivered more than once.

**Dead-letter queue:** where a message goes after repeated failed attempts, so it can be inspected instead of being lost or retried forever.

**Correlation ID:** an identifier attached to one change as it moves through every part of the system, so its whole journey can be traced.

**Temporal table:** a database table that automatically keeps every previous version of each row, so you can ask what the data looked like at any point in time.

**Managed identity:** an identity Azure gives to a service so it can access other Azure resources without storing a password.

**Infrastructure as code (Bicep):** describing cloud resources in files, so the whole environment can be created, reviewed and rebuilt from code.

**ADR (Architecture Decision Record):** a short document that records a design decision, the options considered and why one was chosen.

**Access governance:** knowing who has access to what, checking that it is still right, and being able to prove it.

**Access certification (also called recertification or access review):** asking a responsible person to confirm or remove someone's access, usually on a schedule.

**Connected and disconnected apps:** a connected app has an API, so access can be read and changed automatically. A disconnected app does not, so access is read from an exported file and changed by hand.

**Star schema:** a way of arranging data for reports, with central tables of what happened (facts) linked to tables of what to group by (dimensions), such as date, app or department.

**DAX:** the formula language Power BI uses to calculate numbers such as totals, averages and trends.
