"""Organization and employee SQLAlchemy models."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    JSON,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

ROLE_TITLES = ("POD_LEAD", "SENIOR_EXEC", "EXEC", "FLOATER")
WEEKLY_OFF_TYPES = ("FIXED", "ROTATIONAL_1", "ROTATIONAL_2")
SHIFT_TYPES = ("GENERAL", "MORNING", "EVENING", "NIGHT")


class Pod(db.Model):
    """Operational pod grouping brands and employees under a Pod Lead."""

    __tablename__ = "pods"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    pod_lead_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "employees.id",
            name="fk_pods_pod_lead_id",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    lead = relationship(
        "Employee",
        foreign_keys=[pod_lead_id],
        post_update=True,
    )
    employees = relationship(
        "Employee",
        back_populates="pod",
        foreign_keys="Employee.pod_id",
    )
    brands = relationship("Brand", back_populates="pod")


class Employee(db.Model):
    """Employee master record including individual weekly-off and capacity rules."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    role_title: Mapped[str] = mapped_column(
        Enum(*ROLE_TITLES, name="employee_role_title_enum"), nullable=False
    )
    pod_id: Mapped[int] = mapped_column(
        ForeignKey("pods.id", ondelete="RESTRICT"), nullable=False
    )
    weekly_off_type: Mapped[str] = mapped_column(
        Enum(*WEEKLY_OFF_TYPES, name="weekly_off_type_enum"),
        default="FIXED",
        nullable=False,
    )
    fixed_weekly_offs: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    required_weekly_offs_per_week: Mapped[int] = mapped_column(
        SmallInteger, default=1, nullable=False
    )
    preferred_weekly_offs: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    preferred_shift: Mapped[str] = mapped_column(
        Enum(*SHIFT_TYPES, name="preferred_shift_enum"),
        default="GENERAL",
        nullable=False,
    )
    max_daily_workload: Mapped[float] = mapped_column(
        Numeric(3, 2), default=1.00, nullable=False
    )
    preferred_max_brands_per_day: Mapped[int] = mapped_column(
        SmallInteger, default=2, nullable=False
    )
    is_rosterable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    joined_on: Mapped[datetime] = mapped_column(Date, nullable=False)
    relieved_on: Mapped[datetime | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "max_daily_workload > 0.00 AND max_daily_workload <= 1.50",
            name="ck_emp_max_daily_workload",
        ),
        CheckConstraint(
            "required_weekly_offs_per_week >= 1 AND required_weekly_offs_per_week <= 3",
            name="ck_emp_required_weekly_offs",
        ),
        CheckConstraint(
            "preferred_max_brands_per_day >= 1",
            name="ck_emp_preferred_max_brands",
        ),
        Index("idx_emp_pod_active", "pod_id", "is_active", "is_rosterable"),
    )

    pod = relationship("Pod", back_populates="employees", foreign_keys=[pod_id])
    process_assignments = relationship(
        "EmployeeProcessAssignment", back_populates="employee"
    )
    time_off_records = relationship("EmployeeTimeOff", back_populates="employee")
