"""Every check-in seen so far, for all configured users, kept on disk for the shared calendar.

The public profile only lists the latest check-ins, so the history grows from the moment a user is added.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .parser import Checkin

_KEY = f"{DOMAIN}_history"
_SAVE_DELAY = 10  # seconds
_FIELDS = ("beer", "brewery", "rating", "venue", "comment", "url")


class CheckinHistory:
    """One instance for the whole integration."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.checkins")
        self._loaded: asyncio.Task | None = None
        # username (lower case) -> check-in id -> stored check-in
        self.users: dict[str, dict[str, dict]] = {}
        self._listeners: list[Callable[[], None]] = []
        # The calendar belongs to one config entry; these let another one take it over.
        self.calendar_adders: dict[str, AddEntitiesCallback] = {}
        self.calendar_owner: str | None = None

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        self.users = (stored or {}).get("users", {})

    @callback
    def add(self, username: str, checkins: list[Checkin]) -> None:
        """Remember these check-ins. A check-in seen again replaces the stored one (an edited rating)."""
        known = self.users.setdefault(username.lower(), {})
        changed = False
        for checkin in checkins:
            if checkin.checkin_time is None:
                continue
            when = checkin.checkin_time
            if when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            record = {"user": username, "time": when.isoformat()}
            record.update({name: getattr(checkin, name) for name in _FIELDS})
            if known.get(checkin.checkin_id) != record:
                known[checkin.checkin_id] = record
                changed = True
        if changed:
            self._changed()

    @callback
    def remove_user(self, username: str) -> None:
        if self.users.pop(username.lower(), None) is not None:
            self._changed()

    def checkins(self) -> list[tuple[str, datetime, dict]]:
        """All check-ins of all users, oldest first."""
        found = [
            (checkin_id, datetime.fromisoformat(record["time"]), record)
            for known in self.users.values()
            for checkin_id, record in known.items()
        ]
        return sorted(found, key=lambda item: item[1])

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(lambda: {"users": self.users}, _SAVE_DELAY)
        for listener in list(self._listeners):
            listener()


async def async_get_history(hass: HomeAssistant) -> CheckinHistory:
    """The shared history, loaded once even when several entries set up at the same time."""
    history: CheckinHistory | None = hass.data.get(_KEY)
    if history is None:
        history = hass.data[_KEY] = CheckinHistory(hass)
        history._loaded = hass.async_create_task(history.async_load())
    await history._loaded
    return history
