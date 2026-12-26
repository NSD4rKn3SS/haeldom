"""A smart boiler's statistics and events, as the My Eldom site's Statistic and Diagnostic tabs.

The site reads both from the device endpoints, by the boiler's numeric ID:

    POST /api/device/getstat    {"deviceId": 25}   -> the last 60 days, two records a day
    POST /api/device/getevents  {"deviceId": 25}   -> the boiler's event log

A statistics record holds one day as "index:value;index:value": with statisticType 0 the energy
used in each hour, in tenths of a kWh, and with statisticType 1 the average temperature of each
half hour. Hours and half hours without a value are left out. The running hour is in it with what
it has used so far.

The boiler uploads both only when it is asked to, as the site does when its pages are opened:

    POST /api/device/updatestat    {"deviceId": 25}
    POST /api/device/updateEvents  {"deviceId": 25}

The upload arrives some twenty seconds later.

All times are the boiler's wall-clock times: the "Z" the API ends them with is not a time zone.

Nothing here needs Home Assistant, so that the tests can run without it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json

STATISTIC_ENERGY = 0
STATISTIC_TEMPERATURE = 1
ENERGY_UNIT_KWH = 0.1
HOURS = 24
HALF_HOURS = 48

# The events of a smart boiler (the site's texts DevH_5_EVID_<id>), by the key that names each
# in the translation files.
EVENTS = {
    0: "sl_disconnected",
    1: "sl_short",
    2: "sh_disconnected",
    3: "sh_short",
    4: "frost",
    5: "leakage",
    6: "faulty_heating_element",
    32: "frost_protection_activated",
    33: "anti_legionella_started",
    34: "power_on",
    35: "power_off",
    36: "diagnostic_start_after_delete",
    37: "diagnostic_start_after_reset",
}
EVENT_OPTIONS = list(EVENTS.values())


def _records(body: str) -> list[dict]:
    """Return the list of records in a response body; an empty body is an empty list."""
    if not body or not body.strip():
        return []
    records = json.loads(body)
    if not isinstance(records, list):
        raise ValueError("Expected a list of records")
    return [record for record in records if isinstance(record, dict)]


def _day(record: dict) -> date:
    year, month, day = (int(part) for part in record["dateData"].split(":"))
    return date(year, month, day)


def _values(record: dict, slots: int) -> dict[int, float]:
    """Return a record's values by their index; an index the day does not have is an error."""
    values = {}
    for pair in filter(None, record.get("statInformation", "").split(";")):
        index, value = pair.split(":")
        if not 0 <= int(index) < slots:
            raise ValueError(f"No slot {index} in a day")
        values[int(index)] = float(value)
    return values


def parse_energy(body: str) -> dict[date, list[float]]:
    """Return the energy used in each hour of each day, in kWh, from a getstat response."""
    days: dict[date, list[float]] = {}
    for record in _records(body):
        if record.get("statisticType") != STATISTIC_ENERGY:
            continue
        try:
            values = _values(record, HOURS)
            days[_day(record)] = [
                round(values.get(hour, 0.0) * ENERGY_UNIT_KWH, 1) for hour in range(HOURS)
            ]
        except (KeyError, ValueError, AttributeError):
            continue  # a record that cannot be read is left out, the others still count
    return days


def parse_temperature(body: str) -> dict[date, list[float | None]]:
    """Return the average temperature of each half hour of each day from a getstat response.

    A half hour the boiler has no value for is None.
    """
    days: dict[date, list[float | None]] = {}
    for record in _records(body):
        if record.get("statisticType") != STATISTIC_TEMPERATURE:
            continue
        try:
            values = _values(record, HALF_HOURS)
            days[_day(record)] = [values.get(slot) for slot in range(HALF_HOURS)]
        except (KeyError, ValueError, AttributeError):
            continue
    return days


@dataclass(frozen=True)
class Event:
    """One line of the boiler's event log."""

    time: datetime
    event_id: int

    @property
    def key(self) -> str | None:
        """Return the event's translation key, or None for an event the site has no text for."""
        return EVENTS.get(self.event_id)

    def as_dict(self) -> dict:
        """Return the event as plain data, for an entity's attributes."""
        return {"time": self.time.isoformat(), "event": self.key or f"event_{self.event_id}"}


def parse_events(body: str) -> list[Event]:
    """Return the boiler's events from a getevents response, newest first."""
    events = []
    for record in _records(body):
        try:
            time = datetime.fromisoformat(str(record["date"]).rstrip("Z")).replace(tzinfo=None)
            events.append(Event(time, int(record["eventId"])))
        except (KeyError, ValueError, TypeError):
            continue
    return sorted(events, key=lambda event: event.time, reverse=True)


@dataclass(frozen=True)
class HourTemperature:
    """The temperature of one hour: the mean, lowest and highest of its half-hour averages."""

    mean: float
    low: float
    high: float


def _hours(first: datetime, last: datetime):
    hour = first.replace(minute=0, second=0, microsecond=0)
    while hour <= last:
        yield hour
        hour += timedelta(hours=1)


class SmartBoilerHistory:
    """What a smart boiler has recorded: its energy use, its temperature and its events."""

    def __init__(
        self,
        energy: dict[date, list[float]],
        events: list[Event],
        temperature: dict[date, list[float | None]] | None = None,
    ) -> None:
        """Keep the parsed statistics and events."""
        self._energy = energy
        self._temperature = temperature or {}
        self.events = events

    @property
    def first_day(self) -> date | None:
        """Return the oldest day there is a record of, or None without records."""
        days = [*self._energy, *self._temperature]
        return min(days) if days else None

    def energy_by_hour(self, first: datetime, last: datetime) -> list[tuple[datetime, float]]:
        """Return (hour, kWh) for each hour from `first` to `last`, in the boiler's own time.

        The hours of a day without a record are left out.
        """
        return [
            (hour, self._energy[hour.date()][hour.hour])
            for hour in _hours(first, last)
            if hour.date() in self._energy
        ]

    def temperature_by_hour(
        self, first: datetime, last: datetime
    ) -> list[tuple[datetime, HourTemperature]]:
        """Return (hour, temperature) for each hour from `first` to `last` that has a value."""
        rows = []
        for hour in _hours(first, last):
            day = self._temperature.get(hour.date())
            if day is None:
                continue
            halves = [value for value in day[hour.hour * 2 : hour.hour * 2 + 2] if value is not None]
            if halves:
                rows.append(
                    (hour, HourTemperature(sum(halves) / len(halves), min(halves), max(halves)))
                )
        return rows

    def hourly_energy(self, day: date) -> list[float] | None:
        """Return the kWh used in each hour of a day, or None if the day has no record."""
        return self._energy.get(day)

    def energy(self, day: date) -> float | None:
        """Return the kWh used on a day, or None if the day has no record."""
        hours = self.hourly_energy(day)
        return None if hours is None else round(sum(hours), 1)

    @property
    def last_event(self) -> Event | None:
        """Return the newest event, or None if the log is empty."""
        return self.events[0] if self.events else None
