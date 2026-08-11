"""Extension 1 (SDE-1) — Business-day and month-end calendars.

Cron cannot say "the last Friday of the month" and it cannot say "not on a bank holiday".
Both are calendar facts, and the README puts calendars out of scope for the core precisely
because `Trigger` is where they belong: one abstract method, `next_fire_time(after)`, taking
the reference instant as an argument and reading no clock.

So this extension is two decorators and one new trigger, and **zero** changes to `JobScheduler`:

* `BusinessCalendar` — weekends plus a holiday set, the only calendar knowledge in the file.
* `SkipHolidays(inner)` — a firing that lands on a closed day is dropped; the job runs next
  time the market is open. Right for a report on data that does not exist on a closed day.
* `RollBackToBusinessDay(inner)` — a firing that lands on a closed day moves *earlier* to the
  preceding business day. Right for payroll: paying early is fine, paying late is not.
* `LastWeekdayOfMonthTrigger` — "last Friday of the month at 17:00", which no five-field cron
  expression can express.

The interesting bit is not the calendar arithmetic, it is that rolling *backwards* can produce
an instant that is already in the past relative to `after`. A trigger that returned it would
make the scheduler fire the same slot forever. The decorator detects that and asks the inner
trigger for the following occurrence instead; `test_rollback_cannot_go_backwards` in `main`
asserts it.

Client contract delta: none. These are `Trigger` implementations, so `add_job`, `run_pending`,
the heap key, the epoch and the idempotency log all behave exactly as documented. If you found
yourself editing `JobScheduler` to add a holiday check, the Strategy seam was not being used.

    python3 problems/job-scheduler/extension_1_business_days.py
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from solution import (
    CronTrigger,
    FakeClock,
    InvalidTriggerError,
    Job,
    JobScheduler,
    RunStatus,
    Trigger,
    _epoch,
    _fmt,
    advance_to,
)

MONDAY, FRIDAY, SATURDAY, SUNDAY = 0, 4, 5, 6


class BusinessCalendar:
    """Which days the business is open. The only place in this file that knows about holidays."""

    def __init__(self, holidays: frozenset[date] = frozenset(),
                 weekend: frozenset[int] = frozenset({SATURDAY, SUNDAY})) -> None:
        self.holidays = holidays
        self.weekend = weekend

    def is_open(self, day: date) -> bool:
        return day.weekday() not in self.weekend and day not in self.holidays


def _utc(moment: float) -> datetime:
    return datetime.fromtimestamp(moment, tz=timezone.utc)


class SkipHolidays(Trigger):
    """Decorator: drop any firing that lands on a closed day, keep the inner schedule otherwise.

    Composition rather than a subclass of `CronTrigger`, so it wraps *any* trigger — the daily
    cron below today, an interval or a month-end trigger tomorrow — without knowing how that
    trigger computes anything.
    """

    MAX_SKIPS = 400   # a calendar that closes for more than a year is a configuration bug

    def __init__(self, inner: Trigger, calendar: BusinessCalendar) -> None:
        self._inner = inner
        self._calendar = calendar

    def next_fire_time(self, after: float) -> float | None:
        cursor = after
        for _ in range(self.MAX_SKIPS):
            candidate = self._inner.next_fire_time(cursor)
            if candidate is None:
                return None
            if self._calendar.is_open(_utc(candidate).date()):
                return candidate
            cursor = candidate
        raise InvalidTriggerError(f"{self.description} found no open day within {self.MAX_SKIPS}")

    @property
    def description(self) -> str:
        return f"skip-holidays({self._inner.description})"


class RollBackToBusinessDay(Trigger):
    """Decorator: a firing on a closed day moves earlier, to the preceding business day.

    The trap this closes: rolling backwards can land *before* `after` — ask for the next firing
    at 18:00 on Thursday when Friday's payroll has already been rolled back to Thursday 17:00,
    and the naive answer is 17:00, an instant in the past that the scheduler would re-fire
    every pass forever. When that happens the occurrence is spent; we take the inner trigger's
    next one instead.
    """

    MAX_ROLL_DAYS = 10

    def __init__(self, inner: Trigger, calendar: BusinessCalendar) -> None:
        self._inner = inner
        self._calendar = calendar

    def _roll(self, moment: float) -> float:
        stamp = _utc(moment)
        for _ in range(self.MAX_ROLL_DAYS):
            if self._calendar.is_open(stamp.date()):
                return stamp.timestamp()
            stamp -= timedelta(days=1)
        raise InvalidTriggerError(f"{self.description}: no open day within {self.MAX_ROLL_DAYS}")

    def next_fire_time(self, after: float) -> float | None:
        cursor = after
        for _ in range(self.MAX_ROLL_DAYS + 2):
            candidate = self._inner.next_fire_time(cursor)
            if candidate is None:
                return None
            rolled = self._roll(candidate)
            if rolled > after:
                return rolled
            cursor = candidate          # rolled into the past: that occurrence is already spent
        return None

    @property
    def description(self) -> str:
        return f"roll-back({self._inner.description})"


class LastWeekdayOfMonthTrigger(Trigger):
    """"The last Friday of the month at 17:00" — a schedule no five-field cron can express.

    UTC, minute resolution, same as `CronTrigger`, and for the same reason: daylight saving is
    dodged here rather than solved.
    """

    def __init__(self, weekday: int, hour: int, minute: int = 0) -> None:
        if not 0 <= weekday <= 6:
            raise InvalidTriggerError("weekday must be 0=Monday .. 6=Sunday")
        self._weekday, self._hour, self._minute = weekday, hour, minute

    def _occurrence(self, year: int, month: int) -> float:
        first_next = date(year + month // 12, month % 12 + 1, 1)
        day = first_next - timedelta(days=1)
        day -= timedelta(days=(day.weekday() - self._weekday) % 7)
        return datetime(day.year, day.month, day.day, self._hour, self._minute,
                        tzinfo=timezone.utc).timestamp()

    def next_fire_time(self, after: float) -> float | None:
        stamp = _utc(after)
        year, month = stamp.year, stamp.month
        for _ in range(2):
            candidate = self._occurrence(year, month)
            if candidate > after:
                return candidate
            year, month = year + month // 12, month % 12 + 1
        return None

    @property
    def description(self) -> str:
        return f"last weekday {self._weekday} of month @{self._hour:02d}:{self._minute:02d}"


def main() -> None:
    # Good Friday and Easter Monday 2024, so the market is shut Fri 29 Mar .. Mon 1 Apr.
    calendar = BusinessCalendar(holidays=frozenset({date(2024, 3, 29), date(2024, 4, 1)}))

    print("== SkipHolidays: a daily 09:00 report over a four-day Easter shutdown ==")
    report = SkipHolidays(CronTrigger("0 9 * * 1-5"), calendar)
    after_thursday = report.next_fire_time(_epoch("2024-03-28 09:00"))
    assert after_thursday is not None
    assert _fmt(after_thursday) == "Tue 02 Apr 09:00", _fmt(after_thursday)
    print(f"  next after Thu 28 Mar 09:00 -> {_fmt(after_thursday)} "
          f"(Good Friday, weekend and Easter Monday all dropped)")

    print("== The same schedule driven through a real scheduler ==")
    start = _epoch("2024-03-27 08:00")
    clock = FakeClock(start)
    scheduler = JobScheduler(clock)
    fired: list[str] = []
    scheduler.add_job(Job("eod-report", lambda: fired.append(_fmt(clock.now)), report))
    advance_to(scheduler, clock, _epoch("2024-04-03 23:59"))
    assert fired == ["Wed 27 Mar 09:00", "Thu 28 Mar 09:00",
                     "Tue 02 Apr 09:00", "Wed 03 Apr 09:00"], fired
    assert all(r.status is RunStatus.SUCCEEDED for r in scheduler.runs)
    assert scheduler.stats.misfired == 0, "advancing to each firing means nothing is ever late"
    print(f"  fired {fired}")

    print("== LastWeekdayOfMonthTrigger: payroll, last Friday of the month at 17:00 ==")
    payroll = LastWeekdayOfMonthTrigger(FRIDAY, 17)
    march = payroll.next_fire_time(_epoch("2024-03-01 00:00"))
    april = payroll.next_fire_time(march)                        # type: ignore[arg-type]
    assert march is not None and _fmt(march) == "Fri 29 Mar 17:00", _fmt(march)
    assert april is not None and _fmt(april) == "Fri 26 Apr 17:00", _fmt(april)
    print(f"  raw occurrences: {_fmt(march)}, {_fmt(april)}")

    print("== RollBackToBusinessDay: payroll pays early, never late ==")
    safe_payroll = RollBackToBusinessDay(payroll, calendar)
    rolled = safe_payroll.next_fire_time(_epoch("2024-03-01 00:00"))
    assert rolled is not None and _fmt(rolled) == "Thu 28 Mar 17:00", _fmt(rolled)
    print(f"  29 Mar is Good Friday -> paid {_fmt(rolled)}")

    # The hard part: asking again from *after* the rolled-back instant must not re-offer it.
    # A trigger that returned a time <= `after` would make the scheduler fire this slot on
    # every single pass, forever.
    spent = safe_payroll.next_fire_time(_epoch("2024-03-28 18:00"))
    assert spent is not None and _fmt(spent) == "Fri 26 Apr 17:00", _fmt(spent)
    assert spent > _epoch("2024-03-28 18:00")
    print(f"  asked again at Thu 28 Mar 18:00 -> {_fmt(spent)}, not the spent occurrence")

    print("== Both decorators wrap any trigger, including each other ==")
    both = SkipHolidays(RollBackToBusinessDay(payroll, calendar), calendar)
    assert both.description == "skip-holidays(roll-back(last weekday 4 of month @17:00))"
    stacked = both.next_fire_time(_epoch("2024-03-01 00:00"))
    assert stacked is not None and _fmt(stacked) == "Thu 28 Mar 17:00", _fmt(stacked)
    print(f"  {both.description} -> {_fmt(stacked)}")

    # A calendar that is never open is a configuration error, and it says so rather than
    # spinning: the bound is in the decorator, not in the scheduler loop.
    shut = BusinessCalendar(weekend=frozenset(range(7)))
    try:
        SkipHolidays(CronTrigger("0 9 * * *"), shut).next_fire_time(start)
        raise AssertionError("a permanently closed calendar must be rejected")
    except InvalidTriggerError as exc:
        print(f"  InvalidTriggerError: {exc}")

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
