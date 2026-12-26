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


def _whole(value: Any) -> Any:
    """Return a number without its ".0": the API sends whole degrees as 38.0."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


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
                temperature=_whole(alarm.get("Temperature")),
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

    def _option(self, key: str, options: tuple[str, ...]) -> str | None:
        """Return the option a setting's number (or flag) stands for."""
        value = self.raw.get(key)
        if isinstance(value, (bool, int)) and 0 <= int(value) < len(options):
            return options[int(value)]
        return None

    @property
    def automatic_datetime(self) -> bool | None:
        """Return whether the boiler's clock is set automatically."""
        return self._flag("AutomaticDatetime")

    @property
    def compensation(self) -> bool | None:
        """Return whether the seasonal compensation is on."""
        return self._flag("Compensation")

    @property
    def smart_control(self) -> str | None:
        """Return the correction of the Smart mode: "0", "+3" or "+6"."""
        return self._option("SmartBoilerControl", SMART_CONTROL_OPTIONS)

    @property
    def usage_type(self) -> str | None:
        """Return what the Smart mode gives priority to."""
        return self._option("UsageType", USAGE_TYPE_OPTIONS)

    @property
    def weekly_programmer(self) -> str | None:
        """Return what the timers do: change the temperature, or switch on and off."""
        return self._option("WeeklyProgramator", WEEKLY_PROGRAMMER_OPTIONS)

    @property
    def volume(self) -> str | None:
        """Return the tank's volume, as the site names it."""
        return self._option("VolumeIDX", VOLUME_OPTIONS)

    @property
    def power(self) -> str | None:
        """Return the power of the heating element in kW, as the site names it."""
        return self._option("PowerIDX", POWER_OPTIONS)

    @property
    def low_tariff_begin(self) -> str | None:
        """Return when the low cost tariff begins ("HH:MM"); the status calls it Rate2Start."""
        return _time_of_day(self.raw.get("Rate2Start"))

    @property
    def low_tariff_end(self) -> str | None:
        """Return when the low cost tariff ends ("HH:MM"); the status calls it Rate1Start."""
        return _time_of_day(self.raw.get("Rate1Start"))


# --- Settings -------------------------------------------------------------------------------
#
# The boiler's settings are part of the status. They are changed as the My Eldom site does it:
# the whole settings object, timers included, is posted to /api/smartboiler/save in the site's
# own field names. build_save_payload makes that object from a status.

# "SmartBoilerControl": the correction of the Smart mode, in degrees.
SMART_CONTROL_OPTIONS = ("0", "+3", "+6")

# "UsageType": what the Smart mode gives priority to.
USAGE_TYPE_OPTIONS = ("night_energy", "schedule", "schedule_en814")

# "WeeklyProgramator": False makes the timers change the temperature, True switches on and off.
WEEKLY_PROGRAMMER_OPTIONS = ("change_temperature", "on_off")

# "VolumeIDX": the tank's volume, in litres (80M1 and 80M2 are two 80 litre models).
VOLUME_OPTIONS = ("30", "50", "60", "65", "80M1", "80M2", "100", "120", "150")

# "PowerIDX": the power of the heating element, in kW.
POWER_OPTIONS = (
    "0.75", "1.0", "1.2", "1.5", "1.6", "2.0", "2.2", "2.5", "3.0", "3.15", "3.5", "4.0", "4.5",
)  # fmt: skip

# The settings that can be changed: the name in the save object, and the name in the status.
SAVE_SETTINGS = {
    "automaticDatetime": "AutomaticDatetime",
    "smartBoilerControl": "SmartBoilerControl",
    "usageType": "UsageType",
    "rate1Start": "Rate1Start",
    "rate2Start": "Rate2Start",
    "Compensation": "Compensation",
    "weeklyProgramator": "WeeklyProgramator",
    "powerIDX": "PowerIDX",
    "volumeIDX": "VolumeIDX",
}

SAVE_TIME_SETTINGS = ("rate1Start", "rate2Start")

# "ReturnStatus" of a save: -1 is an error, 0 success, 1 means another save is still running.
SAVE_STATUS_SUCCESS = 0
SAVE_STATUS_LOCKED = 1


class SaveError(Exception):
    """The boiler's settings could not be saved."""


class SaveLockedError(SaveError):
    """Another save is still being applied to the boiler; try again in a few seconds."""


def _save_time(value: Any, what: str) -> str:
    """Return a time of day as the site sends it: the time, written as UTC, on a fixed date."""
    time = value if _is_time_of_day(value) else _time_of_day(value)
    if time is None:
        raise ValueError(f"{what} is not a time of day: {value!r}")
    return f"2016-02-01T{time}:00.000Z"


