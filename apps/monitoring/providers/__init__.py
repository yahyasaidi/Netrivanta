"""Monitoring providers. They only measure; the engine decides what a measurement means."""

from apps.monitoring.models import Provider

from .base import CheckResult, CheckTarget, MonitoringProvider
from .simulated import SimulatedProvider
from .snmp import SnmpProvider

_PROVIDERS = {Provider.SIMULATED: SimulatedProvider, Provider.SNMP: SnmpProvider}


def get_provider(name: str) -> MonitoringProvider:
    return _PROVIDERS[name]()


__all__ = ["CheckResult", "CheckTarget", "MonitoringProvider", "get_provider"]
