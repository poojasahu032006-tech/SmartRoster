"""Pure-Python value objects shared across scheduling engine modules."""

from dataclasses import dataclass, field
from datetime import date, time


@dataclass(frozen=True)
class ProcessSpec:
    """Immutable process configuration snapshot used by scheduling modules."""

    brand_process_id: int
    brand_id: int
    pod_id: int
    pod_name: str
    brand_code: str
    brand_name: str
    process_name: str
    resource_model: str
    holiday_region: str
    operating_rule: str
    custom_operating_days: tuple[str, ...] | None
    observe_public_holidays: bool
    shift_type: str
    shift_start_time: time
    shift_end_time: time
    min_staff_weekday: int
    min_staff_weekend: int
    min_staff_holiday: int
    is_active: bool = True


@dataclass(frozen=True)
class EmployeeSpec:
    """Immutable employee rule and capacity snapshot."""

    employee_id: int
    employee_code: str
    full_name: str
    role_title: str
    pod_id: int
    weekly_off_type: str
    fixed_weekly_offs: tuple[str, ...]
    required_weekly_offs_per_week: int
    preferred_weekly_offs: tuple[str, ...]
    preferred_shift: str
    max_daily_workload: float
    preferred_max_brands_per_day: int
    is_rosterable: bool
    is_active: bool
    joined_on: date
    relieved_on: date | None = None


@dataclass(frozen=True)
class AssignmentSpec:
    """Employee-to-process eligibility and workload weight."""

    employee_id: int
    brand_process_id: int
    assignment_role: str
    workload_weight: float
    priority_rank: int
    is_active: bool = True


@dataclass(frozen=True)
class TimeOffSpec:
    """Approved or pending leave / comp-off / unavailability interval."""

    employee_id: int
    off_type: str
    start_date: date
    end_date: date
    status: str = "APPROVED"


@dataclass(frozen=True)
class HolidaySpec:
    """Region-scoped public holiday."""

    holiday_date: date
    name: str
    region: str


@dataclass
class ProcessDayStatus:
    """Resolved operating calendar state for one process on one date."""

    work_date: date
    brand_process_id: int
    is_operating: bool
    closed_reason: str
    holiday_name: str | None
    required_min_staff: int


@dataclass
class EmployeeDayState:
    """Daily availability / working / off status for one employee."""

    work_date: date
    employee_id: int
    day_status: str
    off_source: str = "NONE"
    is_manual_override: bool = False
    notes: str | None = None


@dataclass
class AllocationItem:
    """Single employee-to-process allocation on a specific date."""

    work_date: date
    brand_process_id: int
    employee_id: int
    workload_used: float
    shift_start_time: time
    shift_end_time: time
    allocation_source: str = "AUTO"
    is_backup_allocation: bool = False


@dataclass
class ConflictItem:
    """Detected mandatory violation or preference warning."""

    conflict_date: date
    severity: str
    conflict_type: str
    brand_id: int | None
    brand_process_id: int | None
    employee_id: int | None
    message: str
    suggested_resolutions: list[dict] = field(default_factory=list)
    is_resolved: bool = False


@dataclass
class PriorMonthContext:
    """Boundary continuity from a published prior month's roster."""

    trailing_working_streaks: dict[int, int] = field(default_factory=dict)
    last_day_shift_windows: dict[int, list[tuple[time, time]]] = field(
        default_factory=dict
    )
    iso_week_offs_taken: dict[tuple[int, tuple[int, int]], int] = field(
        default_factory=dict
    )
