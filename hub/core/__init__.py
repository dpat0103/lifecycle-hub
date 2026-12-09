"""Pure lifecycle logic with no I/O.

Role mapping, desired state, HR change detection, idempotency keys and
reconciliation comparison live here. Nothing in this package talks to a
database, Service Bus, HTTP or the clock, so every rule can be unit tested
with plain values. The Azure Functions in the parent hub package do the I/O
and call into this package.
"""
