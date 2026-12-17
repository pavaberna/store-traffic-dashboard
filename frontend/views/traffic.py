"""Forgalom részletesen: belépők a választott időszakban, napszakos profil, táblázat."""

import pandas as pd
import streamlit as st

from components.charts import hourly_profile_chart, traffic_chart
from components.labels import WEEKDAYS
from components.layout import chart_card
from data import load_traffic, safe
from views.common import Period, current_store, period_picker, store_data_range, thousands

BUCKET_NAMES = {
    "hour": "Legforgalmasabb óra",
    "day": "Legforgalmasabb nap",
    "week": "Legforgalmasabb hét",
}


def render() -> None:
    """Az oldal kirajzolása."""
    store = current_store()
    covered = store_data_range(store)
    if covered is None:
        return
    period = period_picker("traffic", *covered, default="week")

    buckets = safe(lambda: load_traffic(store["id"], period.start, period.end, period.granularity))
    hourly = safe(lambda: load_traffic(store["id"], period.start, period.end, "hour"))
    if buckets is None or hourly is None:
        return
    if buckets.empty or buckets["entries"].sum() == 0:
        st.info("Ebben az időszakban nincs forgalmi adat.")
        return

    day_count = (period.end - period.start).days + 1
    busiest = buckets.loc[buckets["entries"].idxmax()]
    profile = (
        hourly.assign(hour=hourly["start"].dt.hour)
        .groupby("hour", as_index=False)["entries"]
        .sum()
        .assign(entries=lambda f: f["entries"] / day_count)
    )
    peak_hour = profile.loc[profile["entries"].idxmax()]

    cols = st.columns(4)
    cols[0].metric("Összes belépő", thousands(buckets["entries"].sum()))
    cols[1].metric("Napi átlag", thousands(buckets["entries"].sum() / day_count))
    cols[2].metric(
        BUCKET_NAMES[period.granularity],
        _bucket_label(busiest["start"], period.granularity),
        f"{thousands(busiest['entries'])} belépő",
        delta_color="off",
        delta_arrow="off",
    )
    cols[3].metric(
        "Csúcsóra (átlag)",
        f"{int(peak_hour['hour'])}:00",
        f"{peak_hour['entries']:.0f} belépő",
        delta_color="off",
        delta_arrow="off",
    )

    chart_card(
        f"Belépők · {period.label}",
        traffic_chart(buckets, period.granularity),
    )

    if period.kind != "day":
        chart_card(
            "Átlagos belépők óránként",
            hourly_profile_chart(profile),
        )

    st.subheader("Részletes lista", anchor=False)
    st.dataframe(_table(buckets, period), hide_index=True, width="stretch")


def _bucket_label(start: pd.Timestamp, granularity: str) -> str:
    if granularity == "hour":
        return f"{start:%H}:00"
    if granularity == "day":
        return f"{start:%m.%d.} ({WEEKDAYS[start.weekday()]})"
    return f"{start:%m.%d.}–{start + pd.Timedelta(days=6):%m.%d.}"


def _table(buckets: pd.DataFrame, period: Period) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Időszak": [_bucket_label(s, period.granularity) for s in buckets["start"]],
            "Belépők": buckets["entries"],
            "Kilépők": buckets["exits"],
        }
    )
