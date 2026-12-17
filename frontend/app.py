"""A FootfallWatch Streamlit-felülete: streamlit run frontend/app.py."""

import logging
import time

import streamlit as st

from components.layout import style_header
from data import get_client, load_stores, safe
from views import dashboard, data_admin, demographics, occupancy, traffic

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

st.set_page_config(page_title="FootfallWatch", layout="wide", initial_sidebar_state="collapsed")

started = time.monotonic()
health = safe(lambda: get_client().health())
if health is None:
    st.info(
        "Ha a backend a Render ingyenes csomagján fut, inaktivitás után akár egy percig is "
        "eltarthat, mire felébred. Frissítsd az oldalt kicsit később."
    )
    st.stop()
if time.monotonic() - started > 5:
    st.info("A backend most ébredt fel (Render ingyenes csomag), ezért tartott tovább a betöltés.")
st.session_state["maintenance"] = bool(health.get("maintenance_mode"))

stores = safe(load_stores)
if not stores:
    st.info("Még nincs bolt az adatbázisban. Futtasd: `python -m backend.db.init_db --seed`")
    st.stop()

details = {
    "occupancy": st.Page(occupancy.render, title="Telítettség", url_path="telitettseg"),
    "traffic": st.Page(traffic.render, title="Forgalom", url_path="forgalom"),
    "demographics": st.Page(demographics.render, title="Demográfia", url_path="demografia"),
}


def show_dashboard() -> None:
    """A dashboard, a részletes oldalakra mutató linkekkel."""
    dashboard.render(details)


home = st.Page(show_dashboard, title="Áttekintés", url_path="attekintes", default=True)
admin = st.Page(data_admin.render, title="Adatkezelés", url_path="adatkezeles")
pages = [home, *details.values(), admin]
page = st.navigation(pages, position="top")
style_header()

by_id = {store["id"]: store for store in stores}
title_col, store_col = st.columns([3, 1], vertical_alignment="bottom")
with store_col:
    selected = st.selectbox(
        "Bolt",
        options=list(by_id),
        format_func=lambda i: by_id[i]["name"],
        key="store_id",
        label_visibility="collapsed",
    )
store = by_id[selected]
with title_col:
    st.header(
        store["name"],
        anchor=False,
        help=(
            f"Kapacitás: {store['capacity']} fő  \n"
            f"Figyelmeztetés: {store['warn_ratio']:.0%}-tól  \n"
            f"Nyitva: {store['opening_time'][:5]}–{store['closing_time'][:5]}"
        ),
    )
    if page.url_path == home.url_path:
        dashboard.status_line(store)
if st.session_state["maintenance"]:
    st.warning("Karbantartás folyik, az adatmódosítás szünetel.")
st.session_state["store"] = store
page.run()
