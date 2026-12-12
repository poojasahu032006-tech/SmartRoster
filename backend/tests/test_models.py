"""Day 1 unit tests verifying all 15 database tables, relationships, and constraints."""

from datetime import date, time
from pathlib import Path
import re
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Brand,
    BrandProcess,
    Employee,
    EmployeeProcessAssignment,
    EmployeeTimeOff,
    Pod,
    PublicHoliday,
    Roster,
    RosterAllocation,
    RosterAssignmentSnapshot,
    RosterConflict,
    RosterEmployeeDay,
    RosterEmployeeSnapshot,
    RosterProcessDay,
    RosterProcessSnapshot,
)
from app.models.roster import CONFLICT_SEVERITIES, CONFLICT_SEVERITY_MAP, CONFLICT_TYPES


def test_all_15_tables_created(app):
    """Verify all 12 core tables + 3 snapshot tables exist in metadata and DB."""
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    expected = {
        "pods",
        "employees",
        "brands",
        "brand_processes",
        "employee_process_assignments",
        "public_holidays",
        "employee_time_off",
        "rosters",
        "roster_process_snapshots",
        "roster_employee_snapshots",
        "roster_assignment_snapshots",
        "roster_process_days",
        "roster_employee_days",
        "roster_allocations",
        "roster_conflicts",
    }
    assert expected.issubset(tables)
    assert len(expected) == 15


