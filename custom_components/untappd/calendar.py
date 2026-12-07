"""One calendar with the check-ins of every configured user."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import UntappdConfigEntry
from .const import DOMAIN
from .history import CheckinHistory, async_get_history

PARALLEL_UPDATES = 0
# A check-in is a moment; the calendar needs a length.
DURATION = timedelta(minutes=30)


async def async_setup_entry(
    hass: HomeAssistant, entry: UntappdConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    history = await async_get_history(hass)
    history.calendar_adders[entry.entry_id] = async_add_entities
    add_calendar_if_missing(history)


@callback
def add_calendar_if_missing(history: CheckinHistory) -> None:
    """There is one calendar for all users, created by the first entry that can."""
    if history.calendar_owner is None and history.calendar_adders:
        history.calendar_owner, async_add_entities = next(iter(history.calendar_adders.items()))
        async_add_entities([UntappdCalendar(history)])


def _event(checkin_id: str, when: datetime, record: dict) -> CalendarEvent:
    rating = f" ({record['rating']:g}★)" if record["rating"] else ""
    description = [record["brewery"], record["comment"], record["url"]]
    return CalendarEvent(
        uid=checkin_id,
        start=dt_util.as_local(when),
        end=dt_util.as_local(when + DURATION),
        summary=f"{record['user']}: {record['beer'] or 'Check-in'}{rating}",
        description="\n".join(line for line in description if line),
        location=record["venue"],
    )


class UntappdCalendar(CalendarEntity):
    _attr_name = "Untappd check-ins"
    _attr_unique_id = f"{DOMAIN}_checkins"
    _attr_should_poll = False

    def __init__(self, history: CheckinHistory) -> None:
        self._history = history

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._history.add_listener(self.async_write_ha_state))

    @property
    def event(self) -> CalendarEvent | None:
        """The check-in going on now: the calendar is "on" for half an hour after the latest one."""
        now = dt_util.utcnow()
        for checkin_id, when, record in reversed(self._history.checkins()):
            if when <= now < when + DURATION:
                return _event(checkin_id, when, record)
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            _event(checkin_id, when, record)
            for checkin_id, when, record in self._history.checkins()
            if when < end_date and when + DURATION > start_date
        ]
