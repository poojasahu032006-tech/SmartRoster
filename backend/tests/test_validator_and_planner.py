"""Automated tests for ConflictValidator, MonthlyPlanner, and ResolutionAdvisor."""

from datetime import date, time

from app.scheduling.calendar_resolver import get_month_dates, iso_week_groups
from app.scheduling.conflict_validator import ConflictValidator
from app.scheduling.monthly_planner import MonthlyPlanner
from app.scheduling.resolution_advisor import ResolutionAdvisor
from app.scheduling.types import (
    AllocationItem,
    AssignmentSpec,
    EmployeeDayState,
    EmployeeSpec,
    HolidaySpec,
    PriorMonthContext,
    ProcessDayStatus,
    ProcessSpec,
    TimeOffSpec,
)


def _proc(bp_id, brand_id=1, name="Support", **kw) -> ProcessSpec:
    defaults = dict(
        brand_process_id=bp_id,
        brand_id=brand_id,
        pod_id=1,
        pod_name="Pod Alpha",
        brand_code=f"B{brand_id}",
        brand_name=f"Brand {brand_id}",
        process_name=name,
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
        operating_rule="DAILY_EX_HOLIDAYS",
        custom_operating_days=None,
        observe_public_holidays=True,
        shift_type="GENERAL",
        shift_start_time=time(9, 0),
        shift_end_time=time(18, 0),
        min_staff_weekday=1,
        min_staff_weekend=1,
        min_staff_holiday=0,
        is_active=True,
    )
    defaults.update(kw)
    return ProcessSpec(**defaults)


def _emp(emp_id, **kw) -> EmployeeSpec:
    defaults = dict(
        employee_id=emp_id,
        employee_code=f"EMP-{emp_id:03d}",
        full_name=f"Employee {emp_id}",
        role_title="EXEC",
        pod_id=1,
        weekly_off_type="FIXED",
        fixed_weekly_offs=("SUN",),
        required_weekly_offs_per_week=1,
        preferred_weekly_offs=(),
        preferred_shift="GENERAL",
        max_daily_workload=1.00,
        preferred_max_brands_per_day=2,
        is_rosterable=True,
        is_active=True,
        joined_on=date(2026, 1, 1),
        relieved_on=None,
    )
    defaults.update(kw)
    return EmployeeSpec(**defaults)


def test_planner_determinism_and_primary_backup_semantics():
    """Planner output is 100% deterministic and uses SECONDARY backup only when PRIMARY is off."""
    planner = MonthlyPlanner()
    proc = _proc(1, brand_id=1, operating_rule="365_DAYS", observe_public_holidays=False, min_staff_holiday=1)
    primary = _emp(1, weekly_off_type="FIXED", fixed_weekly_offs=("SUN",))
    backup = _emp(2, role_title="FLOATER", weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=(), preferred_weekly_offs=("WED",))
    asgns = [
        AssignmentSpec(employee_id=1, brand_process_id=1, assignment_role="PRIMARY", workload_weight=1.0, priority_rank=1),
        AssignmentSpec(employee_id=2, brand_process_id=1, assignment_role="SECONDARY", workload_weight=1.0, priority_rank=2),
    ]

    res1 = planner.generate(2026, 12, [proc], [primary, backup], asgns, [], [])
    res2 = planner.generate(2026, 12, [proc], [primary, backup], asgns, [], [])

    assert res1.status == "VALID"
    assert res1.hard_conflict_count == 0
    assert res1.allocations == res2.allocations
    assert res1.employee_days == res2.employee_days

    for alloc in res1.allocations:
        if alloc.work_date.weekday() == 6:  # Sunday: primary fixed off -> backup steps in
            assert alloc.employee_id == 2
            assert alloc.is_backup_allocation is True
        else:
            assert alloc.employee_id == 1
            assert alloc.is_backup_allocation is False


