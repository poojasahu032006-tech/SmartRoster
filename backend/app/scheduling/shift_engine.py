"""Shift time-window compatibility, daily span, and inter-day rest engine."""

from datetime import date, datetime, time, timedelta


class ShiftEngine:
    """Validates shift overlaps, 12-hour daily span limit, and >=11h inter-day rest."""

    MIN_INTERDAY_REST_HOURS = 11.0
    MAX_DAILY_SPAN_HOURS = 12.0

    @staticmethod
    def to_interval(
        work_date: date, start_time: time, end_time: time
    ) -> tuple[datetime, datetime]:
        """Convert (work_date, start_time, end_time) to concrete [start, end) datetimes."""
        start_dt = datetime.combine(work_date, start_time)
        if end_time <= start_time:
            end_dt = datetime.combine(work_date + timedelta(days=1), end_time)
        else:
            end_dt = datetime.combine(work_date, end_time)
        return start_dt, end_dt

    def check_same_day_compatibility(
        self, intervals: list[tuple[datetime, datetime]]
    ) -> tuple[bool, str | None]:
        """
        Validate all shift windows assigned to an employee on a single date.

        - Identical (start_dt, end_dt) windows are allowed (concurrent multi-hatting).
        - Differing windows must not overlap and total span must not exceed 12 hours.
        """
        if len(intervals) <= 1:
            return True, None

        unique_windows = sorted(set(intervals), key=lambda item: (item[0], item[1]))
        if len(unique_windows) <= 1:
            return True, None

        for idx in range(len(unique_windows) - 1):
            _s1, e1 = unique_windows[idx]
            s2, _e2 = unique_windows[idx + 1]
            if s2 < e1:
                return (
                    False,
                    "Overlapping differing shift windows on the same date",
                )

        earliest_start = min(s for s, _ in unique_windows)
        latest_end = max(e for _, e in unique_windows)
        span_hours = (latest_end - earliest_start).total_seconds() / 3600.0
        if span_hours > self.MAX_DAILY_SPAN_HOURS:
            return (
                False,
                f"Combined daily shift span ({span_hours:.1f}h) exceeds {int(self.MAX_DAILY_SPAN_HOURS)}h",
            )

        return True, None

    def check_interday_rest(
        self,
        prev_day_intervals: list[tuple[datetime, datetime]],
        curr_day_intervals: list[tuple[datetime, datetime]],
    ) -> tuple[bool, float | None]:
        """Verify >= 11 hours of rest between previous day's latest end and current start."""
        if not prev_day_intervals or not curr_day_intervals:
            return True, None

        latest_prev_end = max(e for _, e in prev_day_intervals)
        earliest_curr_start = min(s for s, _ in curr_day_intervals)
        rest_hours = (earliest_curr_start - latest_prev_end).total_seconds() / 3600.0
        if rest_hours < self.MIN_INTERDAY_REST_HOURS:
            return False, rest_hours
        return True, rest_hours

    def check_compatibility(
        self,
        work_date: date,
        candidate_window: tuple[time, time],
        same_day_windows: list[tuple[time, time]],
        prev_day_windows: list[tuple[time, time]] | None = None,
        next_day_windows: list[tuple[time, time]] | None = None,
    ) -> tuple[bool, str | None]:
        """Check whether adding candidate_window on work_date passes all shift & rest rules."""
        cand_interval = self.to_interval(work_date, *candidate_window)
        all_same_day = [
            self.to_interval(work_date, s, e) for s, e in same_day_windows
        ] + [cand_interval]

        same_ok, same_reason = self.check_same_day_compatibility(all_same_day)
        if not same_ok:
            return False, same_reason

        if prev_day_windows:
            prev_date = work_date - timedelta(days=1)
            prev_intervals = [
                self.to_interval(prev_date, s, e) for s, e in prev_day_windows
            ]
            rest_ok, rest_hours = self.check_interday_rest(prev_intervals, all_same_day)
            if not rest_ok:
                return (
                    False,
                    f"Insufficient rest from prior day ({rest_hours:.1f}h < {int(self.MIN_INTERDAY_REST_HOURS)}h)",
                )

        if next_day_windows:
            next_date = work_date + timedelta(days=1)
            next_intervals = [
                self.to_interval(next_date, s, e) for s, e in next_day_windows
            ]
            rest_ok, rest_hours = self.check_interday_rest(all_same_day, next_intervals)
            if not rest_ok:
                return (
                    False,
                    f"Insufficient rest before next day ({rest_hours:.1f}h < {int(self.MIN_INTERDAY_REST_HOURS)}h)",
                )

        return True, None
