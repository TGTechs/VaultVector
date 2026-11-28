"""Streamlit dashboard skeleton."""
from datetime import UTC, datetime

import pandas as pd
import streamlit as st

from vaultvector.config import data_dir, load_config

st.set_page_config(page_title="VaultVector", layout="wide")
st.title("VaultVector")
st.caption("Gold and silver: market, global conditions and planetary layer. "
           "Research tool, not financial advice.")

tab_overview, tab_planets = st.tabs(["Overview", "Planetary"])

with tab_overview:
    f = data_dir("raw") / "metals.parquet"
    if f.exists():
        df = pd.read_parquet(f)
        st.line_chart(df[["gold_close", "silver_close"]].dropna())
    else:
        st.info("No data yet. Run `make ingest` first.")

with tab_planets:
    try:
        from vaultvector.planetary.ephemeris import positions, sign_of
        p = load_config()["planetary"]
        pos = positions(datetime.now(UTC), p["sidereal"], p["ayanamsa"])
        rows = [{"body": k, "longitude": round(v["lon"], 2), "sign": sign_of(v["lon"]),
                 "retrograde": v["retro"]} for k, v in pos.items()]
        st.dataframe(pd.DataFrame(rows))
    except ImportError as exc:
        st.warning(f"Planetary features unavailable: {exc}")
        st.info("Install with: `pip install -e '.[planetary]'` (requires MSVC Build Tools on Windows)")
