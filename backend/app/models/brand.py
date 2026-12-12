"""Brand, brand process, and employee process eligibility models."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    JSON,
    Numeric,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

RESOURCE_MODELS = ("SINGLE_RESOURCE", "MULTI_RESOURCE")
OPERATING_RULES = (
    "365_DAYS",
    "DAILY_EX_HOLIDAYS",
    "MON_SAT_EX_HOLIDAYS",
    "MON_FRI_EX_HOLIDAYS",
    "CUSTOM_DAYS",
)
PROCESS_SHIFT_TYPES = ("GENERAL", "MORNING", "EVENING", "NIGHT", "CUSTOM")
ASSIGNMENT_ROLES = ("PRIMARY", "SECONDARY", "SHARED")


class Brand(db.Model):
    """Client brand grouped under an operational pod with a holiday region."""

    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    brand_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    pod_id: Mapped[int] = mapped_column(
        ForeignKey("pods.id", ondelete="RESTRICT"), nullable=False
    )
    resource_model: Mapped[str] = mapped_column(
        Enum(*RESOURCE_MODELS, name="resource_model_enum"), nullable=False
    )
    holiday_region: Mapped[str] = mapped_column(
        String(20), default="IN", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    pod = relationship("Pod", back_populates="brands")
    processes = relationship("BrandProcess", back_populates="brand")


class BrandProcess(db.Model):
    """Process within a brand with its own operating rule, shift window, and headcount."""

    __tablename__ = "brand_processes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    brand_id: Mapped[int] = mapped_column(
        ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False
    )
    process_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operating_rule: Mapped[str] = mapped_column(
        Enum(*OPERATING_RULES, name="operating_rule_enum"), nullable=False
    )
    custom_operating_days: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    observe_public_holidays: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    shift_type: Mapped[str] = mapped_column(
        Enum(*PROCESS_SHIFT_TYPES, name="process_shift_type_enum"),
        default="GENERAL",
        nullable=False,
    )
    shift_start_time: Mapped[object] = mapped_column(Time, nullable=False)
    shift_end_time: Mapped[object] = mapped_column(Time, nullable=False)
    min_staff_weekday: Mapped[int] = mapped_column(
        SmallInteger, default=1, nullable=False
    )
    min_staff_weekend: Mapped[int] = mapped_column(
        SmallInteger, default=1, nullable=False
    )
    min_staff_holiday: Mapped[int] = mapped_column(
        SmallInteger, default=0, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("brand_id", "process_name", name="uq_brand_process"),
        CheckConstraint(
            "shift_start_time <> shift_end_time", name="ck_bp_non_zero_shift"
        ),
        CheckConstraint("min_staff_weekday >= 0", name="ck_bp_min_weekday"),
        CheckConstraint("min_staff_weekend >= 0", name="ck_bp_min_weekend"),
        CheckConstraint("min_staff_holiday >= 0", name="ck_bp_min_holiday"),
    )

    brand = relationship("Brand", back_populates="processes")
    employee_assignments = relationship(
        "EmployeeProcessAssignment", back_populates="brand_process"
    )


class EmployeeProcessAssignment(db.Model):
    """Maps eligible employees to brand processes with employee-specific workload weight."""

    __tablename__ = "employee_process_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    brand_process_id: Mapped[int] = mapped_column(
        ForeignKey("brand_processes.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_role: Mapped[str] = mapped_column(
        Enum(*ASSIGNMENT_ROLES, name="assignment_role_enum"), nullable=False
    )
    workload_weight: Mapped[float] = mapped_column(
        Numeric(3, 2), default=1.00, nullable=False
    )
    priority_rank: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("employee_id", "brand_process_id", name="uq_emp_process"),
        CheckConstraint(
            "workload_weight > 0.00 AND workload_weight <= 1.00",
            name="ck_assign_workload_weight",
        ),
        CheckConstraint("priority_rank >= 1", name="ck_assign_priority_rank"),
        Index(
            "idx_assign_proc_active",
            "brand_process_id",
            "is_active",
            "priority_rank",
        ),
    )

    employee = relationship("Employee", back_populates="process_assignments")
    brand_process = relationship(
        "BrandProcess", back_populates="employee_assignments"
    )
