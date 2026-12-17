"""Altair-diagramok a retailerr-arculatban: minimalista tengelyek, színátmenetes oszlopok."""

import altair as alt
import pandas as pd

from components.labels import AGE_ORDER

CYAN = "#3be3ff"
LIME = "#b6ff3b"
VIOLET = "#a26bff"
AMBER = "#ffb547"
RED = "#ff4d5e"
MUTED = "#8d8d9e"
DIM = "#5a5a6a"
GRID = "rgba(255,255,255,0.05)"
LEVEL_COLORS = alt.Scale(domain=["Rendben", "Figyelmeztetés", "Kritikus"], range=[CYAN, AMBER, RED])
TIME_FORMATS = {"hour": "%H", "day": "%m.%d.", "week": "%m.%d."}
TIME_TITLES = {"hour": "Óra", "day": "Nap", "week": "A hét kezdete"}


def _fade(color: str, rgb: str) -> alt.Gradient:
    return alt.Gradient(
        gradient="linear",
        stops=[
            alt.GradientStop(color=color, offset=0),
            alt.GradientStop(color=f"rgba({rgb},0.15)", offset=1),
        ],
        x1=1,
        x2=1,
        y1=0,
        y2=1,
    )


CYAN_FADE = _fade(CYAN, "59,227,255")
LIME_FADE = _fade(LIME, "182,255,59")
VIOLET_FADE = _fade(VIOLET, "162,107,255")


@alt.theme.register("footfall", enable=True)
def footfall_theme() -> alt.theme.ThemeConfig:
    """Sötét, minimalista diagramtéma: nincs keret és tengelyvonal, halvány rács, mono feliratok."""
    return {
        "config": {
            "background": "transparent",
            "autosize": {"type": "fit", "contains": "padding"},
            "padding": 8,
            "font": "Inter",
            "view": {"stroke": "transparent"},
            "axis": {
                "domain": False,
                "ticks": False,
                "gridColor": GRID,
                "labelColor": DIM,
                "labelFont": "JetBrains Mono",
                "labelFontSize": 10,
                "labelPadding": 8,
                "title": None,
            },
            "axisX": {"grid": False, "labelAngle": 0},
            "axisY": {"labelPadding": 10, "tickCount": 4, "minExtent": 36},
            "legend": {
                "orient": "bottom",
                "direction": "horizontal",
                "title": None,
                "labelColor": MUTED,
                "labelFont": "Inter",
                "labelFontSize": 11,
                "symbolSize": 60,
                "symbolType": "circle",
                "columnPadding": 16,
            },
            "bar": {"cornerRadiusTopLeft": 5, "cornerRadiusTopRight": 5},
            "scale": {"bandPaddingInner": 0.28},
        }
    }


def _limit_lines(threshold: int, capacity: int, labelled: bool = True) -> alt.LayerChart:
    rules = pd.DataFrame(
        [
            {"value": threshold, "label": f"figyelmeztetés {threshold}", "color": AMBER},
            {"value": capacity, "label": f"kapacitás {capacity}", "color": RED},
        ]
    )
    base = alt.Chart(rules)
    lines = base.mark_rule(strokeDash=[4, 4], opacity=0.7).encode(
        y="value:Q", color=alt.Color("color:N", scale=None)
    )
    labels = base.mark_text(
        align="right", baseline="bottom", dy=-3, font="JetBrains Mono", fontSize=10
    ).encode(
        y="value:Q",
        x=alt.value("width"),
        text="label:N",
        color=alt.Color("color:N", scale=None),
    )
    return alt.layer(lines, labels) if labelled else alt.layer(lines)


def traffic_chart(
    frame: pd.DataFrame, granularity: str, height: int = 300, highlight_last: bool = False
) -> alt.Chart:
    """Belépők óránként, naponként vagy hetenként; élő nézetben az utolsó (mostani) oszlop lime."""
    positions = range(len(frame))
    data = frame.assign(
        label=frame["start"].dt.strftime(TIME_FORMATS[granularity]),
        is_now=[highlight_last and i == len(frame) - 1 for i in positions],
    )
    return (
        alt.Chart(data, height=height)
        .mark_bar()
        .encode(
            x=alt.X("label:O", sort=None),
            y=alt.Y("entries:Q"),
            color=alt.condition("datum.is_now", alt.value(LIME_FADE), alt.value(CYAN_FADE)),
            tooltip=[
                alt.Tooltip("label:O", title=TIME_TITLES[granularity]),
                alt.Tooltip("entries:Q", title="Belépők"),
                alt.Tooltip("exits:Q", title="Kilépők"),
            ],
        )
    )


