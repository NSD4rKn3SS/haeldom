"""Sensor platform for Eldom integration."""

from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    DEVICE_TYPE_CONVECTOR_HEATER_IOT_ELDOM,
    DEVICE_TYPE_FLAT_BOILER_ELDOM,
    DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM,
    DEVICE_TYPE_NATURELA_BOILER_ELDOM,
    DEVICE_TYPE_SMART_BOILER_ELDOM,
    DOMAIN,
)
from .coordinator import EldomCoordinator
from .eldom_boiler import EldomBoiler, FlatEldomBoiler, FlatIoTEldomBoiler
from .eldom_convector import IoTEldomConvectorHeater
from .entity import SmartBoilerStatusEntity
from .models import EldomData
from .smart_boiler_history import EVENT_OPTIONS, SmartBoilerHistory
from .smart_boiler_status import (
    TIMER_EVENT_DELAY,
    TIMER_EVENT_OFF,
    TIMER_EVENT_START,
    TIMER_EVENT_STOP,
)

HEATER_STATE_ON = "On"
HEATER_STATE_OFF = "Off"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eldom sensor platform."""

    eldom_data: EldomData = hass.data[DOMAIN][config_entry.entry_id]

    await eldom_data.coordinator.async_config_entry_first_refresh()

    entities_to_add = []

    for flat_boiler in eldom_data.coordinator.data.get(
        DEVICE_TYPE_FLAT_BOILER_ELDOM
    ).values():
        entities_to_add.append(
            EldomBoilerDayEnergyConsumptionSensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerNightEnergyConsumptionSensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerSavedEnergySensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerHeaterSensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerEnergyUsageResetDateSensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomFlatBoilerChamber1TempSensor(flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomFlatBoilerChamber2TempSensor(flat_boiler, eldom_data.coordinator)
        )

    for smart_boiler in eldom_data.coordinator.data.get(
        DEVICE_TYPE_SMART_BOILER_ELDOM
    ).values():
        entities_to_add.append(
            EldomBoilerDayEnergyConsumptionSensor(smart_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerNightEnergyConsumptionSensor(
                smart_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomBoilerSavedEnergySensor(smart_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerHeaterSensor(smart_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerEnergyUsageResetDateSensor(smart_boiler, eldom_data.coordinator)
        )
        entities_to_add.extend(
            sensor(smart_boiler, eldom_data.coordinator)
            for sensor in (
                SmartBoilerTimerTemperatureSensor,
                SmartBoilerTimerEventSensor,
                SmartBoilerTimersSensor,
                SmartBoilerSelfLearningSensor,
                SmartBoilerEnergyTodaySensor,
                SmartBoilerEnergyYesterdaySensor,
                SmartBoilerLastEventSensor,
            )
        )

    for naturela_boiler in eldom_data.coordinator.data.get(
        DEVICE_TYPE_NATURELA_BOILER_ELDOM
    ).values():
        entities_to_add.append(
            EldomBoilerDayEnergyConsumptionSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomBoilerNightEnergyConsumptionSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomBoilerHeaterSensor(naturela_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomBoilerEnergyUsageResetDateSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomNaturelaSolarTemperatureSensor(naturela_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomNaturelaBoilerTemperatureSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomNaturelaTopTemperatureSensor(naturela_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            EldomNaturelaMiddleTemperatureSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomNaturelaBottomTemperatureSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            EldomNaturelaHeaterOnTemperatureSensor(
                naturela_boiler, eldom_data.coordinator
            )
        )

    for iot_flat_boiler in eldom_data.coordinator.data.get(
        DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM
    ).values():
        entities_to_add.append(
            IoTFlatBoilerHeaterSensor(iot_flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            IoTFlatBoilerChamber1TempSensor(iot_flat_boiler, eldom_data.coordinator)
        )
        entities_to_add.append(
            IoTFlatBoilerChamber2TempSensor(iot_flat_boiler, eldom_data.coordinator)
        )

    for iot_convector_heater in eldom_data.coordinator.data.get(
        DEVICE_TYPE_CONVECTOR_HEATER_IOT_ELDOM
    ).values():
        entities_to_add.append(
            IoTConvectorHeaterDayEnergyConsumptionSensor(
                iot_convector_heater, eldom_data.coordinator
            )
        )
        entities_to_add.append(
            IoTConvectorHeaterNightEnergyConsumptionSensor(
                iot_convector_heater, eldom_data.coordinator
            )
        )

    async_add_entities(entities_to_add)


class EldomBoilerDayEnergyConsumptionSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom boiler day energy consumption sensor."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom energy consumption sensor."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-day-energy-consumption-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Day Energy Consumption"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:lightning-bolt"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENERGY

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.TOTAL_INCREASING

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfEnergy.KILO_WATT_HOUR

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return int(self._eldom_boiler.day_energy_consumption)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomBoilerNightEnergyConsumptionSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom boiler night energy consumption sensor."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom energy consumption sensor."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-night-energy-consumption-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Night Energy Consumption"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:lightning-bolt"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENERGY

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.TOTAL_INCREASING

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfEnergy.KILO_WATT_HOUR

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return int(self._eldom_boiler.night_energy_consumption)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomBoilerSavedEnergySensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom boiler energy saved sensor."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom energy saved sensor."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-energy-saved-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Saved Energy"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:lightning-bolt"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENERGY

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfEnergy.KILO_WATT_HOUR

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return int(self._eldom_boiler.saved_energy / 100)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomBoilerHeaterSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom boiler's heater."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize a sensor for an Eldom boiler's heater."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-heater-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Heater"

    @property
    def icon(self) -> str:
        """Return the icon of the heater sensor."""
        return "mdi:heat-wave"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENUM

    @property
    def options(self) -> list[str]:
        """Return a set of possible options."""
        return [HEATER_STATE_ON, HEATER_STATE_OFF]

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return (
            HEATER_STATE_ON if self._eldom_boiler.heater_enabled else HEATER_STATE_OFF
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomBoilerEnergyUsageResetDateSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom boiler's energy usage reset date."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize a sensor for an Eldom boiler's heater."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-energy-usage-reset-date-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Energy Usage Reset Date"

    @property
    def icon(self) -> str:
        """Return the icon of the heater sensor."""
        return "mdi:calendar-range"

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        if self._eldom_boiler.energy_usage_reset_date == "0001-01-01T00:00:00Z":
            return "Never"

        return self._eldom_boiler.energy_usage_reset_date

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomFlatBoilerChamber1TempSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom flat boiler's chamber 1 temperature."""

    def __init__(
        self, eldom_boiler: FlatEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom flat boiler chamber 1 temperature sensor."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-chamber1-temp-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Chamber 1 Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float:
        """Return the state of the sensor."""
        return self._eldom_boiler.chamber1_temperature

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomFlatBoilerChamber2TempSensor(SensorEntity, CoordinatorEntity):
    """Representation of an Eldom flat boiler's chamber 2 temperature."""

    def __init__(
        self, eldom_boiler: FlatEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an Eldom flat boiler chamber 2 temperature sensor."""
        super().__init__(coordinator)

        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-chamber2-temp-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Chamber 2 Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float:
        """Return the state of the sensor."""
        return self._eldom_boiler.chamber2_temperature

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )

        self.async_write_ha_state()


class EldomNaturelaTemperatureSensor(SensorEntity, CoordinatorEntity):
    """Base class for Naturela boiler temperature sensors."""

    def __init__(
        self, eldom_boiler: EldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize a Naturela temperature sensor."""
        super().__init__(coordinator)
        self._eldom_boiler = eldom_boiler

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this sensor."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._eldom_boiler.device_id)},
        )

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._eldom_boiler = self.coordinator.data.get(self._eldom_boiler.type).get(
            self._eldom_boiler.id
        )
        self.async_write_ha_state()


class EldomNaturelaSolarTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's solar collector temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-solar-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Solar Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:solar-panel"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.solar_temperature


class EldomNaturelaBoilerTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's intake temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-boiler-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Boiler Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer-water"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.boiler_temperature


class EldomNaturelaTopTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's top tank zone temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-top-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Tank Top Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer-chevron-up"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.top_temperature


class EldomNaturelaMiddleTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's middle tank zone temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-middle-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Tank Middle Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.middle_temperature


class EldomNaturelaBottomTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's bottom tank zone temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-bottom-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Tank Bottom Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer-chevron-down"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.bottom_temperature


class EldomNaturelaHeaterOnTemperatureSensor(EldomNaturelaTemperatureSensor):
    """Sensor for the Naturela boiler's electric heater activation temperature."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._eldom_boiler.device_id}-heater-on-temperature-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._eldom_boiler.name}'s Heater Activation Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer-alert"

    @property
    def native_value(self) -> int:
        """Return the state of the sensor."""
        return self._eldom_boiler.heater_on_temperature


class IoTFlatBoilerHeaterSensor(SensorEntity, CoordinatorEntity):
    """Representation of an IoT Eldom flat boiler's heater."""

    def __init__(
        self, boiler: FlatIoTEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an IoT flat boiler heater sensor."""
        super().__init__(coordinator)

        self._boiler = boiler

    @property
    def available(self) -> bool:
        """Return False if the boiler is offline."""
        return super().available and self._boiler.available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._boiler.device_id}-heater-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._boiler.name}'s Heater"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:heat-wave"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENUM

    @property
    def options(self) -> list[str]:
        """Return a set of possible options."""
        return [HEATER_STATE_ON, HEATER_STATE_OFF]

    @property
    def native_value(self) -> str:
        """Return the state of the sensor."""
        return HEATER_STATE_ON if self._boiler.heater_enabled else HEATER_STATE_OFF

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._boiler = self.coordinator.data.get(self._boiler.type).get(
            self._boiler.id
        )

        self.async_write_ha_state()


class IoTFlatBoilerChamber1TempSensor(SensorEntity, CoordinatorEntity):
    """Representation of an IoT Eldom flat boiler's chamber 1 temperature."""

    def __init__(
        self, boiler: FlatIoTEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an IoT flat boiler chamber 1 temperature sensor."""
        super().__init__(coordinator)

        self._boiler = boiler

    @property
    def available(self) -> bool:
        """Return False if the boiler is offline."""
        return super().available and self._boiler.available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._boiler.device_id}-chamber1-temp-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._boiler.name}'s Chamber 1 Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float:
        """Return the state of the sensor."""
        return self._boiler.chamber1_temperature

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._boiler = self.coordinator.data.get(self._boiler.type).get(
            self._boiler.id
        )

        self.async_write_ha_state()


class IoTFlatBoilerChamber2TempSensor(SensorEntity, CoordinatorEntity):
    """Representation of an IoT Eldom flat boiler's chamber 2 temperature."""

    def __init__(
        self, boiler: FlatIoTEldomBoiler, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an IoT flat boiler chamber 2 temperature sensor."""
        super().__init__(coordinator)

        self._boiler = boiler

    @property
    def available(self) -> bool:
        """Return False if the boiler is offline."""
        return super().available and self._boiler.available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this water heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._boiler.device_id)},
        )

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._boiler.device_id}-chamber2-temp-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._boiler.name}'s Chamber 2 Temperature"

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:thermometer"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.MEASUREMENT

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float:
        """Return the state of the sensor."""
        return self._boiler.chamber2_temperature

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._boiler = self.coordinator.data.get(self._boiler.type).get(
            self._boiler.id
        )

        self.async_write_ha_state()


class IoTConvectorHeaterEnergySensor(SensorEntity, CoordinatorEntity):
    """Base class for IoT convector heater energy consumption sensors."""

    def __init__(
        self, convector_heater: IoTEldomConvectorHeater, coordinator: EldomCoordinator
    ) -> None:
        """Initialize an IoT convector heater energy consumption sensor."""
        super().__init__(coordinator)

        self._convector_heater = convector_heater

    @property
    def available(self) -> bool:
        """Return False if the heater is offline."""
        return super().available and self._convector_heater.available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this convector heater."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._convector_heater.device_id)},
        )

    @property
    def icon(self) -> str:
        """Return the icon of the sensor."""
        return "mdi:lightning-bolt"

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class of the sensor."""
        return SensorDeviceClass.ENERGY

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class of the sensor."""
        return SensorStateClass.TOTAL_INCREASING

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the unit of measurement."""
        return UnitOfEnergy.WATT_HOUR

    @property
    def suggested_unit_of_measurement(self) -> str:
        """Return the unit to display by default, same as for the boilers."""
        return UnitOfEnergy.KILO_WATT_HOUR

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._convector_heater = self.coordinator.data.get(
            self._convector_heater.type
        ).get(self._convector_heater.id)

        self.async_write_ha_state()


class IoTConvectorHeaterDayEnergyConsumptionSensor(IoTConvectorHeaterEnergySensor):
    """Representation of an IoT convector heater's day energy consumption."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._convector_heater.device_id}-day-energy-consumption-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._convector_heater.name}'s Day Energy Consumption"

    @property
    def native_value(self) -> int | None:
        """Return the state of the sensor."""
        return self._convector_heater.day_energy_consumption


class IoTConvectorHeaterNightEnergyConsumptionSensor(IoTConvectorHeaterEnergySensor):
    """Representation of an IoT convector heater's night energy consumption."""

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"{self._convector_heater.device_id}-night-energy-consumption-sensor"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return f"{self._convector_heater.name}'s Night Energy Consumption"

    @property
    def native_value(self) -> int | None:
        """Return the state of the sensor."""
        return self._convector_heater.night_energy_consumption


class SmartBoilerTimerTemperatureSensor(SmartBoilerStatusEntity, SensorEntity):
    """The temperature a smart boiler's timers ask for right now."""

    key = "timer_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float | None:
        """Return the temperature the timers ask for."""
        return self.status.timer_temperature if self.status else None


class SmartBoilerTimerEventSensor(SmartBoilerStatusEntity, SensorEntity):
    """What a smart boiler's timers do next; the time of it is an attribute."""

    key = "timer_event"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        TIMER_EVENT_OFF,
        TIMER_EVENT_START,
        TIMER_EVENT_STOP,
        TIMER_EVENT_DELAY,
    ]

    @property
    def native_value(self) -> str | None:
        """Return the next timer event."""
        return self.status.timer_event if self.status else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return when the event happens, in the boiler's own time."""
        if not self.status:
            return None
        return {
            "time": self.status.timer_event_time,
            "start_day": self.status.timer_start_day,
        }


class SmartBoilerTimersSensor(SmartBoilerStatusEntity, SensorEntity):
    """The number of a smart boiler's enabled timers; the timers are an attribute."""

    key = "timers"
    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> int | None:
        """Return how many timers are enabled."""
        if not self.status:
            return None
        return sum(1 for timer in self.status.timers if timer.enabled)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return every timer, and the one that covers the boiler's clock now."""
        if not self.status:
            return None
        active = self.status.active_timer
        return {
            "timers": [timer.as_dict() for timer in self.status.timers],
            "active_timer": active.as_dict() if active else None,
        }


class SmartBoilerSelfLearningSensor(SmartBoilerStatusEntity, SensorEntity):
    """The time a smart boiler still needs to learn the household's schedule."""

    key = "self_learning_remaining"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self) -> int | None:
        """Return the minutes of self-learning left."""
        return self.status.self_learning_minutes if self.status else None


# How many of the newest events the last event sensor lists.
LISTED_EVENTS = 20


class SmartBoilerHistoryEntity(SmartBoilerStatusEntity):
    """An entity that reads a smart boiler's statistics or events."""

    @property
    def history(self) -> SmartBoilerHistory | None:
        """Return the boiler's statistics and events, or None if they could not be read."""
        return self._eldom_boiler.history

    @property
    def available(self) -> bool:
        """Return False while there is no history to read from."""
        return self.coordinator.last_update_success and self.history is not None


class SmartBoilerDayEnergySensor(SmartBoilerHistoryEntity, SensorEntity):
    """The energy a smart boiler used on one day; the energy of each hour is an attribute.

    The boiler's figures are read every quarter of an hour, so the end of a day arrives after
    midnight. That is why the sensors have no state class: statistics made from them would miss
    it. The history is written to the long-term statistics instead (see history_statistics).

    A subclass sets `days_ago`: 0 for the running day, 1 for the day before.
    """

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    days_ago: int

    @property
    def _day(self):
        return dt_util.now().date() - timedelta(days=self.days_ago)

    @property
    def native_value(self) -> float | None:
        """Return the kWh used on the day, as far as the boiler has reported it."""
        return self.history.energy(self._day) if self.history else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the day and the kWh used in each of its hours."""
        if not self.history:
            return None
        return {
            "date": self._day.isoformat(),
            "hourly": self.history.hourly_energy(self._day),
        }


class SmartBoilerEnergyTodaySensor(SmartBoilerDayEnergySensor):
    """The energy a smart boiler has used today."""

    key = "energy_today"
    days_ago = 0


class SmartBoilerEnergyYesterdaySensor(SmartBoilerDayEnergySensor):
    """The energy a smart boiler used yesterday."""

    key = "energy_yesterday"
    days_ago = 1


class SmartBoilerLastEventSensor(SmartBoilerHistoryEntity, SensorEntity):
    """The newest line of a smart boiler's event log; the log is an attribute."""

    key = "last_event"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = EVENT_OPTIONS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        """Return the newest event."""
        event = self.history.last_event if self.history else None
        return event.key if event else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return when the newest event happened, in the boiler's own time, and the log."""
        if not self.history:
            return None
        event = self.history.last_event
        return {
            "time": event.time.isoformat() if event else None,
            "events": [event.as_dict() for event in self.history.events[:LISTED_EVENTS]],
        }
