"""Throwaway T3 probe for the Flex Consumption risks in ADR 0015. Never merged.

Answers two questions in Azure, using the hub's deployed settings and identity:

1. Does Flex Consumption's Python image have a SQL Server ODBC driver, and can
   the hub's managed identity run SELECT 1 against the hub database?
2. Are app settings visible as environment variables while the worker imports
   this module to index functions? If so, a blob trigger's source can be chosen
   by configuration: Event Grid in Azure, polling locally (AGENTS.md Section 14).
"""

import json
import logging
import os

import azure.functions as func
import pyodbc

# Only the Azure deployment sets this storage setting, so its presence stands in
# for "running in Azure" without adding a setting just for the probe. Linux
# environment variables are case-sensitive and the setting is mixed case, so
# the name stays as the Bicep spells it.
_AZURE_ONLY_SETTING = "STORAGE_CONNECTION__blobServiceUri"  # noqa: SIM112

# Read at import time, which is when the worker indexes the functions.
_SETTING_SEEN_AT_INDEXING = bool(os.environ.get(_AZURE_ONLY_SETTING))
_BLOB_SOURCE = (
    func.BlobSource.EVENT_GRID
    if _SETTING_SEEN_AT_INDEXING
    else func.BlobSource.LOGS_AND_CONTAINER_SCAN
)

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)


@app.route(route="probe", methods=["GET"])
def probe(req: func.HttpRequest) -> func.HttpResponse:
    """Report the ODBC drivers, a SELECT 1 as the managed identity, and the source chosen."""
    result: dict[str, object] = {
        "odbc_drivers": pyodbc.drivers(),
        "setting_seen_at_indexing": _SETTING_SEEN_AT_INDEXING,
        "setting_seen_now": bool(os.environ.get(_AZURE_ONLY_SETTING)),
        "blob_source_registered": _BLOB_SOURCE.value,
    }
    try:
        # 60 s, because the free serverless database may be paused and take
        # most of a minute to resume on the first connection.
        with pyodbc.connect(os.environ["HUB_SQL_CONNECTION"], timeout=60) as connection:
            result["select_1"] = connection.execute("SELECT 1").fetchval()
            result["signed_in_as"] = connection.execute("SELECT USER_NAME()").fetchval()
    except Exception as error:  # noqa: BLE001 - the probe reports any failure as data
        result["sql_error"] = f"{type(error).__name__}: {error}"
    return func.HttpResponse(json.dumps(result, indent=2), mimetype="application/json")


@app.blob_trigger(
    arg_name="blob",
    path="%HR_DROP_CONTAINER%/{name}",
    connection="STORAGE_CONNECTION",
    source=_BLOB_SOURCE,
)
def probe_blob(blob: func.InputStream) -> None:
    """Exists only so its registered source can be read back from Azure."""
    logging.info("probe blob trigger saw %s", blob.name)