def hourly_profile_chart(frame: pd.DataFrame, height: int = 300) -> alt.Chart:
    """Átlagos belépők óránként (a napszakos csúcsok)."""
    return (
        alt.Chart(frame, height=height)
        .mark_bar(color=CYAN_FADE)
        .encode(
            x=alt.X("hour:O"),
            y=alt.Y("entries:Q"),
            tooltip=[
                alt.Tooltip("hour:O", title="Óra"),
                alt.Tooltip("entries:Q", title="Átlagos belépők", format=".1f"),
            ],
        )
    )


def occupancy_chart(
    slots: pd.DataFrame, alerts: pd.DataFrame, threshold: int, capacity: int, height: int = 360
) -> alt.LayerChart:
    """Becsült létszám a nap folyamán: kitöltött görbe, küszöbvonalak, kiemelt riasztási sávok."""
    x = alt.X("slot_start:T", axis=alt.Axis(format="%H:%M", tickCount=6))
    layers: list[alt.Chart | alt.LayerChart] = []
    if not alerts.empty:
        layers.append(
            alt.Chart(alerts)
            .mark_rect(opacity=0.12)
            .encode(
                x="start:T",
                x2="end:T",
                color=alt.Color("level_label:N", scale=LEVEL_COLORS, legend=None),
            )
        )
    area = (
        alt.Chart(slots)
        .mark_area(
            interpolate="step-after",
            line={"color": CYAN, "strokeWidth": 2},
            color=_fade("rgba(59,227,255,0.35)", "59,227,255"),
        )
        .encode(x=x, y=alt.Y("occupancy:Q"))
    )
    points = (
        alt.Chart(slots)
        .mark_circle(size=36, opacity=1)
        .encode(
            x=x,
            y="occupancy:Q",
            color=alt.Color("level_label:N", scale=LEVEL_COLORS),
            tooltip=[
                alt.Tooltip("slot_start:T", title="Sáv", format="%H:%M"),
                alt.Tooltip("occupancy:Q", title="Létszám"),
                alt.Tooltip("level_label:N", title="Szint"),
                alt.Tooltip("inconsistent_label:N", title="Adat"),
            ],
        )
    )
    layers.extend([area, points, _limit_lines(threshold, capacity, labelled=height >= 300)])
    return alt.layer(*layers).resolve_scale(color="independent").properties(height=height)


def daily_peak_chart(
    days: pd.DataFrame, threshold: int, capacity: int, height: int = 320
) -> alt.LayerChart:
    """Napi csúcslétszám a legrosszabb szint színével, küszöbvonalakkal."""
    data = days.assign(label=days["day"].dt.strftime("%m.%d."))
    bars = (
        alt.Chart(data)
        .mark_bar()
        .encode(
            x=alt.X("label:O", sort=None),
            y=alt.Y("peak:Q"),
            color=alt.Color("level_label:N", scale=LEVEL_COLORS),
            tooltip=[
                alt.Tooltip("day:T", title="Nap", format="%Y.%m.%d."),
                alt.Tooltip("peak:Q", title="Csúcs"),
                alt.Tooltip("level_label:N", title="Szint"),
                alt.Tooltip("alert_count:Q", title="Riasztások"),
                alt.Tooltip("alert_minutes:Q", title="Riasztás (perc)"),
            ],
        )
    )
    return (
        alt.layer(bars, _limit_lines(threshold, capacity, labelled=height >= 300))
        .resolve_scale(color="independent")
        .properties(height=height)
    )


def demographics_chart(frame: pd.DataFrame, height: int = 320) -> alt.Chart:
    """Belépők korcsoport és nem szerint, csoportosított oszlopokkal."""
    return (
        alt.Chart(frame, height=height)
        .mark_bar()
        .encode(
            x=alt.X("age_band:N", sort=AGE_ORDER),
            xOffset=alt.XOffset("gender_label:N"),
            y=alt.Y("count:Q"),
            color=alt.Color(
                "gender_label:N",
                scale=alt.Scale(domain=["Nő", "Férfi"], range=[VIOLET, CYAN]),
            ),
            tooltip=[
                alt.Tooltip("age_band:N", title="Korcsoport"),
                alt.Tooltip("gender_label:N", title="Nem"),
                alt.Tooltip("count:Q", title="Belépők"),
            ],
        )
    )
