"""Adatkezelés: import indítása, korábbi importok, boltbeállítások."""

from datetime import date

import pandas as pd
import streamlit as st

from components.labels import STATUS_LABELS
from data import clear_cache, get_client, load_imports, safe
from views.common import PICKER_WIDTH, current_store, to_local


def render() -> None:
    """Az oldal kirajzolása."""
    store = current_store()
    maintenance = st.session_state.get("maintenance", False)
    if maintenance:
        st.warning("Karbantartás folyik, az adatmódosítás átmenetileg le van tiltva.")

    _import_form(store, maintenance)
    _import_history(store)
    _settings_form(store, maintenance)


def _import_form(store: dict, maintenance: bool) -> None:
    st.subheader("Adatok importálása a kamerákból", anchor=False)
    with st.form("import_form", width="content"):
        picked = st.date_input(
            "Napok",
            value=(date.today(), date.today()),
            format="YYYY.MM.DD",
            width=PICKER_WIDTH,
        )
        submitted = st.form_submit_button("Importálás", disabled=maintenance)
    if not submitted:
        return
    if not isinstance(picked, tuple) or len(picked) != 2:
        st.error("Jelöld ki az időszak elejét és végét is.")
        return
    with st.spinner("Adatok lekérése a kamerákból…"):
        result = safe(lambda: get_client().start_import(store["id"], *picked))
    if result is not None:
        clear_cache()
        st.success(
            f"Import kész: {result['inserted']} új, {result['updated']} frissített, "
            f"{result['skipped']} változatlan sáv ({result['devices']} kamera)."
        )


def _import_history(store: dict) -> None:
    st.subheader("Korábbi importok", anchor=False)
    runs = safe(lambda: load_imports(store["id"]))
    if runs is None:
        return
    if not runs:
        st.info("Ehhez a bolthoz még nem volt import.")
        return
    frame = pd.DataFrame(runs)
    tz = store["timezone"]
    st.dataframe(
        pd.DataFrame(
            {
                "Indítva": to_local(frame["started_at"], tz).dt.strftime("%Y.%m.%d. %H:%M"),
                "Időszak": to_local(frame["period_from"], tz).dt.strftime("%m.%d.")
                + " – "
                + (to_local(frame["period_to"], tz) - pd.Timedelta(days=1)).dt.strftime("%m.%d."),
                "Állapot": frame["status"].map(STATUS_LABELS),
                "Új": frame["inserted"],
                "Frissített": frame["updated"],
                "Változatlan": frame["skipped"],
                "Hiba": frame["error"].fillna(""),
            }
        ),
        hide_index=True,
        width="stretch",
    )


def _settings_form(store: dict, maintenance: bool) -> None:
    st.subheader("Bolt beállításai", anchor=False)
    with st.form("settings_form", width="content"):
        capacity = st.number_input(
            "Kapacitás (fő)", min_value=1, value=int(store["capacity"]), width=PICKER_WIDTH
        )
        warn_ratio = st.slider(
            "Figyelmeztetési arány",
            0.05,
            1.0,
            float(store["warn_ratio"]),
            step=0.05,
            width=PICKER_WIDTH,
        )
        submitted = st.form_submit_button("Mentés", disabled=maintenance)
    if not submitted:
        return
    result = safe(
        lambda: get_client().update_store(
            store["id"], {"capacity": int(capacity), "warn_ratio": round(warn_ratio, 3)}
        )
    )
    if result is not None:
        clear_cache()
        st.success("Beállítások mentve. A telítettségi oldal már az új értékekkel számol.")
