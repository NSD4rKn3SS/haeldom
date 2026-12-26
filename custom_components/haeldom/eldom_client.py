"""A wrapper Eldom client uses whichever of the two clients is authenticaed."""

from http import HTTPStatus
import logging
import time

import aiohttp
from eldom.client import Client as EldomClient
from eldom.constants import BASE_URL as ELDOM_BASE_URL
from eldom.models import SmartBoilerDetails
from ioteldom.client import Client as IoTEldomClient

from .const import (
    DEVICE_TYPE_CONVECTOR_HEATER_ELDOM,
    DEVICE_TYPE_CONVECTOR_HEATER_IOT_ELDOM,
    DEVICE_TYPE_FLAT_BOILER_ELDOM,
    DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM,
    DEVICE_TYPE_NATURELA_BOILER_ELDOM,
    DEVICE_TYPE_SMART_BOILER_ELDOM,
    ELDOM_API,
    IOT_ELDOM_API,
)
from .eldom_boiler import FlatEldomBoiler, NaturelaEldomBoiler, SmartEldomBoiler, FlatIoTEldomBoiler
from .eldom_convector import EldomConvectorHeater, IoTEldomConvectorHeater
from .smart_boiler_history import (
    SmartBoilerHistory,
    parse_energy,
    parse_events,
    parse_temperature,
)
from .smart_boiler_status import SmartBoilerStatus, parse_status_body

_LOGGER = logging.getLogger(__name__)

# A boiler uploads its statistics and events only when asked to. It is asked this often, and
# what it uploaded is read a little later: the upload takes some twenty seconds. A read that
# failed is tried again sooner.
HISTORY_INTERVAL = 15 * 60
HISTORY_UPLOAD_TIME = 25
HISTORY_RETRY_INTERVAL = 60
HISTORY_UPLOAD_ENDPOINTS = ("updatestat", "updateEvents")


def _is_device_offline(err: Exception) -> bool:
    """Return True if a failed status request means that the device is offline.

    The API relays the request to the device and answers with 406 Not Acceptable
    if the device can't be reached. Other error responses, such as 401 or 403, are
    not about the device, so they must not be mistaken for an offline one.
    """
    if isinstance(err, aiohttp.ClientResponseError):
        return err.status == HTTPStatus.NOT_ACCEPTABLE
    return isinstance(err, (aiohttp.ClientConnectionError, TimeoutError))


