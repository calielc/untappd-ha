"""The Untappd integration (reads a public profile; Untappd closed its public API)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_USERNAME
from .coordinator import UntappdCoordinator
from .history import async_get_history

PLATFORMS = ["sensor", "event", "button", "number", "time", "calendar"]

type UntappdConfigEntry = ConfigEntry[UntappdCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: UntappdConfigEntry) -> bool:
    coordinator = UntappdCoordinator(hass, entry)
    await coordinator.async_load_library()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    history = await async_get_history(hass)

    def remember_checkins() -> None:
        if coordinator.data:
            history.add(coordinator.username, coordinator.data.checkins)

    remember_checkins()
    entry.async_on_unload(coordinator.async_add_listener(remember_checkins))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: UntappdConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: UntappdConfigEntry) -> bool:
    from .calendar import add_calendar_if_missing  # the platform imports this module

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        history = await async_get_history(hass)
        history.calendar_adders.pop(entry.entry_id, None)
        if history.calendar_owner == entry.entry_id:
            history.calendar_owner = None
            add_calendar_if_missing(history)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: UntappdConfigEntry) -> None:
    """Deleting a user also deletes their check-ins from the calendar."""
    (await async_get_history(hass)).remove_user(entry.data[CONF_USERNAME])