def test_fixed_weekly_off_never_overridden_even_when_shortage_occurs():
    """Single-resource brand without backup on Sunday produces explicit gap, never overrides FIXED off."""
    planner = MonthlyPlanner()
    proc = _proc(1, operating_rule="365_DAYS", observe_public_holidays=False, min_staff_holiday=1)
    emp = _emp(1, weekly_off_type="FIXED", fixed_weekly_offs=("SUN",))
    asgns = [AssignmentSpec(employee_id=1, brand_process_id=1, assignment_role="PRIMARY", workload_weight=1.0, priority_rank=1)]

    res = planner.generate(2026, 12, [proc], [emp], asgns, [], [])
    assert res.status == "HAS_CONFLICTS"
    assert res.hard_conflict_count > 0

    sunday_allocs = [a for a in res.allocations if a.work_date.weekday() == 6]
    assert sunday_allocs == []

    uncovered_sundays = [
        c for c in res.conflicts if c.conflict_type == "UNCOVERED_PROCESS" and c.conflict_date.weekday() == 6
    ]
    assert len(uncovered_sundays) == 4  # Dec 6, 13, 20, 27 in 2026
    # ResolutionAdvisor must NOT suggest swapping FIXED off
    for c in uncovered_sundays:
        assert c.suggested_resolutions == []


def test_rotational_weekly_off_exact_quota_fairness_and_boundary_weeks():
    """Shared 365-day process balances rotational offs across peers & respects boundary weeks."""
    planner = MonthlyPlanner()
    proc = _proc(
        1,
        resource_model="MULTI_RESOURCE",
        operating_rule="365_DAYS",
        observe_public_holidays=False,
        min_staff_weekday=2,
        min_staff_weekend=2,
        min_staff_holiday=2,
    )
    emps = [
        _emp(i, weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=(), required_weekly_offs_per_week=1)
        for i in (1, 2, 3)
    ]
    asgns = [
        AssignmentSpec(employee_id=i, brand_process_id=1, assignment_role="SHARED", workload_weight=1.0, priority_rank=1)
        for i in (1, 2, 3)
    ]

    res = planner.generate(2026, 12, [proc], emps, asgns, [], [])
    assert res.status == "VALID"
    assert res.hard_conflict_count == 0

    # Check exact ISO week counts in Dec 2026 (W49=6d -> 1 off, W50..52=7d -> 1 off, W53=4d -> 1 off)
    for emp_id in (1, 2, 3):
        for _iso_key, week_dates in iso_week_groups(res.month_dates):
            offs = sum(
                1 for d in week_dates if res.employee_days[(d, emp_id)].day_status == "WEEKLY_OFF"
            )
            assert offs == 1

    # Check consecutive working streak across month boundary with prior_context
    prior = PriorMonthContext(
        trailing_working_streaks={1: 5, 2: 0, 3: 0},
        iso_week_offs_taken={(1, (2026, 49)): 0, (2, (2026, 49)): 1, (3, (2026, 49)): 1},
    )
    res_boundary = planner.generate(2026, 12, [proc], emps, asgns, [], [], prior_context=prior)
    assert res_boundary.hard_conflict_count == 0
    # Emp 1 already had 0 offs in W49 (Nov 30) and 5 trailing days -> gets off early in W49!
    assert any(
        res_boundary.employee_days[(date(2026, 12, day), 1)].day_status == "WEEKLY_OFF"
        for day in (1, 2)
    )
    # Emp 2 & 3 already took their W49 off on Nov 30 -> 0 more offs in Dec 1..6 (W49)!
    assert sum(
        1
        for day in range(1, 7)
        if res_boundary.employee_days[(date(2026, 12, day), 2)].day_status == "WEEKLY_OFF"
    ) == 0


