"""Simulated HR system of record and the fake directory beside it.

Stands in for the real HR platform (and for IT's directory process) on a
developer machine: a deterministic synthetic population, scenario commands that
change workers the way HR would, and the nightly HR file. It writes only to the
hr database, the HR drop container and the fake directory file; it never touches
the hub or the app (ADR 0003). All people are generated; no real personal data.
"""
