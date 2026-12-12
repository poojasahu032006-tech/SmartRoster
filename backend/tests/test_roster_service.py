"""End-to-end transactional tests for RosterService, snapshots, immutability, and rollback."""

from datetime import date, time
import pytest

from app.extensions import db
from app.models import (
    Brand,
    BrandProcess,
    Employee,
    EmployeeProcessAssignment,
    Pod,
    Roster,
    RosterAllocation,
    RosterConflict,
    RosterEmployeeDay,
)
from app.services.roster_service import (
    ManualEditRejectedError,
    PublishBlockedError,
    ResolutionInvalidError,
    RosterImmutableError,
    RosterService,
)


def _seed_mini_org(session):
    """Create a small multi-brand + backup setup inside isolated SQLite."""
    pod_a = Pod(name="Pod Alpha")
    pod_b = Pod(name="Pod Beta")
    session.add_all([pod_a, pod_b])
    session.flush()

    emp_multi = Employee(
        employee_code="EMP-023",
        full_name="Sneha Joshi",
        email="sneha@smartroster.local",
        role_title="EXEC",
        pod_id=pod_a.id,
        weekly_off_type="FIXED",
        fixed_weekly_offs=["SUN"],
        required_weekly_offs_per_week=1,
        preferred_shift="GENERAL",
        max_daily_workload=1.00,
        preferred_max_brands_per_day=2,
        is_rosterable=True,
        joined_on=date(2026, 1, 1),
    )
    emp_backup = Employee(
        employee_code="EMP-024",
        full_name="Arjun Menon",
        email="arjun@smartroster.local",
        role_title="FLOATER",
        pod_id=pod_a.id,
        weekly_off_type="ROTATIONAL_1",
        fixed_weekly_offs=None,
        required_weekly_offs_per_week=1,
        preferred_shift="GENERAL",
        max_daily_workload=1.00,
        preferred_max_brands_per_day=2,
        is_rosterable=True,
        joined_on=date(2026, 1, 1),
    )
    session.add_all([emp_multi, emp_backup])
    session.flush()

    b1 = Brand(
        brand_code="VELV",
        name="VelvetSkin",
        pod_id=pod_a.id,
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
    )
    b2 = Brand(
        brand_code="BREW",
        name="PureBrew",
        pod_id=pod_a.id,
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
    )
    session.add_all([b1, b2])
    session.flush()

    p1 = BrandProcess(
        brand_id=b1.id,
        process_name="Email Support",
        operating_rule="MON_SAT_EX_HOLIDAYS",
        observe_public_holidays=True,
        shift_type="GENERAL",
        shift_start_time=time(9, 0),
        shift_end_time=time(18, 0),
        min_staff_weekday=1,
        min_staff_weekend=1,
        min_staff_holiday=0,
    )
    p2 = BrandProcess(
        brand_id=b2.id,
        process_name="Chat Support",
        operating_rule="MON_SAT_EX_HOLIDAYS",
        observe_public_holidays=True,
        shift_type="GENERAL",
        shift_start_time=time(9, 0),
        shift_end_time=time(18, 0),
        min_staff_weekday=1,
        min_staff_weekend=1,
        min_staff_holiday=0,
    )
    session.add_all([p1, p2])
    session.flush()

    session.add_all(
        [
            EmployeeProcessAssignment(
                employee_id=emp_multi.id,
                brand_process_id=p1.id,
                assignment_role="PRIMARY",
                workload_weight=0.50,
                priority_rank=1,
            ),
            EmployeeProcessAssignment(
                employee_id=emp_multi.id,
                brand_process_id=p2.id,
                assignment_role="PRIMARY",
                workload_weight=0.50,
                priority_rank=1,
            ),
            # Arjun is backup only for VelvetSkin (p1), leaving PureBrew (p2) without backup
            EmployeeProcessAssignment(
                employee_id=emp_backup.id,
                brand_process_id=p1.id,
                assignment_role="SECONDARY",
                workload_weight=0.50,
                priority_rank=2,
            ),
        ]
    )
    session.commit()
    return pod_a, pod_b, emp_multi, emp_backup, b1, b2, p1, p2


