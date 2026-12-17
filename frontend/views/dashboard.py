"""Áttekintő dashboard: a mai (vagy utolsó adatnapi) állapot kártyákon, részletek linkkel."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from api_client import ApiError
from components.charts import daily_peak_chart, demographics_chart, occupancy_chart, traffic_chart
from components.labels import AGE_ORDER, WEEKDAYS
from components.layout import card
from data import (
    load_data_range,
    load_data_until,
    load_demographics,
    load_occupancy,
    load_occupancy_summary,
    load_traffic,
    safe,
)
from views.common import (
    alerts_table,
    current_store,
    demographics_frame,
    gender_split,
    local_today,
    occupancy_frames,
    reference_day,
    store_data_range,
    summary_frame,
    thousands,
)

CARD_CHART_HEIGHT = 220
LEVEL_DELTA_COLORS = {"ok": "blue", "warning": "orange", "critical": "red"}
REFRESH_SECONDS = 60


def render(links: dict[str, Any]) -> None:
    """Az oldal kirajzolása; a links a részletes oldalak (st.Page) kategóriánként."""
    store = current_store()
    st.fragment(_live_view, run_every=REFRESH_SECONDS)(store, links)


def status_line(store: dict) -> None:
    """Dátum és utolsó frissítés a fejlécbe; percenként frissül."""
    st.fragment(_status, run_every=REFRESH_SECONDS)(store)


def _status(store: dict) -> None:
    try:
        _, last = load_data_range(store["id"])
        until = load_data_until(store["id"])
    except ApiError:
        return
    if last is None:
        return
    day = reference_day(last, store["timezone"])
    day_label = f"{day:%Y.%m.%d.} {WEEKDAYS[day.weekday()]}"
    if day != local_today(store["timezone"]):
        st.caption(f"Utolsó adatnap: {day_label}")
    elif until is None:
        st.caption(day_label)
    else:
        st.caption(f"{day_label} · {_freshness(until, store['timezone'])}")


def _freshness(until: datetime, tz_name: str) -> str:
    local = until.astimezone(ZoneInfo(tz_name))
    minutes = max(0, int((datetime.now(UTC) - until).total_seconds() // 60))
    ago = "most" if minutes == 0 else f"{minutes} perce"
    return f"utolsó frissítés: {local:%H:%M} ({ago})"


def _live_view(store: dict, links: dict[str, Any]) -> None:
    covered = store_data_range(store)
    if covered is None:
        return
    first, last = covered
    day = reference_day(last, store["timezone"])
    is_today = day == local_today(store["timezone"])
    if not is_today:
        st.caption(
            "Mai adat még nincs: "
            "nyitvatartás alatt az automatikus import negyedóránként hozza, "
            "vagy az Adatkezelés oldalon kézzel is importálható."
        )

    top = st.columns(2)
    bottom = st.columns(2)
    with top[0], card("occupancy"):
        _occupancy_card(store, day, is_today, links["occupancy"])
    with top[1], card("traffic"):
        _traffic_card(store, day, is_today, links["traffic"])
    with bottom[0], card("demographics"):
        _demographics_card(store, day, links["demographics"])
    with bottom[1], card("alerts"):
        _alerts_card(store, day, first, links["occupancy"])


def _card_header(title: str, page: Any) -> None:
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.subheader(title, anchor=False)
    with right, st.container(horizontal=True, horizontal_alignment="right"):
        st.page_link(page, label="Részletek")


def _now_local(tz_name: str) -> pd.Timestamp:
    return pd.Timestamp.now(tz=tz_name).tz_localize(None)


def _occupancy_card(store: dict, day: date, is_today: bool, page: Any) -> None:
    _card_header("Telítettség", page)
    result = safe(lambda: load_occupancy(store["id"], day))
    if result is None:
        return
    slots, alerts = occupancy_frames(result, store["timezone"])
    if is_today:
        slots = slots[slots["slot_start"] <= _now_local(store["timezone"])]
    if slots.empty or result["peak"] == 0:
        st.info("Erre a napra még nincs mérés.")
        return

    capacity = result["capacity"]
    cols = st.columns(2)
    if is_today:
        latest = slots.iloc[-1]
        cols[0].metric(
            "Bent most",
            f"{latest['occupancy']} fő",
            latest["level_label"],
            delta_color=LEVEL_DELTA_COLORS[latest["level"]],
            delta_arrow="off",
        )
        cols[1].metric(
            "Kihasználtság",
            f"{latest['occupancy'] / capacity:.0%}",
            f"{capacity} fős kapacitás",
            delta_color="off",
            delta_arrow="off",
        )
    else:
        peak_row = slots.loc[slots["occupancy"].idxmax()]
        cols[0].metric(
            "Napi csúcs",
            f"{result['peak']} fő",
            f"{peak_row['slot_start']:%H:%M}-kor",
            delta_color="off",
            delta_arrow="off",
        )
        cols[1].metric(
            "Kihasználtság",
            f"{result['peak'] / capacity:.0%}",
            "a csúcson",
            delta_color="off",
            delta_arrow="off",
        )
    st.altair_chart(
        occupancy_chart(slots, alerts, result["warn_threshold"], capacity, CARD_CHART_HEIGHT),
        width="stretch",
        theme=None,
    )


def _traffic_card(store: dict, day: date, is_today: bool, page: Any) -> None:
    _card_header("Forgalom", page)
    week_ago = day - timedelta(days=7)
    hourly = safe(lambda: load_traffic(store["id"], day, day, "hour"))
    previous = safe(lambda: load_traffic(store["id"], week_ago, week_ago, "hour"))
    if hourly is None or previous is None:
        return
    if hourly.empty:
        st.info("Erre a napra még nincs mérés.")
        return

    if is_today and not previous.empty:
        cutoff = hourly["start"].max().hour
        previous = previous[previous["start"].dt.hour <= cutoff]
    entries = int(hourly["entries"].sum())
    busiest = hourly.loc[hourly["entries"].idxmax()]

    cols = st.columns(2)
    if previous.empty:
        cols[0].metric("Belépők", thousands(entries))
    else:
        diff = entries - int(previous["entries"].sum())
        cols[0].metric("Belépők", thousands(entries), f"{diff:+d} fő a múlt héthez")
    cols[1].metric(
        "Legforgalmasabb óra",
        f"{busiest['start']:%H}:00",
        f"{int(busiest['entries'])} belépő",
        delta_color="off",
        delta_arrow="off",
    )
    st.altair_chart(
        traffic_chart(hourly, "hour", CARD_CHART_HEIGHT, highlight_last=is_today),
        width="stretch",
        theme=None,
    )


def _demographics_card(store: dict, day: date, page: Any) -> None:
    _card_header("Demográfia", page)
    result = safe(lambda: load_demographics(store["id"], day, day))
    if result is None:
        return
    if result["total"] == 0:
        st.info("Erre a napra még nincs mérés.")
        return
    frame = demographics_frame(result)
    by_gender = frame.groupby("gender_label")["count"].sum()
    by_age = frame.groupby("age_band")["count"].sum().reindex(AGE_ORDER).fillna(0)

    cols = st.columns(2)
    cols[0].metric("Nők / férfiak", gender_split(by_gender.get("Nő", 0), result["total"]))
    cols[1].metric("Fő korcsoport", f"{by_age.idxmax()} év")
    st.altair_chart(demographics_chart(frame, CARD_CHART_HEIGHT), width="stretch", theme=None)


def _alerts_card(store: dict, day: date, first: date, page: Any) -> None:
    _card_header("Riasztások", page)
    week_start = max(first, day - timedelta(days=6))
    today_result = safe(lambda: load_occupancy(store["id"], day))
    summary = safe(lambda: load_occupancy_summary(store["id"], week_start, day))
    if today_result is None or summary is None:
        return

    days = summary_frame(summary)
    cols = st.columns(2)
    cols[0].metric("Riasztásos napok", f"{int((days['alert_count'] > 0).sum())} / {len(days)}")
    cols[1].metric("Kritikus napok", int((days["level"] == "critical").sum()))

    _, alerts = occupancy_frames(today_result, store["timezone"])
    if alerts.empty:
        st.success(f"{day:%m.%d.}: nem volt riasztás.")
    else:
        st.dataframe(alerts_table(alerts), hide_index=True, width="stretch")
    st.caption(f"Napi csúcsok: {week_start:%m.%d.}–{day:%m.%d.}")
    st.altair_chart(
        daily_peak_chart(days, summary["warn_threshold"], summary["capacity"], 160),
        width="stretch",
        theme=None,
    )
