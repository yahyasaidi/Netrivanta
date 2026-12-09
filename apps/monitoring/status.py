"""Status transition logic — no database, no network, no side effects.

This is the brain of the monitoring engine. It takes the current counters,
the latest check result, and a set of thresholds, and returns what the
device's status should be next. Because there's no I/O here, every rule
can be tested with a plain function call — no database fixtures required.

Default thresholds (all adjustable per device):
  3 consecutive failures  → Offline
  2 consecutive successes → back to Online after an outage
  > 200 ms response time  → Warning
  > 5 % packet loss       → Warning
  5+ failures in the last 20 checks (since the last recovery) → Warning (intermittent)

The intermittent check catches flapping links that never stay down long
enough to cross the failure threshold but are clearly not healthy either.
"""

from dataclasses import dataclass

# How far back we look when counting failures for the intermittent warning.
INTERMITTENT_WINDOW = 20
# How many of those checks need to be failures before we say "intermittent".
INTERMITTENT_FAILURES = 5
# If the worker stops running, we show Unknown after this many missed intervals
# rather than leaving a stale "Online" on screen. See effective_status.
STALE_INTERVALS = 3


@dataclass(frozen=True)
class Counters:
    """Everything the engine remembers between checks for one device.

    Frozen so next_state can't accidentally mutate its input — it always
    returns a new Counters instead of modifying the one it received.
    """

    status: str
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    # True means the device just came back from an outage but hasn't yet
    # racked up enough consecutive successes to be trusted as Online again.
    recovering: bool = False


@dataclass(frozen=True)
class Thresholds:
    """The numbers that control when status changes happen.

    Defaults match the MonitoringConfig field defaults so a fresh config
    and a fresh Thresholds object behave the same way.
    """

    failure: int = 3
    recovery: int = 2
    latency_ms: int = 200
    loss_pct: int = 5


def next_state(
    current: Counters,
    thresholds: Thresholds,
    *,
    outcome: str,
    response_time_ms: float | None = None,
    packet_loss_pct: float | None = None,
    recent_failures: int = 0,
) -> Counters:
    """Work out what the device's status should be after one check.

    outcome is "success", "failure", or "error".

    recent_failures is how many FAILURE outcomes appeared in the last
    INTERMITTENT_WINDOW non-error checks since the last recovery. The caller
    (apply_result in services.py) is responsible for counting these — this
    function just uses the number.
    """

    # An "error" means our check machinery broke (SNMP misconfigured, timeout
    # during setup, etc.) — it says nothing about whether the device is up.
    # We store the error for visibility but leave the status exactly as it was.
    if outcome == "error":
        return current

    if outcome == "failure":
        failures = current.consecutive_failures + 1
        # Go straight to Offline if we're already there or recovering — one more
        # failure while crawling back from an outage means the outage isn't over.
        # Otherwise go Offline once we've hit the threshold.
        offline = failures >= thresholds.failure or current.status == "offline" or current.recovering
        return Counters(
            status="offline" if offline else "warning",
            consecutive_failures=failures,
            consecutive_successes=0,
            # Stay in recovering mode until we get enough successes in a row.
            # A single failure during recovery resets the success counter.
            recovering=current.recovering or offline,
        )

    # Everything below is a success.
    successes = current.consecutive_successes + 1

    # We're recovering but haven't crossed the recovery threshold yet.
    # Stay Warning so we don't flip back to Online after just one good check.
    if current.recovering and successes < thresholds.recovery:
        return Counters("warning", 0, successes, True)

    # Check whether this successful response is actually a healthy one.
    slow = response_time_ms is not None and response_time_ms > thresholds.latency_ms
    lossy = packet_loss_pct is not None and packet_loss_pct > thresholds.loss_pct
    # Don't count failures from the outage we just recovered from as "intermittent" —
    # the window was reset on recovery specifically to avoid this.
    intermittent = not current.recovering and recent_failures >= INTERMITTENT_FAILURES

    status = "warning" if slow or lossy or intermittent else "online"
    return Counters(status, 0, successes, False)
