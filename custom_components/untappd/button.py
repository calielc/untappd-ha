"""A button that reads the Untappd profile now, instead of waiting for the next update."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import UntappdConfigEntry
from .coordinator import UntappdCoordinator
from .entity import UntappdEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: UntappdConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([UntappdRefreshButton(entry.runtime_data)])


class UntappdRefreshButton(UntappdEntity, ButtonEntity):
    _attr_translation_key = "refresh"

    def __init__(self, coordinator: UntappdCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.username.lower()}_refresh"

    async def async_press(self) -> None:
        # The coordinator's own debounce keeps repeated presses from hammering Untappd,
        # and a rate-limit backoff still applies.
        await self.coordinator.async_request_refresh()
