"""The integration set up end to end: sensors, the check-in event, diagnostics and unload."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.untappd.const import CONF_COOKIE, CONF_USERNAME, DOMAIN
from custom_components.untappd.diagnostics import async_get_config_entry_diagnostics

PROFILE_HTML = (Path(__file__).parent / "fixtures" / "profile.html").read_text(encoding="utf-8")
BEERS_URL = re.compile(r"https://untappd\.com/(user/testuser/beers|profile/more_beer/testuser/\d+).*")
PROFILE_URL = re.compile(r"https://untappd\.com/user/testuser(\?.*)?$")
NEW_CHECKIN_HTML = PROFILE_HTML.replace(
    'id="checkin_200" data-checkin-id="200"', 'id="checkin_201" data-checkin-id="201"'
)


async def _setup(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, **data) -> MockConfigEntry:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: "testuser", **data}, unique_id="testuser")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id, f"no {platform} entity with unique id {unique_id}"
    return entity_id


async def test_profile_sensors(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    await _setup(hass, aioclient_mock)

    assert hass.states.get(_entity_id(hass, "sensor", "testuser_total")).state == "1321"
    assert hass.states.get(_entity_id(hass, "sensor", "testuser_unique")).state == "1227"
    assert hass.states.get(_entity_id(hass, "sensor", "testuser_friends")).state == "28"
    assert hass.states.get(_entity_id(hass, "sensor", "testuser_last_beer")).state == "Dark Ale & Co."
    assert hass.states.get(_entity_id(hass, "sensor", "testuser_last_rating")).state == "4.25"


async def test_beer_history_sensors_need_a_cookie(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    await _setup(hass, aioclient_mock)

    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "testuser_average_rating") is None


async def test_event_fires_only_for_new_checkins(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    entry = await _setup(hass, aioclient_mock)
    event_id = _entity_id(hass, "event", "testuser_checkin_event")
    assert hass.states.get(event_id).attributes.get("event_type") is None  # start-up does not replay old check-ins

    aioclient_mock.clear_requests()
    aioclient_mock.get(PROFILE_URL, text=NEW_CHECKIN_HTML)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    attributes = hass.states.get(event_id).attributes
    assert attributes["event_type"] == "new_checkin"
    assert attributes["checkin_id"] == "201"
    assert attributes["beer"] == "Dark Ale & Co."

    await entry.runtime_data.async_refresh()  # the same page again: nothing new
    await hass.async_block_till_done()
    assert hass.states.get(event_id).attributes["checkin_id"] == "201"


async def test_diagnostics_hide_personal_data(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("custom_components.untappd.coordinator.PAGE_DELAY", 0)
    aioclient_mock.get(BEERS_URL, text="<html></html>")  # beer history: nothing to read
    entry = await _setup(hass, aioclient_mock, **{CONF_COOKIE: "session=super-secret"})

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    last = diagnostics["last_checkin"]
    assert last["url"] == last["venue"] == last["comment"] == "**REDACTED**"
    assert last["beer"] == "Dark Ale & Co."
    assert diagnostics["stats"]["total"] == 1321
    dumped = json.dumps(diagnostics, default=str)
    assert "super-secret" not in dumped
    assert "The Pub" not in dumped
    assert "Roasty" not in dumped


@pytest.mark.parametrize("status", [404, 500])
async def test_setup_retries_when_the_profile_cannot_be_read(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    aioclient_mock.get(PROFILE_URL, status=status)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: "testuser"}, unique_id="testuser")
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    entry = await _setup(hass, aioclient_mock)

    assert await hass.config_entries.async_unload(entry.entry_id)

    assert entry.state is ConfigEntryState.NOT_LOADED
