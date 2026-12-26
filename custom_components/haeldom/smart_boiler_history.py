"""A smart boiler's statistics and events, as the My Eldom site's Statistic and Diagnostic tabs.

The site reads both from the device endpoints, by the boiler's numeric ID:

    POST /api/device/getstat    {"deviceId": 25}   -> the last 60 days, two records a day
    POST /api/device/getevents  {"deviceId": 25}   -> the boiler's event log

A statistics record holds one day as "index:value;index:value": with statisticType 0 the energy
used in each hour, in tenths of a kWh, and with statisticType 1 the average temperature of each
half hour. Hours and half hours without a value are left out. The boiler uploads them about an
hour or two late, so the running day is never complete.

All times are the boiler's wall-clock times: the "Z" the API ends them with is not a time zone.

Nothing here needs Home Assistant, so that the tests can run without it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json

STATISTIC_ENERGY = 0
ENERGY_UNIT_KWH = 0.1
HOURS = 24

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


def parse_energy(body: str) -> dict[date, list[float]]:
    """Return the energy used in each hour of each day, in kWh, from a getstat response."""
    days: dict[date, list[float]] = {}
    for record in _records(body):
        if record.get("statisticType") != STATISTIC_ENERGY:
            continue
        try:
            year, month, day = (int(part) for part in record["dateData"].split(":"))
            hours = [0.0] * HOURS
            for pair in filter(None, record.get("statInformation", "").split(";")):
                hour, value = pair.split(":")
                hours[int(hour)] = round(float(value) * ENERGY_UNIT_KWH, 1)
            days[date(year, month, day)] = hours
        except (KeyError, ValueError, IndexError, AttributeError):
            continue  # a record that cannot be read is left out, the others still count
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


class SmartBoilerHistory:
    """What a smart boiler has recorded: its energy use by hour and its events."""

    def __init__(self, energy: dict[date, list[float]], events: list[Event]) -> None:
        """Keep the parsed statistics and events."""
        self._energy = energy
        self.events = events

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
