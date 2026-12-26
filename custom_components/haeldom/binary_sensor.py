"""Binary sensor platform for Eldom integration: what a smart boiler reports about itself."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_TYPE_SMART_BOILER_ELDOM, DOMAIN
from .entity import SmartBoilerStatusEntity
from .models import EldomData


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eldom binary sensor platform."""

    eldom_data: EldomData = hass.data[DOMAIN][config_entry.entry_id]

    await eldom_data.coordinator.async_config_entry_first_refresh()

    async_add_entities(
        sensor(smart_boiler, eldom_data.coordinator)
        for smart_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_SMART_BOILER_ELDOM
        ).values()
        for sensor in (
            SmartBoilerFaultSensor,
            SmartBoilerAntiLegionellaSensor,
            SmartBoilerReducedPowerSensor,
            SmartBoilerFrostProtectionSensor,
        )
    )


class SmartBoilerFaultSensor(SmartBoilerStatusEntity, BinarySensorEntity):
    """On while the boiler reports a fault; the faults are listed in an attribute."""

    key = "fault"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool | None:
        """Return True if the boiler reports at least one fault."""
        return bool(self.status.faults) if self.status else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the reported faults by name."""
        return {"faults": self.status.faults} if self.status else None


class SmartBoilerAntiLegionellaSensor(SmartBoilerStatusEntity, BinarySensorEntity):
    """On while an anti-legionella heating cycle is running."""

    key = "anti_legionella"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    @property
    def is_on(self) -> bool | None:
        """Return True if an anti-legionella cycle is running."""
        return self.status.anti_legionella_active if self.status else None


class SmartBoilerReducedPowerSensor(SmartBoilerStatusEntity, BinarySensorEntity):
    """On while the boiler heats with reduced power."""

    key = "reduced_power"

    @property
    def is_on(self) -> bool | None:
        """Return True if the boiler heats with reduced power."""
        return self.status.reduced_power if self.status else None


class SmartBoilerFrostProtectionSensor(SmartBoilerStatusEntity, BinarySensorEntity):
    """On while the boiler heats to protect itself from frost."""

    key = "frost_protection"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    @property
    def is_on(self) -> bool | None:
        """Return True if frost protection is heating."""
        return self.status.frost_protection_active if self.status else None
