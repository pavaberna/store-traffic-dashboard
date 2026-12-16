"""Determinisztikus napi forgalomgenerátor (tiszta függvények)."""

import math
import random
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from zoneinfo import ZoneInfo

from backend.domain.timeutil import opening_hours_utc
from backend.domain.types import AGE_BANDS, GENDERS, SLOT, DemographicCount
from backend.simulator.catalog import DeviceSpec, StoreSpec

WEEKDAY_FACTOR = {5: 1.3, 6: 0.7}
FEMALE_SHARE = 0.55
MAX_STAY_SLOTS = 4


@dataclass(frozen=True)
class SimSlot:
    """Egy eszköz egy szimulált sávja demográfiai bontással."""

    slot_start: datetime
    entries: int
    exits: int
    demographics: tuple[DemographicCount, ...]


def make_rng(seed: int, device_code: str, day: date) -> random.Random:
    """Az eszköz és a nap saját véletlengenerátora; azonos bemenetre azonos sorozat."""
    digest = sha256(f"{seed}|{device_code}|{day.isoformat()}".encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


def hour_weight(hour: int) -> float:
    """A napszak súlya: reggeli enyhe csúcs, ebédcsúcs, délutáni fő csúcs."""
    if 17 <= hour < 19:
        return 1.8
    if 12 <= hour < 14:
        return 1.4
    if 8 <= hour < 10:
        return 1.0
    return 0.7


def age_weights(hour: int) -> tuple[float, ...]:
    """Korcsoport-arányok napszak szerint (0-17, 18-29, 30-44, 45-59, 60+)."""
    if hour < 10:
        return (0.05, 0.12, 0.23, 0.25, 0.35)
    if hour >= 17:
        return (0.10, 0.30, 0.32, 0.18, 0.10)
    return (0.08, 0.20, 0.30, 0.22, 0.20)


def draw_demographics(rng: random.Random, count: int, hour: int) -> tuple[DemographicCount, ...]:
    """A belépők véletlen besorolása nem és korcsoport szerint; az összeg mindig ``count``."""
    weights = age_weights(hour)
    people = Counter(
        (
            GENDERS[0] if rng.random() < FEMALE_SHARE else GENDERS[1],
            rng.choices(AGE_BANDS, weights=weights)[0],
        )
        for _ in range(count)
    )
    return tuple(
        DemographicCount(gender=gender, age_band=band, count=people[(gender, band)])
        for gender in GENDERS
        for band in AGE_BANDS
        if people[(gender, band)] > 0
    )


def generate_day(
    store: StoreSpec, device: DeviceSpec, day: date, seed: int, anomaly_rate: float = 0.0
) -> tuple[SimSlot, ...]:
    """Egy eszköz egy helyi napjának sávjai nyitástól zárásig; ugyanarra a napra mindig ugyanaz."""
    rng = make_rng(seed, device.code, day)
    open_utc, close_utc = opening_hours_utc(day, store.timezone, store.opening, store.closing)
    count = int((close_utc - open_utc) / SLOT)
    zone = ZoneInfo(store.timezone)
    day_factor = WEEKDAY_FACTOR.get(day.weekday(), 1.0)

    starts = [open_utc + i * SLOT for i in range(count)]
    hours = [start.astimezone(zone).hour for start in starts]
    entries = [
        max(0, round(rng.gauss(mean, math.sqrt(mean) + 0.5)))
        for mean in (store.base_rate * hour_weight(h) * day_factor * device.share for h in hours)
    ]

    exits = [0] * count
    for i, arrived in enumerate(entries):
        for _ in range(arrived):
            exits[min(i + rng.randint(1, MAX_STAY_SLOTS), count - 1)] += 1

    anomalies = [rng.randint(3, 8) if rng.random() < anomaly_rate else 0 for _ in range(count)]

    return tuple(
        SimSlot(
            slot_start=start,
            entries=entries[i],
            exits=exits[i] + anomalies[i],
            demographics=draw_demographics(rng, entries[i], hours[i]),
        )
        for i, start in enumerate(starts)
    )
