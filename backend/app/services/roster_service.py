"""Transactional roster service connecting SQLAlchemy models with the scheduling core."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func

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
from app.scheduling.calendar_resolver import get_month_dates
from app.scheduling.conflict_validator import ConflictValidator
from app.scheduling.monthly_planner import MonthlyPlanner
from app.scheduling.resolution_advisor import ResolutionAdvisor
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


class RosterServiceError(Exception):
    """Base domain error for roster operations."""


class RosterImmutableError(RosterServiceError):
    """Raised when attempting direct mutation on a PUBLISHED roster."""


class PublishBlockedError(RosterServiceError):
    """Raised when publishing a roster with unresolved MANDATORY conflicts."""


class ManualEditRejectedError(RosterServiceError):
    """Raised when a manual edit fails strict validation and rolls back."""


class ResolutionInvalidError(RosterServiceError):
    """Raised when a resolution suggestion is stale or would introduce mandatory conflicts."""


class RosterService:
    """Orchestrates snapshot persistence, validation, revisions, edits, and publishing."""

    def __init__(self) -> None:
        self.planner = MonthlyPlanner()
        self.validator = ConflictValidator()
        self.advisor = ResolutionAdvisor()

    @staticmethod
    def _prev_month_str(roster_month: str) -> str:
        year, month = map(int, roster_month.split("-"))
        if month == 1:
            return f"{year - 1}-12"
        return f"{year}-{month - 1:02d}"

    def _load_prior_month_context(self, roster_month: str) -> PriorMonthContext | None:
        prev_month = self._prev_month_str(roster_month)
        prev_roster = (
            Roster.query.filter_by(roster_month=prev_month, status="PUBLISHED")
            .order_by(Roster.version.desc())
            .first()
        )
        if prev_roster is None:
            return None

        p_year, p_month = map(int, prev_month.split("-"))
        prev_dates = get_month_dates(p_year, p_month)
        last_date = prev_dates[-1]

        # Trailing working streak per employee ending on last_date
        emp_days = RosterEmployeeDay.query.filter_by(roster_id=prev_roster.id).all()
        status_by_emp_date = {
            (ed.employee_id, ed.work_date): ed.day_status for ed in emp_days
        }
        emp_ids = {ed.employee_id for ed in emp_days}

        trailing_streaks: dict[int, int] = {}
        iso_week_offs: dict[tuple[int, tuple[int, int]], int] = defaultdict(int)

        for emp_id in emp_ids:
            streak = 0
            for d in reversed(prev_dates):
                if status_by_emp_date.get((emp_id, d)) == "WORKING":
                    streak += 1
                else:
                    break
            trailing_streaks[emp_id] = streak

            # Count weekly offs in the trailing ISO week if it overlaps the next month
            last_iso = (last_date.isocalendar()[0], last_date.isocalendar()[1])
            for d in prev_dates[-6:]:
                d_iso = (d.isocalendar()[0], d.isocalendar()[1])
                if d_iso == last_iso and status_by_emp_date.get((emp_id, d)) == "WEEKLY_OFF":
                    iso_week_offs[(emp_id, last_iso)] += 1
            # Ensure key exists for the boundary ISO week even if 0 offs were taken in prev month
            if last_date.weekday() != 6:  # Not Sunday => week continues into next month
                iso_week_offs.setdefault((emp_id, last_iso), 0)

        last_allocs = RosterAllocation.query.filter_by(
            roster_id=prev_roster.id, work_date=last_date
        ).all()
        last_windows: dict[int, list[tuple]] = defaultdict(list)
        for a in last_allocs:
            last_windows[a.employee_id].append((a.shift_start_time, a.shift_end_time))

        return PriorMonthContext(
            trailing_working_streaks=trailing_streaks,
            last_day_shift_windows=dict(last_windows),
            iso_week_offs_taken=dict(iso_week_offs),
        )

    @staticmethod
    def _load_snapshots_for_roster(roster: Roster):
        """Load immutable snapshotted specs and daily state for reproducible validation."""
        p_year, p_month = map(int, roster.roster_month.split("-"))
        month_dates = get_month_dates(p_year, p_month)

        processes: dict[int, ProcessSpec] = {}
        for ps in RosterProcessSnapshot.query.filter_by(roster_id=roster.id).all():
            processes[ps.brand_process_id] = ProcessSpec(
                brand_process_id=ps.brand_process_id,
                brand_id=ps.brand_id,
                pod_id=ps.pod_id,
                pod_name=ps.pod_name,
                brand_code=ps.brand_code,
                brand_name=ps.brand_name,
                process_name=ps.process_name,
                resource_model=ps.resource_model,
                holiday_region=ps.holiday_region,
                operating_rule=ps.operating_rule,
                custom_operating_days=(
                    tuple(ps.custom_operating_days)
                    if ps.custom_operating_days
                    else None
                ),
                observe_public_holidays=ps.observe_public_holidays,
                shift_type=ps.shift_type,
                shift_start_time=ps.shift_start_time,
                shift_end_time=ps.shift_end_time,
                min_staff_weekday=ps.min_staff_weekday,
                min_staff_weekend=ps.min_staff_weekend,
                min_staff_holiday=ps.min_staff_holiday,
                is_active=True,
            )

        employees: dict[int, EmployeeSpec] = {}
        for es in RosterEmployeeSnapshot.query.filter_by(roster_id=roster.id).all():
            employees[es.employee_id] = EmployeeSpec(
                employee_id=es.employee_id,
                employee_code=es.employee_code,
                full_name=es.full_name,
                role_title=es.role_title,
                pod_id=es.pod_id,
                weekly_off_type=es.weekly_off_type,
                fixed_weekly_offs=tuple(es.fixed_weekly_offs or ()),
                required_weekly_offs_per_week=es.required_weekly_offs_per_week,
                preferred_weekly_offs=tuple(es.preferred_weekly_offs or ()),
                preferred_shift=es.preferred_shift,
                max_daily_workload=float(es.max_daily_workload),
                preferred_max_brands_per_day=es.preferred_max_brands_per_day,
                is_rosterable=es.is_rosterable,
                is_active=es.is_active,
                joined_on=es.joined_on,
                relieved_on=es.relieved_on,
            )

        assignments = [
            AssignmentSpec(
                employee_id=asnap.employee_id,
                brand_process_id=asnap.brand_process_id,
                assignment_role=asnap.assignment_role,
                workload_weight=float(asnap.workload_weight),
                priority_rank=asnap.priority_rank,
                is_active=True,
            )
            for asnap in RosterAssignmentSnapshot.query.filter_by(
                roster_id=roster.id
            ).all()
        ]

        process_days = {
            (rpd.work_date, rpd.brand_process_id): ProcessDayStatus(
                work_date=rpd.work_date,
                brand_process_id=rpd.brand_process_id,
                is_operating=rpd.is_operating,
                closed_reason=rpd.closed_reason,
                holiday_name=rpd.holiday_name,
                required_min_staff=rpd.required_min_staff,
            )
            for rpd in RosterProcessDay.query.filter_by(roster_id=roster.id).all()
        }

        employee_days = {
            (red.work_date, red.employee_id): EmployeeDayState(
                work_date=red.work_date,
                employee_id=red.employee_id,
                day_status=red.day_status,
                off_source=red.off_source,
                is_manual_override=red.is_manual_override,
                notes=red.notes,
            )
            for red in RosterEmployeeDay.query.filter_by(roster_id=roster.id).all()
        }

        allocations = [
            AllocationItem(
                work_date=ra.work_date,
                brand_process_id=ra.brand_process_id,
                employee_id=ra.employee_id,
                workload_used=float(ra.workload_used),
                shift_start_time=ra.shift_start_time,
                shift_end_time=ra.shift_end_time,
                allocation_source=ra.allocation_source,
                is_backup_allocation=ra.is_backup_allocation,
            )
            for ra in RosterAllocation.query.filter_by(roster_id=roster.id).all()
        ]

        return (
            month_dates,
            processes,
            employees,
            assignments,
            process_days,
            employee_days,
            allocations,
        )

    def _revalidate_and_persist_conflicts(self, roster: Roster) -> list[ConflictItem]:
        """Re-validate roster strictly from snapshots and replace persisted conflicts."""
        (
            month_dates,
            processes,
            employees,
            assignments,
            process_days,
            employee_days,
            allocations,
        ) = self._load_snapshots_for_roster(roster)
        prior_context = self._load_prior_month_context(roster.roster_month)

        conflicts = self.validator.validate(
            month_dates=month_dates,
            processes=processes,
            employees=employees,
            assignments=assignments,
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
                    processes=processes,
                    employees=employees,
                    assignments=assignments,
                    process_days=process_days,
                    employee_days=employee_days,
                    allocations=allocations,
                    baseline_conflicts=conflicts,
                    prior_context=prior_context,
                )

        RosterConflict.query.filter_by(roster_id=roster.id).delete()
        for c in conflicts:
            db.session.add(
                RosterConflict(
                    roster_id=roster.id,
                    conflict_date=c.conflict_date,
                    severity=c.severity,
                    conflict_type=c.conflict_type,
                    brand_id=c.brand_id,
                    brand_process_id=c.brand_process_id,
                    employee_id=c.employee_id,
                    message=c.message,
                    suggested_resolutions=c.suggested_resolutions or None,
                    is_resolved=c.is_resolved,
                )
            )

        roster.hard_conflict_count = sum(
            1 for c in conflicts if c.severity == "MANDATORY"
        )
        roster.soft_warning_count = sum(
            1 for c in conflicts if c.severity == "PREFERENCE"
        )
        roster.status = "VALID" if roster.hard_conflict_count == 0 else "HAS_CONFLICTS"
        return conflicts

    def generate_monthly_roster(
        self, roster_month: str, generated_by: str = "Operations Manager"
    ) -> Roster:
        """Generate a new versioned monthly roster with full historical snapshots."""
        year, month = map(int, roster_month.split("-"))

        try:
            # Lock existing month versions to allocate next version safely
            max_ver = (
                db.session.query(func.max(Roster.version))
                .filter(Roster.roster_month == roster_month)
                .with_for_update()
                .scalar()
            )
            next_version = (max_ver or 0) + 1

            pods_by_id = {p.id: p for p in Pod.query.all()}
            brands_by_id = {b.id: b for b in Brand.query.filter_by(is_active=True).all()}

            db_processes = BrandProcess.query.filter_by(is_active=True).all()
            process_specs: list[ProcessSpec] = []
            for bp in db_processes:
                brand = brands_by_id.get(bp.brand_id)
                if brand is None:
                    continue
                pod = pods_by_id[brand.pod_id]
                process_specs.append(
                    ProcessSpec(
                        brand_process_id=bp.id,
                        brand_id=brand.id,
                        pod_id=pod.id,
                        pod_name=pod.name,
                        brand_code=brand.brand_code,
                        brand_name=brand.name,
                        process_name=bp.process_name,
                        resource_model=brand.resource_model,
                        holiday_region=brand.holiday_region,
                        operating_rule=bp.operating_rule,
                        custom_operating_days=(
                            tuple(bp.custom_operating_days)
                            if bp.custom_operating_days
                            else None
                        ),
                        observe_public_holidays=bp.observe_public_holidays,
                        shift_type=bp.shift_type,
                        shift_start_time=bp.shift_start_time,
                        shift_end_time=bp.shift_end_time,
                        min_staff_weekday=bp.min_staff_weekday,
                        min_staff_weekend=bp.min_staff_weekend,
                        min_staff_holiday=bp.min_staff_holiday,
                        is_active=bp.is_active,
                    )
                )

            db_employees = Employee.query.filter_by(is_active=True).all()
            employee_specs = [
                EmployeeSpec(
                    employee_id=e.id,
                    employee_code=e.employee_code,
                    full_name=e.full_name,
                    role_title=e.role_title,
                    pod_id=e.pod_id,
                    weekly_off_type=e.weekly_off_type,
                    fixed_weekly_offs=tuple(e.fixed_weekly_offs or ()),
                    required_weekly_offs_per_week=e.required_weekly_offs_per_week,
                    preferred_weekly_offs=tuple(e.preferred_weekly_offs or ()),
                    preferred_shift=e.preferred_shift,
                    max_daily_workload=float(e.max_daily_workload),
                    preferred_max_brands_per_day=e.preferred_max_brands_per_day,
                    is_rosterable=e.is_rosterable,
                    is_active=e.is_active,
                    joined_on=e.joined_on,
                    relieved_on=e.relieved_on,
                )
                for e in db_employees
            ]

            db_asgns = EmployeeProcessAssignment.query.filter_by(is_active=True).all()
            asgn_specs = [
                AssignmentSpec(
                    employee_id=a.employee_id,
                    brand_process_id=a.brand_process_id,
                    assignment_role=a.assignment_role,
                    workload_weight=float(a.workload_weight),
                    priority_rank=a.priority_rank,
                    is_active=a.is_active,
                )
                for a in db_asgns
            ]

            holidays = [
                HolidaySpec(
                    holiday_date=h.holiday_date, name=h.name, region=h.region
                )
                for h in PublicHoliday.query.all()
            ]
            time_offs = [
                TimeOffSpec(
                    employee_id=t.employee_id,
                    off_type=t.off_type,
                    start_date=t.start_date,
                    end_date=t.end_date,
                    status=t.status,
                )
                for t in EmployeeTimeOff.query.filter_by(status="APPROVED").all()
            ]

            prior_context = self._load_prior_month_context(roster_month)
            result = self.planner.generate(
                year=year,
                month=month,
                processes=process_specs,
                employees=employee_specs,
                assignments=asgn_specs,
                holidays=holidays,
                time_offs=time_offs,
                prior_context=prior_context,
            )

            roster = Roster(
                roster_month=roster_month,
                version=next_version,
                status=result.status,
                hard_conflict_count=result.hard_conflict_count,
                soft_warning_count=result.soft_warning_count,
                generated_by=generated_by,
            )
            db.session.add(roster)
            db.session.flush()

            for ps in process_specs:
                db.session.add(
                    RosterProcessSnapshot(
                        roster_id=roster.id,
                        brand_process_id=ps.brand_process_id,
                        brand_id=ps.brand_id,
                        pod_id=ps.pod_id,
                        pod_name=ps.pod_name,
                        brand_code=ps.brand_code,
                        brand_name=ps.brand_name,
                        process_name=ps.process_name,
                        resource_model=ps.resource_model,
                        holiday_region=ps.holiday_region,
                        operating_rule=ps.operating_rule,
                        custom_operating_days=(
                            list(ps.custom_operating_days)
                            if ps.custom_operating_days
                            else None
                        ),
                        observe_public_holidays=ps.observe_public_holidays,
                        shift_type=ps.shift_type,
                        shift_start_time=ps.shift_start_time,
                        shift_end_time=ps.shift_end_time,
                        min_staff_weekday=ps.min_staff_weekday,
                        min_staff_weekend=ps.min_staff_weekend,
                        min_staff_holiday=ps.min_staff_holiday,
                    )
                )

            for es in employee_specs:
                db.session.add(
                    RosterEmployeeSnapshot(
                        roster_id=roster.id,
                        employee_id=es.employee_id,
                        employee_code=es.employee_code,
                        full_name=es.full_name,
                        role_title=es.role_title,
                        pod_id=es.pod_id,
                        weekly_off_type=es.weekly_off_type,
                        fixed_weekly_offs=list(es.fixed_weekly_offs) or None,
                        required_weekly_offs_per_week=es.required_weekly_offs_per_week,
                        preferred_weekly_offs=list(es.preferred_weekly_offs) or None,
                        preferred_shift=es.preferred_shift,
                        max_daily_workload=es.max_daily_workload,
                        preferred_max_brands_per_day=es.preferred_max_brands_per_day,
                        is_rosterable=es.is_rosterable,
                        is_active=es.is_active,
                        joined_on=es.joined_on,
                        relieved_on=es.relieved_on,
                    )
                )

            active_proc_ids = {ps.brand_process_id for ps in process_specs}
            active_emp_ids = {es.employee_id for es in employee_specs}
            for asgn in asgn_specs:
                if (
                    asgn.brand_process_id in active_proc_ids
                    and asgn.employee_id in active_emp_ids
                ):
                    db.session.add(
                        RosterAssignmentSnapshot(
                            roster_id=roster.id,
                            employee_id=asgn.employee_id,
                            brand_process_id=asgn.brand_process_id,
                            assignment_role=asgn.assignment_role,
                            workload_weight=asgn.workload_weight,
                            priority_rank=asgn.priority_rank,
                        )
                    )

            for pday in result.process_days.values():
                db.session.add(
                    RosterProcessDay(
                        roster_id=roster.id,
                        work_date=pday.work_date,
                        brand_process_id=pday.brand_process_id,
                        is_operating=pday.is_operating,
                        closed_reason=pday.closed_reason,
                        holiday_name=pday.holiday_name,
                        required_min_staff=pday.required_min_staff,
                    )
                )

            for eday in result.employee_days.values():
                db.session.add(
                    RosterEmployeeDay(
                        roster_id=roster.id,
                        work_date=eday.work_date,
                        employee_id=eday.employee_id,
                        day_status=eday.day_status,
                        off_source=eday.off_source,
                        is_manual_override=eday.is_manual_override,
                        notes=eday.notes,
                    )
                )

            for alloc in result.allocations:
                db.session.add(
                    RosterAllocation(
                        roster_id=roster.id,
                        work_date=alloc.work_date,
                        brand_process_id=alloc.brand_process_id,
                        employee_id=alloc.employee_id,
                        workload_used=alloc.workload_used,
                        shift_start_time=alloc.shift_start_time,
                        shift_end_time=alloc.shift_end_time,
                        allocation_source=alloc.allocation_source,
                        is_backup_allocation=alloc.is_backup_allocation,
                    )
                )

            for c in result.conflicts:
                db.session.add(
                    RosterConflict(
                        roster_id=roster.id,
                        conflict_date=c.conflict_date,
                        severity=c.severity,
                        conflict_type=c.conflict_type,
                        brand_id=c.brand_id,
                        brand_process_id=c.brand_process_id,
                        employee_id=c.employee_id,
                        message=c.message,
                        suggested_resolutions=c.suggested_resolutions or None,
                        is_resolved=c.is_resolved,
                    )
                )

            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise

    def validate_roster(self, roster_id: int) -> Roster:
        """Re-validate an existing roster strictly from its immutable snapshots."""
        try:
            roster = (
                Roster.query.filter_by(id=roster_id).with_for_update().first_or_404()
            )
            self._revalidate_and_persist_conflicts(roster)
            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise

    def publish_roster(self, roster_id: int) -> Roster:
        """Publish a roster strictly blocking any unresolved MANDATORY conflicts."""
        try:
            roster = (
                Roster.query.filter_by(id=roster_id).with_for_update().first_or_404()
            )
            if roster.status == "PUBLISHED":
                return roster

            self._revalidate_and_persist_conflicts(roster)
            if roster.hard_conflict_count > 0:
                db.session.commit()
                raise PublishBlockedError(
                    f"Cannot publish roster {roster.roster_month} v{roster.version}: "
                    f"{roster.hard_conflict_count} unresolved mandatory conflict(s)."
                )

            roster.status = "PUBLISHED"
            roster.published_at = datetime.now(timezone.utc)
            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise

    def revise_published_roster(
        self, published_roster_id: int, generated_by: str = "Operations Manager"
    ) -> Roster:
        """Fork a PUBLISHED roster into a new immutable-safe DRAFT version."""
        try:
            source = (
                Roster.query.filter_by(id=published_roster_id)
                .with_for_update()
                .first_or_404()
            )
            max_ver = (
                db.session.query(func.max(Roster.version))
                .filter(Roster.roster_month == source.roster_month)
                .with_for_update()
                .scalar()
            )
            draft = Roster(
                roster_month=source.roster_month,
                version=(max_ver or source.version) + 1,
                parent_roster_id=source.id,
                status="DRAFT",
                hard_conflict_count=source.hard_conflict_count,
                soft_warning_count=source.soft_warning_count,
                generated_by=generated_by,
            )
            db.session.add(draft)
            db.session.flush()

            for ps in RosterProcessSnapshot.query.filter_by(roster_id=source.id).all():
                db.session.add(
                    RosterProcessSnapshot(
                        roster_id=draft.id,
                        brand_process_id=ps.brand_process_id,
                        brand_id=ps.brand_id,
                        pod_id=ps.pod_id,
                        pod_name=ps.pod_name,
                        brand_code=ps.brand_code,
                        brand_name=ps.brand_name,
                        process_name=ps.process_name,
                        resource_model=ps.resource_model,
                        holiday_region=ps.holiday_region,
                        operating_rule=ps.operating_rule,
                        custom_operating_days=ps.custom_operating_days,
                        observe_public_holidays=ps.observe_public_holidays,
                        shift_type=ps.shift_type,
                        shift_start_time=ps.shift_start_time,
                        shift_end_time=ps.shift_end_time,
                        min_staff_weekday=ps.min_staff_weekday,
                        min_staff_weekend=ps.min_staff_weekend,
                        min_staff_holiday=ps.min_staff_holiday,
                    )
                )

            for es in RosterEmployeeSnapshot.query.filter_by(roster_id=source.id).all():
                db.session.add(
                    RosterEmployeeSnapshot(
                        roster_id=draft.id,
                        employee_id=es.employee_id,
                        employee_code=es.employee_code,
                        full_name=es.full_name,
                        role_title=es.role_title,
                        pod_id=es.pod_id,
                        weekly_off_type=es.weekly_off_type,
                        fixed_weekly_offs=es.fixed_weekly_offs,
                        required_weekly_offs_per_week=es.required_weekly_offs_per_week,
                        preferred_weekly_offs=es.preferred_weekly_offs,
                        preferred_shift=es.preferred_shift,
                        max_daily_workload=es.max_daily_workload,
                        preferred_max_brands_per_day=es.preferred_max_brands_per_day,
                        is_rosterable=es.is_rosterable,
                        is_active=es.is_active,
                        joined_on=es.joined_on,
                        relieved_on=es.relieved_on,
                    )
                )

            for asnap in RosterAssignmentSnapshot.query.filter_by(
                roster_id=source.id
            ).all():
                db.session.add(
                    RosterAssignmentSnapshot(
                        roster_id=draft.id,
                        employee_id=asnap.employee_id,
                        brand_process_id=asnap.brand_process_id,
                        assignment_role=asnap.assignment_role,
                        workload_weight=asnap.workload_weight,
                        priority_rank=asnap.priority_rank,
                    )
                )

            for rpd in RosterProcessDay.query.filter_by(roster_id=source.id).all():
                db.session.add(
                    RosterProcessDay(
                        roster_id=draft.id,
                        work_date=rpd.work_date,
                        brand_process_id=rpd.brand_process_id,
                        is_operating=rpd.is_operating,
                        closed_reason=rpd.closed_reason,
                        holiday_name=rpd.holiday_name,
                        required_min_staff=rpd.required_min_staff,
                    )
                )

            for red in RosterEmployeeDay.query.filter_by(roster_id=source.id).all():
                db.session.add(
                    RosterEmployeeDay(
                        roster_id=draft.id,
                        work_date=red.work_date,
                        employee_id=red.employee_id,
                        day_status=red.day_status,
                        off_source=red.off_source,
                        is_manual_override=red.is_manual_override,
                        notes=red.notes,
                    )
                )

            for ra in RosterAllocation.query.filter_by(roster_id=source.id).all():
                db.session.add(
                    RosterAllocation(
                        roster_id=draft.id,
                        work_date=ra.work_date,
                        brand_process_id=ra.brand_process_id,
                        employee_id=ra.employee_id,
                        workload_used=ra.workload_used,
                        shift_start_time=ra.shift_start_time,
                        shift_end_time=ra.shift_end_time,
                        allocation_source=ra.allocation_source,
                        is_backup_allocation=ra.is_backup_allocation,
                    )
                )

            db.session.flush()
            self._revalidate_and_persist_conflicts(draft)
            db.session.commit()
            return draft
        except Exception:
            db.session.rollback()
            raise

    def apply_manual_cell_edit(
        self,
        roster_id: int,
        work_date: date,
        brand_process_id: int,
        action: str,
        employee_id: int,
        replace_employee_id: int | None = None,
        reject_on_mandatory: bool = False,
    ) -> Roster:
        """Atomically edit a roster cell; rejects PUBLISHED rosters and rolls back on failure."""
        try:
            roster = (
                Roster.query.filter_by(id=roster_id).with_for_update().first_or_404()
            )
            if roster.status == "PUBLISHED":
                raise RosterImmutableError(
                    "Published roster is immutable; create a new DRAFT revision first."
                )

            proc_snap = RosterProcessSnapshot.query.filter_by(
                roster_id=roster.id, brand_process_id=brand_process_id
            ).first()
            if proc_snap is None:
                raise ManualEditRejectedError("Process not found in roster snapshot.")

            # Preserve pre-existing mandatory conflicts as the baseline.
            baseline_mandatory = {
                (
                    c.conflict_date,
                    c.conflict_type,
                    c.brand_id,
                    c.brand_process_id,
                    c.employee_id,
                )
                for c in RosterConflict.query.filter_by(
                    roster_id=roster.id, severity="MANDATORY"
                ).all()
            }

            if action in ("REMOVE", "REPLACE"):
                target_emp = (
                    replace_employee_id if action == "REPLACE" else employee_id
                )
                if target_emp is None:
                    raise ManualEditRejectedError("Target employee_id required.")
                existing = RosterAllocation.query.filter_by(
                    roster_id=roster.id,
                    work_date=work_date,
                    brand_process_id=brand_process_id,
                    employee_id=target_emp,
                ).first()
                if existing is not None:
                    db.session.delete(existing)
                    db.session.flush()
                    remaining_today = RosterAllocation.query.filter_by(
                        roster_id=roster.id,
                        work_date=work_date,
                        employee_id=target_emp,
                    ).count()
                    if remaining_today == 0:
                        ed = RosterEmployeeDay.query.filter_by(
                            roster_id=roster.id,
                            work_date=work_date,
                            employee_id=target_emp,
                        ).first()
                        if ed is not None and ed.day_status == "WORKING":
                            ed.day_status = "IDLE_AVAILABLE"
                            ed.is_manual_override = True

            if action in ("ADD", "REPLACE"):
                asgn_snap = RosterAssignmentSnapshot.query.filter_by(
                    roster_id=roster.id,
                    employee_id=employee_id,
                    brand_process_id=brand_process_id,
                ).first()
                weight = float(asgn_snap.workload_weight) if asgn_snap else 1.00
                is_backup = bool(asgn_snap and asgn_snap.assignment_role == "SECONDARY")

                db.session.add(
                    RosterAllocation(
                        roster_id=roster.id,
                        work_date=work_date,
                        brand_process_id=brand_process_id,
                        employee_id=employee_id,
                        workload_used=weight,
                        shift_start_time=proc_snap.shift_start_time,
                        shift_end_time=proc_snap.shift_end_time,
                        allocation_source="MANUAL",
                        is_backup_allocation=is_backup,
                    )
                )
                ed = RosterEmployeeDay.query.filter_by(
                    roster_id=roster.id,
                    work_date=work_date,
                    employee_id=employee_id,
                ).first()
                if ed is not None and ed.day_status == "IDLE_AVAILABLE":
                    ed.day_status = "WORKING"
                    ed.is_manual_override = True

            db.session.flush()
            conflicts = self._revalidate_and_persist_conflicts(roster)

            new_mandatory = [
                c
                for c in conflicts
                if c.severity == "MANDATORY"
                and (
                    c.conflict_date,
                    c.conflict_type,
                    c.brand_id,
                    c.brand_process_id,
                    c.employee_id,
                ) not in baseline_mandatory
            ]

            if reject_on_mandatory and new_mandatory:
                raise ManualEditRejectedError(
                    f"Manual edit rejected: {len(new_mandatory)} new mandatory conflict(s) introduced."
                )

            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise

    def mark_employee_unavailable(
        self,
        roster_id: int,
        employee_id: int,
        start_date: date,
        end_date: date,
        reason: str | None = None,
    ) -> Roster:
        """Mark an employee unavailable on a DRAFT roster and detect resulting gaps."""
        try:
            roster = (
                Roster.query.filter_by(id=roster_id).with_for_update().first_or_404()
            )
            if roster.status == "PUBLISHED":
                raise RosterImmutableError(
                    "Published roster is immutable; create a new DRAFT revision first."
                )

            db.session.add(
                EmployeeTimeOff(
                    employee_id=employee_id,
                    off_type="EMERGENCY_UNAVAILABLE",
                    start_date=start_date,
                    end_date=end_date,
                    status="APPROVED",
                    reason=reason or "Post-generation unavailability",
                )
            )

            cursor = start_date
            while cursor <= end_date:
                RosterAllocation.query.filter_by(
                    roster_id=roster.id, work_date=cursor, employee_id=employee_id
                ).delete()
                ed = RosterEmployeeDay.query.filter_by(
                    roster_id=roster.id, work_date=cursor, employee_id=employee_id
                ).first()
                if ed is not None:
                    ed.day_status = "UNAVAILABLE"
                    ed.off_source = "TIME_OFF"
                    ed.is_manual_override = True
                    ed.notes = reason
                cursor += timedelta(days=1)

            db.session.flush()
            self._revalidate_and_persist_conflicts(roster)
            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise

    def apply_conflict_resolution(
        self, roster_id: int, conflict_id: int, suggestion_index: int = 0
    ) -> Roster:
        """Validate and apply a suggested resolution inside an atomic transaction."""
        try:
            roster = (
                Roster.query.filter_by(id=roster_id).with_for_update().first_or_404()
            )
            if roster.status == "PUBLISHED":
                raise RosterImmutableError(
                    "Published roster is immutable; create a new DRAFT revision first."
                )

            conflict_row = RosterConflict.query.filter_by(
                id=conflict_id, roster_id=roster.id
            ).first_or_404()

            (
                month_dates,
                processes,
                employees,
                assignments,
                process_days,
                employee_days,
                allocations,
            ) = self._load_snapshots_for_roster(roster)
            prior_context = self._load_prior_month_context(roster.roster_month)
            baseline_conflicts = self.validator.validate(
                month_dates=month_dates,
                processes=processes,
                employees=employees,
                assignments=assignments,
                process_days=process_days,
                employee_days=employee_days,
                allocations=allocations,
                prior_context=prior_context,
            )

            matching = [
                c
                for c in baseline_conflicts
                if c.conflict_date == conflict_row.conflict_date
                and c.conflict_type == conflict_row.conflict_type
                and c.brand_process_id == conflict_row.brand_process_id
            ]
            if not matching:
                raise ResolutionInvalidError("Conflict is no longer active.")

            fresh_suggestions = self.advisor.suggest_for_conflict(
                conflict=matching[0],
                month_dates=month_dates,
                processes=processes,
                employees=employees,
                assignments=assignments,
                process_days=process_days,
                employee_days=employee_days,
                allocations=allocations,
                baseline_conflicts=baseline_conflicts,
                prior_context=prior_context,
            )
            if suggestion_index >= len(fresh_suggestions):
                raise ResolutionInvalidError(
                    "Requested resolution suggestion is no longer valid under current roster state."
                )

            chosen = fresh_suggestions[suggestion_index]
            cand_emp_id = chosen["employee_id"]
            proc = processes[conflict_row.brand_process_id]
            target_date = conflict_row.conflict_date

            if chosen["action"] == "SWAP_ROTATIONAL_OFF":
                swap_date = date.fromisoformat(chosen["swap_off_to_date"])
                emp_snap = employees[cand_emp_id]
                if emp_snap.weekly_off_type == "FIXED":
                    raise ResolutionInvalidError("Cannot swap a FIXED weekly off.")

                old_off = RosterEmployeeDay.query.filter_by(
                    roster_id=roster.id, work_date=target_date, employee_id=cand_emp_id
                ).first()
                new_off = RosterEmployeeDay.query.filter_by(
                    roster_id=roster.id, work_date=swap_date, employee_id=cand_emp_id
                ).first()
                if old_off is None or new_off is None:
                    raise ResolutionInvalidError("Missing employee day records for swap.")
                old_off.day_status = "WORKING"
                old_off.off_source = "NONE"
                old_off.is_manual_override = True
                new_off.day_status = "WEEKLY_OFF"
                new_off.off_source = "ROTATIONAL"
                new_off.is_manual_override = True
            else:
                ed = RosterEmployeeDay.query.filter_by(
                    roster_id=roster.id, work_date=target_date, employee_id=cand_emp_id
                ).first()
                if ed is not None and ed.day_status == "IDLE_AVAILABLE":
                    ed.day_status = "WORKING"

            db.session.add(
                RosterAllocation(
                    roster_id=roster.id,
                    work_date=target_date,
                    brand_process_id=proc.brand_process_id,
                    employee_id=cand_emp_id,
                    workload_used=chosen["workload_weight"],
                    shift_start_time=proc.shift_start_time,
                    shift_end_time=proc.shift_end_time,
                    allocation_source="RESOLUTION",
                    is_backup_allocation=(chosen["assignment_role"] == "SECONDARY"),
                )
            )
            db.session.flush()
            self._revalidate_and_persist_conflicts(roster)
            db.session.commit()
            return roster
        except Exception:
            db.session.rollback()
            raise