def test_core_relationships_and_snapshot_models(db_session):
    """Create minimal related records across master, assignment, and snapshot tables."""
    pod = Pod(name="Pod Alpha", description="E-Commerce & Retail")
    db_session.add(pod)
    db_session.flush()

    emp = Employee(
        employee_code="EMP-001",
        full_name="Ananya Nair",
        email="ananya@smartroster.local",
        role_title="POD_LEAD",
        pod_id=pod.id,
        weekly_off_type="FIXED",
        fixed_weekly_offs=["SUN"],
        required_weekly_offs_per_week=1,
        preferred_shift="GENERAL",
        max_daily_workload=1.00,
        preferred_max_brands_per_day=2,
        is_rosterable=True,
        joined_on=date(2026, 1, 1),
    )
    db_session.add(emp)
    db_session.flush()

    pod.pod_lead_id = emp.id
    brand = Brand(
        brand_code="VELV",
        name="VelvetSkin",
        pod_id=pod.id,
        resource_model="SINGLE_RESOURCE",
        holiday_region="IN",
    )
    db_session.add(brand)
    db_session.flush()

    proc = BrandProcess(
        brand_id=brand.id,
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
    db_session.add(proc)
    db_session.flush()

    assignment = EmployeeProcessAssignment(
        employee_id=emp.id,
        brand_process_id=proc.id,
        assignment_role="PRIMARY",
        workload_weight=0.50,
        priority_rank=1,
    )
    db_session.add(assignment)

    roster = Roster(roster_month="2026-12", version=1, status="DRAFT")
    db_session.add(roster)
    db_session.flush()

    db_session.add(
        RosterProcessSnapshot(
            roster_id=roster.id,
            brand_process_id=proc.id,
            brand_id=brand.id,
            pod_id=pod.id,
            pod_name=pod.name,
            brand_code=brand.brand_code,
            brand_name=brand.name,
            process_name=proc.process_name,
            resource_model=brand.resource_model,
            holiday_region=brand.holiday_region,
            operating_rule=proc.operating_rule,
            observe_public_holidays=proc.observe_public_holidays,
            shift_type=proc.shift_type,
            shift_start_time=proc.shift_start_time,
            shift_end_time=proc.shift_end_time,
            min_staff_weekday=proc.min_staff_weekday,
            min_staff_weekend=proc.min_staff_weekend,
            min_staff_holiday=proc.min_staff_holiday,
        )
    )
    db_session.add(
        RosterEmployeeSnapshot(
            roster_id=roster.id,
            employee_id=emp.id,
            employee_code=emp.employee_code,
            full_name=emp.full_name,
            role_title=emp.role_title,
            pod_id=emp.pod_id,
            weekly_off_type=emp.weekly_off_type,
            fixed_weekly_offs=emp.fixed_weekly_offs,
            required_weekly_offs_per_week=emp.required_weekly_offs_per_week,
            preferred_weekly_offs=emp.preferred_weekly_offs,
            preferred_shift=emp.preferred_shift,
            max_daily_workload=emp.max_daily_workload,
            preferred_max_brands_per_day=emp.preferred_max_brands_per_day,
            is_rosterable=emp.is_rosterable,
            is_active=emp.is_active,
            joined_on=emp.joined_on,
            relieved_on=emp.relieved_on,
        )
    )
    db_session.add(
        RosterAssignmentSnapshot(
            roster_id=roster.id,
            employee_id=emp.id,
            brand_process_id=proc.id,
            assignment_role=assignment.assignment_role,
            workload_weight=assignment.workload_weight,
            priority_rank=assignment.priority_rank,
        )
    )
    db_session.add(
        RosterProcessDay(
            roster_id=roster.id,
            work_date=date(2026, 12, 1),
            brand_process_id=proc.id,
            is_operating=True,
            closed_reason="NONE",
            required_min_staff=1,
        )
    )
    db_session.add(
        RosterEmployeeDay(
            roster_id=roster.id,
            work_date=date(2026, 12, 1),
            employee_id=emp.id,
            day_status="WORKING",
            off_source="NONE",
        )
    )
    db_session.add(
        RosterAllocation(
            roster_id=roster.id,
            work_date=date(2026, 12, 1),
            brand_process_id=proc.id,
            employee_id=emp.id,
            workload_used=0.50,
            shift_start_time=time(9, 0),
            shift_end_time=time(18, 0),
            allocation_source="AUTO",
            is_backup_allocation=False,
        )
    )
    db_session.commit()

    assert pod.lead.id == emp.id
    assert len(roster.process_snapshots) == 1
    assert roster.process_snapshots[0].pod_id == pod.id
    assert roster.process_snapshots[0].pod_name == "Pod Alpha"
    assert len(roster.employee_snapshots) == 1
    assert roster.employee_snapshots[0].is_active is True
    assert roster.employee_snapshots[0].joined_on == date(2026, 1, 1)
    assert roster.employee_snapshots[0].relieved_on is None
    assert len(roster.assignment_snapshots) == 1


def test_unique_and_check_constraints(db_session):
    """Verify unique roster month+version and check constraints are enforced."""
    db_session.add(Roster(roster_month="2026-12", version=1, status="DRAFT"))
    db_session.commit()

    db_session.add(Roster(roster_month="2026-12", version=1, status="DRAFT"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    pod = Pod(name="Pod Check")
    db_session.add(pod)
    db_session.flush()

    bad_emp = Employee(
        employee_code="EMP-999",
        full_name="Invalid Workload",
        email="bad@smartroster.local",
        role_title="EXEC",
        pod_id=pod.id,
        max_daily_workload=2.50,
        joined_on=date(2026, 1, 1),
    )
    db_session.add(bad_emp)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_conflict_enum_and_severity_map():
    """Confirm all 14 conflict types map cleanly and uniquely to MANDATORY/PREFERENCE."""
    expected_mandatory = {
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
    }
    expected_preference = {
        "CONSECUTIVE_DAYS_EXCEEDED",
        "PREFERENCE_VIOLATED",
    }
    expected_all = expected_mandatory | expected_preference

    assert set(CONFLICT_TYPES) == expected_all
    assert set(CONFLICT_SEVERITY_MAP.keys()) == set(CONFLICT_TYPES)
    assert set(CONFLICT_SEVERITY_MAP.values()).issubset(set(CONFLICT_SEVERITIES))

    for ctype in expected_mandatory:
        assert CONFLICT_SEVERITY_MAP[ctype] == "MANDATORY"
    for ctype in expected_preference:
        assert CONFLICT_SEVERITY_MAP[ctype] == "PREFERENCE"

    assert RosterConflict is not None
    assert PublicHoliday is not None
    assert EmployeeTimeOff is not None


def test_models_and_schema_sql_aligned(app):
    """Verify schema.sql tables, snapshot columns, and conflict enum align with ORM."""
    schema_path = Path(__file__).resolve().parent.parent / "schema.sql"
    sql_text = schema_path.read_text(encoding="utf-8")

    ddl_tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", sql_text))
    orm_tables = set(db.metadata.tables.keys())
    assert ddl_tables == orm_tables

    # Check new snapshot columns exist in both ORM metadata and schema.sql
    rps_cols = set(db.metadata.tables["roster_process_snapshots"].columns.keys())
    assert {"pod_id", "pod_name"}.issubset(rps_cols)
    assert "pod_id INT NOT NULL" in sql_text
    assert "pod_name VARCHAR(100) NOT NULL" in sql_text
    assert "CONSTRAINT fk_rps_pod FOREIGN KEY (pod_id) REFERENCES pods(id) ON DELETE RESTRICT" in sql_text

    res_cols = set(db.metadata.tables["roster_employee_snapshots"].columns.keys())
    assert {"joined_on", "relieved_on", "is_active"}.issubset(res_cols)
    assert "joined_on DATE NOT NULL" in sql_text
    assert "relieved_on DATE NULL" in sql_text
    assert "is_active BOOLEAN NOT NULL" in sql_text

    # Check conflict_type ENUM in schema.sql matches CONFLICT_TYPES
    enum_match = re.search(r"conflict_type ENUM\((.*?)\) NOT NULL", sql_text, re.DOTALL)
    assert enum_match is not None
    sql_conflict_types = set(re.findall(r"'([A-Z_]+)'", enum_match.group(1)))
    assert sql_conflict_types == set(CONFLICT_TYPES)
