"""Availability and response-time figures.

Availability = successful checks / (successful + failed). Check errors and periods
without data are excluded, and coverage says how much of the period was measured.
Counts are always summed before dividing, and sources are never mixed.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

from .models import DailyMonitoringSummary, MonitoringRecord
from .services import aggregate_raw, retention_boundary, start_of_day


@dataclass
class Totals:
    ok: int = 0
    failed: int = 0
    errors: int = 0
    response_sum: float = 0.0
    response_count: int = 0

    def add(self, row) -> None:
        self.ok += row["ok_count"]
        self.failed += row["failed_count"]
        self.errors += row["error_count"]
        self.response_sum += row["response_sum_ms"] or 0
        self.response_count += row["response_count"]

    @property
    def checks(self) -> int:
        return self.ok + self.failed

    @property
    def availability(self) -> float | None:
        return round(100 * self.ok / self.checks, 2) if self.checks else None

    @property
    def average_response_ms(self) -> float | None:
        if not self.response_count:
            return None
        return round(self.response_sum / self.response_count, 1)

    def as_dict(self) -> dict:
        return {
            "checks": self.checks, "successful": self.ok, "failed": self.failed,
            "errors": self.errors, "availability_pct": self.availability,
            "average_response_ms": self.average_response_ms,
        }


def daily_rows(device_ids, source: str, start: date, end: date) -> list[dict]:
    """Per-device daily counts for start..end inclusive."""
    boundary = retention_boundary()
    rows: list[dict] = []
    if start < boundary:
        rows += list(
            DailyMonitoringSummary.objects.filter(
                device_id__in=device_ids, source=source,
                day__gte=start, day__lte=min(end, boundary - timedelta(days=1)),
            ).values("device_id", "day", "source", "ok_count", "failed_count",
                     "error_count", "response_sum_ms", "response_count")
        )
    raw_start = max(start, boundary)
    if raw_start <= end:
        rows += list(
            aggregate_raw(
                MonitoringRecord.objects.filter(
                    device_id__in=device_ids, source=source,
                    checked_at__gte=start_of_day(raw_start),
                    checked_at__lt=start_of_day(end + timedelta(days=1)),
                )
            )
        )
    return rows


def totals(device_ids, source: str, start: date, end: date) -> Totals:
    result = Totals()
    for row in daily_rows(device_ids, source, start, end):
        result.add(row)
    return result


def totals_by(device_ids, source: str, start: date, end: date, key: str) -> dict:
    grouped: dict = defaultdict(Totals)
    for row in daily_rows(device_ids, source, start, end):
        grouped[row[key]].add(row)
    return grouped


def day_range(days: int) -> tuple[date, date]:
    end = timezone.localdate()
    return end - timedelta(days=days - 1), end


def daily_series(device_ids, source: str, days: int) -> list[dict]:
    start, end = day_range(days)
    grouped = totals_by(device_ids, source, start, end, "day")
    series = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        values = grouped.get(day, Totals())
        series.append({"day": day, **values.as_dict()})
    return series


def coverage_pct(checks: int, interval_seconds: int, start: date, end: date) -> float | None:
    seconds = (min(timezone.now(), start_of_day(end + timedelta(days=1)))
               - start_of_day(start)).total_seconds()
    expected = seconds / interval_seconds
    return round(min(100.0, 100 * checks / expected), 1) if expected >= 1 else None
