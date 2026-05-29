"""
Streamlit UI for AI-Powered Genie Space Generator.

Mirrors notebook cells 4–6 (AI_Powered_Genie_Space_Generator.ipynb):
  1. auto_configure(table_list, config_path)
  2. GenieSpaceFramework(config_path).run()

Run from project root (requires Databricks Spark + auth, same as the notebook):

  streamlit run streamlit_app.py

Install: pip install streamlit langchain-databricks databricks-sdk pyyaml databricks-connect
(Use **databricks-connect** for remote Spark on Apps; do not install standalone `pyspark` in the same env.)
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import Callable

import streamlit as st

# Project root on sys.path (same idea as notebook cell 5, without dbutils)
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from framework.spark_runtime import resolve_genie_spark_backend

CONFIG_REL = "config.yaml"


def _default_config_path() -> str:
    return os.path.normpath(os.path.join(_PROJECT_ROOT, CONFIG_REL))


def _resolved_config_path(user_path: str) -> str:
    """Absolute path as-is; otherwise path relative to project root."""
    raw = (user_path or "").strip()
    if not raw:
        return _default_config_path()
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(_PROJECT_ROOT, raw))


def _is_databricks_apps_container() -> bool:
    """
    Databricks Apps mount Python source under /app/python/... — no local Spark JVM.
    Use Databricks Connect (serverless/cluster), not GENIE_SPARK_BACKEND=local.
    """
    root = os.path.abspath(_PROJECT_ROOT)
    return root.startswith("/app/python") or root.startswith("/app/")


def _framework_run_to_ui_result(fw_result: dict) -> dict:
    """Shape `last_result` like the job path so the success UI stays one code path."""
    genie_space = fw_result.get("genie_space", {}) if isinstance(fw_result, dict) else {}
    metric_views = fw_result.get("metric_views", {}) if isinstance(fw_result, dict) else {}
    return {
        "status": "success",
        "mode": "in_app",
        "run_id": None,
        "run_page_url": None,
        "cluster_id": None,
        "workspace_notebook_path": None,
        "notebook_result": {
            "status": "success",
            "genie_space": genie_space,
            "metric_views": metric_views,
        },
        "framework_result": fw_result if isinstance(fw_result, dict) else {},
        "message": "Pipeline completed in this app process.",
    }


def _run_genie_pipeline_in_app_for_ui(
    table_list: list[str],
    config_path: str,
    progress_callback: Callable[[str], None] | None = None,
) -> dict:
    """In-process pipeline with short progress hints (same logic as notebook cells 4–6)."""
    from framework.auto_configurator import auto_configure
    from framework.main_orchestrator import GenieSpaceFramework

    try:
        if progress_callback:
            progress_callback("Running **auto_configure** …")
        auto_configure(table_list=table_list, config_path=config_path)
        if progress_callback:
            progress_callback("Running **GenieSpaceFramework** (may take several minutes) …")
        framework = GenieSpaceFramework(config_path=config_path)
        fw_result = framework.run()
    except Exception as e:
        err_s = str(e)
        if (
            "JAVA_GATEWAY" in err_s
            or "Java gateway" in err_s
            or "gateway process exited" in err_s
        ):
            raise RuntimeError(
                "This runtime has **no local Spark JVM** (typical for Databricks Apps). "
                "Use **Databricks Connect**: unset **`GENIE_SPARK_BACKEND`** for **serverless** "
                "when **`DATABRICKS_HOST`** is set, or set **`GENIE_SPARK_BACKEND=serverless`** / **`cluster`** with a cluster id. "
                f"Original error: {err_s}"
            ) from e
        raise

    if not isinstance(fw_result, dict):
        fw_result = {}
    return _framework_run_to_ui_result(fw_result)


def _quote_ident(identifier: str) -> str:
    return f"`{identifier.replace('`', '``')}`"


@st.cache_resource
def _get_spark_session():
    from framework.spark_runtime import get_framework_spark_session

    return get_framework_spark_session()


@st.cache_resource
def _get_workspace_client():
    from databricks.sdk import WorkspaceClient
    return WorkspaceClient()


def _list_catalogs_via_sdk() -> list[str]:
    w = _get_workspace_client()
    values = [str(getattr(c, "name", "")) for c in w.catalogs.list()]
    return sorted([v for v in values if v])


def _list_schemas_via_sdk(catalog: str) -> list[str]:
    w = _get_workspace_client()
    values = [str(getattr(s, "name", "")) for s in w.schemas.list(catalog_name=catalog)]
    return sorted([v for v in values if v])


def _list_tables_via_sdk(catalog: str, schema: str) -> list[str]:
    w = _get_workspace_client()
    values = [str(getattr(t, "name", "")) for t in w.tables.list(catalog_name=catalog, schema_name=schema)]
    return sorted([v for v in values if v])


@st.cache_data(ttl=300)
def _list_catalogs() -> list[str]:
    # Databricks Apps commonly run without a local Spark JVM; prefer SDK.
    try:
        return _list_catalogs_via_sdk()
    except Exception:
        spark = _get_spark_session()
        rows = spark.sql("SHOW CATALOGS").collect()
        values = [str(row[0]) for row in rows if row and row[0]]
        return sorted(values)


@st.cache_data(ttl=300)
def _list_schemas(catalog: str) -> list[str]:
    try:
        return _list_schemas_via_sdk(catalog)
    except Exception:
        spark = _get_spark_session()
        q_catalog = _quote_ident(catalog)
        rows = spark.sql(f"SHOW SCHEMAS IN {q_catalog}").collect()
        values = [str(row[0]) for row in rows if row and row[0]]
        return sorted(values)


@st.cache_data(ttl=300)
def _list_tables(catalog: str, schema: str) -> list[str]:
    try:
        return _list_tables_via_sdk(catalog, schema)
    except Exception:
        spark = _get_spark_session()
        q_catalog = _quote_ident(catalog)
        q_schema = _quote_ident(schema)
        rows = spark.sql(f"SHOW TABLES IN {q_catalog}.{q_schema}").collect()
        values = []
        for row in rows:
            data = row.asDict()
            name = data.get("tableName") or data.get("table_name")
            if name and not data.get("isTemporary", False):
                values.append(str(name))
        return sorted(values)


def _fq_name(catalog: str, schema: str, table: str) -> str:
    c, s, t = catalog.strip(), schema.strip(), table.strip()
    return f"{c}.{s}.{t}"


def _init_session_state() -> None:
    if "tables" not in st.session_state:
        st.session_state.tables = []
    if "last_result" not in st.session_state:
        st.session_state.last_result = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None
    if "config_file_path" not in st.session_state:
        st.session_state.config_file_path = _default_config_path()


def _add_table(catalog: str, schema: str, table: str) -> tuple[bool, str]:
    if not catalog.strip() or not schema.strip() or not table.strip():
        return False, "Fill catalog, schema, and table before adding."
    fq = _fq_name(catalog, schema, table)
    parts = fq.split(".")
    if len(parts) != 3:
        return False, "Table must resolve to catalog.schema.table (three parts)."
    if fq in st.session_state.tables:
        return False, "That table is already in the list."
    st.session_state.tables.append(fq)
    return True, ""


def _remove_table(fq: str) -> None:
    st.session_state.tables = [t for t in st.session_state.tables if t != fq]


def _add_multiple_tables(catalog: str, schema: str, table_names: list[str]) -> tuple[int, int]:
    added = 0
    duplicate = 0
    for table in table_names:
        fq = _fq_name(catalog, schema, table)
        if fq in st.session_state.tables:
            duplicate += 1
            continue
        st.session_state.tables.append(fq)
        added += 1
    return added, duplicate


def main() -> None:
    st.set_page_config(page_title="Genie Space Generator", layout="wide")
    _init_session_state()

    st.title("AI Powered Genie Space Generator")
    st.markdown(
        "Select Unity Catalog tables and this app auto-configures semantics, builds metric views, "
        "and creates a Genie space using your chosen config file."
    )

    st.subheader("Pick tables from Unity Catalog")
    if st.button("Refresh Unity Catalog lists", type="secondary"):
        st.cache_data.clear()
        st.rerun()

    catalog_error = None
    catalogs: list[str] = []
    try:
        catalogs = _list_catalogs()
    except Exception as e:
        catalog_error = str(e)

    if catalog_error:
        st.error(
            "Could not load catalogs from Unity Catalog. "
            "Confirm app authentication and Unity Catalog permissions."
        )
        with st.expander("Technical details"):
            st.code(catalog_error)
    elif not catalogs:
        st.warning("No catalogs found in this workspace.")
    else:
        selected_catalog = st.selectbox("Catalog", catalogs, key="sel_catalog")
        schemas = _list_schemas(selected_catalog)
        if not schemas:
            st.warning(f"No schemas found in catalog `{selected_catalog}`.")
        else:
            selected_schema = st.selectbox("Schema", schemas, key="sel_schema")
            table_options = _list_tables(selected_catalog, selected_schema)
            selected_tables = st.multiselect(
                "Tables",
                options=table_options,
                key="sel_tables",
                placeholder="Select one or more tables",
            )
            if st.button("Add selected tables", type="secondary", disabled=not selected_tables):
                added, dup = _add_multiple_tables(selected_catalog, selected_schema, selected_tables)
                if added:
                    st.success(f"Added {added} table(s).")
                if dup:
                    st.info(f"Skipped {dup} duplicate table(s).")
                st.rerun()

    st.subheader("Selected tables")
    if not st.session_state.tables:
        st.info("No tables yet. Enter catalog, schema, table and click **Add table**.")
    else:
        for fq in list(st.session_state.tables):
            c1, c2 = st.columns([6, 1])
            with c1:
                st.code(fq, language="text")
            with c2:
                if st.button("Remove", key=f"rm_{fq}"):
                    _remove_table(fq)
                    st.rerun()

    st.text_input(
        "Config file",
        key="config_file_path",
        help="Absolute path, or relative to the app / project root (e.g. `config.yaml`).",
    )
    resolved_cfg = _resolved_config_path(str(st.session_state.get("config_file_path", "")))
    st.caption(f"Resolved path: `{resolved_cfg}`")
    if not os.path.isfile(resolved_cfg):
        st.warning("That path is not an existing file. Fix it before **Create Genie space**.")

    st.divider()
    create = st.button(
        "Create Genie space",
        type="primary",
        disabled=len(st.session_state.tables) == 0 or not os.path.isfile(resolved_cfg),
    )

    if create:
        st.session_state.last_error = None
        st.session_state.last_result = None
        st.session_state.genie_failed_notebook_output = None
        st.session_state.genie_ui_progress_pct = 4
        config_path = _resolved_config_path(str(st.session_state.get("config_file_path", "")))
        if not os.path.isfile(config_path):
            st.session_state.last_error = f"Config file not found: `{config_path}`"
            st.rerun()
        if _is_databricks_apps_container():
            if resolve_genie_spark_backend() == "local":
                st.warning(
                    "Spark is set to **local** on a Databricks App (no JVM here). "
                    "Unset **`GENIE_SPARK_BACKEND`** to use **Spark Connect → serverless** by default."
                )
        phase_status = st.empty()
        phase_progress = st.progress(0)

        def _in_app_progress(msg: str) -> None:
            phase_status.info(msg)
            if "GenieSpaceFramework" in msg:
                phase_progress.progress(40)
            elif "auto_configure" in msg:
                phase_progress.progress(15)
            else:
                phase_progress.progress(60)

        with st.spinner("Running Genie pipeline in this app (Spark required)…"):
            try:
                st.session_state.last_result = _run_genie_pipeline_in_app_for_ui(
                    table_list=list(st.session_state.tables),
                    config_path=config_path,
                    progress_callback=_in_app_progress,
                )
                phase_progress.progress(100)
                phase_status.success("Pipeline finished in this app.")
            except Exception as e:
                st.session_state.last_error = f"{e}\n\n{traceback.format_exc()}"
        st.rerun()

    if st.session_state.last_error:
        st.error(st.session_state.last_error)
        fb_out = st.session_state.get("genie_failed_notebook_output") or ""
        if isinstance(fb_out, str) and fb_out.strip():
            with st.expander("Notebook output from failed job", expanded=False):
                st.code(fb_out)
    elif st.session_state.last_result is not None:
        run_result = st.session_state.last_result if isinstance(st.session_state.last_result, dict) else {}
        if run_result.get("status") == "success" and run_result.get("mode") in (
            "in_app",
            "workspace_notebook_job",
        ):
            st.success("**Your Genie space was created successfully.**")
        else:
            st.success("Pipeline finished.")
        if run_result.get("run_id"):
            st.caption(f"Job run id: `{run_result.get('run_id')}`")
        notebook_result = run_result.get("notebook_result", {}) if isinstance(run_result, dict) else {}
        genie_space = notebook_result.get("genie_space", {}) if isinstance(notebook_result, dict) else {}
        genie_url = genie_space.get("url", "")
        genie_id = genie_space.get("genie_space_id", "")

        if genie_space:
            st.subheader("Genie space details")
            st.write(f"Genie space ID: `{genie_id or 'N/A'}`")
            if genie_url:
                st.link_button("Open Genie space", genie_url)
            else:
                st.info("Space was created, but no URL was returned in the job output.")
        elif run_result.get("run_page_url"):
            st.info("Job finished. Open the run to confirm assets if needed.")
            st.link_button("Open job run", run_result.get("run_page_url"))

        nb_done = ""
        if isinstance(run_result, dict):
            nb_done = run_result.get("notebook_job_output_text") or ""
        if isinstance(nb_done, str) and nb_done.strip():
            with st.expander("Notebook output from job run", expanded=False):
                st.code(nb_done)
                if run_result.get("notebook_job_output_truncated"):
                    rcap = max(8192, int(os.getenv("GENIE_NOTEBOOK_OUTPUT_RESULT_MAX_CHARS", "150000")))
                    st.caption(
                        "Preview truncated to the tail of the captured output "
                        f"(`GENIE_NOTEBOOK_OUTPUT_RESULT_MAX_CHARS`, default {rcap})."
                    )
        with st.expander("Raw job result (JSON)", expanded=False):
            st.json(st.session_state.last_result)


if __name__ == "__main__":
    main()
