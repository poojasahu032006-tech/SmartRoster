"""Per-brand/process operating calendar, holiday precedence, and ISO-week helpers."""

from calendar import monthrange
from collections import defaultdict
from datetime import date

from app.scheduling.types import (
    EmployeeDayState,
    EmployeeSpec,
    HolidaySpec,
    PriorMonthContext,
    ProcessDayStatus,
    ProcessSpec,
    TimeOffSpec,
)

WEEKDAY_CODES = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def get_month_dates(year: int, month: int) -> list[date]:
    """Return ordered calendar dates for a given year and month."""
    _, num_days = monthrange(year, month)
    return [date(year, month, day) for day in range(1, num_days + 1)]


def iso_week_groups(dates: list[date]) -> list[tuple[tuple[int, int], list[date]]]:
    """Group month dates sequentially by ISO (year, week_number)."""
    groups: dict[tuple[int, int], list[date]] = defaultdict(list)
    order: list[tuple[int, int]] = []
    for d in dates:
        iso_year, iso_week, _ = d.isocalendar()
        key = (iso_year, iso_week)
        if key not in groups:
            order.append(key)
        groups[key].append(d)
    return [(k, groups[k]) for k in order]


def expected_rotational_offs_for_week(
    employee: EmployeeSpec,
    iso_key: tuple[int, int],
    week_dates: list[date],
    non_leave_days_count: int,
    prior_context: PriorMonthContext | None = None,
) -> int:
    """Determine exact weekly-off quota for a rotational employee in an ISO week."""
    if employee.weekly_off_type == "FIXED":
        return 0

    k = len(week_dates)
    quota = employee.required_weekly_offs_per_week

    if k == 7:
        target = quota
    elif (
        week_dates[0].day == 1
        and prior_context is not None
        and (employee.employee_id, iso_key) in prior_context.iso_week_offs_taken
    ):
        taken_prev = prior_context.iso_week_offs_taken[(employee.employee_id, iso_key)]
        target = max(0, quota - taken_prev)
    else:
        if quota == 1:
            target = 1 if k >= 4 else 0
        elif quota == 2:
            if k >= 6:
                target = 2
            elif k >= 3:
                target = 1
            else:
                target = 0
        else:
            target = min(quota, round(quota * k / 7))

    return min(target, max(0, non_leave_days_count))


