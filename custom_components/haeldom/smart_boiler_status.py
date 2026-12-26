"""Decoding of a My Eldom smart boiler's full status.

The status the API returns carries more than the pyeldom library keeps: the timers, the next
timer event, the fault flags and the flags for what the boiler is doing right now. This module
reads those from the raw status.

It has no Home Assistant imports, so it can be tested on its own (see tests/).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from typing import Any

# The boiler reports this for a temperature it does not have.
INVALID_TEMPERATURE = -128

# Bit order of a timer's days: Monday is 1, Sunday is 64.
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

TIMER_EVENT_OFF = "off"
TIMER_EVENT_START = "start"
TIMER_EVENT_STOP = "stop"
TIMER_EVENT_DELAY = "delay"

# The "TimerSFI" codes: what the timers will do next.
TIMER_EVENTS = {
    0: TIMER_EVENT_OFF,
    1: TIMER_EVENT_START,
    2: TIMER_EVENT_STOP,
    3: TIMER_EVENT_DELAY,
}

# The "ErrorFlag" bits, in bit order. SL and SH are the boiler's lower and upper sensors.
FAULTS = (
    "sl_disconnected",
    "sl_short_circuit",
    "sh_disconnected",
    "sh_short_circuit",
    "frozen",
    "leakage",
    "heating_element_fault",
    "flash_fault",
)

# The API sends 16 fault bits; the ones past the named eight have no known meaning.
FAULT_BITS = 16


def parse_status_body(body: str) -> dict[str, Any]:
    """Return the status object from the body of a status response.

    The body is JSON whose "objectJson" member is the status, itself encoded as a JSON string.
    Some responses encode the whole body as a JSON string once more.
    """
    wrapper = json.loads(body)
    if isinstance(wrapper, str):
        wrapper = json.loads(wrapper)
    if not isinstance(wrapper, dict):
        raise ValueError("The status response is not a JSON object")

    status = wrapper.get("objectJson")
    if isinstance(status, str):
        status = json.loads(status)
    if not isinstance(status, dict):
        raise ValueError("The status response has no status object")

    return status


def _time_of_day(value: Any) -> str | None:
    """Return "HH:MM" from a timestamp such as "2000-01-01T15:45:00Z"."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%H:%M")
    except ValueError:
        return None


def _days(mask: Any) -> tuple[str, ...]:
    """Return the day names set in a days bit mask."""
    if not isinstance(mask, int):
        return ()
    return tuple(day for bit, day in enumerate(DAYS) if mask & (1 << bit))


@dataclass(frozen=True)
class Timer:
    """One timer: on its days, between begin and end, the boiler heats to the temperature."""

    enabled: bool
    days: tuple[str, ...]
    begin: str | None
    end: str | None
    temperature: float | None

    def as_dict(self) -> dict[str, Any]:
        """Return the timer as plain values, for a state attribute."""
        return {
            "enabled": self.enabled,
            "days": list(self.days),
            "begin": self.begin,
            "end": self.end,
            "temperature": self.temperature,
        }


class SmartBoilerStatus:
    """A smart boiler's status, read from the raw status object."""

    def __init__(self, raw: dict[str, Any]) -> None:
        """Wrap a raw status object, as parse_status_body returns it."""
        self.raw = raw

    def _flag(self, key: str) -> bool | None:
        value = self.raw.get(key)
        return value if isinstance(value, bool) else None

    @property
    def timers(self) -> list[Timer]:
        """Return every timer of the boiler, enabled or not, in the boiler's order."""
        alarms = self.raw.get("Alarms")
        if not isinstance(alarms, list):
            return []
        return [
            Timer(
                enabled=alarm.get("Enabled") is True,
                days=_days(alarm.get("DaysEnabled")),
                begin=_time_of_day(alarm.get("Begin")),
                end=_time_of_day(alarm.get("End")),
                temperature=alarm.get("Temperature"),
            )
            for alarm in alarms
            if isinstance(alarm, dict)
        ]

    @property
    def active_timer(self) -> Timer | None:
        """Return the enabled timer that covers the boiler's own clock, if any.

        "Date" is the boiler's local time, although it is written as UTC. A timer runs from its
        begin up to, but not including, its end.
        """
        date = self.raw.get("Date")
        if not isinstance(date, str):
            return None
        try:
            clock = datetime.fromisoformat(date.replace("Z", "+00:00"))
        except ValueError:
            return None

        day = DAYS[clock.weekday()]
        now = clock.strftime("%H:%M")
        for timer in self.timers:
            if (
                timer.enabled
                and day in timer.days
                and timer.begin is not None
                and timer.end is not None
                and timer.begin <= now < timer.end
            ):
                return timer
        return None

    @property
    def timer_event(self) -> str | None:
        """Return what the timers do next: off, start, stop or delay."""
        return TIMER_EVENTS.get(self.raw.get("TimerSFI"))

    @property
    def timer_event_time(self) -> str | None:
        """Return the time of day ("HH:MM") of the next timer event, if there is one."""
        if self.timer_event in (None, TIMER_EVENT_OFF):
            return None
        return _time_of_day(self.raw.get("TimerNDate"))

    @property
    def timer_start_day(self) -> str | None:
        """Return the day of the next start, when the next timer event is a start."""
        if self.timer_event != TIMER_EVENT_START:
            return None
        days = _days(self.raw.get("TimerStartDoW"))
        return days[0] if len(days) == 1 else None

    @property
    def timer_temperature(self) -> float | None:
        """Return the temperature the timers ask for right now."""
        value = self.raw.get("TimerSTempA")
        if not isinstance(value, (int, float)) or value == INVALID_TEMPERATURE:
            return None
        return value

    @property
    def faults(self) -> list[str]:
        """Return the faults the boiler reports, by name."""
        flags = self.raw.get("ErrorFlag")
        if not isinstance(flags, int):
            return []
        return [
            FAULTS[bit] if bit < len(FAULTS) else f"fault_{bit}"
            for bit in range(FAULT_BITS)
            if flags & (1 << bit)
        ]

    @property
    def anti_legionella_active(self) -> bool | None:
        """Return whether an anti-legionella heating cycle is running."""
        return self._flag("Antilegionela")

    @property
    def reduced_power(self) -> bool | None:
        """Return whether the boiler is heating with reduced power."""
        return self._flag("ALReducedPower")

    @property
    def frost_protection_active(self) -> bool | None:
        """Return whether the boiler is heating to protect itself from frost."""
        return self._flag("AntiFrost")

    @property
    def self_learning_minutes(self) -> int | None:
        """Return the minutes left of self-learning."""
        value = self.raw.get("SelfLearningCNT")
        return value if isinstance(value, int) else None
