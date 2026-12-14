"""Cambodia Used-Car Intelligence: exactly five read-only analytics pages."""
from pathlib import Path
import logging
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from dashboard import components as ui
from dashboard.services import analytics_service as data
from dashboard.views import market_overview, data_quality, vehicle_explorer, price_prediction, model_insights

st.set_page_config(page_title="Cambodia Used-Car Intelligence", page_icon="🚘", layout="wide")
ui.style()
PAGES = {
    "Executive Overview": market_overview,
    "Data Operations": data_quality,
    "Market Intelligence": vehicle_explorer,
    "Vehicle Valuation & Prediction": price_prediction,
    "Model Performance & Insights": model_insights,
}

with st.sidebar:
    st.markdown("## 🚘 CARIQ")
    st.caption("Cambodia Used-Car Intelligence")
    page = st.radio("Navigation", list(PAGES), key="main_nav_radio")
    st.divider()
    try:
        inventory = data.listings()
        scope = ui.filters(inventory)
    except Exception as exc:
        logging.exception("Market data unavailable")
        st.warning(f"Market filters unavailable: {exc}")
        scope = {}
    st.caption("Scope applies to market pages and valuation comparables. Operations and model evaluation use their full evidence sets.")
    if st.button("Refresh local artifacts", key="refresh"):
        st.cache_data.clear()
        st.cache_resource.clear()
        st.session_state.pop("valuation", None)
        st.rerun()
    st.caption("Read-only analytics • USD asking prices")

try:
    PAGES[page].render(scope)
except Exception as exc:
    logging.exception("Page could not load: %s", page)
    st.error(f"This page could not load its local artifacts: {exc}")
    st.info("Check the artifact paths and schemas in docs/DASHBOARD.md, then refresh local artifacts.")

st.divider()
st.caption("Khmer24 listing observations • Asking prices are not completed-sale prices • Python / Streamlit / DuckDB / dbt")
