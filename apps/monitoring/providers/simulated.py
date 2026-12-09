"""Generated measurements for development and demonstration. No packet is ever sent."""

import random

from .base import CheckResult, CheckTarget, MonitoringProvider


class SimulatedProvider(MonitoringProvider):
    source = "simulated"

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()

    def check(self, target: CheckTarget) -> CheckResult:
        scenario = target.scenario
        if scenario == "down" or (scenario == "intermittent" and self.rng.random() < 0.35):
            return CheckResult(
                self.source, "failure", packet_loss_pct=100.0, error="Simulated: no response"
            )
        low, high = {"slow": (250, 600), "recovering": (60, 180)}.get(scenario, (4, 45))
        loss = round(self.rng.uniform(0, 2), 1) if self.rng.random() < 0.05 else 0.0
        return CheckResult(
            self.source, "success",
            response_time_ms=round(self.rng.uniform(low, high), 1), packet_loss_pct=loss,
        )
