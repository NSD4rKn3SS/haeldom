"""Select platform for Eldom integration: the settings of a smart boiler that are a choice."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_TYPE_SMART_BOILER_ELDOM, DOMAIN
from .entity import SmartBoilerSettingEntity
from .models import EldomData
from .smart_boiler_status import (
    POWER_OPTIONS,
    SMART_CONTROL_OPTIONS,
    USAGE_TYPE_OPTIONS,
    VOLUME_OPTIONS,
    WEEKLY_PROGRAMMER_OPTIONS,
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eldom select platform."""

    eldom_data: EldomData = hass.data[DOMAIN][config_entry.entry_id]

    await eldom_data.coordinator.async_config_entry_first_refresh()

    async_add_entities(
        select(smart_boiler, eldom_data.coordinator)
        for smart_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_SMART_BOILER_ELDOM
        ).values()
        for select in (
            SmartBoilerSmartControlSelect,
            SmartBoilerUsageTypeSelect,
            SmartBoilerWeeklyProgrammerSelect,
            SmartBoilerVolumeSelect,
            SmartBoilerPowerSelect,
        )
    )


class SmartBoilerSettingSelect(SmartBoilerSettingEntity, SelectEntity):
    """A setting that is one of a few options; the boiler stores the option's position.

    A subclass sets `choices` (the options in the boiler's order) and `status_attribute` (the
    SmartBoilerStatus property that reads the current option).
    """

    choices: tuple[str, ...]
    status_attribute: str
    as_flag = False

    @property
    def options(self) -> list[str]:
        """Return the options to choose from."""
        return list(self.choices)

    @property
    def current_option(self) -> str | None:
        """Return the option the boiler is set to."""
        return getattr(self.status, self.status_attribute) if self.status else None

    async def async_select_option(self, option: str) -> None:
        """Set the boiler to an option."""
        position = self.choices.index(option)
        await self._async_save(bool(position) if self.as_flag else position)


class SmartBoilerSmartControlSelect(SmartBoilerSettingSelect):
    """The correction of the Smart mode, in degrees."""

    key = "smart_control"
    setting = "smartBoilerControl"
    choices = SMART_CONTROL_OPTIONS
    status_attribute = "smart_control"


class SmartBoilerUsageTypeSelect(SmartBoilerSettingSelect):
    """What the Smart mode gives priority to."""

    key = "usage_type"
    setting = "usageType"
    choices = USAGE_TYPE_OPTIONS
    status_attribute = "usage_type"


class SmartBoilerWeeklyProgrammerSelect(SmartBoilerSettingSelect):
    """What the timers do: change the temperature, or switch the boiler on and off."""

    key = "weekly_programmer"
    setting = "weeklyProgramator"
    choices = WEEKLY_PROGRAMMER_OPTIONS
    status_attribute = "weekly_programmer"
    as_flag = True


class SmartBoilerVolumeSelect(SmartBoilerSettingSelect):
    """The tank's volume in litres. It is a fact about the boiler, set once."""

    key = "volume"
    setting = "volumeIDX"
    choices = VOLUME_OPTIONS
    status_attribute = "volume"
    _attr_entity_registry_enabled_default = False


class SmartBoilerPowerSelect(SmartBoilerSettingSelect):
    """The power of the heating element in kW. It is a fact about the boiler, set once."""

    key = "power"
    setting = "powerIDX"
    choices = POWER_OPTIONS
    status_attribute = "power"
    _attr_entity_registry_enabled_default = False