def _is_time_of_day(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError:
        return False
    return len(value) == 5


# A timer's temperature must be within these, as on the site.
TIMER_MIN_TEMPERATURE = 20
TIMER_MAX_TEMPERATURE = 75


def timers_to_alarms(timers: Any, current: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the boiler's timers ("Alarms", in the status's form) replaced by `timers`.

    The boiler has a fixed number of timers: `current` is what it has now. `timers` is a list
    of at most that many, each a mapping with "days" (names from DAYS), "begin" and "end"
    ("HH:MM", begin before end), "temperature" (a whole number of degrees) and, optionally,
    "enabled" (True if left out). The timers the list does not reach are kept, switched off.
    Anything else raises ValueError that says which timer is wrong.
    """
    if not isinstance(timers, (list, tuple)):
        raise ValueError("The timers must be a list")
    if len(timers) > len(current):
        raise ValueError(
            f"The boiler has {len(current)} timers, {len(timers)} were given"
        )

    alarms = []
    for number, timer in enumerate(timers, start=1):
        if not isinstance(timer, dict):
            raise ValueError(f"Timer {number} is not a mapping")

        enabled = timer.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"Timer {number}: enabled must be true or false")

        days = timer.get("days")
        if (
            not isinstance(days, (list, tuple))
            or any(day not in DAYS for day in days)
            or len(set(days)) != len(days)
        ):
            raise ValueError(f"Timer {number}: days must be a list of {', '.join(DAYS)}")
        if enabled and not days:
            raise ValueError(f"Timer {number} is enabled but has no days")

        begin, end = timer.get("begin"), timer.get("end")
        if not _is_time_of_day(begin) or not _is_time_of_day(end):
            raise ValueError(f"Timer {number}: begin and end must be times as HH:MM")
        if begin >= end:
            raise ValueError(f"Timer {number}: begin must be before end")

        temperature = _whole(timer.get("temperature"))
        if (
            isinstance(temperature, bool)
            or not isinstance(temperature, int)
            or not TIMER_MIN_TEMPERATURE <= temperature <= TIMER_MAX_TEMPERATURE
        ):
            raise ValueError(
                f"Timer {number}: temperature must be a whole number from "
                f"{TIMER_MIN_TEMPERATURE} to {TIMER_MAX_TEMPERATURE}"
            )

        alarms.append(
            {
                "ID": 0,
                "Enabled": enabled,
                "Begin": f"2000-01-01T{begin}:00Z",
                "End": f"2000-01-01T{end}:00Z",
                "Temperature": temperature,
                "DaysEnabled": sum(1 << DAYS.index(day) for day in days),
            }
        )

    for alarm in current[len(timers) :]:
        alarms.append({**alarm, "Enabled": False})
    return alarms


def build_save_payload(
    raw: dict[str, Any],
    changes: dict[str, Any] | None = None,
    timers: Any = None,
) -> dict[str, Any]:
    """Return the object to post to /api/smartboiler/save: the status's settings, with changes.

    `changes` maps names from SAVE_SETTINGS to new values; the two times are given as "HH:MM".
    `timers`, if given, replaces the timers (see timers_to_alarms). Everything else is carried
    over from the status unchanged, because a save replaces all of the boiler's settings and
    timers. A status that lacks a setting raises ValueError, so an incomplete object is never
    sent. The object has the members the site sends, including the ones that only matter to
    the site's own pages.
    """
    changes = changes or {}
    unknown = set(changes) - set(SAVE_SETTINGS)
    if unknown:
        raise ValueError(f"Not a setting: {', '.join(sorted(unknown))}")

    def field(key: str) -> Any:
        if key not in raw:
            raise ValueError(f"The status has no {key}")
        return raw[key]

    alarms = field("Alarms")
    if not isinstance(alarms, list):
        raise ValueError("The status has no list of timers")
    if timers is not None:
        alarms = timers_to_alarms(timers, alarms)

    payload: dict[str, Any] = {
        "listeners": {},
        "INVALID_TEMPERATURE": INVALID_TEMPERATURE,
        "formid": 0,
        "alarms": [
            {
                "listeners": {},
                "validateTime": False,
                "daysEnabled": alarm["DaysEnabled"],
                "step": 1,
                "id": index,
                "enabled": alarm["Enabled"],
                "begin": _save_time(alarm["Begin"], "A timer's begin"),
                "end": _save_time(alarm["End"], "A timer's end"),
                "temperature": _whole(alarm["Temperature"]),
                "rangeMin": 20,
                "rangeMax": 75,
            }
            for index, alarm in enumerate(alarms)
        ],
    }

    for name, key in SAVE_SETTINGS.items():
        value = changes[name] if name in changes else field(key)
        payload[name] = _save_time(value, name) if name in SAVE_TIME_SETTINGS else value

    payload["hasAnode"] = field("HasAnode")
    payload["hasAntilegionela"] = field("HasAntilegionela")
    payload["deviceId"] = field("DeviceID")
    payload["state"] = field("State")
    payload["HardwareVersion"] = field("HardwareVersion")
    payload["SoftwareVersion"] = field("SoftwareVersion")
    payload["setTemp"] = field("SetTemp")
    return payload


def check_save_result(body: str) -> None:
    """Raise SaveError unless the body of a save response reports success."""
    try:
        result = json.loads(body)
        if isinstance(result, str):
            result = json.loads(result)
        if not isinstance(result, dict):
            raise ValueError("not a JSON object")
        if not result.get("status"):
            raise SaveError(result.get("statusMessage") or "The save was refused")
        outcome = result.get("objectJson")
        if isinstance(outcome, str):
            outcome = json.loads(outcome)
        if not isinstance(outcome, dict):
            raise ValueError("no save result")
    except ValueError as err:
        raise SaveError(f"The save response could not be read: {err}") from err

    status = outcome.get("ReturnStatus")
    if status == SAVE_STATUS_LOCKED:
        raise SaveLockedError("Another save is still being applied to the boiler")
    if status != SAVE_STATUS_SUCCESS:
        raise SaveError(f"The boiler did not accept the save (status {status})")


def with_changes(
    raw: dict[str, Any], changes: dict[str, Any] | None = None, timers: Any = None
) -> dict[str, Any]:
    """Return a copy of a status with saved changes applied, in the status's own form."""
    updated = dict(raw)
    changes = changes or {}
    if timers is not None:
        updated["Alarms"] = timers_to_alarms(timers, raw["Alarms"])
    for name, value in changes.items():
        if name in SAVE_TIME_SETTINGS:
            value = f"2000-01-01T{value}:00Z"
        updated[SAVE_SETTINGS[name]] = value
    return updated


# An export of a boiler's settings and timers: what export_settings returns and read_export
# takes. The settings are named as in the save object, the times are "HH:MM", and the timers
# are as the Timers sensor shows them.
EXPORT_VERSION = 1
_FLAG_SETTINGS = ("automaticDatetime", "Compensation", "weeklyProgramator")
_INDEX_SETTINGS = {
    "smartBoilerControl": len(SMART_CONTROL_OPTIONS),
    "usageType": len(USAGE_TYPE_OPTIONS),
    "powerIDX": len(POWER_OPTIONS),
    "volumeIDX": len(VOLUME_OPTIONS),
}


def export_settings(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a status's settings and timers as plain data that read_export takes back."""
    settings = {}
    for name, key in SAVE_SETTINGS.items():
        if key not in raw:
            raise ValueError(f"The status has no {key}")
        value = raw[key]
        if name in SAVE_TIME_SETTINGS:
            value = _time_of_day(value)
            if value is None:
                raise ValueError(f"{key} is not a time of day: {raw[key]!r}")
        settings[name] = value
    return {
        "version": EXPORT_VERSION,
        "settings": settings,
        "timers": [timer.as_dict() for timer in SmartBoilerStatus(raw).timers],
    }


def read_export(data: Any) -> tuple[dict[str, Any], list | None]:
    """Return (changes, timers) from an export, for build_save_payload.

    The export may hold only some settings, or only the timers. Raises ValueError that says
    what is wrong for anything that is not an export: nothing of it is used then. The timers
    themselves are checked by timers_to_alarms, when the save is built.
    """
    if not isinstance(data, dict):
        raise ValueError("The export must be a mapping")
    version = data.get("version", EXPORT_VERSION)
    if version != EXPORT_VERSION:
        raise ValueError(f"The export is of version {version!r}, not {EXPORT_VERSION}")

    settings = data.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("The export's settings must be a mapping")
    unknown = set(settings) - set(SAVE_SETTINGS)
    if unknown:
        raise ValueError(f"Not a setting: {', '.join(sorted(map(str, unknown)))}")

    for name, value in settings.items():
        if name in _FLAG_SETTINGS:
            valid = isinstance(value, bool)
        elif name in SAVE_TIME_SETTINGS:
            valid = _is_time_of_day(value)
        else:
            valid = type(value) is int and 0 <= value < _INDEX_SETTINGS[name]
        if not valid:
            raise ValueError(f"{name} cannot be {value!r}")

    timers = data.get("timers")
    if timers is not None and not isinstance(timers, list):
        raise ValueError("The export's timers must be a list")
    if not settings and timers is None:
        raise ValueError("The export has neither settings nor timers")
    return dict(settings), timers
