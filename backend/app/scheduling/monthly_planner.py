"""Deterministic monthly roster planner with slack-aware offs and swap-repair."""

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import combinations

from app.scheduling.calendar_resolver import (
    WEEKDAY_CODES,
    CalendarResolver,
    expected_rotational_offs_for_week,
    get_month_dates,
    iso_week_groups,
)
from app.scheduling.conflict_validator import ConflictValidator
from app.scheduling.resolution_advisor import ResolutionAdvisor
from app.scheduling.shift_engine import ShiftEngine
from app.scheduling.types import (
    AllocationItem,
    AssignmentSpec,
    ConflictItem,
    EmployeeDayState,
    EmployeeSpec,
    HolidaySpec,
    PriorMonthContext,
    ProcessDayStatus,
    ProcessSpec,
    TimeOffSpec,
)


@dataclass
class PlannerResult:
    """Complete deterministic output from MonthlyPlanner.generate()."""

    month_dates: list[date]
    process_days: dict[tuple[date, int], ProcessDayStatus]
    employee_days: dict[tuple[date, int], EmployeeDayState]
    allocations: list[AllocationItem]
    conflicts: list[ConflictItem]
    hard_conflict_count: int
    soft_warning_count: int
    status: str


class MonthlyPlanner:
    """Generates monthly rosters deterministically using scarcity-first + swap-repair."""

    def __init__(self) -> None:
        self.calendar_resolver = CalendarResolver()
        self.shift_engine = ShiftEngine()
        self.validator = ConflictValidator()
        self.advisor = ResolutionAdvisor()

    def _is_candidate_viable_for_process(
        self,
        emp: EmployeeSpec,
        proc: ProcessSpec,
        asgn: AssignmentSpec,
        work_date: date,
        emp_day: EmployeeDayState | None,
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]],
        prior_context: PriorMonthContext | None,
        first_month_date: date,
    ) -> bool:
        """Check all 6 mandatory eligibility, availability, capacity, shift, and rest gates."""
        if not asgn.is_active or not proc.is_active:
            return False
        if not CalendarResolver.is_employee_active_on_date(emp, work_date):
            return False
        if emp_day is None or emp_day.day_status not in ("IDLE_AVAILABLE", "WORKING"):
            return False

        allocs_today = allocs_by_emp_date.get((work_date, emp.employee_id), [])
        if any(a.brand_process_id == proc.brand_process_id for a in allocs_today):
            return False

        used_workload = sum(float(a.workload_used) for a in allocs_today)
        if used_workload + float(asgn.workload_weight) > float(emp.max_daily_workload) + 1e-6:
            return False

        prev_date = work_date - timedelta(days=1)
        next_date = work_date + timedelta(days=1)
        prev_windows = [
            (a.shift_start_time, a.shift_end_time)
            for a in allocs_by_emp_date.get((prev_date, emp.employee_id), [])
        ]
        if (
            not prev_windows
            and work_date == first_month_date
            and prior_context is not None
        ):
            prev_windows = list(
                prior_context.last_day_shift_windows.get(emp.employee_id, [])
            )
        next_windows = [
            (a.shift_start_time, a.shift_end_time)
            for a in allocs_by_emp_date.get((next_date, emp.employee_id), [])
        ]
        same_windows = [(a.shift_start_time, a.shift_end_time) for a in allocs_today]

        shift_ok, _ = self.shift_engine.check_compatibility(
            work_date=work_date,
            candidate_window=(proc.shift_start_time, proc.shift_end_time),
            same_day_windows=same_windows,
            prev_day_windows=prev_windows or None,
            next_day_windows=next_windows or None,
        )
        return shift_ok

    def compute_daily_effective_slack(
        self,
        work_date: date,
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        emp_proc_asgn: dict[int, list[AssignmentSpec]],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]],
        allocs_by_proc_date: dict[tuple[date, int], list[AllocationItem]],
        prior_context: PriorMonthContext | None,
        first_month_date: date,
    ) -> dict[int, float]:
        """
        Compute contention-adjusted supply slack per open process on work_date.

        Prevents double-counting a shared employee or floater across simultaneous
        competing demands by pre-reserving zero-slack bottlenecks and dividing
        remaining capacity across compatible demand groups |G(e, d)|.
        """
        asgn_by_proc: dict[int, list[AssignmentSpec]] = defaultdict(list)
        for emp_id, asgns in emp_proc_asgn.items():
            for a in asgns:
                if a.is_active:
                    asgn_by_proc[a.brand_process_id].append(a)

        remaining_demand: dict[int, int] = {}
        viable_by_proc: dict[int, list[AssignmentSpec]] = {}

        for bp_id in sorted(processes.keys()):
            proc = processes[bp_id]
            pday = process_days.get((work_date, bp_id))
            if pday is None or not pday.is_operating or pday.required_min_staff <= 0:
                continue
            already = len(
                {a.employee_id for a in allocs_by_proc_date.get((work_date, bp_id), [])}
            )
            needed = max(0, pday.required_min_staff - already)
            if needed == 0:
                remaining_demand[bp_id] = 0
                viable_by_proc[bp_id] = []
                continue
            remaining_demand[bp_id] = needed
            viable_list: list[AssignmentSpec] = []
            for a in asgn_by_proc.get(bp_id, []):
                emp = employees.get(a.employee_id)
                if emp is None:
                    continue
                if self._is_candidate_viable_for_process(
                    emp=emp,
                    proc=proc,
                    asgn=a,
                    work_date=work_date,
                    emp_day=employee_days.get((work_date, emp.employee_id)),
                    allocs_by_emp_date=allocs_by_emp_date,
                    prior_context=prior_context,
                    first_month_date=first_month_date,
                ):
                    viable_list.append(a)
            viable_by_proc[bp_id] = viable_list

        # Pre-reserve only uncontested PRIMARY/SHARED bottlenecks (avoid arbitrarily locking shared floaters)
        prim_open_count_by_emp: dict[int, int] = defaultdict(int)
        for bp_id, viable_list in viable_by_proc.items():
            if remaining_demand.get(bp_id, 0) <= 0:
                continue
            for a in viable_list:
                if a.assignment_role in ("PRIMARY", "SHARED"):
                    prim_open_count_by_emp[a.employee_id] += 1

        reserved_cap_used: dict[int, float] = defaultdict(float)
        reserved_windows: dict[int, list[tuple]] = defaultdict(list)
        reserved_procs_for_emp: dict[int, set[int]] = defaultdict(set)

        for bp_id in sorted(remaining_demand.keys()):
            needed = remaining_demand[bp_id]
            if needed <= 0:
                continue
            proc = processes[bp_id]
            prim_viable = [
                a
                for a in viable_by_proc[bp_id]
                if a.assignment_role in ("PRIMARY", "SHARED")
            ]
            if not (0 < len(prim_viable) <= needed):
                continue
            for a in prim_viable:
                if prim_open_count_by_emp[a.employee_id] > 1:
                    continue
                emp = employees[a.employee_id]
                curr_allocs = allocs_by_emp_date.get((work_date, emp.employee_id), [])
                base_used = sum(float(x.workload_used) for x in curr_allocs)
                if (
                    base_used + reserved_cap_used[emp.employee_id] + float(a.workload_weight)
                    > float(emp.max_daily_workload) + 1e-6
                ):
                    continue
                same_wins = [(x.shift_start_time, x.shift_end_time) for x in curr_allocs] + list(
                    reserved_windows[emp.employee_id]
                )
                ok, _ = self.shift_engine.check_compatibility(
                    work_date=work_date,
                    candidate_window=(proc.shift_start_time, proc.shift_end_time),
                    same_day_windows=same_wins,
                )
                if ok:
                    reserved_cap_used[emp.employee_id] += float(a.workload_weight)
                    reserved_windows[emp.employee_id].append(
                        (proc.shift_start_time, proc.shift_end_time)
                    )
                    reserved_procs_for_emp[emp.employee_id].add(bp_id)

        # Group remaining open eligible demands per employee to compute fractional contributions
        emp_eligible_open_procs: dict[int, list[tuple[int, AssignmentSpec]]] = defaultdict(
            list
        )
        for bp_id, viable_list in viable_by_proc.items():
            if remaining_demand.get(bp_id, 0) <= 0:
                continue
            proc = processes[bp_id]
            for a in viable_list:
                emp = employees[a.employee_id]
                if bp_id in reserved_procs_for_emp[emp.employee_id]:
                    emp_eligible_open_procs[emp.employee_id].append((bp_id, a))
                    continue
                curr_allocs = allocs_by_emp_date.get((work_date, emp.employee_id), [])
                base_used = sum(float(x.workload_used) for x in curr_allocs)
                rem_cap = float(emp.max_daily_workload) - (
                    base_used + reserved_cap_used[emp.employee_id]
                )
                if rem_cap + 1e-6 < float(a.workload_weight):
                    continue
                same_wins = [(x.shift_start_time, x.shift_end_time) for x in curr_allocs] + list(
                    reserved_windows[emp.employee_id]
                )
                ok, _ = self.shift_engine.check_compatibility(
                    work_date=work_date,
                    candidate_window=(proc.shift_start_time, proc.shift_end_time),
                    same_day_windows=same_wins,
                )
                if ok:
                    emp_eligible_open_procs[emp.employee_id].append((bp_id, a))

        # Partition each employee's unreserved open demands into compatible shift/capacity groups
        supply_by_proc: dict[int, float] = defaultdict(float)
        for emp_id, items in emp_eligible_open_procs.items():
            emp = employees[emp_id]
            curr_allocs = allocs_by_emp_date.get((work_date, emp_id), [])
            base_used = sum(float(x.workload_used) for x in curr_allocs)

            # Reserved procs contribute 1.0 directly
            unreserved: list[tuple[int, AssignmentSpec]] = []
            for bp_id, a in items:
                if bp_id in reserved_procs_for_emp[emp_id]:
                    supply_by_proc[bp_id] += 1.0
                else:
                    unreserved.append((bp_id, a))

            if not unreserved:
                continue

            rem_cap = max(
                0.0,
                float(emp.max_daily_workload)
                - (base_used + reserved_cap_used[emp_id]),
            )

            # Pack into greedy compatible groups (identical shift window + fits inside rem_cap)
            groups: list[tuple[tuple, float, list[tuple[int, AssignmentSpec]]]] = []
            for bp_id, a in unreserved:
                proc = processes[bp_id]
                win = (proc.shift_start_time, proc.shift_end_time)
                w = float(a.workload_weight)
                placed = False
                for idx, (g_win, g_load, g_items) in enumerate(groups):
                    if g_win == win and g_load + w <= rem_cap + 1e-6:
                        g_items.append((bp_id, a))
                        groups[idx] = (g_win, g_load + w, g_items)
                        placed = True
                        break
                if not placed:
                    groups.append((win, w, [(bp_id, a)]))

            num_groups = max(1, len(groups))
            for _g_win, _g_load, g_items in groups:
                for bp_id, a in g_items:
                    contrib = min(1.0, rem_cap / float(a.workload_weight)) / num_groups
                    supply_by_proc[bp_id] += contrib

        slack: dict[int, float] = {}
        for bp_id, needed in remaining_demand.items():
            slack[bp_id] = supply_by_proc.get(bp_id, 0.0) - float(needed)
        return slack

    def _plan_rotational_weekly_offs(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        emp_proc_asgn: dict[int, list[AssignmentSpec]],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        prior_context: PriorMonthContext | None,
    ) -> None:
        """Assign exact rotational weekly-off quotas globally across ISO weeks."""
        first_month_date = month_dates[0]
        rotational_emps = sorted(
            [
                e
                for e in employees.values()
                if e.weekly_off_type in ("ROTATIONAL_1", "ROTATIONAL_2")
                and e.is_active
                and e.is_rosterable
            ],
            key=lambda e: e.employee_id,
        )
        weekend_offs_taken: dict[int, int] = defaultdict(int)

        for iso_key, week_dates in iso_week_groups(month_dates):
            for emp in rotational_emps:
                active_week_dates = [
                    d
                    for d in week_dates
                    if CalendarResolver.is_employee_active_on_date(emp, d)
                ]
                if not active_week_dates:
                    continue

                non_leave_dates = [
                    d
                    for d in active_week_dates
                    if employee_days[(d, emp.employee_id)].day_status
                    not in ("PLANNED_LEAVE", "COMP_OFF", "UNAVAILABLE")
                ]
                expected_offs = expected_rotational_offs_for_week(
                    employee=emp,
                    iso_key=iso_key,
                    week_dates=active_week_dates,
                    non_leave_days_count=len(non_leave_dates),
                    prior_context=prior_context,
                )
                if expected_offs <= 0:
                    continue

                # Prefer placing weekly offs on non-holiday operating days so holiday-off days remain separate
                non_holiday_candidates = [
                    d
                    for d in non_leave_dates
                    if employee_days[(d, emp.employee_id)].day_status != "HOLIDAY_OFF"
                ]
                candidate_pool = (
                    non_holiday_candidates
                    if len(non_holiday_candidates) >= expected_offs
                    else non_leave_dates
                )
                if not candidate_pool:
                    continue

                pref_set = {w.upper() for w in emp.preferred_weekly_offs}
                avg_weekend_offs = (
                    sum(weekend_offs_taken.values()) / max(1, len(rotational_emps))
                )

                # Trailing consecutive working streak entering this ISO week
                entering_streak = (
                    prior_context.trailing_working_streaks.get(emp.employee_id, 0)
                    if (prior_context is not None and active_week_dates[0] == month_dates[0])
                    else 0
                )
                if active_week_dates[0] > month_dates[0]:
                    cursor = active_week_dates[0] - timedelta(days=1)
                    while cursor >= month_dates[0]:
                        st = employee_days[(cursor, emp.employee_id)].day_status
                        if st in ("IDLE_AVAILABLE", "WORKING"):
                            entering_streak += 1
                            cursor -= timedelta(days=1)
                        else:
                            break

                best_combo: tuple[date, ...] | None = None
                best_score: tuple[float, tuple[date, ...]] | None = None

                # Compute baseline daily slack for days in candidate_pool once
                assigned_bp_ids = {
                    a.brand_process_id
                    for a in emp_proc_asgn.get(emp.employee_id, [])
                    if a.is_active
                }
                base_slack_by_day: dict[date, dict[int, float]] = {}
                for cand_d in candidate_pool:
                    base_slack_by_day[cand_d] = self.compute_daily_effective_slack(
                        work_date=cand_d,
                        processes=processes,
                        employees=employees,
                        emp_proc_asgn=emp_proc_asgn,
                        process_days=process_days,
                        employee_days=employee_days,
                        allocs_by_emp_date={},
                        allocs_by_proc_date={},
                        prior_context=prior_context,
                        first_month_date=first_month_date,
                    )

                for combo in combinations(candidate_pool, expected_offs):
                    combo_set = set(combo)
                    score = 0.0

                    # 1. Slack impact penalty if taking off creates a process deficit
                    for off_d in combo:
                        orig_state = employee_days[(off_d, emp.employee_id)]
                        employee_days[(off_d, emp.employee_id)] = EmployeeDayState(
                            work_date=off_d,
                            employee_id=emp.employee_id,
                            day_status="WEEKLY_OFF",
                            off_source="ROTATIONAL",
                        )
                        new_slack = self.compute_daily_effective_slack(
                            work_date=off_d,
                            processes=processes,
                            employees=employees,
                            emp_proc_asgn=emp_proc_asgn,
                            process_days=process_days,
                            employee_days=employee_days,
                            allocs_by_emp_date={},
                            allocs_by_proc_date={},
                            prior_context=prior_context,
                            first_month_date=first_month_date,
                        )
                        employee_days[(off_d, emp.employee_id)] = orig_state

                        for bp_id in assigned_bp_ids:
                            after_s = new_slack.get(bp_id, 0.0)
                            before_s = base_slack_by_day[off_d].get(bp_id, 0.0)
                            if after_s < -1e-6:
                                deficit = abs(min(0.0, after_s) - min(0.0, before_s))
                                if deficit > 1e-6:
                                    score -= 1000.0 * deficit

                    # 2. Streak continuity penalty (>6 consecutive non-off days)
                    streak = entering_streak
                    max_streak = entering_streak
                    for d in active_week_dates:
                        if d in combo_set or employee_days[(d, emp.employee_id)].day_status in (
                            "PLANNED_LEAVE",
                            "COMP_OFF",
                            "UNAVAILABLE",
                            "HOLIDAY_OFF",
                        ):
                            streak = 0
                        else:
                            streak += 1
                            max_streak = max(max_streak, streak)
                    if max_streak > 6:
                        score -= 500.0 * (max_streak - 6)

                    # 3. Weekend off fairness + soft preferences
                    for off_d in combo:
                        wcode = WEEKDAY_CODES[off_d.weekday()]
                        if off_d.weekday() >= 5:
                            if weekend_offs_taken[emp.employee_id] <= avg_weekend_offs:
                                score += 20.0
                            else:
                                score -= 10.0
                        if wcode in pref_set:
                            score += 15.0

                    # Deterministic tie-breaker: prefer later/earlier evenly, sort by score desc
                    rank_key = (score, tuple(-d.toordinal() for d in combo))
                    if best_score is None or rank_key > best_score:
                        best_score = rank_key
                        best_combo = combo

                if best_combo:
                    for off_d in best_combo:
                        employee_days[(off_d, emp.employee_id)] = EmployeeDayState(
                            work_date=off_d,
                            employee_id=emp.employee_id,
                            day_status="WEEKLY_OFF",
                            off_source="ROTATIONAL",
                        )
                        if off_d.weekday() >= 5:
                            weekend_offs_taken[emp.employee_id] += 1

    def _allocate_daily_scarcity_first(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        emp_proc_asgn: dict[int, list[AssignmentSpec]],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocations: list[AllocationItem],
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]],
        allocs_by_proc_date: dict[tuple[date, int], list[AllocationItem]],
        prior_context: PriorMonthContext | None,
    ) -> None:
        """Allocate processes scarcity-first with Primary priority and lookahead."""
        first_month_date = month_dates[0]
        asgn_by_proc: dict[int, list[AssignmentSpec]] = defaultdict(list)
        for asgns in emp_proc_asgn.values():
            for a in asgns:
                if a.is_active:
                    asgn_by_proc[a.brand_process_id].append(a)

        mtd_shifts: dict[int, int] = defaultdict(int)
        mtd_weekend_shifts: dict[int, int] = defaultdict(int)

        for d in month_dates:
            daily_slack = self.compute_daily_effective_slack(
                work_date=d,
                processes=processes,
                employees=employees,
                emp_proc_asgn=emp_proc_asgn,
                process_days=process_days,
                employee_days=employee_days,
                allocs_by_emp_date=allocs_by_emp_date,
                allocs_by_proc_date=allocs_by_proc_date,
                prior_context=prior_context,
                first_month_date=first_month_date,
            )

            # Sort open processes: tightest slack first, then single-resource primaries
            open_bp_ids = [
                bp_id
                for bp_id, pday in (
                    (pid, process_days.get((d, pid))) for pid in processes
                )
                if pday is not None and pday.is_operating and pday.required_min_staff > 0
            ]
            open_bp_ids.sort(
                key=lambda bp_id: (
                    round(daily_slack.get(bp_id, 0.0), 4),
                    0 if processes[bp_id].resource_model == "SINGLE_RESOURCE" else 1,
                    bp_id,
                )
            )

            # Identify bottleneck primary needs for lookahead preservation
            tight_primary_needs: dict[int, set[int]] = defaultdict(set)
            for bp_id in open_bp_ids:
                if daily_slack.get(bp_id, 1.0) <= 0.05:
                    for a in asgn_by_proc.get(bp_id, []):
                        if a.assignment_role in ("PRIMARY", "SHARED"):
                            tight_primary_needs[a.employee_id].add(bp_id)

            for bp_id in open_bp_ids:
                proc = processes[bp_id]
                pday = process_days[(d, bp_id)]

                while True:
                    assigned_ids = {
                        a.employee_id for a in allocs_by_proc_date.get((d, bp_id), [])
                    }
                    if len(assigned_ids) >= pday.required_min_staff:
                        break

                    # Phase 3A: PRIMARY / SHARED first; Phase 3B: SECONDARY contingency only if needed
                    primary_candidates: list[tuple[tuple, AssignmentSpec]] = []
                    backup_candidates: list[tuple[tuple, AssignmentSpec]] = []

                    for a in asgn_by_proc.get(bp_id, []):
                        emp = employees.get(a.employee_id)
                        if emp is None:
                            continue
                        if not self._is_candidate_viable_for_process(
                            emp=emp,
                            proc=proc,
                            asgn=a,
                            work_date=d,
                            emp_day=employee_days.get((d, emp.employee_id)),
                            allocs_by_emp_date=allocs_by_emp_date,
                            prior_context=prior_context,
                            first_month_date=first_month_date,
                        ):
                            continue

                        score = 0.0
                        score -= 10.0 * a.priority_rank
                        if (
                            proc.shift_type == emp.preferred_shift
                            or proc.shift_type == "CUSTOM"
                        ):
                            score += 30.0

                        curr_allocs = allocs_by_emp_date.get((d, emp.employee_id), [])
                        brands_after = {
                            processes[x.brand_process_id].brand_id for x in curr_allocs
                        } | {proc.brand_id}
                        if len(brands_after) <= emp.preferred_max_brands_per_day:
                            score += 20.0

                        # Lookahead preservation: avoid blocking an unallocated tight bottleneck for this employee
                        other_tight = {
                            t_bp
                            for t_bp in tight_primary_needs.get(emp.employee_id, set())
                            if t_bp != bp_id
                            and not any(
                                x.brand_process_id == t_bp
                                for x in allocs_by_proc_date.get((d, t_bp), [])
                                if x.employee_id == emp.employee_id
                            )
                        }
                        if other_tight:
                            # Check if allocating bp_id would block emp from covering any other_tight proc
                            for t_bp in other_tight:
                                t_proc = processes[t_bp]
                                t_asgn = next(
                                    (
                                        x
                                        for x in asgn_by_proc[t_bp]
                                        if x.employee_id == emp.employee_id
                                    ),
                                    None,
                                )
                                if t_asgn is None:
                                    continue
                                used_after = sum(
                                    float(x.workload_used) for x in curr_allocs
                                ) + float(a.workload_weight)
                                rem_ok = (
                                    used_after + float(t_asgn.workload_weight)
                                    <= float(emp.max_daily_workload) + 1e-6
                                )
                                shift_ok, _ = self.shift_engine.check_compatibility(
                                    work_date=d,
                                    candidate_window=(
                                        t_proc.shift_start_time,
                                        t_proc.shift_end_time,
                                    ),
                                    same_day_windows=[
                                        (x.shift_start_time, x.shift_end_time)
                                        for x in curr_allocs
                                    ]
                                    + [(proc.shift_start_time, proc.shift_end_time)],
                                )
                                if not (rem_ok and shift_ok):
                                    score -= 50.0
                                    break

                        # Fairness across month
                        score -= 2.0 * mtd_shifts[emp.employee_id]
                        if d.weekday() >= 5:
                            score -= 5.0 * mtd_weekend_shifts[emp.employee_id]

                        key = (score, -emp.employee_id)
                        if a.assignment_role in ("PRIMARY", "SHARED"):
                            primary_candidates.append((key, a))
                        else:
                            backup_candidates.append((key, a))

                    chosen_pool = primary_candidates or backup_candidates
                    if not chosen_pool:
                        break

                    chosen_pool.sort(key=lambda item: item[0], reverse=True)
                    chosen_asgn = chosen_pool[0][1]
                    is_backup = chosen_asgn.assignment_role == "SECONDARY"

                    alloc = AllocationItem(
                        work_date=d,
                        brand_process_id=bp_id,
                        employee_id=chosen_asgn.employee_id,
                        workload_used=float(chosen_asgn.workload_weight),
                        shift_start_time=proc.shift_start_time,
                        shift_end_time=proc.shift_end_time,
                        allocation_source="AUTO",
                        is_backup_allocation=is_backup,
                    )
                    allocations.append(alloc)
                    allocs_by_emp_date[(d, chosen_asgn.employee_id)].append(alloc)
                    allocs_by_proc_date[(d, bp_id)].append(alloc)

                    if employee_days[(d, chosen_asgn.employee_id)].day_status == "IDLE_AVAILABLE":
                        employee_days[(d, chosen_asgn.employee_id)].day_status = "WORKING"
                    mtd_shifts[chosen_asgn.employee_id] += 1
                    if d.weekday() >= 5:
                        mtd_weekend_shifts[chosen_asgn.employee_id] += 1

    def _validate_repair_candidate(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        active_asgns: list[AssignmentSpec],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        cand_employee_days: dict[tuple[date, int], EmployeeDayState],
        cand_allocations: list[AllocationItem],
        baseline_conflicts: list[ConflictItem],
        prior_context: PriorMonthContext | None,
        check_streak_emp_ids: set[int] | None = None,
    ) -> tuple[bool, list[ConflictItem] | None]:
        """Revalidate a proposed repair and reject if it adds any mandatory or streak conflict."""
        new_conflicts = self.validator.validate(
            month_dates=month_dates,
            processes=processes,
            employees=employees,
            assignments=active_asgns,
            process_days=process_days,
            employee_days=cand_employee_days,
            allocations=cand_allocations,
            prior_context=prior_context,
        )

        old_mand = Counter(
            (c.conflict_date, c.conflict_type, c.brand_process_id, c.employee_id)
            for c in baseline_conflicts
            if c.severity == "MANDATORY"
        )
        new_mand = Counter(
            (c.conflict_date, c.conflict_type, c.brand_process_id, c.employee_id)
            for c in new_conflicts
            if c.severity == "MANDATORY"
        )
        if new_mand - old_mand:
            return False, None

        if check_streak_emp_ids:
            old_streaks = Counter(
                (c.conflict_date, c.employee_id)
                for c in baseline_conflicts
                if c.conflict_type == "CONSECUTIVE_DAYS_EXCEEDED"
                and c.employee_id in check_streak_emp_ids
            )
            new_streaks = Counter(
                (c.conflict_date, c.employee_id)
                for c in new_conflicts
                if c.conflict_type == "CONSECUTIVE_DAYS_EXCEEDED"
                and c.employee_id in check_streak_emp_ids
            )
            if new_streaks - old_streaks:
                return False, None

        return True, new_conflicts

    def _repair_deficits(
        self,
        month_dates: list[date],
        processes: dict[int, ProcessSpec],
        employees: dict[int, EmployeeSpec],
        emp_proc_asgn: dict[int, list[AssignmentSpec]],
        active_asgns: list[AssignmentSpec],
        process_days: dict[tuple[date, int], ProcessDayStatus],
        employee_days: dict[tuple[date, int], EmployeeDayState],
        allocations: list[AllocationItem],
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]],
        allocs_by_proc_date: dict[tuple[date, int], list[AllocationItem]],
        prior_context: PriorMonthContext | None,
    ) -> None:
        """Run bounded intra-day reallocation and within-week rotational off swaps."""
        first_month_date = month_dates[0]
        asgn_by_proc: dict[int, list[AssignmentSpec]] = defaultdict(list)
        for asgns in emp_proc_asgn.values():
            for a in asgns:
                if a.is_active:
                    asgn_by_proc[a.brand_process_id].append(a)

        week_map = dict(iso_week_groups(month_dates))
        baseline_conflicts = self.validator.validate(
            month_dates=month_dates,
            processes=processes,
            employees=employees,
            assignments=active_asgns,
            process_days=process_days,
            employee_days=employee_days,
            allocations=allocations,
            prior_context=prior_context,
        )

        for d in month_dates:
            for bp_id in sorted(processes.keys()):
                proc = processes[bp_id]
                pday = process_days.get((d, bp_id))
                if pday is None or not pday.is_operating or pday.required_min_staff <= 0:
                    continue

                while (
                    len(
                        {
                            a.employee_id
                            for a in allocs_by_proc_date.get((d, bp_id), [])
                        }
                    )
                    < pday.required_min_staff
                ):
                    repaired = False

                    # Repair A: Intra-day reallocation swap
                    for asgn_p in sorted(
                        asgn_by_proc.get(bp_id, []),
                        key=lambda x: (x.priority_rank, x.employee_id),
                    ):
                        e1_id = asgn_p.employee_id
                        e1 = employees.get(e1_id)
                        if e1 is None:
                            continue
                        e1_day = employee_days.get((d, e1_id))
                        if e1_day is None or e1_day.day_status not in (
                            "IDLE_AVAILABLE",
                            "WORKING",
                        ):
                            continue
                        e1_allocs = allocs_by_emp_date.get((d, e1_id), [])
                        if any(a.brand_process_id == bp_id for a in e1_allocs):
                            continue

                        for blocking_alloc in list(e1_allocs):
                            p2_id = blocking_alloc.brand_process_id
                            p2 = processes[p2_id]

                            # Temporarily simulate removing blocking_alloc from E1
                            allocs_by_emp_date[(d, e1_id)].remove(blocking_alloc)
                            e1_fits_p1 = self._is_candidate_viable_for_process(
                                emp=e1,
                                proc=proc,
                                asgn=asgn_p,
                                work_date=d,
                                emp_day=e1_day,
                                allocs_by_emp_date=allocs_by_emp_date,
                                prior_context=prior_context,
                                first_month_date=first_month_date,
                            )
                            allocs_by_emp_date[(d, e1_id)].append(blocking_alloc)

                            if not e1_fits_p1:
                                continue

                            for cand_p2 in sorted(
                                asgn_by_proc.get(p2_id, []),
                                key=lambda x: (
                                    0 if x.assignment_role != "SECONDARY" else 1,
                                    x.priority_rank,
                                    x.employee_id,
                                ),
                            ):
                                if cand_p2.employee_id == e1_id:
                                    continue
                                e2 = employees.get(cand_p2.employee_id)
                                if e2 is None:
                                    continue
                                if not self._is_candidate_viable_for_process(
                                    emp=e2,
                                    proc=p2,
                                    asgn=cand_p2,
                                    work_date=d,
                                    emp_day=employee_days.get((d, e2.employee_id)),
                                    allocs_by_emp_date=allocs_by_emp_date,
                                    prior_context=prior_context,
                                    first_month_date=first_month_date,
                                ):
                                    continue

                                new_p2_alloc = AllocationItem(
                                    work_date=d,
                                    brand_process_id=p2_id,
                                    employee_id=cand_p2.employee_id,
                                    workload_used=float(cand_p2.workload_weight),
                                    shift_start_time=p2.shift_start_time,
                                    shift_end_time=p2.shift_end_time,
                                    allocation_source="AUTO",
                                    is_backup_allocation=(
                                        cand_p2.assignment_role == "SECONDARY"
                                    ),
                                )
                                new_p1_alloc = AllocationItem(
                                    work_date=d,
                                    brand_process_id=bp_id,
                                    employee_id=e1_id,
                                    workload_used=float(asgn_p.workload_weight),
                                    shift_start_time=proc.shift_start_time,
                                    shift_end_time=proc.shift_end_time,
                                    allocation_source="AUTO",
                                    is_backup_allocation=(
                                        asgn_p.assignment_role == "SECONDARY"
                                    ),
                                )

                                cand_emp_days = deepcopy(employee_days)
                                cand_emp_days[(d, cand_p2.employee_id)].day_status = (
                                    "WORKING"
                                )
                                cand_allocs = [
                                    a for a in allocations if a is not blocking_alloc
                                ] + [new_p2_alloc, new_p1_alloc]

                                ok, updated_conflicts = self._validate_repair_candidate(
                                    month_dates=month_dates,
                                    processes=processes,
                                    employees=employees,
                                    active_asgns=active_asgns,
                                    process_days=process_days,
                                    cand_employee_days=cand_emp_days,
                                    cand_allocations=cand_allocs,
                                    baseline_conflicts=baseline_conflicts,
                                    prior_context=prior_context,
                                    check_streak_emp_ids={e1_id, cand_p2.employee_id},
                                )
                                if not ok:
                                    continue

                                # Commit validated Repair A swap
                                allocations.remove(blocking_alloc)
                                allocs_by_emp_date[(d, e1_id)].remove(blocking_alloc)
                                allocs_by_proc_date[(d, p2_id)].remove(blocking_alloc)
                                allocations.extend([new_p2_alloc, new_p1_alloc])
                                allocs_by_emp_date[(d, cand_p2.employee_id)].append(
                                    new_p2_alloc
                                )
                                allocs_by_proc_date[(d, p2_id)].append(new_p2_alloc)
                                allocs_by_emp_date[(d, e1_id)].append(new_p1_alloc)
                                allocs_by_proc_date[(d, bp_id)].append(new_p1_alloc)
                                employee_days[(d, cand_p2.employee_id)].day_status = (
                                    "WORKING"
                                )
                                baseline_conflicts = updated_conflicts
                                repaired = True
                                break
                            if repaired:
                                break
                        if repaired:
                            break

                    if repaired:
                        continue

                    # Repair B: Within-week rotational weekly-off swap (never touches FIXED offs)
                    iso_key = (d.isocalendar()[0], d.isocalendar()[1])
                    same_week = week_map.get(iso_key, [d])

                    for asgn_p in sorted(
                        asgn_by_proc.get(bp_id, []),
                        key=lambda x: (
                            0 if x.assignment_role != "SECONDARY" else 1,
                            x.priority_rank,
                            x.employee_id,
                        ),
                    ):
                        er_id = asgn_p.employee_id
                        er = employees.get(er_id)
                        if er is None or er.weekly_off_type == "FIXED":
                            continue
                        er_day = employee_days.get((d, er_id))
                        if (
                            er_day is None
                            or er_day.day_status != "WEEKLY_OFF"
                            or er_day.off_source != "ROTATIONAL"
                        ):
                            continue

                        temp_working = EmployeeDayState(
                            work_date=d,
                            employee_id=er_id,
                            day_status="IDLE_AVAILABLE",
                            off_source="NONE",
                        )
                        if not self._is_candidate_viable_for_process(
                            emp=er,
                            proc=proc,
                            asgn=asgn_p,
                            work_date=d,
                            emp_day=temp_working,
                            allocs_by_emp_date=allocs_by_emp_date,
                            prior_context=prior_context,
                            first_month_date=first_month_date,
                        ):
                            continue

                        for d_swap in same_week:
                            if d_swap == d:
                                continue
                            if not CalendarResolver.is_employee_active_on_date(er, d_swap):
                                continue
                            swap_state = employee_days.get((d_swap, er_id))
                            if swap_state is None or swap_state.day_status not in (
                                "IDLE_AVAILABLE",
                                "WORKING",
                            ):
                                continue

                            # Track simulated allocations per employee/date across all replacements on d_swap
                            sim_allocs_by_emp_date = {
                                k: list(v) for k, v in allocs_by_emp_date.items()
                            }
                            sim_emp_days = deepcopy(employee_days)
                            allocs_on_swap = list(
                                sim_allocs_by_emp_date.get((d_swap, er_id), [])
                            )
                            replacements: list[
                                tuple[AllocationItem, AssignmentSpec, AllocationItem]
                            ] = []
                            possible = True

                            for old_alloc in allocs_on_swap:
                                sw_proc = processes[old_alloc.brand_process_id]
                                rep_asgn = None
                                for cand in sorted(
                                    asgn_by_proc.get(old_alloc.brand_process_id, []),
                                    key=lambda x: (
                                        0 if x.assignment_role != "SECONDARY" else 1,
                                        x.priority_rank,
                                        x.employee_id,
                                    ),
                                ):
                                    if cand.employee_id == er_id:
                                        continue
                                    cand_emp = employees.get(cand.employee_id)
                                    if cand_emp is None:
                                        continue
                                    if self._is_candidate_viable_for_process(
                                        emp=cand_emp,
                                        proc=sw_proc,
                                        asgn=cand,
                                        work_date=d_swap,
                                        emp_day=sim_emp_days.get(
                                            (d_swap, cand_emp.employee_id)
                                        ),
                                        allocs_by_emp_date=sim_allocs_by_emp_date,
                                        prior_context=prior_context,
                                        first_month_date=first_month_date,
                                    ):
                                        rep_asgn = cand
                                        break
                                if rep_asgn is None:
                                    possible = False
                                    break

                                rep_alloc = AllocationItem(
                                    work_date=d_swap,
                                    brand_process_id=old_alloc.brand_process_id,
                                    employee_id=rep_asgn.employee_id,
                                    workload_used=float(rep_asgn.workload_weight),
                                    shift_start_time=sw_proc.shift_start_time,
                                    shift_end_time=sw_proc.shift_end_time,
                                    allocation_source="AUTO",
                                    is_backup_allocation=(
                                        rep_asgn.assignment_role == "SECONDARY"
                                    ),
                                )
                                sim_allocs_by_emp_date[(d_swap, er_id)].remove(
                                    old_alloc
                                )
                                sim_allocs_by_emp_date.setdefault(
                                 (d_swap, rep_asgn.employee_id), []
                                ).append(rep_alloc)
                                sim_emp_days[(d_swap, rep_asgn.employee_id)].day_status = (
                                    "WORKING"
                                )
                                replacements.append((old_alloc, rep_asgn, rep_alloc))

                            if not possible:
                                continue

                            new_alloc = AllocationItem(
                                work_date=d,
                                brand_process_id=bp_id,
                                employee_id=er_id,
                                workload_used=float(asgn_p.workload_weight),
                                shift_start_time=proc.shift_start_time,
                                shift_end_time=proc.shift_end_time,
                                allocation_source="AUTO",
                                is_backup_allocation=(
                                    asgn_p.assignment_role == "SECONDARY"
                                ),
                            )

                            sim_emp_days[(d, er_id)] = EmployeeDayState(
                                work_date=d,
                                employee_id=er_id,
                                day_status="WORKING",
                                off_source="NONE",
                            )
                            sim_emp_days[(d_swap, er_id)] = EmployeeDayState(
                                work_date=d_swap,
                                employee_id=er_id,
                                day_status="WEEKLY_OFF",
                                off_source="ROTATIONAL",
                            )

                            displaced_set = {id(old) for old, _, _ in replacements}
                            cand_allocs = [
                                a for a in allocations if id(a) not in displaced_set
                            ] + [rep for _, _, rep in replacements] + [new_alloc]

                            affected_emps = {er_id} | {
                                rep_asgn.employee_id for _, rep_asgn, _ in replacements
                            }
                            ok, updated_conflicts = self._validate_repair_candidate(
                                month_dates=month_dates,
                                processes=processes,
                                employees=employees,
                                active_asgns=active_asgns,
                                process_days=process_days,
                                cand_employee_days=sim_emp_days,
                                cand_allocations=cand_allocs,
                                baseline_conflicts=baseline_conflicts,
                                prior_context=prior_context,
                                check_streak_emp_ids=affected_emps,
                            )
                            if not ok:
                                continue

                            # Commit validated Repair B swap
                            employee_days[(d, er_id)] = sim_emp_days[(d, er_id)]
                            employee_days[(d_swap, er_id)] = sim_emp_days[
                                (d_swap, er_id)
                            ]
                            for old_alloc, rep_asgn, rep_alloc in replacements:
                                allocations.remove(old_alloc)
                                allocs_by_emp_date[(d_swap, er_id)].remove(old_alloc)
                                allocs_by_proc_date[
                                    (d_swap, old_alloc.brand_process_id)
                                ].remove(old_alloc)
                                allocations.append(rep_alloc)
                                allocs_by_emp_date[
                                    (d_swap, rep_asgn.employee_id)
                                ].append(rep_alloc)
                                allocs_by_proc_date[
                                    (d_swap, old_alloc.brand_process_id)
                                ].append(rep_alloc)
                                employee_days[(d_swap, rep_asgn.employee_id)].day_status = (
                                    "WORKING"
                                )

                            allocations.append(new_alloc)
                            allocs_by_emp_date[(d, er_id)].append(new_alloc)
                            allocs_by_proc_date[(d, bp_id)].append(new_alloc)
                            baseline_conflicts = updated_conflicts
                            repaired = True
                            break
                        if repaired:
                            break

                    if not repaired:
                        break

    def generate(
        self,
        year: int,
        month: int,
        processes: list[ProcessSpec],
        employees: list[EmployeeSpec],
        assignments: list[AssignmentSpec],
        holidays: list[HolidaySpec],
        time_offs: list[TimeOffSpec],
        prior_context: PriorMonthContext | None = None,
    ) -> PlannerResult:
        """Deterministically generate and validate a complete monthly roster."""
        month_dates = get_month_dates(year, month)
        proc_map = {p.brand_process_id: p for p in processes if p.is_active}
        emp_map = {e.employee_id: e for e in employees if e.is_active}

        emp_proc_asgn: dict[int, list[AssignmentSpec]] = defaultdict(list)
        for a in assignments:
            if a.is_active and a.employee_id in emp_map and a.brand_process_id in proc_map:
                emp_proc_asgn[a.employee_id].append(a)

        # Phase 1: Resolve process operating calendar & baseline employee states
        process_days = self.calendar_resolver.resolve_month(
            year=year,
            month=month,
            processes=list(proc_map.values()),
            holidays=holidays,
        )

        employee_days: dict[tuple[date, int], EmployeeDayState] = {}
        for d in month_dates:
            for emp_id, emp in emp_map.items():
                assigned_pds = [
                    process_days[(d, a.brand_process_id)]
                    for a in emp_proc_asgn.get(emp_id, [])
                    if (d, a.brand_process_id) in process_days
                ]
                employee_days[(d, emp_id)] = (
                    self.calendar_resolver.resolve_employee_day_base(
                        employee=emp,
                        work_date=d,
                        time_offs=time_offs,
                        assigned_process_days=assigned_pds,
                    )
                )

        # Phase 2: Global rotational weekly-off placement across ISO weeks
        self._plan_rotational_weekly_offs(
            month_dates=month_dates,
            processes=proc_map,
            employees=emp_map,
            emp_proc_asgn=emp_proc_asgn,
            process_days=process_days,
            employee_days=employee_days,
            prior_context=prior_context,
        )

        # Phase 3: Scarcity-first daily allocation
        allocations: list[AllocationItem] = []
        allocs_by_emp_date: dict[tuple[date, int], list[AllocationItem]] = defaultdict(
            list
        )
        allocs_by_proc_date: dict[tuple[date, int], list[AllocationItem]] = defaultdict(
            list
        )
        self._allocate_daily_scarcity_first(
            month_dates=month_dates,
            processes=proc_map,
            employees=emp_map,
            emp_proc_asgn=emp_proc_asgn,
            process_days=process_days,
            employee_days=employee_days,
            allocations=allocations,
            allocs_by_emp_date=allocs_by_emp_date,
            allocs_by_proc_date=allocs_by_proc_date,
            prior_context=prior_context,
        )

        # Phase 4: Bounded intra-day & within-week rotational swap-repair
        active_asgns = [
            a
            for a in assignments
            if a.is_active and a.employee_id in emp_map and a.brand_process_id in proc_map
        ]
        self._repair_deficits(
            month_dates=month_dates,
            processes=proc_map,
            employees=emp_map,
            emp_proc_asgn=emp_proc_asgn,
            active_asgns=active_asgns,
            process_days=process_days,
            employee_days=employee_days,
            allocations=allocations,
            allocs_by_emp_date=allocs_by_emp_date,
            allocs_by_proc_date=allocs_by_proc_date,
            prior_context=prior_context,
        )

        # Phase 5: Finalize employee WORKING/IDLE_AVAILABLE status & validate
        for d in month_dates:
            for emp_id in emp_map:
                ed = employee_days[(d, emp_id)]
                has_alloc = bool(allocs_by_emp_date.get((d, emp_id)))
                if has_alloc and ed.day_status == "IDLE_AVAILABLE":
                    ed.day_status = "WORKING"
                elif not has_alloc and ed.day_status == "WORKING":
                    ed.day_status = "IDLE_AVAILABLE"

        conflicts = self.validator.validate(
            month_dates=month_dates,
            processes=proc_map,
            employees=emp_map,
            assignments=active_asgns,
            process_days=process_days,
            employee_days=employee_days,
            allocations=allocations,
            prior_context=prior_context,
        )

        for c in conflicts:
            if c.conflict_type in ("UNCOVERED_PROCESS", "UNDERSTAFFED"):
                c.suggested_resolutions = self.advisor.suggest_for_conflict(
                    conflict=c,
                    month_dates=month_dates,
                    processes=proc_map,
                    employees=emp_map,
                    assignments=active_asgns,
                    process_days=process_days,
                    employee_days=employee_days,
                    allocations=allocations,
                    baseline_conflicts=conflicts,
                    prior_context=prior_context,
                )

        hard_count = sum(1 for c in conflicts if c.severity == "MANDATORY")
        soft_count = sum(1 for c in conflicts if c.severity == "PREFERENCE")
        status = "VALID" if hard_count == 0 else "HAS_CONFLICTS"

        return PlannerResult(
            month_dates=month_dates,
            process_days=process_days,
            employee_days=employee_days,
            allocations=allocations,
            conflicts=conflicts,
            hard_conflict_count=hard_count,
            soft_warning_count=soft_count,
            status=status,
        )
