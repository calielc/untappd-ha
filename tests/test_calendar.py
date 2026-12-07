"""The shared calendar: every user's check-ins in one place."""

from __future__ import annotations

import re
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.untappd.const import CONF_USERNAME, DOMAIN

PROFILE_HTML = (Path(__file__).parent / "fixtures" / "profile.html").read_text(encoding="utf-8")
# The same page with other check-in ids stands in for a second person.
OTHER_HTML = PROFILE_HTML.replace("checkin_200", "checkin_300").replace("checkin_199", "checkin_299")


def _url(username: str) -> re.Pattern[str]:
    return re.compile(rf"https://untappd\.com/user/{username}(\?.*)?$")


async def _add_user(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, username: str, html: str):
    aioclient_mock.get(_url(username), text=html)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: username}, unique_id=username)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _calendar_id(hass: HomeAssistant) -> str:
    entity_id = er.async_get(hass).async_get_entity_id("calendar", DOMAIN, "untappd_checkins")
    assert entity_id
    return entity_id


async def _events(hass: HomeAssistant) -> list[dict]:
    entity_id = _calendar_id(hass)
    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": entity_id, "start_date_time": "2026-01-01 00:00:00", "end_date_time": "2027-01-01 00:00:00"},
        blocking=True,
        return_response=True,
    )
    return response[entity_id]["events"]


async def test_all_users_share_one_calendar(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    await _add_user(hass, aioclient_mock, "testuser", PROFILE_HTML)
    await _add_user(hass, aioclient_mock, "friend", OTHER_HTML)

    events = await _events(hass)

    assert [e["summary"].split(":")[0] for e in events] == ["testuser", "friend", "testuser", "friend"]
    latest = events[-1]
    assert latest["summary"] == "friend: Dark Ale & Co. (4.25★)"
    assert latest["location"] == "The Pub"
    assert "Roasty & smooth" in latest["description"]
    calendars = [e for e in er.async_get(hass).entities.values() if e.domain == "calendar"]
    assert len(calendars) == 1


async def test_check_ins_stay_after_they_leave_the_profile_page(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _add_user(hass, aioclient_mock, "testuser", PROFILE_HTML)

    aioclient_mock.clear_requests()
    aioclient_mock.get(_url("testuser"), text=OTHER_HTML)  # two new ids, the old ones are gone
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert len(await _events(hass)) == 4


async def test_calendar_survives_unloading_the_entry_that_owns_it(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    first = await _add_user(hass, aioclient_mock, "testuser", PROFILE_HTML)
    await _add_user(hass, aioclient_mock, "friend", OTHER_HTML)

    assert await hass.config_entries.async_unload(first.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(_calendar_id(hass)).state != "unavailable"
    assert len(await _events(hass)) == 4  # history is kept for an unloaded user


async def test_deleting_a_user_removes_their_check_ins(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    first = await _add_user(hass, aioclient_mock, "testuser", PROFILE_HTML)
    await _add_user(hass, aioclient_mock, "friend", OTHER_HTML)

    await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()

    events = await _events(hass)
    assert {e["summary"].split(":")[0] for e in events} == {"friend"}
