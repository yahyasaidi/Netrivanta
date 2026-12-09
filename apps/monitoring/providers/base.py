from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class CheckTarget:
    device_id: int
    ip: str
    scenario: str = "stable"
    snmp_credential: str = ""


@dataclass(frozen=True)
class CheckResult:
    source: str
    outcome: str  # "success", "failure" (no response) or "error" (check could not run)
    response_time_ms: float | None = None
    packet_loss_pct: float | None = None  # None means "not measured"
    error: str = ""


class MonitoringProvider(ABC):
    source: str

    @abstractmethod
    def check(self, target: CheckTarget) -> CheckResult:
        """Measure one device. Must not raise and must not touch the database."""
