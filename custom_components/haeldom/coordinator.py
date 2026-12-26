"""The Eldom Coordinator."""

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DEVICE_TYPE_SMART_BOILER_ELDOM, DOMAIN
from .eldom_client import EldomClientWrapper

_LOGGER = logging.getLogger(__name__)


class EldomCoordinator(DataUpdateCoordinator):
    """Eldom coordinator."""

    def __init__(
        self,
        hass: HomeAssistant,
        eldom_wrapper_client: EldomClientWrapper,
    ) -> None:
        """Initialize my coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=30),
        )
        self.eldom_wrapper_client = eldom_wrapper_client

        # Per smart boiler: the history that was last written to the long-term statistics.
        self._imported_history: dict = {}

    async def _async_update_data(self) -> dict:
        """Fetch data from Eldom."""

        devices = await self.eldom_wrapper_client.get_devices()
        await self._async_import_history(devices)
        return devices

    async def _async_import_history(self, devices: dict) -> None:
        """Write each smart boiler's newly read history to the long-term statistics.

        It is an extra: without the recorder nothing is written, and an import that fails is
        logged and tried again with the next history.
        """
        if "recorder" not in self.hass.config.components:
            return

        # Imported here, so that the integration loads without the recorder.
        from .history_statistics import async_import_history  # noqa: PLC0415

        for boiler in devices.get(DEVICE_TYPE_SMART_BOILER_ELDOM, {}).values():
            history = boiler.history
            if history is None or self._imported_history.get(boiler.id) is history:
                continue
            self._imported_history[boiler.id] = history
            try:
                await async_import_history(self.hass, boiler, history)
            except Exception:  # noqa: BLE001 - statistics must never fail the update
                _LOGGER.warning(
                    "Could not write the history of %s to the statistics",
                    boiler.name,
                    exc_info=True,
                )
