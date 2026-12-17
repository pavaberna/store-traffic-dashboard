"""Az oldalak közös segédfüggvényei: időszakválasztó és adatátalakítás."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from components.labels import GENDER_LABELS, LEVEL_LABELS, MONTHS, PERIOD_LABELS
from data import load_data_range, safe

PeriodKind = Literal["day", "week", "month", "quarter"]
GRANULARITY: dict[str, str] = {"day": "hour", "week": "day", "month": "day", "quarter": "week"}

PICKER_WIDTH = 300


@dataclass(frozen=True)
class Period:
    """A kiválasztott időszak: típus, első és utolsó nap, felirat."""

    kind: PeriodKind
    start: date
    end: date
    label: str

    @property
    def granularity(self) -> str:
        """A diagram bontása: napnál óra, hétnél és hónapnál nap, negyedévnél hét."""
        return GRANULARITY[self.kind]


def current_store() -> dict[str, Any]:
    """Az oldalsávban kiválasztott bolt."""
    return st.session_state["store"]


def store_data_range(store: dict[str, Any]) -> tuple[date, date] | None:
    """Az adatokkal lefedett napok; ha nincs adat, üzenetet ír és None-t ad."""
    found = safe(lambda: load_data_range(store["id"]))
    if found is None:
        return None
    first, last = found
    if first is None or last is None:
        st.info("Ehhez a bolthoz még nincs adat. Importálj az Adatkezelés oldalon.")
        return None
    return first, last


def local_today(tz_name: str) -> date:
    """A mai nap a bolt időzónájában; a szerver órájától (felhőben UTC) független."""
    return datetime.now(ZoneInfo(tz_name)).date()


def reference_day(last: date, tz_name: str) -> date:
    """A dashboard napja: ma, ha van már mai adat, különben az utolsó adatnap."""
    return min(local_today(tz_name), last)


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _month_end(year: int, month: int) -> date:
    first_of_next = date(year + month // 12, month % 12 + 1, 1)
    return first_of_next - timedelta(days=1)


def _weeks(first: date, last: date) -> list[Period]:
    mondays = range(_monday(last).toordinal(), _monday(first).toordinal() - 1, -7)
    periods = []
    for ordinal in mondays:
        start = date.fromordinal(ordinal)
        end = start + timedelta(days=6)
        year, week, _ = start.isocalendar()
        label = f"{year}. {week}. hét ({start:%m.%d.}–{end:%m.%d.})"
        periods.append(Period("week", start, end, label))
    return periods


def _months(first: date, last: date) -> list[Period]:
    periods = []
    year, month = last.year, last.month
    while (year, month) >= (first.year, first.month):
        label = f"{year}. {MONTHS[month - 1]}"
        periods.append(Period("month", date(year, month, 1), _month_end(year, month), label))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return periods


def _quarters(first: date, last: date) -> list[Period]:
    periods = []
    year, quarter = last.year, (last.month - 1) // 3 + 1
    while (year, quarter) >= (first.year, (first.month - 1) // 3 + 1):
        start_month = 3 * quarter - 2
        start = date(year, start_month, 1)
        end = _month_end(year, start_month + 2)
        label = f"{year} Q{quarter} ({MONTHS[start_month - 1][:3]}.–{MONTHS[start_month + 1][:3]}.)"
        periods.append(Period("quarter", start, end, label))
        year, quarter = (year, quarter - 1) if quarter > 1 else (year - 1, 4)
    return periods


def _clip(period: Period, first: date, last: date) -> Period:
    return Period(period.kind, max(period.start, first), min(period.end, last), period.label)


def period_picker(key: str, first: date, last: date, default: PeriodKind = "week") -> Period:
    """Nap / hét / hónap / negyedév választása; csak az adattal lefedett időszakok jelennek meg."""
    kind = (
        st.segmented_control(
            "Időszak",
            options=list(PERIOD_LABELS),
            format_func=PERIOD_LABELS.get,
            default=default,
            key=f"{key}_kind",
        )
        or default
    )

    if kind == "day":
        day = st.date_input(
            "Nap",
            value=reference_day(last, current_store()["timezone"]),
            min_value=first,
            max_value=last,
            format="YYYY.MM.DD",
            key=f"{key}_day",
            width=PICKER_WIDTH,
        )
        return Period("day", day, day, f"{day:%Y.%m.%d.}")

    options = {"week": _weeks, "month": _months, "quarter": _quarters}[kind](first, last)
    chosen = st.selectbox(
        PERIOD_LABELS[kind],
        options,
        format_func=lambda p: p.label,
        key=f"{key}_{kind}",
        width=PICKER_WIDTH,
    )
    return _clip(chosen, first, last)


def to_local(series: pd.Series, tz_name: str) -> pd.Series:
    """UTC időpontok a bolt helyi idejére, időzóna-jelölés nélkül (a diagramokhoz)."""
    return pd.to_datetime(series, utc=True).dt.tz_convert(tz_name).dt.tz_localize(None)


def occupancy_frames(result: dict[str, Any], tz_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A telítettségi válasz sávjai és riasztásai táblázatként, helyi időben, magyar szintekkel."""
    slots = pd.DataFrame(
        result["slots"], columns=["slot_start", "occupancy", "level", "inconsistent"]
    )
    slots["slot_start"] = to_local(slots["slot_start"], tz_name)
    slots["level_label"] = slots["level"].map(LEVEL_LABELS)
    slots["inconsistent_label"] = slots["inconsistent"].map({True: "gyanús", False: "rendben"})

    alerts = pd.DataFrame(result["alerts"], columns=["start", "end", "level", "peak"])
    alerts["start"] = to_local(alerts["start"], tz_name)
    alerts["end"] = to_local(alerts["end"], tz_name)
    alerts["level_label"] = alerts["level"].map(LEVEL_LABELS)
    return slots, alerts


def summary_frame(result: dict[str, Any]) -> pd.DataFrame:
    """A napi összefoglaló azon napjai, amelyekre van adat."""
    days = pd.DataFrame(result["days"])
    days = days[days["has_data"]].copy()
    days["day"] = pd.to_datetime(days["day"])
    days["level_label"] = days["level"].map(LEVEL_LABELS)
    return days


def demographics_frame(result: dict[str, Any]) -> pd.DataFrame:
    """A demográfiai csoportok magyar nemfelirattal."""
    frame = pd.DataFrame(result["groups"], columns=["gender", "age_band", "count"])
    frame["gender_label"] = frame["gender"].map(GENDER_LABELS)
    return frame


def alerts_table(alerts: pd.DataFrame) -> pd.DataFrame:
    """Riasztási időszakok megjelenítéshez."""
    return pd.DataFrame(
        {
            "Kezdete": alerts["start"].dt.strftime("%H:%M"),
            "Vége": alerts["end"].dt.strftime("%H:%M"),
            "Szint": alerts["level_label"],
            "Csúcs (fő)": alerts["peak"],
        }
    )


def thousands(value: float) -> str:
    """Egész szám szóközzel tagolva (magyar írásmód)."""
    return f"{int(value):,}".replace(",", " ")


def gender_split(female: float, total: float) -> str:
    """Nők és férfiak aránya „52% / 48%” alakban; a kettő együtt mindig 100%."""
    women = round(female / total * 100)
    return f"{women}% / {100 - women}%"
