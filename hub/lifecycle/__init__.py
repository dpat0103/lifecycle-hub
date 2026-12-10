"""The hub's I/O and orchestration around the pure rules in ``core``.

Each module owns one boundary: the hub database, the HR database, Service Bus,
SCIM, the directory, or one Azure Functions entry point's work (ingest,
provisioning, audit, directory sync, reconciliation, the operator console).
``function_app.py`` only wires triggers to these services.
"""