class EldomClientWrapper:
    """An Eldom client wrapper that uses whichever of the two clients is authenticated."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        api: str,
    ) -> None:
        """Creates a wrapper Eldom client that operates based on which API is chosen."""
        self.username = username
        self.password = password
        self.api = api

        self.eldom_client = EldomClient(session)
        self.iot_eldom_client = IoTEldomClient(session, username, password)

        # Per smart boiler: its history as last read, when to ask it for the next upload, and
        # when to read what it has uploaded.
        self._history: dict[int, SmartBoilerHistory] = {}
        self._history_upload_due: dict[int, float] = {}
        self._history_read_due: dict[int, float] = {}

    async def login(self):
        """Try to login with the clients."""
        if self.api == ELDOM_API:
            await self.eldom_client.login(self.username, self.password)
        elif self.api == IOT_ELDOM_API:
            return

    async def is_connected(self):
        """Returns true if the corresponding API client is connected."""
        if self.api == ELDOM_API:
            return await self.eldom_client.is_connected()

        if self.api == IOT_ELDOM_API:
            return await self.iot_eldom_client.is_connected()

        raise ValueError("Invalid API")

    async def get_devices(self):
        """Fetches all devices from the connected API client."""
        (
            eldom_flat_boilers,
            eldom_smart_boilers,
            eldom_naturela_boilers,
            eldom_convector_heaters,
        ) = await self._fetch_eldom_data()
        (
            iot_eldom_convector_heaters,
            iot_eldom_flat_boilers,
        ) = await self._fetch_iot_eldom_data()

        return {
            DEVICE_TYPE_FLAT_BOILER_ELDOM: eldom_flat_boilers,
            DEVICE_TYPE_SMART_BOILER_ELDOM: eldom_smart_boilers,
            DEVICE_TYPE_NATURELA_BOILER_ELDOM: eldom_naturela_boilers,
            DEVICE_TYPE_CONVECTOR_HEATER_ELDOM: eldom_convector_heaters,
            DEVICE_TYPE_CONVECTOR_HEATER_IOT_ELDOM: iot_eldom_convector_heaters,
            DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM: iot_eldom_flat_boilers,
        }

    async def _fetch_eldom_data(self):
        if self.api != ELDOM_API:
            return {}, {}, {}, {}

        devices = await self.eldom_client.get_devices()

        flat_boilers: dict[str, FlatEldomBoiler] = {
            device.id: FlatEldomBoiler(
                device.id,
                await self.eldom_client.flat_boiler.get_flat_boiler_status(device.id),
                self.eldom_client,
            )
            for device in devices
            if device.deviceType == DEVICE_TYPE_FLAT_BOILER_ELDOM
        }

        smart_boilers: dict[str, SmartEldomBoiler] = {
            device.id: await self._get_smart_boiler(device.id)
            for device in devices
            if device.deviceType == DEVICE_TYPE_SMART_BOILER_ELDOM
        }

        naturela_boilers: dict[str, NaturelaEldomBoiler] = {
            device.id: NaturelaEldomBoiler(
                device.id,
                await self.eldom_client.naturela_boiler.get_naturela_boiler_status(
                    device.id
                ),
                self.eldom_client,
            )
            for device in devices
            if device.deviceType == DEVICE_TYPE_NATURELA_BOILER_ELDOM
        }

        convector_heaters: dict[str, EldomConvectorHeater] = {
            device.id: EldomConvectorHeater(
                device.id,
                await self.eldom_client.convector_heater.get_convector_heater_status(
                    device.id
                ),
                self.eldom_client,
            )
            for device in devices
            if device.deviceType == DEVICE_TYPE_CONVECTOR_HEATER_ELDOM
        }

        return flat_boilers, smart_boilers, naturela_boilers, convector_heaters

    async def _get_smart_boiler(self, device_id) -> SmartEldomBoiler:
        """Fetch a smart boiler with its full status.

        pyeldom keeps only the fields of its SmartBoilerDetails and drops the rest of the
        status (the timers, the next timer event, the faults), so the status is requested
        here, with the session pyeldom logged in.
        """
        response = await self.eldom_client.session.get(
            f"{ELDOM_BASE_URL}/api/smartboiler/{device_id}"
        )
        response.raise_for_status()
        raw = parse_status_body(await response.text())

        details_fields = SmartBoilerDetails.__dataclass_fields__
        details = SmartBoilerDetails(
            **{key: value for key, value in raw.items() if key in details_fields}
        )

        return SmartEldomBoiler(
            device_id,
            details,
            self.eldom_client,
            SmartBoilerStatus(raw),
            await self._get_smart_boiler_history(device_id),
        )

    async def _get_smart_boiler_history(self, device_id) -> SmartBoilerHistory | None:
        """Return a smart boiler's statistics and events, bringing them up to date now and then.

        Every HISTORY_INTERVAL the boiler is asked to upload them, and a later update reads the
        upload. The first call also reads what is there already. They are extras: a request
        that fails keeps what the last read returned and never fails the boiler's update.
        """
        now = time.monotonic()
        first = device_id not in self._history_upload_due

        if now >= self._history_upload_due.get(device_id, 0):
            self._history_upload_due[device_id] = now + HISTORY_INTERVAL
            self._history_read_due[device_id] = now + HISTORY_UPLOAD_TIME
            try:
                for endpoint in HISTORY_UPLOAD_ENDPOINTS:
                    await self._post_device(endpoint, device_id)
            except (aiohttp.ClientError, TimeoutError) as err:
                _LOGGER.debug("Could not ask device %s for its history: %s", device_id, err)

        read_due = self._history_read_due.get(device_id)
        if first or (read_due is not None and now >= read_due):
            try:
                statistics = await self._post_device("getstat", device_id)
                self._history[device_id] = SmartBoilerHistory(
                    parse_energy(statistics),
                    parse_events(await self._post_device("getevents", device_id)),
                    parse_temperature(statistics),
                )
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                _LOGGER.debug("Could not read the history of device %s: %s", device_id, err)
                self._history_read_due[device_id] = now + HISTORY_RETRY_INTERVAL
            else:
                if not first:
                    del self._history_read_due[device_id]

        return self._history.get(device_id)

    async def _post_device(self, endpoint: str, device_id) -> str:
        """Return the body of a device endpoint that is read with a POST of the device's ID."""
        response = await self.eldom_client.session.post(
            f"{ELDOM_BASE_URL}/api/device/{endpoint}", json={"deviceId": device_id}
        )
        response.raise_for_status()
        return await response.text()

    async def _fetch_iot_eldom_data(self):
        if self.api != IOT_ELDOM_API:
            return {}, {}

        devices = await self.iot_eldom_client.get_devices()

        convector_heaters: dict[str, IoTEldomConvectorHeater] = {
            device.uuid: IoTEldomConvectorHeater(
                device,
                await self._get_iot_device_status(
                    self.iot_eldom_client.convector_heater.get_convector_heater_status,
                    device,
                ),
                self.iot_eldom_client,
            )
            for device in devices
            if device.model == DEVICE_TYPE_CONVECTOR_HEATER_IOT_ELDOM
        }

        flat_boilers: dict[str, FlatIoTEldomBoiler] = {
            device.uuid: FlatIoTEldomBoiler(
                device,
                await self._get_iot_device_status(
                    self.iot_eldom_client.flat_boiler.get_flat_boiler_status,
                    device,
                ),
                self.iot_eldom_client,
            )
            for device in devices
            if device.model == DEVICE_TYPE_FLAT_BOILER_IOT_ELDOM
        }

        return convector_heaters, flat_boilers

    async def _get_iot_device_status(self, get_status, device):
        """Fetch a device's status with `get_status`, or None if it is offline.

        The status request is relayed to the device itself, so a device that has
        dropped off its WiFi makes it fail (e.g. with 406 Not Acceptable). That
        should only make this device unavailable, not fail the whole entry.
        """
        try:
            return await get_status(device)
        except (aiohttp.ClientError, TimeoutError) as err:
            if not _is_device_offline(err):
                raise
            _LOGGER.warning(
                "Device %s (%s) is not responding, marking it unavailable: %s",
                device.uuid,
                device.model,
                err,
            )
            return None
