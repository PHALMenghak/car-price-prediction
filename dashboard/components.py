"""Shared UI, consistent scope controls, and chart presentation."""
import pandas as pd
import plotly.express as px
import streamlit as st
from dashboard.config import apply_plot_theme, format_currency
from dashboard.services import analytics_service as data

PALETTE = ["#2563eb", "#0d9488", "#64748b", "#d97706", "#7c3aed"]


def style():
    st.markdown("""<style>
    .block-container {max-width:1500px;padding-top:2rem;padding-bottom:3rem}
    [data-testid="stSidebar"] {border-right:1px solid #e2e8f0}
    [data-testid="stMetric"] {background:#f8fafc;border:1px solid #e2e8f0;
      border-radius:12px;padding:18px;min-height:115px}
    [data-testid="stMetricValue"] {color:#0f172a;font-weight:700}
    h1 {letter-spacing:-1px} h3 {letter-spacing:-.3px}
    </style>""", unsafe_allow_html=True)


def header(title, subtitle):
    st.caption("CARIQ / CAMBODIA USED-CAR INTELLIGENCE")
    st.title(title)
    st.caption(subtitle)


def kpis(items):
    for col, (label, value) in zip(st.columns(len(items)), items):
        col.metric(label, value)


def chart(fig, key, title=None):
    if title:
        st.subheader(title)
    apply_plot_theme(fig, height=350)
    st.plotly_chart(fig, use_container_width=True, key=key, config={"displaylogo": False})


def options(df, column):
    return sorted(df[column].dropna().astype(str).unique().tolist()) if column in df else []


def filters(df):
    st.subheader("Market scope")
    if df.empty:
        st.caption("Filters appear when Gold listings are available.")
        return {}
    brands = st.multiselect("Brands", options(df, "vehicle_brand"), key="scope_brands")
    subset = df[df.vehicle_brand.isin(brands)] if brands else df
    model_options = options(subset, "vehicle_model")
    if "scope_models" in st.session_state:
        st.session_state.scope_models = [v for v in st.session_state.scope_models if v in model_options]
    models = st.multiselect("Models", model_options, key="scope_models")
    provinces = st.multiselect("Provinces", options(df, "province"), key="scope_provinces")
    years = pd.to_numeric(df.vehicle_year, errors="coerce").dropna()
    year_range = None
    if not years.empty and years.min() < years.max():
        year_range = st.slider("Model years", int(years.min()), int(years.max()), (int(years.min()), int(years.max())), key="scope_years")
    prices = pd.to_numeric(df.price, errors="coerce").dropna()
    price_range = None
    if not prices.empty and prices.min() < prices.max():
        price_range = st.slider("Asking price (USD)", float(prices.min()), float(prices.max()), (float(prices.min()), float(prices.max())), key="scope_prices")
    observed = pd.to_datetime(df.scrape_date, errors="coerce").dropna()
    dates = None
    if not observed.empty:
        selected = st.date_input("Observation dates", (observed.min().date(), observed.max().date()), min_value=observed.min().date(), max_value=observed.max().date(), key="scope_dates")
        if len(selected) == 2:
            dates = selected
        else:
            st.caption("Choose an end date to apply the observation window.")
    return dict(brands=brands, models=models, provinces=provinces, years=year_range, prices=price_range, dates=dates)


def scoped_listings(scope):
    df = data.market_rows(data.filter_frame(data.listings(), scope or {}))
    if df.empty:
        st.info("No listings match this scope. Broaden the filters or restore the Gold listings export.")
    return df


def trends(scope, prefix):
    history = data.history(scope or {})
    if len(history) < 2:
        st.info("At least two observed dates are needed for a price trend.")
        return
    left, right = st.columns(2)
    with left:
        chart(px.line(history, x="scrape_date", y="median_price", markers=True, labels={"scrape_date": "Observation date", "median_price": "Median asking price (USD)"}), prefix + "_price_trend", "Observed asking-price trend")
    with right:
        chart(px.bar(history, x="scrape_date", y="listings", color_discrete_sequence=PALETTE, labels={"scrape_date": "Observation date", "listings": "Observed listings"}), prefix + "_volume_trend", "Observation volume")
    st.caption("Silver observations with VALID/WARNING status; repeat listings count once per day. Changes reflect the observed mix, not a same-vehicle price index or sales volume.")
