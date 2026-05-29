"""
Render rich HTML banners in Streamlit or Jupyter (IPython).

Databricks Apps omit IPython; when Streamlit is active we use ``components.html``.
Notebooks with IPython use ``IPython.display`` when not inside Streamlit.
"""

from __future__ import annotations


def display_html_card(html: str, *, height: int = 480) -> None:
    """Show ``html`` in the active UI context, or skip quietly if none applies."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is not None:
            import streamlit.components.v1 as components

            components.html(html, height=height, scrolling=True)
            return
    except ImportError:
        pass

    try:
        from IPython.display import HTML, display  # type: ignore[import-not-found]
    except ModuleNotFoundError:
        return

    display(HTML(html))
