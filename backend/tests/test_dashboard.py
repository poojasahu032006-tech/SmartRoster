"""Tests for the dashboard summary endpoint."""

from datetime import date, datetime, time

from app.models import (
    Brand,
    BrandProcess,
    Employee,
    Pod,
    Roster,
    RosterConflict,
)


def test_dashboard_summary_empty_database(client):
    response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 200
    data = response.get_json()["data"]

    assert data["active_employees"] == 0
    assert data["active_brands"] == 0
    assert data["active_processes"] == 0
    assert data["single_resource_brands"] == 0
    assert data["multi_resource_brands"] == 0
    assert data["latest_roster"] is None


def test_dashboard_summary_returns_live_counts_and_latest_conflicts(
    client, db_session
):
    pod = Pod(name="Dashboard Test Pod")
    db_session.add(pod)
    db_session.flush()

    employee = Employee(
        employee_code="DASH-001",
        full_name="Dashboard Employee",
        email="dashboard@smartroster.local",
        role_title="EXEC",
        pod_id=pod.id,
        weekly_off_type="FIXED",
        fixed_weekly_offs=["SUN"],
        required_weekly_offs_per_week=1,
        preferred_shift="GENERAL",
        max_daily_workload=1.00,
        preferred_max_brands_per_day=2,
        is_rosterable=True,
        is_active=True,
        joined_on=date(2026, 1, 1),
    )

    brand_single = Brand(
        brand_code="DASH-S",
        name="Dashboard Single Brand",
        pod_id=pod.id,
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
        is_active=True,
    )
    brand_multi = Brand(
        brand_code="DASH-M",
        name="Dashboard Multi Brand",
        pod_id=pod.id,
        resource_model="MULTI_RESOURCE",
        holiday_region="IN",
        is_active=True,
    )
    db_session.add_all([employee, brand_single, brand_multi])
    db_session.flush()

    process = BrandProcess(
        brand_id=brand_single.id,
        process_name="Dashboard Support",
        operating_rule="MON_SAT_EX_HOLIDAYS",
        observe_public_holidays=True,
        shift_type="GENERAL",
        shift_start_time=time(9, 0),
        shift_end_time=time(18, 0),
        min_staff_weekday=1,
        min_staff_weekend=1,
        min_staff_holiday=0,
        is_active=True,
    )
    db_session.add(process)
    db_session.flush()

    roster = Roster(
        roster_month="2026-12",
        version=1,
        status="HAS_CONFLICTS",
        hard_conflict_count=2,
        soft_warning_count=1,
        generated_at=datetime(2026, 12, 10, 10, 0, 0),
    )
    db_session.add(roster)
    db_session.flush()

    conflicts = [
        RosterConflict(
            roster_id=roster.id,
            conflict_date=date(2026, 12, 10),
            severity="MANDATORY",
            conflict_type="INSUFFICIENT_STAFFING",
            message="Mandatory conflict one",
            is_resolved=False,
        ),
        RosterConflict(
            roster_id=roster.id,
            conflict_date=date(2026, 12, 11),
            severity="MANDATORY",
            conflict_type="INSUFFICIENT_STAFFING",
            message="Mandatory conflict two",
            is_resolved=True,
        ),
        RosterConflict(
            roster_id=roster.id,
            conflict_date=date(2026, 12, 12),
            severity="PREFERENCE",
            conflict_type="PREFERENCE_SHIFT_MISMATCH",
            message="Preference warning",
            is_resolved=False,
        ),
    ]
    db_session.add_all(conflicts)
    db_session.commit()

    response = client.get("/api/v1/dashboard/summary")

    assert response.status_code == 200
    data = response.get_json()["data"]

    assert data["active_employees"] == 1
    assert data["active_brands"] == 2
    assert data["active_processes"] == 1
    assert data["single_resource_brands"] == 1
    assert data["multi_resource_brands"] == 1

    latest = data["latest_roster"]
    assert latest["month"] == "2026-12"
    assert latest["version"] == 1
    assert latest["status"] == "HAS_CONFLICTS"
    assert latest["mandatory_conflicts"] == 1
    assert latest["preference_warnings"] == 1
