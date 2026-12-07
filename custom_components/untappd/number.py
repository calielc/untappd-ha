"""Update intervals, in minutes, outside and inside happy hour."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import UntappdConfigEntry
from .const import (
    CONF_HAPPY_INTERVAL,
    CONF_SCAN_INTERVAL,
    DEFAULT_HAPPY_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .settings import UntappdSettingEntity

PARALLEL_UPDATES = 0
MAX_MINUTES = 1440


async def async_setup_entry(
    hass: HomeAssistant, entry: UntappdConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            UntappdIntervalNumber(coordinator, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, "update_interval"),
            UntappdIntervalNumber(coordinator, CONF_HAPPY_INTERVAL, DEFAULT_HAPPY_INTERVAL, "happy_hour_interval"),
        ]
    )


class UntappdIntervalNumber(UntappdSettingEntity, NumberEntity):
    _attr_native_min_value = MIN_SCAN_INTERVAL
    _attr_native_max_value = MAX_MINUTES
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    @property
    def native_value(self) -> float:
        return float(self._option)

    async def async_set_native_value(self, value: float) -> None:
        self._save(int(value))
