"""Diagnostics for Untappd."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import UntappdConfigEntry

# The check-in URL holds the username; the venue and the comment are personal.
TO_REDACT = {"url", "venue", "comment"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UntappdConfigEntry) -> dict[str, Any]:
    """Return diagnostics without the username, the cookie or personal check-in text."""
    data = entry.runtime_data.data
    last_checkin = asdict(data.last_checkin) if data.last_checkin else None
    return {
        "stats": data.stats,
        "checkin_count_on_page": len(data.checkins),
        "last_checkin": async_redact_data(last_checkin, TO_REDACT) if last_checkin else None,
        "update_interval": str(entry.runtime_data.update_interval),
        "last_update_success": entry.runtime_data.last_update_success,
    }
