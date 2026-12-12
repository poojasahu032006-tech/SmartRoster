"""Automated tests for CalendarResolver, holiday precedence, and ShiftEngine."""

from datetime import date, time

from app.scheduling.calendar_resolver import CalendarResolver
from app.scheduling.shift_engine import ShiftEngine
from app.scheduling.types import EmployeeSpec, HolidaySpec, ProcessSpec, TimeOffSpec


def _make_proc(**overrides) -> ProcessSpec:
    defaults = dict(
        brand_process_id=1,
        brand_id=1,
        pod_id=1,
        pod_name="Pod Alpha",
        brand_code="BRND",
        brand_name="Brand One",
        process_name="Support",
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
        operating_rule="MON_SAT_EX_HOLIDAYS",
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
    defaults.update(overrides)
    return ProcessSpec(**defaults)


def _make_emp(**overrides) -> EmployeeSpec:
    defaults = dict(
        employee_id=1,
        employee_code="EMP-001",
        full_name="Test Employee",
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
    defaults.update(overrides)
    return EmployeeSpec(**defaults)


def test_multi_region_holiday_does_not_force_employee_holiday_off():
    """Shared employee covering US (closed) and IN (open) brands stays available."""
    resolver = CalendarResolver()
    us_proc = _make_proc(brand_process_id=1, brand_id=1, holiday_region="US")
    in_proc = _make_proc(brand_process_id=2, brand_id=2, holiday_region="IN")
    holidays = [
        HolidaySpec(holiday_date=date(2026, 11, 26), name="Thanksgiving", region="US")
    ]

    month_cal = resolver.resolve_month(2026, 11, [us_proc, in_proc], holidays)
    us_day = month_cal[(date(2026, 11, 26), 1)]
    in_day = month_cal[(date(2026, 11, 26), 2)]

    assert us_day.is_operating is False
    assert us_day.closed_reason == "PUBLIC_HOLIDAY"
    assert us_day.required_min_staff == 0
    assert in_day.is_operating is True
    assert in_day.required_min_staff == 1

    emp = _make_emp(weekly_off_type="ROTATIONAL_1", fixed_weekly_offs=())
    # Shared across US and IN: NOT marked HOLIDAY_OFF
    shared_state = resolver.resolve_employee_day_base(
        emp, date(2026, 11, 26), [], [us_day, in_day]
    )
    assert shared_state.day_status == "IDLE_AVAILABLE"

    # Dedicated only to US: 100% assigned processes closed for holiday -> HOLIDAY_OFF
    us_only_state = resolver.resolve_employee_day_base(
        emp, date(2026, 11, 26), [], [us_day]
    )
    assert us_only_state.day_status == "HOLIDAY_OFF"
    assert us_only_state.off_source == "ALL_PROCESSES_HOLIDAY"


def test_holiday_and_weekend_overlap_precedence():
    """Holiday on Sunday closes MON_SAT process; 365_DAYS uses min_staff_holiday."""
    resolver = CalendarResolver()
    sunday = date(2026, 12, 20)  # Verified Sunday
    assert sunday.weekday() == 6

    proc_mon_sat = _make_proc(
        brand_process_id=1,
        operating_rule="MON_SAT_EX_HOLIDAYS",
        observe_public_holidays=True,
        min_staff_weekday=2,
        min_staff_weekend=1,
        min_staff_holiday=0,
    )
    proc_365 = _make_proc(
        brand_process_id=2,
        operating_rule="365_DAYS",
        observe_public_holidays=False,
        min_staff_weekday=3,
        min_staff_weekend=2,
        min_staff_holiday=1,
    )
    holidays = [HolidaySpec(holiday_date=sunday, name="Sunday Holiday", region="IN")]
    lookup = resolver.build_holiday_lookup(holidays)

    st_mon_sat = resolver.resolve_process_day(proc_mon_sat, sunday, lookup)
    st_365 = resolver.resolve_process_day(proc_365, sunday, lookup)

    assert st_mon_sat.is_operating is False
    assert st_mon_sat.required_min_staff == 0
    assert st_365.is_operating is True
    assert st_365.required_min_staff == 1  # min_staff_holiday beats min_staff_weekend


def test_time_off_and_tenure_availability():
    """Inactive/relieved employees and approved time-offs block availability."""
    resolver = CalendarResolver()
    emp = _make_emp(joined_on=date(2026, 12, 5), relieved_on=date(2026, 12, 20))
    time_offs = [
        TimeOffSpec(
            employee_id=1,
            off_type="PLANNED_LEAVE",
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 12),
            status="APPROVED",
        )
    ]

    assert (
        resolver.resolve_employee_day_base(emp, date(2026, 12, 4), time_offs, []).day_status
        == "UNAVAILABLE"
    )
    assert (
        resolver.resolve_employee_day_base(emp, date(2026, 12, 11), time_offs, []).day_status
        == "PLANNED_LEAVE"
    )
    assert (
        resolver.resolve_employee_day_base(emp, date(2026, 12, 21), time_offs, []).day_status
        == "UNAVAILABLE"
    )


def test_shift_engine_compatibility_and_rest_rules():
    """Validate concurrent identical shifts, disjoint split shifts, overlaps, span, and 11h rest."""
    engine = ShiftEngine()
    d = date(2026, 12, 10)

    # Identical concurrent windows -> allowed
    ok, _ = engine.check_compatibility(
        d, (time(9, 0), time(18, 0)), [(time(9, 0), time(18, 0))]
    )
    assert ok is True

    # Disjoint split shifts within 12h span (09:00-13:00 + 14:00-18:00 = 9h span) -> allowed
    ok, _ = engine.check_compatibility(
        d, (time(14, 0), time(18, 0)), [(time(9, 0), time(13, 0))]
    )
    assert ok is True

    # Overlapping differing windows (07:00-16:00 + 14:00-23:00) -> rejected
    ok, reason = engine.check_compatibility(
        d, (time(14, 0), time(23, 0)), [(time(7, 0), time(16, 0))]
    )
    assert ok is False
    assert "Overlapping" in reason

    # Disjoint exceeding 12h span (07:00-11:00 + 16:00-21:00 = 14h span) -> rejected
    ok, reason = engine.check_compatibility(
        d, (time(16, 0), time(21, 0)), [(time(7, 0), time(11, 0))]
    )
    assert ok is False
    assert "12h" in reason

    # Overnight shift 22:00-07:00 followed by 09:00-18:00 (2h rest < 11h) -> rejected
    ok, reason = engine.check_compatibility(
        d,
        (time(9, 0), time(18, 0)),
        [],
        prev_day_windows=[(time(22, 0), time(7, 0))],
    )
    assert ok is False
    assert "Insufficient rest" in reason

    # Overnight shift 22:00-07:00 followed by 18:00-23:00 (11h rest) -> allowed
    ok, _ = engine.check_compatibility(
        d,
        (time(18, 0), time(23, 0)),
        [],
        prev_day_windows=[(time(22, 0), time(7, 0))],
    )
    assert ok is True
