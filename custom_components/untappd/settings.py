"""Update-interval and happy-hour settings as entities. They write the same options as the options flow."""

from __future__ import annotations

from homeassistant.helpers.entity import EntityCategory

from . import UntappdConfigEntry
from .coordinator import UntappdCoordinator
from .entity import UntappdEntity


class UntappdSettingEntity(UntappdEntity):
    """Base for entities that show and change one option of the config entry."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: UntappdCoordinator, key: str, default: str | int, name_key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._default = default
        self._attr_translation_key = name_key
        self._attr_unique_id = f"{coordinator.username.lower()}_{name_key}"

    @property
    def _entry(self) -> UntappdConfigEntry:
        return self.coordinator.config_entry

    @property
    def _option(self) -> str | int:
        return self._entry.options.get(self._key, self._default)

    def _save(self, value: str | int) -> None:
        # The entry reloads on an options change (see __init__), which applies the new schedule.
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, self._key: value})