def test_contention_aware_slack_does_not_triple_count_single_floater():
    """One floater eligible for 3 competing incompatible processes gets fractional slack < 0."""
    planner = MonthlyPlanner()
    d = date(2026, 12, 7)
    procs = {
        1: _proc(1, brand_id=1, shift_type="MORNING", shift_start_time=time(7, 0), shift_end_time=time(16, 0)),
        2: _proc(2, brand_id=2, shift_type="EVENING", shift_start_time=time(14, 0), shift_end_time=time(23, 0)),
        3: _proc(3, brand_id=3, shift_type="NIGHT", shift_start_time=time(22, 0), shift_end_time=time(7, 0)),
    }
    floater = _emp(10, role_title="FLOATER", weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=())
    asgns = {
        10: [
            AssignmentSpec(10, 1, "SECONDARY", 1.0, 2),
            AssignmentSpec(10, 2, "SECONDARY", 1.0, 2),
            AssignmentSpec(10, 3, "SECONDARY", 1.0, 2),
        ]
    }
    pdays = {
        (d, pid): ProcessDayStatus(d, pid, True, "NONE", None, 1)
        for pid in (1, 2, 3)
    }
    edays = {(d, 10): EmployeeDayState(d, 10, "IDLE_AVAILABLE", "NONE")}

    slack = planner.compute_daily_effective_slack(
        work_date=d,
        processes=procs,
        employees={10: floater},
        emp_proc_asgn=asgns,
        process_days=pdays,
        employee_days=edays,
        allocs_by_emp_date={},
        allocs_by_proc_date={},
        prior_context=None,
        first_month_date=d,
    )
    # 1 floater across 3 competing shift groups = 1/3 supply - 1 demand = -0.67 each
    for pid in (1, 2, 3):
        assert slack[pid] < -0.6


