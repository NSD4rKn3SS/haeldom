"""Platform for Eldom water heater integration."""

import json
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DEVICE_TYPE_FLAT_BOILER_ELDOM,
    DEVICE_TYPE_MAPPING,
    DEVICE_TYPE_NATURELA_BOILER_ELDOM,
    DEVICE_TYPE_SMART_BOILER_ELDOM,
    DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM,
    DOMAIN,
    MANUFACTURER_NAME,
)
from .coordinator import EldomCoordinator
from .eldom_boiler import EldomBoiler, IoTEldomBoiler, SmartEldomBoiler
from .models import EldomData
from .smart_boiler_status import DAYS, SaveError, export_settings, read_export

SUPPORT_FLAGS_ELDOM_HEATER = (
    WaterHeaterEntityFeature.TARGET_TEMPERATURE
    | WaterHeaterEntityFeature.OPERATION_MODE
    | WaterHeaterEntityFeature.ON_OFF
)

SUPPORT_FLAGS_ELDOM_HEATER_NO_TEMP = (
    WaterHeaterEntityFeature.OPERATION_MODE | WaterHeaterEntityFeature.ON_OFF
)

SUPPORT_FLAGS_IOT_ELDOM_HEATER = (
    WaterHeaterEntityFeature.OPERATION_MODE | WaterHeaterEntityFeature.ON_OFF
)

TEMP_UNIT = UnitOfTemperature.CELSIUS

_LOGGER = logging.getLogger(__name__)

SERVICE_SET_TIMERS = "set_timers"
ATTR_TIMERS = "timers"

# One timer, as the "timers" attribute of the Timers sensor shows it.
TIMER_SCHEMA = vol.Schema(
    {
        vol.Optional("enabled", default=True): cv.boolean,
        vol.Required("days"): vol.All(cv.ensure_list, [vol.In(DAYS)]),
        vol.Required("begin"): cv.time,
        vol.Required("end"): cv.time,
        # Whole degrees within the boiler's range; timers_to_alarms checks that.
        vol.Required("temperature"): vol.Coerce(float),
    }
)

SET_TIMERS_SCHEMA = {
    vol.Required(ATTR_TIMERS): vol.All(cv.ensure_list, [TIMER_SCHEMA]),
}


SERVICE_EXPORT_SETTINGS = "export_settings"
SERVICE_IMPORT_SETTINGS = "import_settings"
ATTR_NAME = "name"
ATTR_SETTINGS = "settings"

# The folder, in Home Assistant's configuration folder, that named exports are kept in.
EXPORT_FOLDER = DOMAIN

EXPORT_SETTINGS_SCHEMA = {vol.Optional(ATTR_NAME): cv.slug}
IMPORT_SETTINGS_SCHEMA = {
    vol.Optional(ATTR_NAME): cv.slug,
    vol.Optional(ATTR_SETTINGS): dict,
    vol.Optional(ATTR_TIMERS): list,
}


def _smart_boiler(entity: WaterHeaterEntity, what: str) -> SmartEldomBoiler:
    """Return the smart boiler behind a water heater entity, or refuse the action."""
    boiler = getattr(entity, "_eldom_boiler", None)
    if not isinstance(boiler, SmartEldomBoiler):
        raise ServiceValidationError(f"{entity.entity_id} is not a smart boiler: {what}")
    return boiler


def _export_path(hass: HomeAssistant, name: str) -> Path:
    return Path(hass.config.path(EXPORT_FOLDER, f"{name}.json"))


