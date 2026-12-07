"""Start and end of the happy-hour window."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import UntappdConfigEntry
from .const import CONF_HAPPY_END, CONF_HAPPY_START, DEFAULT_HAPPY_END, DEFAULT_HAPPY_START
from .settings import UntappdSettingEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: UntappdConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            UntappdTimeSetting(coordinator, CONF_HAPPY_START, DEFAULT_HAPPY_START, "happy_hour_start"),
            UntappdTimeSetting(coordinator, CONF_HAPPY_END, DEFAULT_HAPPY_END, "happy_hour_end"),
        ]
    )


class UntappdTimeSetting(UntappdSettingEntity, TimeEntity):
    @property
    def native_value(self) -> time:
        return time.fromisoformat(str(self._option))

    async def async_set_value(self, value: time) -> None:
        self._save(value.replace(microsecond=0).isoformat())
