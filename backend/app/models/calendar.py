"""Public holiday and employee time-off models."""

from datetime import datetime, timezone
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

TIME_OFF_TYPES = ("PLANNED_LEAVE", "COMP_OFF", "EMERGENCY_UNAVAILABLE")
TIME_OFF_STATUSES = ("APPROVED", "PENDING", "CANCELLED")


class PublicHoliday(db.Model):
    """Region-scoped public holiday dates resolved at the brand/process level."""

    __tablename__ = "public_holidays"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    holiday_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    region: Mapped[str] = mapped_column(String(20), default="IN", nullable=False)

    __table_args__ = (
        UniqueConstraint("holiday_date", "region", name="uq_holiday_date_region"),
    )


class EmployeeTimeOff(db.Model):
    """Planned leaves, approved comp-offs, and sudden unavailability records."""

    __tablename__ = "employee_time_off"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    off_type: Mapped[str] = mapped_column(
        Enum(*TIME_OFF_TYPES, name="time_off_type_enum"), nullable=False
    )
    start_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    end_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        Enum(*TIME_OFF_STATUSES, name="time_off_status_enum"),
        default="APPROVED",
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_timeoff_date_range"),
        Index(
            "idx_timeoff_emp_dates",
            "employee_id",
            "status",
            "start_date",
            "end_date",
        ),
    )

    employee = relationship("Employee", back_populates="time_off_records")
