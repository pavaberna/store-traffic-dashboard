"""Demográfia részletesen: a belépők nem és korcsoport szerinti bontása a választott időszakban."""

import streamlit as st

from components.charts import demographics_chart
from components.labels import AGE_ORDER
from components.layout import chart_card
from data import load_demographics, safe
from views.common import (
    current_store,
    demographics_frame,
    gender_split,
    period_picker,
    store_data_range,
    thousands,
)


def render() -> None:
    """Az oldal kirajzolása."""
    store = current_store()
    st.caption("A kamerák becslése alapján, csak összesített számok (egyéni adat nincs).")
    covered = store_data_range(store)
    if covered is None:
        return
    period = period_picker("demographics", *covered, default="week")

    result = safe(lambda: load_demographics(store["id"], period.start, period.end))
    if result is None:
        return
    if result["total"] == 0:
        st.info("Ebben az időszakban nincs demográfiai adat.")
        return

    frame = demographics_frame(result)
    by_gender = frame.groupby("gender_label")["count"].sum()
    by_age = frame.groupby("age_band")["count"].sum()

    cols = st.columns(3)
    cols[0].metric("Összes belépő", thousands(result["total"]))
    cols[1].metric("Nők / férfiak", gender_split(by_gender.get("Nő", 0), result["total"]))
    cols[2].metric("Leggyakoribb korcsoport", f"{by_age.idxmax()} év")

    chart_card(
        f"Belépők nem és korcsoport szerint · {period.label}",
        demographics_chart(frame),
    )

    table = (
        frame.pivot_table(index="age_band", columns="gender_label", values="count", aggfunc="sum")
        .reindex(AGE_ORDER)
        .fillna(0)
        .astype(int)
    )
    table["Összesen"] = table.sum(axis=1)
    st.dataframe(table.rename_axis("Korcsoport"), width="stretch")
