"""
Spark session for the framework: **Databricks Connect → serverless** by default.

When ``GENIE_SPARK_BACKEND`` is unset, we use **Spark Connect to serverless** if any of:

- ``DATABRICKS_HOST`` / ``DATABRICKS_HOSTNAME`` is set (workspace / Apps), or
- This package lives under ``/app/python/...`` (Databricks Apps mount).

Otherwise we fall back to **local** ``SparkSession.builder.getOrCreate()`` (classic JVM — laptop
with PySpark only; do not use on Apps).

Explicit ``GENIE_SPARK_BACKEND``: ``local`` | ``serverless`` | ``cluster`` | ``connect_env``.

Requires ``databricks-connect`` (bundles PySpark API — do not install standalone ``pyspark``).

Docs:
https://docs.databricks.com/aws/en/dev-tools/databricks-connect/python/tutorial-serverless
"""

from __future__ import annotations

import os
from typing import Any

_spark_singleton: Any = None


def _under_databricks_app_mount() -> bool:
    try:
        p = os.path.abspath(os.path.dirname(__file__))
        return "/app/python" in p or p.startswith("/app/")
    except Exception:
        return False


def resolve_genie_spark_backend() -> str:
    """
    Effective Spark backend after applying defaults.

    Unset ``GENIE_SPARK_BACKEND`` → **serverless** when targeting Databricks (host env or App path),
    else **local**.
    """
    raw = (os.getenv("GENIE_SPARK_BACKEND") or "").strip().lower()
    if raw in (
        "local",
        "legacy",
        "classic",
        "serverless",
        "connect_serverless",
        "spark_connect_serverless",
        "cluster",
        "connect_cluster",
        "spark_connect_cluster",
        "connect",
        "connect_env",
        "databricks_connect",
    ):
        if raw in ("connect", "connect_env", "databricks_connect"):
            return "connect_env"
        if raw in ("connect_serverless", "spark_connect_serverless"):
            return "serverless"
        if raw in ("connect_cluster", "spark_connect_cluster"):
            return "cluster"
        return raw

    if os.getenv("DATABRICKS_HOST") or os.getenv("DATABRICKS_HOSTNAME"):
        return "serverless"
    if _under_databricks_app_mount():
        return "serverless"
    return "local"


def reset_framework_spark_session_for_tests() -> None:
    """Clear cached session (unit tests only)."""
    global _spark_singleton
    _spark_singleton = None


def _raise_pyspark_connect_conflict(err: str, e: BaseException) -> None:
    if "pyspark and databricks-connect cannot" in err or "cannot be installed at the same time" in err:
        raise RuntimeError(
            "Databricks Connect conflicts with a standalone **pyspark** install. "
            "Keep **only** `databricks-connect` in `requirements.txt`, redeploy, or run: "
            "`pip uninstall -y pyspark pyspark-connect` then reinstall. "
            f"Details: {err}"
        ) from e
    raise


def get_framework_spark_session():
    """
    Singleton Spark session: **Spark Connect → serverless** unless ``GENIE_SPARK_BACKEND=local``
    (or ``cluster`` / ``connect_env``).
    """
    global _spark_singleton
    if _spark_singleton is not None:
        return _spark_singleton

    backend = resolve_genie_spark_backend()

    if backend == "local":
        from pyspark.sql import SparkSession

        _spark_singleton = SparkSession.builder.getOrCreate()
        return _spark_singleton

    try:
        from databricks.connect import DatabricksSession
    except ImportError as e:
        raise RuntimeError(
            "Spark Connect requires `databricks-connect` (see requirements.txt). "
            f"Import error: {e}"
        ) from e

    b = DatabricksSession.builder

    if backend == "serverless":
        if not (os.getenv("DATABRICKS_HOST") or os.getenv("DATABRICKS_HOSTNAME")):
            raise RuntimeError(
                "Serverless Spark Connect needs **DATABRICKS_HOST** (Apps inject this when OAuth is set)."
            )
        os.environ.setdefault(
            "DATABRICKS_SERVERLESS_COMPUTE_ID",
            (os.getenv("DATABRICKS_SERVERLESS_COMPUTE_ID") or "auto").strip() or "auto",
        )
        try:
            if hasattr(b, "serverless"):
                _spark_singleton = b.serverless().getOrCreate()
            else:
                _spark_singleton = b.getOrCreate()
        except Exception as e:
            _raise_pyspark_connect_conflict(str(e), e)
        return _spark_singleton

    if backend == "cluster":
        cid = (
            os.getenv("GENIE_DATABRICKS_CLUSTER_ID")
            or os.getenv("DATABRICKS_CLUSTER_ID")
            or ""
        ).strip()
        if not cid or cid.startswith("__REQ"):
            raise RuntimeError(
                "GENIE_SPARK_BACKEND=cluster needs **GENIE_DATABRICKS_CLUSTER_ID** or **DATABRICKS_CLUSTER_ID**."
            )
        os.environ.setdefault("DATABRICKS_CLUSTER_ID", cid)
        try:
            if hasattr(b, "clusterId"):
                _spark_singleton = b.clusterId(cid).getOrCreate()
            else:
                _spark_singleton = b.getOrCreate()
        except Exception as e:
            _raise_pyspark_connect_conflict(str(e), e)
        return _spark_singleton

    if backend == "connect_env":
        try:
            _spark_singleton = b.getOrCreate()
        except Exception as e:
            _raise_pyspark_connect_conflict(str(e), e)
        return _spark_singleton

    raise RuntimeError(
        f"Unknown GENIE_SPARK_BACKEND / resolved backend={backend!r}. "
        "Use: local | serverless | cluster | connect_env"
    )