class CalendarResolver:
    """Resolves daily operating status and employee baseline availability."""

    @staticmethod
    def build_holiday_lookup(
        holidays: list[HolidaySpec],
    ) -> dict[tuple[date, str], HolidaySpec]:
        """Index holidays by (holiday_date, region)."""
        return {(h.holiday_date, h.region.upper()): h for h in holidays}

    @staticmethod
    def find_holiday(
        work_date: date,
        region: str,
        holidays_by_region: dict[tuple[date, str], HolidaySpec],
    ) -> HolidaySpec | None:
        """Look up regional holiday first, falling back to GLOBAL."""
        return holidays_by_region.get(
            (work_date, region.upper())
        ) or holidays_by_region.get((work_date, "GLOBAL"))

    def resolve_process_day(
        self,
        process: ProcessSpec,
        work_date: date,
        holidays_by_region: dict[tuple[date, str], HolidaySpec],
    ) -> ProcessDayStatus:
        """Resolve operating status and headcount with strict holiday precedence."""
        holiday = self.find_holiday(
            work_date, process.holiday_region, holidays_by_region
        )

        if holiday is not None and process.observe_public_holidays:
            return ProcessDayStatus(
                work_date=work_date,
                brand_process_id=process.brand_process_id,
                is_operating=False,
                closed_reason="PUBLIC_HOLIDAY",
                holiday_name=holiday.name,
                required_min_staff=0,
            )

        weekday_idx = work_date.weekday()
        weekday_code = WEEKDAY_CODES[weekday_idx]
        rule = process.operating_rule

        if rule in ("365_DAYS", "DAILY_EX_HOLIDAYS"):
            is_open_weekday = True
        elif rule == "MON_SAT_EX_HOLIDAYS":
            is_open_weekday = weekday_idx < 6
        elif rule == "MON_FRI_EX_HOLIDAYS":
            is_open_weekday = weekday_idx < 5
        elif rule == "CUSTOM_DAYS":
            allowed = {d.upper() for d in (process.custom_operating_days or ())}
            is_open_weekday = weekday_code in allowed
        else:
            is_open_weekday = False

        if not is_open_weekday:
            return ProcessDayStatus(
                work_date=work_date,
                brand_process_id=process.brand_process_id,
                is_operating=False,
                closed_reason="NON_OPERATING_WEEKDAY",
                holiday_name=None,
                required_min_staff=0,
            )

        # Open process staffing precedence: Holiday (if not closed) > Weekend > Weekday
        if holiday is not None:
            required = process.min_staff_holiday
        elif weekday_idx >= 5:
            required = process.min_staff_weekend
        else:
            required = process.min_staff_weekday

        return ProcessDayStatus(
            work_date=work_date,
            brand_process_id=process.brand_process_id,
            is_operating=True,
            closed_reason="NONE",
            holiday_name=holiday.name if holiday is not None else None,
            required_min_staff=required,
        )

    def resolve_month(
        self,
        year: int,
        month: int,
        processes: list[ProcessSpec],
        holidays: list[HolidaySpec],
    ) -> dict[tuple[date, int], ProcessDayStatus]:
        """Resolve operating calendar for every active process across the month."""
        lookup = self.build_holiday_lookup(holidays)
        dates = get_month_dates(year, month)
        result: dict[tuple[date, int], ProcessDayStatus] = {}
        for d in dates:
            for proc in processes:
                if not proc.is_active:
                    continue
                result[(d, proc.brand_process_id)] = self.resolve_process_day(
                    proc, d, lookup
                )
        return result

    @staticmethod
    def is_employee_active_on_date(employee: EmployeeSpec, work_date: date) -> bool:
        """Check whether employee is active, rosterable, and within tenure window."""
        if not employee.is_active or not employee.is_rosterable:
            return False
        if work_date < employee.joined_on:
            return False
        if employee.relieved_on is not None and work_date > employee.relieved_on:
            return False
        return True

    def resolve_employee_day_base(
        self,
        employee: EmployeeSpec,
        work_date: date,
        time_offs: list[TimeOffSpec],
        assigned_process_days: list[ProcessDayStatus],
    ) -> EmployeeDayState:
        """Resolve baseline employee day state before rotational offs and allocations."""
        if not self.is_employee_active_on_date(employee, work_date):
            return EmployeeDayState(
                work_date=work_date,
                employee_id=employee.employee_id,
                day_status="UNAVAILABLE",
                off_source="NONE",
                notes="Inactive or outside employment dates",
            )

        approved_offs = [
            t
            for t in time_offs
            if t.employee_id == employee.employee_id
            and t.status == "APPROVED"
            and t.start_date <= work_date <= t.end_date
        ]
        if approved_offs:
            off_types = {t.off_type for t in approved_offs}
            if "EMERGENCY_UNAVAILABLE" in off_types:
                status = "UNAVAILABLE"
            elif "PLANNED_LEAVE" in off_types:
                status = "PLANNED_LEAVE"
            else:
                status = "COMP_OFF"
            return EmployeeDayState(
                work_date=work_date,
                employee_id=employee.employee_id,
                day_status=status,
                off_source="TIME_OFF",
            )

        weekday_code = WEEKDAY_CODES[work_date.weekday()]
        if employee.weekly_off_type == "FIXED" and weekday_code in {
            d.upper() for d in employee.fixed_weekly_offs
        }:
            return EmployeeDayState(
                work_date=work_date,
                employee_id=employee.employee_id,
                day_status="WEEKLY_OFF",
                off_source="FIXED",
            )

        # Mark HOLIDAY_OFF only when 100% of assigned processes are closed due to PUBLIC_HOLIDAY
        if assigned_process_days and all(
            (not pd.is_operating and pd.closed_reason == "PUBLIC_HOLIDAY")
            for pd in assigned_process_days
        ):
            return EmployeeDayState(
                work_date=work_date,
                employee_id=employee.employee_id,
                day_status="HOLIDAY_OFF",
                off_source="ALL_PROCESSES_HOLIDAY",
            )

        return EmployeeDayState(
            work_date=work_date,
            employee_id=employee.employee_id,
            day_status="IDLE_AVAILABLE",
            off_source="NONE",
        )
