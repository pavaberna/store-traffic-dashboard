"""Telítettség részletesen: egy nap 15 perces sávjai, vagy hosszabb időszak napi csúcsai."""

from datetime import date

import pandas as pd
import streamlit as st

from components.charts import daily_peak_chart, occupancy_chart
from components.labels import WEEKDAYS
from components.layout import chart_card
from data import load_occupancy, load_occupancy_summary, safe
from views.common import (
    Period,
    alerts_table,
    current_store,
    local_today,
    occupancy_frames,
    period_picker,
    store_data_range,
    summary_frame,
    to_local,
)


def render() -> None:
    """Az oldal kirajzolása."""
    store = current_store()
    covered = store_data_range(store)
    if covered is None:
        return
    period = period_picker("occupancy", *covered, default="day")
    if period.kind == "day":
        _single_day(store, period.start)
    else:
        _many_days(store, period)


def _single_day(store: dict, day: date) -> None:
    result = safe(lambda: load_occupancy(store["id"], day))
    if result is None:
        return
    slots, alerts = occupancy_frames(result, store["timezone"])
    if day == local_today(store["timezone"]):
        now = pd.Timestamp.now(tz=store["timezone"]).tz_localize(None)
        slots = slots[slots["slot_start"] <= now]
    if slots.empty or result["peak"] == 0:
        st.info("Erre a napra nincs forgalmi adat.")
        return

    peak_at = to_local(pd.Series([result["peak_at"]]), store["timezone"]).iloc[0]
    cols = st.columns(5)
    cols[0].metric(
        "Csúcs",
        f"{result['peak']} fő",
        peak_at.strftime("%H:%M"),
        delta_color="off",
        delta_arrow="off",
    )
    cols[1].metric("Figyelmeztetés", f"{result['warn_threshold']} főtől")
    cols[2].metric("Kapacitás", f"{result['capacity']} fő")
    cols[3].metric("Riasztások", len(alerts))
    cols[4].metric("Záráskor bent", f"{result['residual_at_close']} fő")

    chart_card(
        "Becsült létszám negyedóránként",
        occupancy_chart(slots, alerts, result["warn_threshold"], result["capacity"]),
    )

    st.subheader("Riasztási időszakok", anchor=False)
    if alerts.empty:
        st.success("Ezen a napon nem volt riasztás.")
    else:
        st.dataframe(alerts_table(alerts), hide_index=True)

    if result["inconsistent_slots"]:
        suspicious = slots[slots["inconsistent"]]
        st.warning(
            f"{result['inconsistent_slots']} sávban több kilépést mértek, mint ahányan bent "
            "lehettek, ez szenzorhibára utal: "
            + ", ".join(suspicious["slot_start"].dt.strftime("%H:%M"))
        )


def _many_days(store: dict, period: Period) -> None:
    summary = safe(lambda: load_occupancy_summary(store["id"], period.start, period.end))
    if summary is None:
        return
    days = summary_frame(summary)
    if days.empty:
        st.info("Ebben az időszakban nincs forgalmi adat.")
        return

    top = days.loc[days["peak"].idxmax()]
    alert_days = int((days["alert_count"] > 0).sum())
    cols = st.columns(4)
    cols[0].metric(
        "Legmagasabb csúcs",
        f"{top['peak']} fő",
        f"{top['day']:%m.%d.}",
        delta_color="off",
        delta_arrow="off",
    )
    cols[1].metric("Riasztásos napok", f"{alert_days} / {len(days)}")
    cols[2].metric("Kritikus napok", int((days["level"] == "critical").sum()))
    cols[3].metric(
        "Riasztás összesen", f"{days['alert_minutes'].sum() / 60:.1f} óra".replace(".", ",")
    )

    chart_card(
        f"Napi csúcslétszám · {period.label}",
        daily_peak_chart(days, summary["warn_threshold"], summary["capacity"]),
    )

    st.subheader("Napok listája", anchor=False)
    peak_times = to_local(days["peak_at"], store["timezone"]).dt.strftime("%H:%M")
    st.dataframe(
        pd.DataFrame(
            {
                "Nap": [f"{d:%Y.%m.%d.} ({WEEKDAYS[d.weekday()]})" for d in days["day"]],
                "Csúcs (fő)": days["peak"],
                "Csúcs ideje": peak_times,
                "Szint": days["level_label"],
                "Riasztások": days["alert_count"],
                "Riasztás (perc)": days["alert_minutes"],
                "Gyanús sávok": days["inconsistent_slots"],
            }
        ),
        hide_index=True,
        width="stretch",
    )
