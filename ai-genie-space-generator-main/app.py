"""
Databricks App entrypoint (declared in app.yaml and databricks.yml).

Keeps implementation in streamlit_app.py for reuse with `streamlit run streamlit_app.py`.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

_log = logging.getLogger(__name__)

# Keep in sync with requirements.txt (databricks-connect pin).
_DATABRICKS_CONNECT_SPEC = "databricks-connect>=15.4.0,<18.0"


def _maybe_repair_databricks_connect_python_env() -> None:
    """
    Transitive deps (e.g. mlflow) can install standalone ``pyspark``, which Connect forbids.

    Uninstalling only ``pyspark`` breaks ``databricks.connect`` (e.g. missing ``ChannelBuilder``).
    Match Databricks guidance: uninstall connect + pyspark wheels, then reinstall connect only.
    """
    if os.environ.get("GENIE_SKIP_STANDALONE_PYSPARK_UNINSTALL", "").lower() in ("1", "true", "yes"):
        return
    here = Path(__file__).resolve().as_posix()
    if not here.startswith("/app/python"):
        return
    try:
        u = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "uninstall",
                "-y",
                "databricks-connect",
                "pyspark",
                "pyspark-connect",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if u.returncode != 0 and u.stderr:
            _log.warning("pip uninstall connect/pyspark: %s", u.stderr.strip()[:500])
        i = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                _DATABRICKS_CONNECT_SPEC,
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if i.returncode != 0:
            _log.warning(
                "pip install %s failed (rc=%s): %s",
                _DATABRICKS_CONNECT_SPEC,
                i.returncode,
                (i.stderr or i.stdout or "").strip()[:800],
            )
    except Exception as exc:  # noqa: BLE001 — best-effort; app should still start
        _log.warning("Could not repair Databricks Connect Python env: %s", exc)


_maybe_repair_databricks_connect_python_env()

from streamlit_app import main

main()
