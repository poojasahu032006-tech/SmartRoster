
"""Constraint-safe resolution suggestion engine with dry-run validation."""

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date, timedelta

from app.scheduling.calendar_resolver import CalendarResolver, iso_week_groups
from app.scheduling.conflict_validator import ConflictValidator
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


class ResolutionAdvisor:
    """Suggests only eligible replacements verified via full dry-run validation."""

    def __init__(self) -> None:
        self.shift_engine = ShiftEngine()
        self.validator = ConflictValidator()

    def _passes_candidate_gates(
        self,
        emp: EmployeeSpec,
        proc: ProcessSpec,
        asgn: AssignmentSpec,
        target_date: date,
        first_month_date: date,
        emp_day: EmployeeDayState | None,
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]],
        prior_context: PriorMonthContext | None,
    ) -> tuple[bool, str]:
        """Verify mandatory eligibility, capacity, shift, and rest gates."""

        if not emp.is_active or not emp.is_rosterable:
            return False, "employee_not_rosterable"

        if not proc.is_active or not asgn.is_active:
            return False, "inactive_assignment_or_process"

        if asgn.employee_id != emp.employee_id:
            return False, "assignment_employee_mismatch"

        if asgn.brand_process_id != proc.brand_process_id:
            return False, "assignment_process_mismatch"

        if not CalendarResolver.is_employee_active_on_date(emp, target_date):
            return False, "inactive"

        if emp_day is None:
            return False, "no_day_state"

        if emp_day.day_status in (
            "PLANNED_LEAVE",
            "COMP_OFF",
            "UNAVAILABLE",
            "HOLIDAY_OFF",
        ):
            return False, "unavailable"

        if emp_day.day_status == "WEEKLY_OFF":
            if (
                emp.weekly_off_type == "FIXED"
                or emp_day.off_source == "FIXED"
            ):
                return False, "fixed_weekly_off"

            if emp_day.off_source != "ROTATIONAL":
                return False, "non_rotational_weekly_off"

        allocs_today = allocs_by_emp_date.get(
            (target_date, emp.employee_id), []
        )

        if any(
            a.brand_process_id == proc.brand_process_id
            for a in allocs_today
        ):
            return False, "already_allocated"

        used_workload = sum(
            float(a.workload_used) for a in allocs_today
        )

        if (
            used_workload + float(asgn.workload_weight)
            > float(emp.max_daily_workload) + 1e-6
        ):
            return False, "over_capacity"

        prev_date = target_date - timedelta(days=1)
        next_date = target_date + timedelta(days=1)

        prev_windows = [
            (a.shift_start_time, a.shift_end_time)
            for a in allocs_by_emp_date.get(
                (prev_date, emp.employee_id), []
            )
        ]

        # Previous-month context is valid only on the first day
        # of the generated month.
        if (
            not prev_windows
            and target_date == first_month_date
            and prior_context is not None
        ):
            prev_windows = list(
                prior_context.last_day_shift_windows.get(
                    emp.employee_id, []
                )
            )

        next_windows = [
            (a.shift_start_time, a.shift_end_time)
            for a in allocs_by_emp_date.get(
                (next_date, emp.employee_id), []
            )
        ]

        same_windows = [
            (a.shift_start_time, a.shift_end_time)
            for a in allocs_today
        ]

        shift_ok, _ = self.shift_engine.check_compatibility(
            work_date=target_date,
            candidate_window=(
                proc.shift_start_time,
                proc.shift_end_time,
            ),
            same_day_windows=same_windows,
            prev_day_windows=prev_windows or None,
            next_day_windows=next_windows or None,
        )

        if not shift_ok:
            return False, "shift_or_rest_conflict"

        if emp_day.day_status == "WEEKLY_OFF":
            return True, "ROTATIONAL_SWAP"

        return True, "DIRECT"

    def _dry_run_new_hard_conflicts(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        assignments: list[AssignmentSpec],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocations: list[AllocationItem],
        baseline_conflicts: list[ConflictItem],
        candidate_emp_id: int,
        target_proc: ProcessSpec,
        target_asgn: AssignmentSpec,
        target_date: date,
        swap_off_to_date: date | None,
        prior_context: PriorMonthContext | None,
    ) -> tuple[bool, int]:
        """
        Simulate a proposed resolution and reject any newly introduced
        mandatory conflict anywhere in the generated month.
        """

        baseline_hard = [
            c for c in baseline_conflicts
            if c.severity == "MANDATORY"
        ]

        baseline_soft_count = sum(
            1 for c in baseline_conflicts
            if c.severity == "PREFERENCE"
        )

        baseline_hard_count = len(baseline_hard)

        sim_emp_days = deepcopy(employee_days)
        sim_allocs = list(allocations)

        target_state = sim_emp_days.get(
            (target_date, candidate_emp_id)
        )

        if target_state is None:
            return False, 0

        if swap_off_to_date is not None:
            swap_state = sim_emp_days.get(
                (swap_off_to_date, candidate_emp_id)
            )

            if (
                swap_state is None
                or swap_state.day_status != "IDLE_AVAILABLE"
            ):
                return False, 0

            # Never move an off onto a date that already has allocations.
            if any(
                a.work_date == swap_off_to_date
                and a.employee_id == candidate_emp_id
                for a in sim_allocs
            ):
                return False, 0

            old_off = target_state
            new_off = swap_state

            sim_emp_days[
                (target_date, candidate_emp_id)
            ] = EmployeeDayState(
                work_date=target_date,
                employee_id=candidate_emp_id,
                day_status="WORKING",
                off_source="NONE",
                is_manual_override=True,
                notes=old_off.notes,
            )

            sim_emp_days[
                (swap_off_to_date, candidate_emp_id)
            ] = EmployeeDayState(
                work_date=swap_off_to_date,
                employee_id=candidate_emp_id,
                day_status="WEEKLY_OFF",
                off_source="ROTATIONAL",
                is_manual_override=True,
                notes=new_off.notes,
            )

        else:
            sim_emp_days[
                (target_date, candidate_emp_id)
            ] = EmployeeDayState(
                work_date=target_date,
                employee_id=candidate_emp_id,
                day_status="WORKING",
                off_source="NONE",
                is_manual_override=target_state.is_manual_override,
                notes=target_state.notes,
            )

        sim_allocs.append(
            AllocationItem(
                work_date=target_date,
                brand_process_id=target_proc.brand_process_id,
                employee_id=candidate_emp_id,
                workload_used=float(target_asgn.workload_weight),
                shift_start_time=target_proc.shift_start_time,
                shift_end_time=target_proc.shift_end_time,
                allocation_source="RESOLUTION",
                is_backup_allocation=(
                    target_asgn.assignment_role == "SECONDARY"
                ),
            )
        )

        # Validate the complete generated month, not just the
        # target date and the date receiving the moved weekly off.
        sim_conflicts = self.validator.validate(
            month_dates=month_dates,
            processes=processes,
            employees=employees,
            assignments=assignments,
            process_days=process_days,
            employee_days=sim_emp_days,
            allocations=sim_allocs,
            prior_context=prior_context,
        )

        sim_hard = [
            c for c in sim_conflicts
            if c.severity == "MANDATORY"
        ]

        sim_soft = [
            c for c in sim_conflicts
            if c.severity == "PREFERENCE"
        ]

        # Compare conflict identities across the entire month.
        # This catches new conflicts affecting other employees
        # or dates, even when the overall count decreases.
        def conflict_key(c: ConflictItem) -> tuple:
            return (
                c.conflict_date,
                c.conflict_type,
                c.brand_process_id,
                c.employee_id,
            )

        baseline_signatures = Counter(
            conflict_key(c) for c in baseline_hard
        )

        simulated_signatures = Counter(
            conflict_key(c) for c in sim_hard
        )

        new_mandatory_conflicts = (
            simulated_signatures - baseline_signatures
        )

        if new_mandatory_conflicts:
            return False, 0

        # A suggestion must actually reduce the mandatory conflict count.
        if len(sim_hard) >= baseline_hard_count:
            return False, 0

        # Additional explicit candidate-date safety check.
        affected_dates = {target_date}

        if swap_off_to_date is not None:
            affected_dates.add(swap_off_to_date)

        candidate_hard = [
            c for c in sim_hard
            if c.employee_id == candidate_emp_id
            and c.conflict_date in affected_dates
        ]

        if candidate_hard:
            return False, 0

        new_soft_delta = max(
            0,
            len(sim_soft) - baseline_soft_count,
        )

        return True, new_soft_delta

    def suggest_for_conflict(
        self,
        conflict: ConflictItem,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        assignments: list[AssignmentSpec],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocations: list[AllocationItem],
        baseline_conflicts: list[ConflictItem],
        prior_context: PriorMonthContext | None = None,
        max_suggestions: int = 3,
    ) -> list[dict]:
        """Generate ranked, dry-run-validated suggestions for a coverage gap."""

        if conflict.conflict_type not in (
            "UNCOVERED_PROCESS",
            "UNDERSTAFFED",
        ):
            return []

        if (
            conflict.brand_process_id is None
            or conflict.brand_process_id not in processes
        ):
            return []

        if not month_dates:
            return []

        target_date = conflict.conflict_date
        first_month_date = month_dates[0]

        proc = processes[conflict.brand_process_id]

        allocs_by_emp_date: dict[
            tuple[date, int], list[AllocationItem]
        ] = defaultdict(list)

        for alloc in allocations:
            allocs_by_emp_date[
                (alloc.work_date, alloc.employee_id)
            ].append(alloc)

        # Map ISO week dates for rotational swap lookup.
        target_iso = (
            target_date.isocalendar()[0],
            target_date.isocalendar()[1],
        )

        week_dates_map = dict(iso_week_groups(month_dates))

        same_week_dates = week_dates_map.get(
            target_iso, [target_date]
        )

        eligible_assignments = sorted(
            [
                a for a in assignments
                if a.is_active
                and a.brand_process_id == proc.brand_process_id
            ],
            key=lambda a: (a.priority_rank, a.employee_id),
        )

        candidates: list[tuple[tuple, dict]] = []

        for asgn in eligible_assignments:
            emp = employees.get(asgn.employee_id)

            if emp is None:
                continue

            emp_day = employee_days.get(
                (target_date, emp.employee_id)
            )

            ok, mode = self._passes_candidate_gates(
                emp=emp,
                proc=proc,
                asgn=asgn,
                target_date=target_date,
                first_month_date=first_month_date,
                emp_day=emp_day,
                allocs_by_emp_date=allocs_by_emp_date,
                prior_context=prior_context,
            )

            if not ok:
                continue

            if mode == "DIRECT":
                valid, soft_delta = self._dry_run_new_hard_conflicts(
                    month_dates=month_dates,
                    processes=processes,
                    employees=employees,
                    assignments=assignments,
                    process_days=process_days,
                    employee_days=employee_days,
                    allocations=allocations,
                    baseline_conflicts=baseline_conflicts,
                    candidate_emp_id=emp.employee_id,
                    target_proc=proc,
                    target_asgn=asgn,
                    target_date=target_date,
                    swap_off_to_date=None,
                    prior_context=prior_context,
                )

                if valid:
                    action = (
                        "ASSIGN_BACKUP"
                        if asgn.assignment_role == "SECONDARY"
                        else "ASSIGN_AVAILABLE"
                    )

                    sort_key = (
                        0,
                        0 if asgn.assignment_role != "SECONDARY" else 1,
                        asgn.priority_rank,
                        soft_delta,
                        emp.employee_id,
                    )

                    candidates.append(
                        (
                            sort_key,
                            {
                                "action": action,
                                "employee_id": emp.employee_id,
                                "employee_code": emp.employee_code,
                                "full_name": emp.full_name,
                                "assignment_role": asgn.assignment_role,
                                "workload_weight": float(
                                    asgn.workload_weight
                                ),
                                "swap_off_to_date": None,
                                "new_soft_warnings": soft_delta,
                                "summary": (
                                    f"Assign {emp.full_name} "
                                    f"({emp.employee_code}, "
                                    f"{asgn.assignment_role}) "
                                    f"to {proc.brand_name} "
                                    f"({proc.process_name}) "
                                    f"on {target_date.isoformat()}."
                                ),
                            },
                        )
                    )

            elif mode == "ROTATIONAL_SWAP":
                for swap_date in same_week_dates:
                    if swap_date == target_date:
                        continue

                    swap_day = employee_days.get(
                        (swap_date, emp.employee_id)
                    )

                    if (
                        swap_day is None
                        or swap_day.day_status != "IDLE_AVAILABLE"
                    ):
                        continue

                    valid, soft_delta = self._dry_run_new_hard_conflicts(
                        month_dates=month_dates,
                        processes=processes,
                        employees=employees,
                        assignments=assignments,
                        process_days=process_days,
                        employee_days=employee_days,
                        allocations=allocations,
                        baseline_conflicts=baseline_conflicts,
                        candidate_emp_id=emp.employee_id,
                        target_proc=proc,
                        target_asgn=asgn,
                        target_date=target_date,
                        swap_off_to_date=swap_date,
                        prior_context=prior_context,
                    )

                    if valid:
                        sort_key = (
                            1,
                            0 if asgn.assignment_role != "SECONDARY" else 1,
                            asgn.priority_rank,
                            soft_delta,
                            emp.employee_id,
                        )

                        candidates.append(
                            (
                                sort_key,
                                {
                                    "action": "SWAP_ROTATIONAL_OFF",
                                    "employee_id": emp.employee_id,
                                    "employee_code": emp.employee_code,
                                    "full_name": emp.full_name,
                                    "assignment_role": asgn.assignment_role,
                                    "workload_weight": float(
                                        asgn.workload_weight
                                    ),
                                    "swap_off_to_date": swap_date.isoformat(),
                                    "new_soft_warnings": soft_delta,
                                    "summary": (
                                        f"Swap {emp.full_name}'s "
                                        f"rotational off from "
                                        f"{target_date.isoformat()} "
                                        f"to {swap_date.isoformat()} "
                                        f"and assign to "
                                        f"{proc.brand_name} "
                                        f"({proc.process_name})."
                                    ),
                                },
                            )
                        )

                        # Pick the earliest valid swap day per candidate.
                        break

        candidates.sort(key=lambda item: item[0])

        return [
            item[1]
            for item in candidates[:max_suggestions]
        ]
