"""Keep a smart boiler's hourly energy and temperature in Home Assistant's long-term statistics.

Eldom keeps 60 days of them; Home Assistant keeps what is imported here for good. They are
external statistics, one pair for each boiler:

    haeldom:energy_<device id>        kWh used in each hour, with a running total
    haeldom:temperature_<device id>   mean, lowest and highest temperature of each hour

The first import takes everything Eldom has. Later ones write the last two days again, because
the running hour is not complete yet and an upload can come late.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.const import UnitOfEnergy, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter, TemperatureConverter

from .const import DOMAIN
from .eldom_boiler import SmartEldomBoiler
from .smart_boiler_history import SmartBoilerHistory

_LOGGER = logging.getLogger(__name__)

# How far back each import writes again.
REWRITE = timedelta(days=2)
HOUR = timedelta(hours=1)


def energy_statistic_id(boiler: SmartEldomBoiler) -> str:
    """Return the ID of a boiler's energy statistic."""
    return f"{DOMAIN}:energy_{boiler.device_id.lower()}"


def temperature_statistic_id(boiler: SmartEldomBoiler) -> str:
    """Return the ID of a boiler's temperature statistic."""
    return f"{DOMAIN}:temperature_{boiler.device_id.lower()}"


def _local(moment: datetime) -> datetime:
    """Return a moment as the boiler's wall-clock time: Home Assistant's local time."""
    return dt_util.as_local(moment).replace(tzinfo=None)


def _last_start(hass: HomeAssistant, statistic_id: str) -> datetime | None:
    """Return the start of a statistic's newest hour, or None if it has none. Blocking."""
    last = get_last_statistics(hass, 1, statistic_id, False, set())
    rows = last.get(statistic_id)
    return dt_util.utc_from_timestamp(rows[0]["start"]) if rows else None


def _sum_before(
    hass: HomeAssistant, statistic_id: str, start: datetime, last: datetime | None
) -> float:
    """Return a statistic's running total just before the hour that starts at `start`. Blocking.

    `last` is the start of the statistic's newest hour. If that is before `start`, the total is
    the newest hour's: Eldom no longer has the hours in between. Otherwise it is the total of
    the hour before `start`, or, if that hour is not there, it is worked out from the hour at
    `start` itself. It is zero when the statistic has nothing to go by.
    """

    def rows_from(first: datetime, until: datetime) -> dict[float, dict]:
        rows = statistics_during_period(
            hass, first, until + timedelta(seconds=1), {statistic_id}, "hour", None,
            {"sum", "state"},
        ).get(statistic_id, [])  # fmt: skip
        return {row["start"]: row for row in rows}

    if last is None:
        return 0.0
    if last < start:
        newest = rows_from(last, last).get(last.timestamp())
        return float(newest["sum"]) if newest and newest.get("sum") is not None else 0.0

    rows = rows_from(start - HOUR, start)
    before = rows.get((start - HOUR).timestamp())
    if before and before.get("sum") is not None:
        return float(before["sum"])
    at = rows.get(start.timestamp())
    if at and at.get("sum") is not None:
        return float(at["sum"]) - float(at.get("state") or 0.0)
    return 0.0


async def async_import_history(
    hass: HomeAssistant, boiler: SmartEldomBoiler, history: SmartBoilerHistory
) -> None:
    """Write a boiler's hourly energy and temperature into the long-term statistics."""
    if history.first_day is None:
        return

    recorder = get_instance(hass)
    now = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    oldest = dt_util.as_utc(datetime.combine(history.first_day, datetime.min.time()))

    async def first_hour(statistic_id: str) -> tuple[datetime, datetime | None]:
        """Return the hour to write from, and the start of the statistic's newest hour.

        Everything is written at first, the last two days later.
        """
        last = await recorder.async_add_executor_job(_last_start, hass, statistic_id)
        if last is None:
            return oldest, None
        return max(oldest, min(last, now - REWRITE)), last

    energy_id = energy_statistic_id(boiler)
    start, last = await first_hour(energy_id)
    total = await recorder.async_add_executor_job(_sum_before, hass, energy_id, start, last)

    # Two local hours can be one hour of UTC when the clocks change: their energy is added up.
    energy: dict[datetime, float] = {}
    for hour, kwh in history.energy_by_hour(_local(start), _local(now)):
        utc = dt_util.as_utc(hour)
        if start <= utc <= now:
            energy[utc] = energy.get(utc, 0.0) + kwh

    energy_rows = []
    for utc in sorted(energy):
        total += energy[utc]
        energy_rows.append(StatisticData(start=utc, state=energy[utc], sum=total))

    if energy_rows:
        async_add_external_statistics(
            hass,
            StatisticMetaData(
                mean_type=StatisticMeanType.NONE,
                has_sum=True,
                name=f"{boiler.name} energy",
                source=DOMAIN,
                statistic_id=energy_id,
                unit_class=EnergyConverter.UNIT_CLASS,
                unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            ),
            energy_rows,
        )

    temperature_id = temperature_statistic_id(boiler)
    start, _ = await first_hour(temperature_id)
    temperature_rows = {
        dt_util.as_utc(hour): StatisticData(
            start=dt_util.as_utc(hour),
            mean=temperature.mean,
            min=temperature.low,
            max=temperature.high,
        )
        for hour, temperature in history.temperature_by_hour(_local(start), _local(now))
        if start <= dt_util.as_utc(hour) <= now
    }

    if temperature_rows:
        async_add_external_statistics(
            hass,
            StatisticMetaData(
                mean_type=StatisticMeanType.ARITHMETIC,
                has_sum=False,
                name=f"{boiler.name} temperature",
                source=DOMAIN,
                statistic_id=temperature_id,
                unit_class=TemperatureConverter.UNIT_CLASS,
                unit_of_measurement=UnitOfTemperature.CELSIUS,
            ),
            list(temperature_rows.values()),
        )

    _LOGGER.debug(
        "Imported %s energy and %s temperature hours for %s",
        len(energy_rows), len(temperature_rows), boiler.device_id,
    )  # fmt: skip
