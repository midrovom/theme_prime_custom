"""Pure event-based metrics, independent of Odoo and of ERP confirmation."""
from datetime import datetime


def preparation_sessions(events, start=None, end=None):
    """Return minutes in closed observable picking intervals, excluding deferred time.

    Each start/first pick opens an interval; a pick closes it and starts the
    next interval at that instant. Defer/resume/transfer close or reset the
    interval. No time is inferred before the first observable start or after
    the last pick. A session is counted only when its pick is in the period.
    """
    anchor = None
    minutes = 0.0
    picks = 0
    for kind, when in events:
        if not isinstance(when, datetime):
            continue
        if kind == 'start':
            if anchor is None:
                anchor = when
        elif kind == 'pick':
            if (start is None or when >= start) and (end is None or when < end):
                picks += 1
                if anchor is not None:
                    minutes += max(0, (when - anchor).total_seconds() / 60)
            anchor = when
        elif kind in ('deferred', 'resumed', 'transfer', 'shortage', 'closed_pending', 'corrected', 'unallocated'):
            anchor = None
    return minutes, picks


def period_metrics(events, start, end):
    """Metrics by timestamp; deferred time is clipped to the reporting period."""
    events = sorted(events, key=lambda e: e[1])
    minutes, picks = preparation_sessions(events, start, end)
    deferred_at = None
    last_pick = None
    wait = consolidation = 0.0
    consolidation_count = deferrals = shortages = 0

    def overlap(a, b):
        return max(0, (min(b, end) - max(a, start)).total_seconds() / 60)

    for kind, when in events:
        if when >= end:
            break
        in_period = when >= start
        if kind == 'deferred':
            if deferred_at is None: deferred_at = when
            if in_period: deferrals += 1
        elif kind in ('resumed', 'closed_pending', 'transfer', 'shortage'):
            if deferred_at is not None:
                wait += overlap(deferred_at, when)
                deferred_at = None
        if kind == 'pick':
            last_pick = when
        elif kind == 'consolidate' and in_period and last_pick is not None:
            consolidation += max(0, (when-last_pick).total_seconds()/60)
            consolidation_count += 1
        elif kind == 'shortage' and in_period:
            shortages += 1
    if deferred_at is not None:
        wait += overlap(deferred_at, end)
    return dict(minutes=minutes, picks=picks, deferred_minutes=wait,
                consolidation_minutes=consolidation, consolidation_count=consolidation_count,
                deferrals=deferrals, shortages=shortages)
