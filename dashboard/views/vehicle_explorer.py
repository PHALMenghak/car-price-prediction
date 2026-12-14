"""Market exploration using the shared scope."""
import plotly.express as px
import streamlit as st
from dashboard import components as ui

def render(scope=None):
    ui.header("Market Intelligence", "Explore brands, models, price dispersion, age, and disclosed mileage.")
    df = ui.scoped_listings(scope)
    if df.empty:
        return
    ui.kpis([("Listings in scope", f"{len(df):,}"), ("Median asking price", ui.format_currency(df.price.median())),
             ("Middle 50% of asking prices", f"{ui.format_currency(df.price.quantile(.25))} – {ui.format_currency(df.price.quantile(.75))}")])
    left, right = st.columns(2)
    grouped = df.groupby(["vehicle_brand", "vehicle_model"], as_index=False).agg(Listings=("listing_id", "nunique"), Median_USD=("price", "median"))
    with left:
        ui.chart(px.histogram(df, x="price", nbins=50, color_discrete_sequence=ui.PALETTE, labels={"price": "Asking price (USD)"}), "market_distribution", "Price distribution")
    with right:
        top = df.vehicle_brand.value_counts().head(10).index
        ui.chart(px.box(df[df.vehicle_brand.isin(top)], x="vehicle_brand", y="price", points=False, labels={"price": "Asking price (USD)", "vehicle_brand": "Brand"}), "market_box", "Price dispersion by brand")
    st.subheader("Brand and model analysis")
    st.dataframe(grouped.sort_values("Listings", ascending=False), hide_index=True, use_container_width=True)
    sample = df.sample(min(len(df), 2500), random_state=42)
    st.caption(f"Scatter plots show up to 2,500 reproducibly sampled listings; summary statistics use all {len(df):,} scoped listings.")
    left, right = st.columns(2)
    with left:
        ui.chart(px.scatter(sample, x="vehicle_year", y="price", color="vehicle_brand", hover_data=["vehicle_model"], labels={"price": "Asking price (USD)", "vehicle_year": "Model year"}), "market_year", "Asking price vs. model year")
    with right:
        mileage = df.dropna(subset=["vehicle_mileage_km"]) if "vehicle_mileage_km" in df else df.iloc[:0]
        mileage = mileage[mileage.vehicle_mileage_km.ge(0)] if not mileage.empty else mileage
        if mileage.empty:
            st.info("Mileage is not disclosed for listings in this scope.")
        else:
            st.caption(f"Mileage disclosed for {len(mileage):,} of {len(df):,} listings.")
            ui.chart(px.scatter(mileage.sample(min(2500, len(mileage)), random_state=42), x="vehicle_mileage_km", y="price", color="vehicle_brand", hover_data=["vehicle_model"], labels={"vehicle_mileage_km": "Disclosed mileage (km)", "price": "Asking price (USD)"}), "market_mileage", "Asking price vs. mileage")
    ui.trends(scope, "market")
    st.subheader("Listing explorer")
    columns = [c for c in ["listing_id", "vehicle_brand", "vehicle_model", "vehicle_year", "price", "vehicle_mileage_km", "province", "scrape_date", "listing_url"] if c in df]
    st.dataframe(df[columns], hide_index=True, use_container_width=True)
    st.download_button("Download scoped listings", df[columns].to_csv(index=False), "market_listings.csv", "text/csv")
