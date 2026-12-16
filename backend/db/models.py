"""Az adatbázis táblái ORM-osztályokként."""

from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base


class Store(Base):
    """Bolt: kapacitás, figyelmeztetési arány és nyitvatartás."""

    __tablename__ = "store"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_store_capacity_positive"),
        CheckConstraint("warn_ratio > 0 AND warn_ratio <= 1", name="ck_store_warn_ratio_range"),
        CheckConstraint("closing_time > opening_time", name="ck_store_hours_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Budapest")
    capacity: Mapped[int] = mapped_column(Integer)
    warn_ratio: Mapped[Decimal] = mapped_column(Numeric(4, 3), default=Decimal("0.800"))
    opening_time: Mapped[time] = mapped_column(Time)
    closing_time: Mapped[time] = mapped_column(Time)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices: Mapped[list[Device]] = relationship(back_populates="store", order_by="Device.id")


class Device(Base):
    """Bejárati számláló (okoskamera); egy bolthoz több is tartozhat."""

    __tablename__ = "device"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("store.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(32), unique=True)
    label: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    store: Mapped[Store] = relationship(back_populates="devices")


class ImportRun(Base):
    """Egy importfutás nyilvántartása és eredménye."""

    __tablename__ = "import_run"
    __table_args__ = (
        CheckConstraint("period_from < period_to", name="ck_import_run_period_order"),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name="ck_import_run_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("store.id"))
    period_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class TrafficRecord(Base):
    """Egy eszköz egy 15 perces sávja; az (eszköz, időpont) pár egyedi."""

    __tablename__ = "traffic_record"
    __table_args__ = (
        UniqueConstraint("device_id", "slot_start", name="uq_traffic_record_device_slot"),
        CheckConstraint("entries >= 0", name="ck_traffic_record_entries"),
        CheckConstraint("exits >= 0", name="ck_traffic_record_exits"),
        CheckConstraint("source IN ('device', 'manual')", name="ck_traffic_record_source"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("device.id"))
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    entries: Mapped[int] = mapped_column(Integer)
    exits: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16), default="device")
    import_run_id: Mapped[int | None] = mapped_column(ForeignKey("import_run.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    demographics: Mapped[list[TrafficDemographic]] = relationship(
        back_populates="record", cascade="all, delete-orphan", order_by="TrafficDemographic.id"
    )


class TrafficDemographic(Base):
    """Egy sáv belépőinek száma nem és korcsoport szerint (csak összesített adat)."""

    __tablename__ = "traffic_demographic"
    __table_args__ = (
        UniqueConstraint(
            "traffic_record_id", "gender", "age_band", name="uq_traffic_demographic_group"
        ),
        CheckConstraint("gender IN ('female', 'male')", name="ck_traffic_demographic_gender"),
        CheckConstraint("count >= 0", name="ck_traffic_demographic_count"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    traffic_record_id: Mapped[int] = mapped_column(
        ForeignKey("traffic_record.id", ondelete="CASCADE")
    )
    gender: Mapped[str] = mapped_column(String(8))
    age_band: Mapped[str] = mapped_column(String(8))
    count: Mapped[int] = mapped_column(Integer)

    record: Mapped[TrafficRecord] = relationship(back_populates="demographics")


class MaintenanceProbe(Base):
    """Próbaírás az adatbázis-csere után, az írhatóság igazolására."""

    __tablename__ = "maintenance_probe"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
