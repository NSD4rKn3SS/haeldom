"""Time platform for Eldom integration: when a smart boiler's low cost tariff begins and ends."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_TYPE_SMART_BOILER_ELDOM, DOMAIN
from .entity import SmartBoilerSettingEntity
from .models import EldomData


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eldom time platform."""

    eldom_data: EldomData = hass.data[DOMAIN][config_entry.entry_id]

    await eldom_data.coordinator.async_config_entry_first_refresh()

    async_add_entities(
        setting(smart_boiler, eldom_data.coordinator)
        for smart_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_SMART_BOILER_ELDOM
        ).values()
        for setting in (SmartBoilerLowTariffBeginTime, SmartBoilerLowTariffEndTime)
    )


class SmartBoilerSettingTime(SmartBoilerSettingEntity, TimeEntity):
    """A setting that is a time of day, in the boiler's own clock.

    A subclass sets `status_attribute`: the SmartBoilerStatus property that reads the time.
    """

    status_attribute: str

    @property
    def native_value(self) -> time | None:
        """Return the time the boiler is set to."""
        value = getattr(self.status, self.status_attribute) if self.status else None
        return time.fromisoformat(value) if value else None

    async def async_set_value(self, value: time) -> None:
        """Set the boiler to a time; the boiler keeps hours and minutes."""
        await self._async_save(value.strftime("%H:%M"))


class SmartBoilerLowTariffBeginTime(SmartBoilerSettingTime):
    """When the low cost tariff begins. The boiler calls this the start of rate 2."""

    key = "low_tariff_begin"
    setting = "rate2Start"
    status_attribute = "low_tariff_begin"


class SmartBoilerLowTariffEndTime(SmartBoilerSettingTime):
    """When the low cost tariff ends. The boiler calls this the start of rate 1."""

    key = "low_tariff_end"
    setting = "rate1Start"
    status_attribute = "low_tariff_end"
