"""Base class for the entities that read a smart boiler's full status."""

from __future__ import annotations

from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EldomCoordinator
from .eldom_boiler import SmartEldomBoiler
from .smart_boiler_status import SaveError, SmartBoilerStatus


class SmartBoilerStatusEntity(CoordinatorEntity):
    """An entity of a smart boiler, named by its translation key.

    A subclass sets `key`: it names the entity in the translation files and ends its unique ID.
    """

    _attr_has_entity_name = True
    key: str

    def __init__(
        self, eldom_boiler: SmartEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize the entity for a smart boiler."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler
        self._attr_translation_key = self.key
        self._attr_unique_id = f"{eldom_boiler.device_id}-{self.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, eldom_boiler.device_id)},
        )

    @property
    def status(self) -> SmartBoilerStatus | None:
        """Return the boiler's full status, or None if the last update had none."""
        return self._eldom_boiler.status

    @property
    def available(self) -> bool:
        """Return False while there is no full status to read from."""
        return super().available and self.status is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class SmartBoilerSettingEntity(SmartBoilerStatusEntity):
    """An entity that shows one of a smart boiler's settings and changes it.

    A subclass sets `setting`: the setting's name in the save object (see SAVE_SETTINGS).
    """

    _attr_entity_category = EntityCategory.CONFIG
    setting: str

    async def _async_save(self, value) -> None:
        """Save a new value of the setting to the boiler."""
        try:
            await self._eldom_boiler.save_settings({self.setting: value})
        except SaveError as err:
            raise HomeAssistantError(str(err)) from err

        # No refresh is asked for: the boiler applies a save a moment later, and until then it
        # would report the old value. The next regular update reads the applied one.
        self.async_write_ha_state()
