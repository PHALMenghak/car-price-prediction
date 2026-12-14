"""Executive market summary."""
import plotly.express as px
import streamlit as st
from dashboard import components as ui
from dashboard.services import analytics_service as data

def render(scope=None):
    ui.header("Executive Overview", "The observed Cambodian used-car market, at a glance.")
    df = ui.scoped_listings(scope)
    if df.empty:
        return
    latest, age = data.freshness(df)
    popular = df.vehicle_brand.value_counts()
    ui.kpis([("Median asking price", ui.format_currency(df.price.median())),
             ("Listing volume", f"{len(df):,}"), ("Brands", f"{df.vehicle_brand.nunique():,}"),
             ("Most listed brand", str(popular.index[0]))])
    st.caption(f"Latest observation in scope: {latest}" + (f" • {age / 24:.1f} days old" if age is not None else ""))
    if age is not None and age > 24:
        st.warning("These observations are more than 24 hours old. This is a stored market snapshot.")
    counts = popular.head(10).rename_axis("Brand").reset_index(name="Listings")
    ui.chart(px.bar(counts, x="Listings", y="Brand", orientation="h", color_discrete_sequence=ui.PALETTE), "executive_brands", "Popular brands by listing volume")
    ui.trends(scope, "executive")