def test_published_immutability_revisions_cascading_gaps_and_resolutions(db_session):
    """Test publish -> immutability -> revise v2 -> unavailability -> multi-brand gap -> resolution."""
    _pod_a, _pod_b, emp_multi, emp_backup, _b1, _b2, p1, p2 = _seed_mini_org(db_session)
    service = RosterService()

    # 1. Generate clean Dec 2026 roster and publish v1
    v1 = service.generate_monthly_roster("2026-12")
    assert v1.status == "VALID"
    assert v1.version == 1

    v1 = service.publish_roster(v1.id)
    assert v1.status == "PUBLISHED"
    assert v1.published_at is not None

    # 2. Direct edits on PUBLISHED roster must be rejected
    with pytest.raises(RosterImmutableError):
        service.apply_manual_cell_edit(
            v1.id, date(2026, 12, 10), p1.id, "REMOVE", emp_multi.id
        )
    with pytest.raises(RosterImmutableError):
        service.mark_employee_unavailable(
            v1.id, emp_multi.id, date(2026, 12, 10), date(2026, 12, 10)
        )

    # 3. Revise v1 -> creates DRAFT v2 while preserving PUBLISHED v1
    v2 = service.revise_published_roster(v1.id)
    assert v2.id != v1.id
    assert v2.version == 2
    assert v2.parent_roster_id == v1.id
    assert v2.status == "VALID"
    assert db_session.get(Roster, v1.id).status == "PUBLISHED"

    # 4. Mark multi-brand owner unavailable on Dec 10 (Thursday) in DRAFT v2
    v2 = service.mark_employee_unavailable(
        v2.id, emp_multi.id, date(2026, 12, 10), date(2026, 12, 10), "Medical emergency"
    )
    assert v2.status == "HAS_CONFLICTS"
    assert v2.hard_conflict_count == 3  # 2 UNCOVERED_PROCESS + 1 MULTI_BRAND_GAP

    conflicts = RosterConflict.query.filter_by(roster_id=v2.id).all()
    ctypes = {c.conflict_type for c in conflicts}
    assert "UNCOVERED_PROCESS" in ctypes
    assert "MULTI_BRAND_GAP" in ctypes

    # Publishing v2 must fail while mandatory conflicts exist
    with pytest.raises(PublishBlockedError):
        service.publish_roster(v2.id)

    # 5. VelvetSkin (p1) conflict has Arjun as validated resolution; PureBrew (p2) has none
    c_p1 = next(
        c for c in conflicts if c.conflict_type == "UNCOVERED_PROCESS" and c.brand_process_id == p1.id
    )
    c_p2 = next(
        c for c in conflicts if c.conflict_type == "UNCOVERED_PROCESS" and c.brand_process_id == p2.id
    )
    assert len(c_p1.suggested_resolutions) >= 1
    assert c_p1.suggested_resolutions[0]["employee_id"] == emp_backup.id
    assert c_p2.suggested_resolutions in (None, [])

    # Apply resolution for VelvetSkin -> resolves p1 (and clears MULTI_BRAND_GAP since only 1 brand remains short!)
    v2 = service.apply_conflict_resolution(v2.id, c_p1.id, suggestion_index=0)
    assert v2.hard_conflict_count == 1  # Only PureBrew remains uncovered
    assert db_session.get(Roster, v1.id).hard_conflict_count == 0


def test_historical_snapshot_reproducibility(db_session):
    """Mutating live pod/workload/shift/relieved_on after publish must not change historical validation."""
    _pod_a, pod_b, emp_multi, _emp_backup, b1, _b2, p1, _p2 = _seed_mini_org(db_session)
    service = RosterService()

    roster = service.generate_monthly_roster("2026-12")
    roster = service.publish_roster(roster.id)
    assert roster.hard_conflict_count == 0

    # Mutate master tables after publication
    b1.pod_id = pod_b.id
    p1.shift_start_time = time(22, 0)
    p1.shift_end_time = time(7, 0)
    emp_multi.relieved_on = date(2026, 12, 5)
    emp_multi.max_daily_workload = 0.25
    db_session.commit()

    # Re-validating historical roster reads snapshots, keeping 0 conflicts and original pod_id
    revalidated = service.validate_roster(roster.id)
    assert revalidated.hard_conflict_count == 0
    assert revalidated.process_snapshots[0].pod_name == "Pod Alpha"


def test_failed_manual_edit_rolls_back_cleanly(db_session):
    """Rejected manual edit reverts all allocation and day-status changes atomically."""
    _pod_a, _pod_b, emp_multi, emp_backup, _b1, _b2, p1, _p2 = _seed_mini_org(db_session)
    service = RosterService()

    roster = service.generate_monthly_roster("2026-12")
    dec_10 = date(2026, 12, 10)
    before_allocs = {
        (a.brand_process_id, a.employee_id)
        for a in RosterAllocation.query.filter_by(roster_id=roster.id, work_date=dec_10).all()
    }
    before_status = RosterEmployeeDay.query.filter_by(
        roster_id=roster.id, work_date=dec_10, employee_id=emp_multi.id
    ).first().day_status

    # Attempt removing emp_multi with reject_on_mandatory=True (creates UNCOVERED_PROCESS)
    with pytest.raises(ManualEditRejectedError):
        service.apply_manual_cell_edit(
            roster_id=roster.id,
            work_date=dec_10,
            brand_process_id=p1.id,
            action="REMOVE",
            employee_id=emp_multi.id,
            reject_on_mandatory=True,
        )

    after_allocs = {
        (a.brand_process_id, a.employee_id)
        for a in RosterAllocation.query.filter_by(roster_id=roster.id, work_date=dec_10).all()
    }
    after_status = RosterEmployeeDay.query.filter_by(
        roster_id=roster.id, work_date=dec_10, employee_id=emp_multi.id
    ).first().day_status

    assert after_allocs == before_allocs
    assert after_status == before_status


def test_stale_resolution_rejected_atomically(db_session):
    """Applying a resolution whose candidate became unavailable fails cleanly without partial edits."""
    _pod_a, _pod_b, emp_multi, emp_backup, _b1, _b2, p1, _p2 = _seed_mini_org(db_session)
    service = RosterService()

    roster = service.generate_monthly_roster("2026-12")
    dec_10 = date(2026, 12, 10)
    roster = service.mark_employee_unavailable(roster.id, emp_multi.id, dec_10, dec_10)

    c_p1 = RosterConflict.query.filter_by(
        roster_id=roster.id, conflict_type="UNCOVERED_PROCESS", brand_process_id=p1.id
    ).first()
    assert len(c_p1.suggested_resolutions) == 1

    # Now Arjun also becomes unavailable on Dec 10, making the old suggestion stale
    roster = service.mark_employee_unavailable(roster.id, emp_backup.id, dec_10, dec_10)
    c_p1_updated = RosterConflict.query.filter_by(
        roster_id=roster.id, conflict_type="UNCOVERED_PROCESS", brand_process_id=p1.id
    ).first()

    with pytest.raises(ResolutionInvalidError):
        service.apply_conflict_resolution(roster.id, c_p1_updated.id, suggestion_index=0)
