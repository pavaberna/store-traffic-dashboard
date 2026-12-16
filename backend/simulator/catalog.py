"""A demóboltok és eszközeik közös leírása (a seed és a szimulátor is ezt használja)."""

from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class DeviceSpec:
    """Egy bejárati számláló: kód, felirat és a bolti forgalomból vett részaránya."""

    code: str
    label: str
    share: float


@dataclass(frozen=True)
class StoreSpec:
    """Egy demóbolt adatai és a szimulált forgalom alapintenzitása."""

    code: str
    name: str
    capacity: int
    warn_ratio: float
    opening: time
    closing: time
    base_rate: float
    devices: tuple[DeviceSpec, ...]
    timezone: str = "Europe/Budapest"


STORES: tuple[StoreSpec, ...] = (
    StoreSpec(
        code="BP-CENTRUM",
        name="Demo Bolt – Belváros",
        capacity=60,
        warn_ratio=0.8,
        opening=time(7),
        closing=time(21),
        base_rate=12.0,
        devices=(
            DeviceSpec("BP-CENTRUM-E1", "Főbejárat", 0.7),
            DeviceSpec("BP-CENTRUM-E2", "Oldalbejárat", 0.3),
        ),
    ),
    StoreSpec(
        code="BP-PLAZA",
        name="Demo Bolt – Pláza",
        capacity=120,
        warn_ratio=0.8,
        opening=time(10),
        closing=time(21),
        base_rate=22.0,
        devices=(DeviceSpec("BP-PLAZA-E1", "Pláza-bejárat", 1.0),),
    ),
    StoreSpec(
        code="VIDEK-1",
        name="Demo Bolt – Kisváros",
        capacity=25,
        warn_ratio=0.75,
        opening=time(6),
        closing=time(20),
        base_rate=5.0,
        devices=(DeviceSpec("VIDEK-1-E1", "Főbejárat", 1.0),),
    ),
)


def find_device(device_code: str) -> tuple[StoreSpec, DeviceSpec] | None:
    """Megkeresi az eszközt és a boltját a kód alapján; ha nincs ilyen, None."""
    return next(
        (
            (store, device)
            for store in STORES
            for device in store.devices
            if device.code == device_code
        ),
        None,
    )