def _write_export(path: Path, export: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(export, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_export_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


async def _async_export_settings(
    entity: WaterHeaterEntity, call: ServiceCall
) -> ServiceResponse:
    """Return a smart boiler's settings and timers, and keep them in a file if it is named."""
    boiler = _smart_boiler(entity, "its settings cannot be exported")
    if boiler.status is None:
        raise HomeAssistantError(f"{entity.entity_id} has no status to export")

    try:
        export = export_settings(boiler.status.raw)
    except ValueError as err:
        raise HomeAssistantError(str(err)) from err

    if name := call.data.get(ATTR_NAME):
        path = _export_path(entity.hass, name)
        try:
            await entity.hass.async_add_executor_job(_write_export, path, export)
        except OSError as err:
            raise HomeAssistantError(f"Could not write {path}: {err}") from err
        export = {**export, "file": str(path)}

    return export


async def _async_import_settings(entity: WaterHeaterEntity, call: ServiceCall) -> None:
    """Save exported settings and timers to a smart boiler: from a named file, or given."""
    boiler = _smart_boiler(entity, "settings cannot be imported to it")

    name = call.data.get(ATTR_NAME)
    given = {key: call.data[key] for key in (ATTR_SETTINGS, ATTR_TIMERS) if key in call.data}
    if bool(name) == bool(given):
        raise ServiceValidationError(
            "Give either the name of an export, or settings and timers, not both"
        )

    if name:
        path = _export_path(entity.hass, name)
        try:
            given = await entity.hass.async_add_executor_job(_read_export_file, path)
        except FileNotFoundError as err:
            raise ServiceValidationError(f"There is no export named {name} ({path})") from err
        except (OSError, ValueError) as err:
            raise HomeAssistantError(f"Could not read {path}: {err}") from err

    try:
        changes, timers = read_export(given)
        await boiler.save_settings(changes, timers)
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err
    except SaveError as err:
        raise HomeAssistantError(str(err)) from err

    entity.coordinator.async_update_listeners()


async def _async_set_timers(entity: WaterHeaterEntity, call: ServiceCall) -> None:
    """Replace the timers of the smart boiler behind a water heater entity."""
    boiler = _smart_boiler(entity, "its timers cannot be set")

    timers = [
        {
            **timer,
            "begin": timer["begin"].strftime("%H:%M"),
            "end": timer["end"].strftime("%H:%M"),
        }
        for timer in call.data[ATTR_TIMERS]
    ]

    try:
        await boiler.set_timers(timers)
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err
    except SaveError as err:
        raise HomeAssistantError(str(err)) from err

    # Let the entities that show the timers show the new ones now. No refresh is asked for:
    # the boiler applies a save a moment later, and until then it would report the old timers.
    entity.coordinator.async_update_listeners()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Eldom water heaters setup."""

    eldom_data: EldomData = hass.data[DOMAIN][entry.entry_id]

    await eldom_data.coordinator.async_config_entry_first_refresh()

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_SET_TIMERS, SET_TIMERS_SCHEMA, _async_set_timers
    )
    platform.async_register_entity_service(
        SERVICE_EXPORT_SETTINGS,
        EXPORT_SETTINGS_SCHEMA,
        _async_export_settings,
        supports_response=SupportsResponse.OPTIONAL,
    )
    platform.async_register_entity_service(
        SERVICE_IMPORT_SETTINGS, IMPORT_SETTINGS_SCHEMA, _async_import_settings
    )

    async_add_entities(
        EldomWaterHeaterEntity(flat_boiler, eldom_data.coordinator)
        for flat_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_FLAT_BOILER_ELDOM
        ).values()
    )

    async_add_entities(
        EldomWaterHeaterEntity(smart_boiler, eldom_data.coordinator)
        for smart_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_SMART_BOILER_ELDOM
        ).values()
    )

    async_add_entities(
        EldomWaterHeaterEntity(naturela_boiler, eldom_data.coordinator)
        for naturela_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_NATURELA_BOILER_ELDOM
        ).values()
    )

    async_add_entities(
        IoTEldomWaterHeaterEntity(flat_boiler, eldom_data.coordinator)
        for flat_boiler in eldom_data.coordinator.data.get(
            DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM
        ).values()
    )


class EldomWaterHeaterEntity(WaterHeaterEntity, CoordinatorEntity):
    """Representation of an Eldom flat water heater.

    The CoordinatorEntity class provides:
        should_poll
        async_update
        async_added_to_hass
        available
    """

    # Names the custom "timers" state in the translation and icon files.
    _attr_translation_key = "boiler"

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom water heater."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            name=self._eldom_boiler.name,
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
            manufacturer=MANUFACTURER_NAME,
            model=DEVICE_TYPE_MAPPING.get(self._eldom_boiler.type),
            sw_version=str(self._eldom_boiler.software_version),
            hw_version=str(self._eldom_boiler.hardware_version),
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return self._eldom_boiler.device_id

    @property
    def name(self) -> str:
        """Return the name of the water heater."""
        return self._eldom_boiler.name

    @property
    def supported_features(self) -> WaterHeaterEntityFeature:
        """Return the list of supported features."""
        return SUPPORT_FLAGS_ELDOM_HEATER

    @property
    def native_temperature_unit(self) -> str:
        """Return the unit of measurement."""
        return TEMP_UNIT

    @property
    def max_temp(self) -> float:
        """Return the maximum temperature."""
        return self._eldom_boiler.max_temperature

    @property
    def min_temp(self) -> float:
        """Return the minimum temperature."""
        return self._eldom_boiler.min_temperature

    @property
    def native_current_temperature(self) -> float | None:
        """Return the current temperature."""
        return self._eldom_boiler.current_temperature

    @property
    def native_target_temperature(self) -> float | None:
        """Return the temperature we try to reach."""
        return self._eldom_boiler.target_temperature

    @property
    def current_operation(self) -> str | None:
        """Return current operation ie. Heating, Smart, or Study."""
        return self._eldom_boiler.current_operation

    @property
    def operation_list(self) -> list[str] | None:
        """Return the list of available operation modes."""
        return self._eldom_boiler.operation_modes

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the water heater on."""
        await self._eldom_boiler.turn_on()
        self.schedule_update_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the water heater off."""
        await self._eldom_boiler.turn_off()
        self.schedule_update_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Set new target operation mode."""
        try:
            await self._eldom_boiler.set_operation_mode(operation_mode)
            self.schedule_update_ha_state()
            await self.coordinator.async_request_refresh()
        except Exception as e:
            _LOGGER.error("Error while setting operation mode: %s", e)
            raise HomeAssistantError("Error while setting operation mode") from e

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        temperature = kwargs.get("temperature")
        await self._eldom_boiler.set_temperature(temperature)
        self.schedule_update_ha_state()
        await self.coordinator.async_request_refresh()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class IoTEldomWaterHeaterEntity(WaterHeaterEntity, CoordinatorEntity):
    """Representation of an IoT Eldom flat water heater.

    The CoordinatorEntity class provides:
        should_poll
        async_update
        async_added_to_hass
        available
    """

    def __init__(
        self, iot_eldom_boiler: IoTEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom water heater."""
        super().__init__(coordinator)

        self._iot_eldom_boiler = iot_eldom_boiler

    @property
    def available(self) -> bool:
        """Return False if the boiler is offline."""
        return super().available and self._iot_eldom_boiler.available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            name=self._iot_eldom_boiler.name,
            identifiers={(DOMAIN, self._iot_eldom_boiler.device_id)},
            manufacturer=MANUFACTURER_NAME,
            model=DEVICE_TYPE_MAPPING.get(self._iot_eldom_boiler.type),
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return self._iot_eldom_boiler.device_id

    @property
    def name(self) -> str:
        """Return the name of the water heater."""
        return self._iot_eldom_boiler.name

    @property
    def supported_features(self) -> WaterHeaterEntityFeature:
        """Return the list of supported features."""
        return SUPPORT_FLAGS_IOT_ELDOM_HEATER

    @property
    def native_temperature_unit(self) -> str:
        """Return the unit of measurement."""
        return TEMP_UNIT

    @property
    def native_current_temperature(self) -> float | None:
        """Return the current temperature."""
        return self._iot_eldom_boiler.current_temperature

    @property
    def current_operation(self) -> str | None:
        """Return current operation ie. Heating, Smart, or Study."""
        return self._iot_eldom_boiler.current_operation

    @property
    def operation_list(self) -> list[str] | None:
        """Return the list of available operation modes."""
        return self._iot_eldom_boiler.operation_modes

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the water heater on."""
        await self._iot_eldom_boiler.turn_on()
        self.schedule_update_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the water heater off."""
        await self._iot_eldom_boiler.turn_off()
        self.schedule_update_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Set new target operation mode."""
        try:
            await self._iot_eldom_boiler.set_operation_mode(operation_mode)
            self.schedule_update_ha_state()
            await self.coordinator.async_request_refresh()
        except Exception as e:
            _LOGGER.error("Error while setting operation mode: %s", e)
            raise HomeAssistantError("Error while setting operation mode") from e

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._iot_eldom_boiler = self.coordinator.data.get(
            self._iot_eldom_boiler.type
        ).get(self._iot_eldom_boiler.id)

        self.async_write_ha_state()
