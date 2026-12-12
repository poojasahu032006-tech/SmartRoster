"""Mandatory vs. preference roster conflict validator using snapshotted rules."""

from collections import defaultdict
from datetime import date, timedelta

from app.models.roster import CONFLICT_SEVERITY_MAP
from app.scheduling.calendar_resolver import (
    WEEKDAY_CODES,
    CalendarResolver,
    expected_rotational_offs_for_week,
    iso_week_groups,
)
from app.scheduling.shift_engine import ShiftEngine
from app.scheduling.types import (
    AllocationItem,
    AssignmentSpec,
    ConflictItem,
    EmployeeDayState,
    EmployeeSpec,
    PriorMonthContext,
    ProcessDayStatus,
    ProcessSpec,
)


class ConflictValidator:
    """Validates a monthly roster strictly against snapshotted rules."""

    MAX_CONSECUTIVE_WORKING_DAYS = 6

    def __init__(self) -> None:
        self.shift_engine = ShiftEngine()

    @staticmethod
    def _make_conflict(
        conflict_date: date,
        conflict_type: str,
        message: str,
        brand_id: int | None = None,
        brand_process_id: int | None = None,
        employee_id: int | None = None,
    ) -> ConflictItem:
        return ConflictItem(
            conflict_date=conflict_date,
            severity=CONFLICT_SEVERITY_MAP[conflict_type],
            conflict_type=conflict_type,
            brand_id=brand_id,
            brand_process_id=brand_process_id,
            employee_id=employee_id,
            message=message,
        )

    def validate(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        assignments: list[AssignmentSpec],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocations: list[AllocationItem],
        prior_context: PriorMonthContext | None = None,
    ) -> list[ConflictItem]:
        """Run all 14 conflict/preference checks deterministically."""
        conflicts: list[ConflictItem] = []

        assignment_map: dict[tuple[int, int], AssignmentSpec] = {
            (a.employee_id, a.brand_process_id): a
            for a in assignments
            if a.is_active
        }
        emp_assignments: dict[int, list[AssignmentSpec]] = defaultdict(list)
        proc_primaries: dict[int, list[int]] = defaultdict(list)
        for a in assignments:
            if a.is_active:
                emp_assignments[a.employee_id].append(a)
                if a.assignment_role == "PRIMARY":
                    proc_primaries[a.brand_process_id].append(a.employee_id)

        allocs_by_proc_date: dict[tuple[date, int], list[AllocationItem]] = defaultdict(
            list
        )
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]] = defaultdict(
            list
        )
        for alloc in allocations:
            allocs_by_proc_date[(alloc.work_date, alloc.brand_process_id)].append(alloc)
            allocs_by_emp_date[(alloc.work_date, alloc.employee_id)].append(alloc)

        # 1. Process coverage & multi-brand cascading gaps
        gapped_procs_by_date: dict[date, set[int]] = defaultdict(set)
        for d in month_dates:
            for bp_id in sorted(processes.keys()):
                proc = processes[bp_id]
                pday = process_days.get((d, bp_id))
                if pday is None or not pday.is_operating or pday.required_min_staff <= 0:
                    continue

                assigned_emp_ids = {
                    a.employee_id for a in allocs_by_proc_date.get((d, bp_id), [])
                }
                if len(assigned_emp_ids) == 0:
                    gapped_procs_by_date[d].add(bp_id)
                    conflicts.append(
                        self._make_conflict(
                            conflict_date=d,
                            conflict_type="UNCOVERED_PROCESS",
                            brand_id=proc.brand_id,
                            brand_process_id=bp_id,
                            message=(
                                f"{proc.brand_name} ({proc.process_name}) requires "
                                f"{pday.required_min_staff} staff on {d.isoformat()} but has 0 assigned."
                            ),
                        )
                    )
                elif len(assigned_emp_ids) < pday.required_min_staff:
                    gapped_procs_by_date[d].add(bp_id)
                    conflicts.append(
                        self._make_conflict(
                            conflict_date=d,
                            conflict_type="UNDERSTAFFED",
                            brand_id=proc.brand_id,
                            brand_process_id=bp_id,
                            message=(
                                f"{proc.brand_name} ({proc.process_name}) has "
                                f"{len(assigned_emp_ids)}/{pday.required_min_staff} staff on {d.isoformat()}."
                            ),
                        )
                    )

            # Multi-brand cascading gap attribution
            for emp_id in sorted(employees.keys()):
                ed = employee_days.get((d, emp_id))
                if ed is None or ed.day_status not in (
                    "PLANNED_LEAVE",
                    "COMP_OFF",
                    "UNAVAILABLE",
                    "WEEKLY_OFF",
                ):
                    continue
                affected_brands: dict[int, str] = {}
                for asgn in emp_assignments.get(emp_id, []):
                    if asgn.brand_process_id in gapped_procs_by_date[d]:
                        proc = processes[asgn.brand_process_id]
                        affected_brands[proc.brand_id] = proc.brand_name
                if len(affected_brands) >= 2:
                    emp = employees[emp_id]
                    brand_list = ", ".join(sorted(affected_brands.values()))
                    conflicts.append(
                        self._make_conflict(
                            conflict_date=d,
                            conflict_type="MULTI_BRAND_GAP",
                            employee_id=emp_id,
                            message=(
                                f"{emp.full_name} ({ed.day_status}) creates coverage gaps "
                                f"across {len(affected_brands)} brands on {d.isoformat()}: {brand_list}."
                            ),
                        )
                    )

        # 2. Per-employee daily checks (leaves, weekly offs, eligibility, capacity, shifts, rest, preferences)
        for emp_id in sorted(employees.keys()):
            emp = employees[emp_id]
            fixed_offs_set = {w.upper() for w in emp.fixed_weekly_offs}
            preferred_offs_set = {w.upper() for w in emp.preferred_weekly_offs}
            streak = (
                prior_context.trailing_working_streaks.get(emp_id, 0)
                if prior_context is not None
                else 0
            )

            for d in month_dates:
                ed = employee_days.get((d, emp_id))
                allocs_today = allocs_by_emp_date.get((d, emp_id), [])
                weekday_code = WEEKDAY_CODES[d.weekday()]

                # Leave / Comp-Off / Unavailability conflict
                if ed is not None and ed.day_status in (
                    "PLANNED_LEAVE",
                    "COMP_OFF",
                    "UNAVAILABLE",
                ):
                    if allocs_today:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="LEAVE_CONFLICT",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} is allocated while marked {ed.day_status} on {d.isoformat()}."
                                ),
                            )
                        )

                # Fixed weekly-off protection vs rotational weekly-off conflict
                is_fixed_off_day = (
                    emp.weekly_off_type == "FIXED" and weekday_code in fixed_offs_set
                )
                if is_fixed_off_day and CalendarResolver.is_employee_active_on_date(
                    emp, d
                ):
                    if allocs_today or (
                        ed is not None and ed.day_status in ("WORKING", "IDLE_AVAILABLE")
                    ):
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="FIXED_WEEKLY_OFF_VIOLATED",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} has a FIXED weekly off on {weekday_code} ({d.isoformat()}) "
                                    f"which cannot be scheduled or overridden."
                                ),
                            )
                        )
                elif ed is not None and ed.day_status == "WEEKLY_OFF" and allocs_today:
                    conflicts.append(
                        self._make_conflict(
                            conflict_date=d,
                            conflict_type="WEEKLY_OFF_CONFLICT",
                            employee_id=emp_id,
                            message=(
                                f"{emp.full_name} is allocated on scheduled WEEKLY_OFF ({d.isoformat()})."
                            ),
                        )
                    )

                if allocs_today:
                    # Eligibility check
                    for alloc in allocs_today:
                        proc = processes.get(alloc.brand_process_id)
                        if (
                            (emp_id, alloc.brand_process_id) not in assignment_map
                            or not CalendarResolver.is_employee_active_on_date(emp, d)
                        ):
                            conflicts.append(
                                self._make_conflict(
                                    conflict_date=d,
                                    conflict_type="UNASSIGNED_ELIGIBILITY",
                                    brand_id=proc.brand_id if proc else None,
                                    brand_process_id=alloc.brand_process_id,
                                    employee_id=emp_id,
                                    message=(
                                        f"{emp.full_name} is not eligible/assigned for process ID "
                                        f"{alloc.brand_process_id} on {d.isoformat()}."
                                    ),
                                )
                            )

                    # Daily workload capacity check
                    total_workload = sum(float(a.workload_used) for a in allocs_today)
                    if total_workload > float(emp.max_daily_workload) + 1e-6:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="OVER_CAPACITY",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} workload {total_workload:.2f} exceeds daily max "
                                    f"{float(emp.max_daily_workload):.2f} on {d.isoformat()}."
                                ),
                            )
                        )

                    # Same-day shift compatibility
                    intervals_today = [
                        self.shift_engine.to_interval(
                            d, a.shift_start_time, a.shift_end_time
                        )
                        for a in allocs_today
                    ]
                    same_ok, same_reason = self.shift_engine.check_same_day_compatibility(
                        intervals_today
                    )
                    if not same_ok:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="INCOMPATIBLE_SHIFT",
                                employee_id=emp_id,
                                message=f"{emp.full_name} on {d.isoformat()}: {same_reason}.",
                            )
                        )

                    # Inter-day minimum 11h rest check against d - 1
                    prev_date = d - timedelta(days=1)
                    prev_allocs = allocs_by_emp_date.get((prev_date, emp_id), [])
                    if prev_allocs:
                        prev_intervals = [
                            self.shift_engine.to_interval(
                                prev_date, a.shift_start_time, a.shift_end_time
                            )
                            for a in prev_allocs
                        ]
                    elif (
                        d == month_dates[0]
                        and prior_context is not None
                        and emp_id in prior_context.last_day_shift_windows
                    ):
                        prev_intervals = [
                            self.shift_engine.to_interval(prev_date, s, e)
                            for s, e in prior_context.last_day_shift_windows[emp_id]
                        ]
                    else:
                        prev_intervals = []

                    if prev_intervals:
                        rest_ok, rest_hours = self.shift_engine.check_interday_rest(
                            prev_intervals, intervals_today
                        )
                        if not rest_ok:
                            conflicts.append(
                                self._make_conflict(
                                    conflict_date=d,
                                    conflict_type="INSUFFICIENT_REST",
                                    employee_id=emp_id,
                                    message=(
                                        f"{emp.full_name} has only {rest_hours:.1f}h rest before shift "
                                        f"on {d.isoformat()} (minimum 11.0h required)."
                                    ),
                                )
                            )

                    # Soft Preference checks on working allocations
                    distinct_brands = {
                        processes[a.brand_process_id].brand_id
                        for a in allocs_today
                        if a.brand_process_id in processes
                    }
                    if len(distinct_brands) > emp.preferred_max_brands_per_day:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="PREFERENCE_VIOLATED",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} assigned to {len(distinct_brands)} brands on "
                                    f"{d.isoformat()} (preferred max {emp.preferred_max_brands_per_day})."
                                ),
                            )
                        )

                    for alloc in allocs_today:
                        proc = processes.get(alloc.brand_process_id)
                        if proc is None:
                            continue
                        if (
                            proc.shift_type != "CUSTOM"
                            and proc.shift_type != emp.preferred_shift
                        ):
                            conflicts.append(
                                self._make_conflict(
                                    conflict_date=d,
                                    conflict_type="PREFERENCE_VIOLATED",
                                    brand_id=proc.brand_id,
                                    brand_process_id=proc.brand_process_id,
                                    employee_id=emp_id,
                                    message=(
                                        f"{emp.full_name} scheduled on {proc.shift_type} shift "
                                        f"(prefers {emp.preferred_shift}) on {d.isoformat()}."
                                    ),
                                )
                            )

                        if alloc.is_backup_allocation:
                            for primary_id in proc_primaries.get(
                                alloc.brand_process_id, []
                            ):
                                p_state = employee_days.get((d, primary_id))
                                if p_state and p_state.day_status == "IDLE_AVAILABLE":
                                    conflicts.append(
                                        self._make_conflict(
                                            conflict_date=d,
                                            conflict_type="PREFERENCE_VIOLATED",
                                            brand_id=proc.brand_id,
                                            brand_process_id=proc.brand_process_id,
                                            employee_id=emp_id,
                                            message=(
                                                f"Backup {emp.full_name} used for {proc.brand_name} "
                                                f"({proc.process_name}) while primary was idle-available on {d.isoformat()}."
                                            ),
                                        )
                                    )
                                    break

                # Consecutive working days tracking (streak check)
                is_working_day = bool(allocs_today) or (
                    ed is not None and ed.day_status == "WORKING"
                )
                if is_working_day:
                    streak += 1
                    if streak > self.MAX_CONSECUTIVE_WORKING_DAYS:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=d,
                                conflict_type="CONSECUTIVE_DAYS_EXCEEDED",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} has {streak} consecutive working days "
                                    f"ending {d.isoformat()} (limit {self.MAX_CONSECUTIVE_WORKING_DAYS})."
                                ),
                            )
                        )
                else:
                    streak = 0

            # 3. Exact rotational weekly-off quota & weekly preference check per ISO week
            if emp.weekly_off_type in ("ROTATIONAL_1", "ROTATIONAL_2") and emp.is_rosterable:
                for iso_key, week_dates in iso_week_groups(month_dates):
                    active_week_dates = [
                        d
                        for d in week_dates
                        if CalendarResolver.is_employee_active_on_date(emp, d)
                    ]
                    if not active_week_dates:
                        continue
                    non_leave_count = sum(
                        1
                        for d in active_week_dates
                        if (
                            employee_days.get((d, emp_id)) is None
                            or employee_days[(d, emp_id)].day_status
                            not in ("PLANNED_LEAVE", "COMP_OFF", "UNAVAILABLE")
                        )
                    )
                    expected_offs = expected_rotational_offs_for_week(
                        employee=emp,
                        iso_key=iso_key,
                        week_dates=active_week_dates,
                        non_leave_days_count=non_leave_count,
                        prior_context=prior_context,
                    )
                    actual_off_dates = [
                        d
                        for d in active_week_dates
                        if employee_days.get((d, emp_id)) is not None
                        and employee_days[(d, emp_id)].day_status == "WEEKLY_OFF"
                    ]
                    actual_offs = len(actual_off_dates)
                    report_date = active_week_dates[-1]

                    if actual_offs < expected_offs:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=report_date,
                                conflict_type="INSUFFICIENT_WEEKLY_OFFS",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} has {actual_offs}/{expected_offs} required weekly offs "
                                    f"in ISO week {iso_key[0]}-W{iso_key[1]:02d}."
                                ),
                            )
                        )
                    elif actual_offs > expected_offs:
                        conflicts.append(
                            self._make_conflict(
                                conflict_date=report_date,
                                conflict_type="EXCESS_WEEKLY_OFFS",
                                employee_id=emp_id,
                                message=(
                                    f"{emp.full_name} has {actual_offs}/{expected_offs} weekly offs "
                                    f"in ISO week {iso_key[0]}-W{iso_key[1]:02d} (exceeds exact quota)."
                                ),
                            )
                        )

                    # Preferred rotational off day soft check on full weeks
                    if (
                        len(active_week_dates) == 7
                        and preferred_offs_set
                        and actual_offs > 0
                    ):
                        actual_weekdays = {
                            WEEKDAY_CODES[d.weekday()] for d in actual_off_dates
                        }
                        if not (actual_weekdays & preferred_offs_set):
                            pref_dates_unblocked = [
                                d
                                for d in active_week_dates
                                if WEEKDAY_CODES[d.weekday()] in preferred_offs_set
                                and (
                                    employee_days.get((d, emp_id)) is None
                                    or employee_days[(d, emp_id)].day_status
                                    not in ("PLANNED_LEAVE", "COMP_OFF", "UNAVAILABLE")
                                )
                            ]
                            if pref_dates_unblocked:
                                conflicts.append(
                                    self._make_conflict(
                                        conflict_date=report_date,
                                        conflict_type="PREFERENCE_VIOLATED",
                                        employee_id=emp_id,
                                        message=(
                                            f"{emp.full_name} did not receive preferred weekly off "
                                            f"{sorted(preferred_offs_set)} in ISO week {iso_key[0]}-W{iso_key[1]:02d}."
                                        ),
                                    )
                                )

        return conflicts
