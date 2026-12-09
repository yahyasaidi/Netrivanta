"""Optional read-only SNMP check: a single GET of sysUpTime.

Safety rules: SNMP must be enabled, the target must be inside SNMP_ALLOWED_NETWORKS,
secrets are read from the environment, and every request has a timeout.
A successful reply shows that the SNMP agent answered. Silence does not prove the
device is down (a wrong v2c community is also silent).
"""

import asyncio
import ipaddress
import time

from django.conf import settings

from config.env import env

from .base import CheckResult, CheckTarget, MonitoringProvider

SYS_UPTIME_OID = "1.3.6.1.2.1.1.3.0"


class SnmpConfigurationError(Exception):
    pass


def is_allowed_address(ip: str, networks: list[str]) -> bool:
    address = ipaddress.ip_address(ip)
    for network in networks:
        try:
            if address in ipaddress.ip_network(network, strict=False):
                return True
        except ValueError:
            continue
    return False


def load_credential(name: str) -> dict:
    """Read SNMP_CREDENTIAL_<NAME>_* variables."""
    if not name:
        raise SnmpConfigurationError("No SNMP credential name is configured for this device.")
    prefix = f"SNMP_CREDENTIAL_{name}_"
    version = env(prefix + "VERSION")
    if version == "2c":
        community = env(prefix + "COMMUNITY")
        if not community:
            raise SnmpConfigurationError(f"Credential {name} has no community string.")
        return {"version": "2c", "community": community}
    if version == "3":
        user = env(prefix + "USER")
        if not user:
            raise SnmpConfigurationError(f"Credential {name} has no user name.")
        auth_key, priv_key = env(prefix + "AUTH_KEY"), env(prefix + "PRIV_KEY")
        if priv_key and not auth_key:
            raise SnmpConfigurationError(f"Credential {name} has a privacy key but no auth key.")
        return {"version": "3", "user": user, "auth_key": auth_key, "priv_key": priv_key}
    raise SnmpConfigurationError(f"Credential {name} is not defined or has no version (2c or 3).")


async def _get_uptime(ip: str, credential: dict):
    from pysnmp.hlapi.v3arch import asyncio as hlapi

    engine = hlapi.SnmpEngine()
    try:
        if credential["version"] == "2c":
            auth = hlapi.CommunityData(credential["community"], mpModel=1)
        else:
            options = {}
            if credential["auth_key"]:
                options["authKey"] = credential["auth_key"]
                options["authProtocol"] = hlapi.usmHMACSHAAuthProtocol
            if credential["priv_key"]:
                options["privKey"] = credential["priv_key"]
                options["privProtocol"] = hlapi.usmAesCfb128Protocol
            auth = hlapi.UsmUserData(credential["user"], **options)
        transport_class = (
            hlapi.Udp6TransportTarget if ":" in ip else hlapi.UdpTransportTarget
        )
        transport = await transport_class.create(
            (ip, settings.SNMP_PORT),
            timeout=settings.SNMP_TIMEOUT_SECONDS,
            retries=settings.SNMP_RETRIES,
        )
        return await hlapi.get_cmd(
            engine, auth, transport, hlapi.ContextData(),
            hlapi.ObjectType(hlapi.ObjectIdentity(SYS_UPTIME_OID)),
        )
    finally:
        engine.close_dispatcher()


class SnmpProvider(MonitoringProvider):
    source = "snmp"

    def _error(self, message: str) -> CheckResult:
        return CheckResult(self.source, "error", error=message[:250])

    def check(self, target: CheckTarget) -> CheckResult:
        if not settings.SNMP_ENABLED:
            return self._error("SNMP monitoring is disabled (SNMP_ENABLED is off).")
        if not is_allowed_address(target.ip, settings.SNMP_ALLOWED_NETWORKS):
            return self._error("Address is outside SNMP_ALLOWED_NETWORKS; no request was sent.")
        try:
            credential = load_credential(target.snmp_credential)
            started = time.perf_counter()
            error_indication, error_status, _, _ = asyncio.run(_get_uptime(target.ip, credential))
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        except SnmpConfigurationError as error:
            return self._error(str(error))
        except Exception as error:  # noqa: BLE001 - a provider must never crash the worker
            return self._error(f"SNMP check failed: {type(error).__name__}")
        if error_indication:
            message = str(error_indication)
            if "timeout" in message.lower() or "No SNMP response" in message:
                return CheckResult(self.source, "failure", error=message[:250])
            return self._error(message)
        if error_status:
            return self._error(f"Agent returned an error: {error_status.prettyPrint()}")
        return CheckResult(self.source, "success", response_time_ms=elapsed_ms)
