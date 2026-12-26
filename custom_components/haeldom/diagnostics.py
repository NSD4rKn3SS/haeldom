"""Diagnostics for the Eldom integration: what "Download diagnostics" writes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .eldom_boiler import SmartEldomBoiler
from .models import EldomData

# The account, and the device ID: it is the device's MAC address.
TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, "DeviceID"}


def _device(device: Any) -> dict[str, Any]:
    """Return what is known of one device; a smart boiler adds its raw status and history."""
    described: dict[str, Any] = {"kind": type(device).__name__}
    if isinstance(device, SmartEldomBoiler):
        status, history = device.status, device.history
        described["status"] = status.raw if status else None
        described["events"] = (
            [event.as_dict() for event in history.events] if history else None
        )
    return described


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry, without the account and the device IDs."""
    eldom_data: EldomData = hass.data[DOMAIN][entry.entry_id]
    coordinator = eldom_data.coordinator

    devices = {
        str(device_type): [_device(device) for device in group.values()]
        for device_type, group in (coordinator.data or {}).items()
    }

    return async_redact_data(
        {
            "entry": dict(entry.data),
            "last_update_success": coordinator.last_update_success,
            "devices": devices,
        },
        TO_REDACT,
    )