def test_validator_detects_all_14_conflict_types():
    """Explicitly exercise ConflictValidator across all 14 conflict types."""
    validator = ConflictValidator()
    dates = get_month_dates(2026, 12)[:8]  # Dec 1 (Tue) .. Dec 8 (Tue)
    procs = {
        1: _proc(1, brand_id=1, shift_type="GENERAL", shift_start_time=time(9, 0), shift_end_time=time(18, 0), min_staff_weekday=1),
        2: _proc(2, brand_id=2, shift_type="MORNING", shift_start_time=time(7, 0), shift_end_time=time(16, 0), min_staff_weekday=2),
        3: _proc(3, brand_id=3, shift_type="NIGHT", shift_start_time=time(22, 0), shift_end_time=time(7, 0), min_staff_weekday=1),
    }
    emps = {
        1: _emp(1, weekly_off_type="FIXED", fixed_weekly_offs=("SUN",), max_daily_workload=1.0, preferred_max_brands_per_day=1),
        2: _emp(2, weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=(), required_weekly_offs_per_week=1, preferred_weekly_offs=("SAT",)),
        3: _emp(3, weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=(), required_weekly_offs_per_week=1),
    }
    asgns = [
        AssignmentSpec(1, 1, "PRIMARY", 0.50, 1),
        AssignmentSpec(1, 2, "PRIMARY", 0.60, 1),  # 0.50 + 0.60 = 1.10 > 1.00
        AssignmentSpec(2, 2, "SECONDARY", 0.50, 2),
        AssignmentSpec(2, 3, "PRIMARY", 0.50, 1),
    ]

    pdays = {}
    edays = {}
    for d in dates:
        for pid, p in procs.items():
            pdays[(d, pid)] = ProcessDayStatus(d, pid, True, "NONE", None, p.min_staff_weekday)
        for eid in emps:
            edays[(d, eid)] = EmployeeDayState(d, eid, "WORKING", "NONE")

    # Dec 1: Emp 1 on PLANNED_LEAVE -> triggers LEAVE_CONFLICT (has alloc) & MULTI_BRAND_GAP (Proc 1 & Proc 2 both short)
    d1 = dates[0]
    edays[(d1, 1)] = EmployeeDayState(d1, 1, "PLANNED_LEAVE", "TIME_OFF")

    # Dec 6 (Sunday): Emp 1 FIXED SUN off violated via allocation; Emp 2 on ROTATIONAL WEEKLY_OFF with allocation
    d_sun = date(2026, 12, 6)
    edays[(d_sun, 2)] = EmployeeDayState(d_sun, 2, "WEEKLY_OFF", "ROTATIONAL")

    # Emp 3 gets 2 weekly offs in Dec 1..6 (quota 1) -> EXCESS_WEEKLY_OFFS; Emp 2 gets 0 offs in W50 (Dec 7..8 partial k=2 -> quota 0) -> wait: Emp 1/2/3 full streak > 6 days!
    edays[(date(2026, 12, 2), 3)] = EmployeeDayState(date(2026, 12, 2), 3, "WEEKLY_OFF", "ROTATIONAL")
    edays[(date(2026, 12, 3), 3)] = EmployeeDayState(date(2026, 12, 3), 3, "WEEKLY_OFF", "ROTATIONAL")

    # Also test INSUFFICIENT_WEEKLY_OFFS on a full week using a 14-day slice
    full_dates = get_month_dates(2026, 12)[:14]  # Dec 1..14 includes full ISO week Dec 7..13
    for d in full_dates[8:]:
        for pid, p in procs.items():
            pdays[(d, pid)] = ProcessDayStatus(d, pid, True, "NONE", None, p.min_staff_weekday)
        for eid in emps:
            edays[(d, eid)] = EmployeeDayState(d, eid, "WORKING", "NONE")

    allocs = [
        # Dec 1: Emp 1 allocated while PLANNED_LEAVE + OVER_CAPACITY (0.5+0.6) + INCOMPATIBLE_SHIFT (09-18 & 07-16)
        AllocationItem(d1, 1, 1, 0.50, time(9, 0), time(18, 0), "MANUAL", False),
        AllocationItem(d1, 2, 1, 0.60, time(7, 0), time(16, 0), "MANUAL", False),
        # Dec 1: Emp 2 allocated to Proc 3 (unassigned? No, Emp 2 has Proc 3) and Emp 3 allocated to Proc 3 -> UNASSIGNED_ELIGIBILITY
        AllocationItem(d1, 3, 3, 1.00, time(22, 0), time(7, 0), "MANUAL", False),
        # Dec 2: Emp 3 allocated on Proc 1 -> INSUFFICIENT_REST (<11h after 22:00-07:00) + WEEKLY_OFF_CONFLICT
        AllocationItem(date(2026, 12, 2), 1, 3, 1.00, time(9, 0), time(18, 0), "MANUAL", False),
        # Dec 6 (Sunday): Emp 1 FIXED_WEEKLY_OFF_VIOLATED + Emp 2 WEEKLY_OFF_CONFLICT + BACKUP PREFERENCE_VIOLATED (Emp 1 was not idle, wait: test backup when primary IDLE_AVAILABLE on Dec 3!)
        AllocationItem(d_sun, 1, 1, 0.50, time(9, 0), time(18, 0), "MANUAL", False),
        AllocationItem(d_sun, 2, 2, 0.50, time(7, 0), time(16, 0), "MANUAL", True),
        # Dec 3: Emp 2 is SECONDARY on Proc 2 while Emp 1 is IDLE_AVAILABLE -> PREFERENCE_VIOLATED
        AllocationItem(date(2026, 12, 3), 2, 2, 0.50, time(7, 0), time(16, 0), "AUTO", True),
    ]
    edays[(date(2026, 12, 3), 1)] = EmployeeDayState(date(2026, 12, 3), 1, "IDLE_AVAILABLE", "NONE")

    # Add multi-brand gap on Dec 4 for Emp 1 (UNAVAILABLE) leaving Proc 1 and Proc 2 short
    edays[(date(2026, 12, 4), 1)] = EmployeeDayState(date(2026, 12, 4), 1, "UNAVAILABLE", "TIME_OFF")

    # Emp 2 has 0 offs in Dec 7..13 (full week) -> INSUFFICIENT_WEEKLY_OFFS & >6 streak -> CONSECUTIVE_DAYS_EXCEEDED
    conflicts = validator.validate(full_dates, procs, emps, asgns, pdays, edays, allocs)
    found_types = {c.conflict_type for c in conflicts}

    expected_all = {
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
    }
    assert found_types == expected_all
