"""Roster run, historical snapshots, daily state, allocations, and conflict models."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.brand import (
    ASSIGNMENT_ROLES,
    OPERATING_RULES,
    PROCESS_SHIFT_TYPES,
    RESOURCE_MODELS,
)
from app.models.organization import ROLE_TITLES, SHIFT_TYPES, WEEKLY_OFF_TYPES

ROSTER_STATUSES = ("DRAFT", "VALID", "HAS_CONFLICTS", "PUBLISHED")
CLOSED_REASONS = ("NONE", "NON_OPERATING_WEEKDAY", "PUBLIC_HOLIDAY")
DAY_STATUSES = (
    "WORKING",
    "WEEKLY_OFF",
    "PLANNED_LEAVE",
    "COMP_OFF",
    "UNAVAILABLE",
    "HOLIDAY_OFF",
    "IDLE_AVAILABLE",
)
OFF_SOURCES = ("NONE", "FIXED", "ROTATIONAL", "TIME_OFF", "ALL_PROCESSES_HOLIDAY")
ALLOCATION_SOURCES = ("AUTO", "MANUAL", "RESOLUTION")
CONFLICT_SEVERITIES = ("MANDATORY", "PREFERENCE")
CONFLICT_TYPES = (
    "UNCOVERED_PROCESS",
    "UNDERSTAFFED",
    "LEAVE_CONFLICT",
    "WEEKLY_OFF_CONFLICT",
    "FIXED_WEEKLY_OFF_VIOLATED",
    "INSUFFICIENT_WEEKLY_OFFS",
    "EXCESS_WEEKLY_OFFS",
    "INCOMPATIBLE_SHIFT",
    "INSUFFICIENT_REST",
    "OVER_CAPACITY",
    "UNASSIGNED_ELIGIBILITY",
    "MULTI_BRAND_GAP",
    "CONSECUTIVE_DAYS_EXCEEDED",
    "PREFERENCE_VIOLATED",
)
CONFLICT_SEVERITY_MAP: dict[str, str] = {
    "UNCOVERED_PROCESS": "MANDATORY",
    "UNDERSTAFFED": "MANDATORY",
    "LEAVE_CONFLICT": "MANDATORY",
    "WEEKLY_OFF_CONFLICT": "MANDATORY",
    "FIXED_WEEKLY_OFF_VIOLATED": "MANDATORY",
    "INSUFFICIENT_WEEKLY_OFFS": "MANDATORY",
    "EXCESS_WEEKLY_OFFS": "MANDATORY",
    "INCOMPATIBLE_SHIFT": "MANDATORY",
    "INSUFFICIENT_REST": "MANDATORY",
    "OVER_CAPACITY": "MANDATORY",
    "UNASSIGNED_ELIGIBILITY": "MANDATORY",
    "MULTI_BRAND_GAP": "MANDATORY",
    "CONSECUTIVE_DAYS_EXCEEDED": "PREFERENCE",
    "PREFERENCE_VIOLATED": "PREFERENCE",
}


class Roster(db.Model):
    """Monthly roster header supporting immutable published versions and draft revisions."""

    __tablename__ = "rosters"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_month: Mapped[str] = mapped_column(String(7), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    parent_roster_id: Mapped[int | None] = mapped_column(
        ForeignKey("rosters.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        Enum(*ROSTER_STATUSES, name="roster_status_enum"),
        default="DRAFT",
        nullable=False,
    )
    hard_conflict_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    soft_warning_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    generated_by: Mapped[str] = mapped_column(
        String(100), default="Operations Manager", nullable=False
    )

    __table_args__ = (
        UniqueConstraint("roster_month", "version", name="uq_roster_month_version"),
        CheckConstraint("version >= 1", name="ck_roster_version_positive"),
        CheckConstraint("hard_conflict_count >= 0", name="ck_roster_hard_count"),
        CheckConstraint("soft_warning_count >= 0", name="ck_roster_soft_count"),
    )

    process_snapshots = relationship(
        "RosterProcessSnapshot", cascade="all, delete-orphan", back_populates="roster"
    )
    employee_snapshots = relationship(
        "RosterEmployeeSnapshot", cascade="all, delete-orphan", back_populates="roster"
    )
    assignment_snapshots = relationship(
        "RosterAssignmentSnapshot", cascade="all, delete-orphan", back_populates="roster"
    )
    process_days = relationship(
        "RosterProcessDay", cascade="all, delete-orphan", back_populates="roster"
    )
    employee_days = relationship(
        "RosterEmployeeDay", cascade="all, delete-orphan", back_populates="roster"
    )
    allocations = relationship(
        "RosterAllocation", cascade="all, delete-orphan", back_populates="roster"
    )
    conflicts = relationship(
        "RosterConflict", cascade="all, delete-orphan", back_populates="roster"
    )


class RosterProcessSnapshot(db.Model):
    """Immutable snapshot of brand process rules and shift windows for a roster run."""

    __tablename__ = "roster_process_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    brand_id: Mapped[int] = mapped_column(
        ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False
    )
    pod_id: Mapped[int] = mapped_column(
        ForeignKey("pods.id", ondelete="RESTRICT"), nullable=False
    )
    pod_name: Mapped[str] = mapped_column(String(100), nullable=False)
    brand_code: Mapped[str] = mapped_column(String(16), nullable=False)
    brand_name: Mapped[str] = mapped_column(String(100), nullable=False)
    process_name: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_model: Mapped[str] = mapped_column(
        Enum(*RESOURCE_MODELS, name="rps_resource_model_enum"), nullable=False
    )
    holiday_region: Mapped[str] = mapped_column(String(20), nullable=False)
    operating_rule: Mapped[str] = mapped_column(
        Enum(*OPERATING_RULES, name="rps_operating_rule_enum"), nullable=False
    )
    custom_operating_days: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    observe_public_holidays: Mapped[bool] = mapped_column(Boolean, nullable=False)
    shift_type: Mapped[str] = mapped_column(
        Enum(*PROCESS_SHIFT_TYPES, name="rps_shift_type_enum"), nullable=False
    )
    shift_start_time: Mapped[object] = mapped_column(Time, nullable=False)
    shift_end_time: Mapped[object] = mapped_column(Time, nullable=False)
    min_staff_weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    min_staff_weekend: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    min_staff_holiday: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint("roster_id", "brand_process_id", name="uq_rps_roster_proc"),
    )

    roster = relationship("Roster", back_populates="process_snapshots")


class RosterEmployeeSnapshot(db.Model):
    """Immutable snapshot of employee weekly-off, capacity, and preference rules."""

    __tablename__ = "roster_employee_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    employee_code: Mapped[str] = mapped_column(String(20), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role_title: Mapped[str] = mapped_column(
        Enum(*ROLE_TITLES, name="res_role_title_enum"), nullable=False
    )
    pod_id: Mapped[int] = mapped_column(
        ForeignKey("pods.id", ondelete="RESTRICT"), nullable=False
    )
    weekly_off_type: Mapped[str] = mapped_column(
        Enum(*WEEKLY_OFF_TYPES, name="res_weekly_off_type_enum"), nullable=False
    )
    fixed_weekly_offs: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    required_weekly_offs_per_week: Mapped[int] = mapped_column(
        SmallInteger, nullable=False
    )
    preferred_weekly_offs: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    preferred_shift: Mapped[str] = mapped_column(
        Enum(*SHIFT_TYPES, name="res_preferred_shift_enum"), nullable=False
    )
    max_daily_workload: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    preferred_max_brands_per_day: Mapped[int] = mapped_column(
        SmallInteger, nullable=False
    )
    is_rosterable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    joined_on: Mapped[datetime] = mapped_column(Date, nullable=False)
    relieved_on: Mapped[datetime | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        UniqueConstraint("roster_id", "employee_id", name="uq_res_roster_emp"),
    )

    roster = relationship("Roster", back_populates="employee_snapshots")


class RosterAssignmentSnapshot(db.Model):
    """Immutable snapshot of employee-to-process eligibility and workload weights."""

    __tablename__ = "roster_assignment_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_role: Mapped[str] = mapped_column(
        Enum(*ASSIGNMENT_ROLES, name="ras_assignment_role_enum"), nullable=False
    )
    workload_weight: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    priority_rank: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "roster_id",
            "employee_id",
            "brand_process_id",
            name="uq_ras_roster_emp_proc",
        ),
        CheckConstraint(
            "workload_weight > 0.00 AND workload_weight <= 1.00",
            name="ck_ras_workload_weight",
        ),
    )

    roster = relationship("Roster", back_populates="assignment_snapshots")


class RosterProcessDay(db.Model):
    """Per-process daily operating status, holiday closure reason, and required headcount."""

    __tablename__ = "roster_process_days"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    work_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    is_operating: Mapped[bool] = mapped_column(Boolean, nullable=False)
    closed_reason: Mapped[str] = mapped_column(
        Enum(*CLOSED_REASONS, name="closed_reason_enum"),
        default="NONE",
        nullable=False,
    )
    holiday_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    required_min_staff: Mapped[int] = mapped_column(
        SmallInteger, default=0, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "roster_id", "work_date", "brand_process_id", name="uq_rpd_roster_date_proc"
        ),
        CheckConstraint("required_min_staff >= 0", name="ck_rpd_min_staff"),
    )

    roster = relationship("Roster", back_populates="process_days")


class RosterEmployeeDay(db.Model):
    """Employee daily status inside a roster (working, weekly off, leave, holiday-off)."""

    __tablename__ = "roster_employee_days"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    work_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    day_status: Mapped[str] = mapped_column(
        Enum(*DAY_STATUSES, name="day_status_enum"), nullable=False
    )
    off_source: Mapped[str] = mapped_column(
        Enum(*OFF_SOURCES, name="off_source_enum"), default="NONE", nullable=False
    )
    is_manual_override: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "roster_id", "work_date", "employee_id", name="uq_red_roster_date_emp"
        ),
        Index("idx_red_roster_emp", "roster_id", "employee_id", "work_date"),
    )

    roster = relationship("Roster", back_populates="employee_days")


class RosterAllocation(db.Model):
    """Specific employee-to-process shift allocation on a given date."""

    __tablename__ = "roster_allocations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    work_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    workload_used: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False)
    shift_start_time: Mapped[object] = mapped_column(Time, nullable=False)
    shift_end_time: Mapped[object] = mapped_column(Time, nullable=False)
    allocation_source: Mapped[str] = mapped_column(
        Enum(*ALLOCATION_SOURCES, name="allocation_source_enum"),
        default="AUTO",
        nullable=False,
    )
    is_backup_allocation: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "roster_id",
            "work_date",
            "brand_process_id",
            "employee_id",
            name="uq_alloc_roster_date_proc_emp",
        ),
        CheckConstraint(
            "workload_used > 0.00 AND workload_used <= 1.00",
            name="ck_alloc_workload_used",
        ),
        Index("idx_alloc_roster_emp_date", "roster_id", "employee_id", "work_date"),
        Index(
            "idx_alloc_roster_proc_date", "roster_id", "brand_process_id", "work_date"
        ),
    )

    roster = relationship("Roster", back_populates="allocations")


class RosterConflict(db.Model):
    """Detected mandatory violations and soft preference warnings for a roster."""

    __tablename__ = "roster_conflicts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    roster_id: Mapped[int] = mapped_column(
        ForeignKey("rosters.id", ondelete="CASCADE"), nullable=False
    )
    conflict_date: Mapped[datetime] = mapped_column(Date, nullable=False)
    severity: Mapped[str] = mapped_column(
        Enum(*CONFLICT_SEVERITIES, name="conflict_severity_enum"), nullable=False
    )
    conflict_type: Mapped[str] = mapped_column(
        Enum(*CONFLICT_TYPES, name="conflict_type_enum"), nullable=False
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="SET NULL"), nullable=True
    )
    brand_process_id: Mapped[int | None] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="SET NULL"), nullable=True
    )
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_resolutions: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    __table_args__ = (
        Index(
            "idx_conflicts_roster_sev",
            "roster_id",
            "severity",
            "is_resolved",
            "conflict_date",
        ),
    )

    roster = relationship("Roster", back_populates="conflicts")
