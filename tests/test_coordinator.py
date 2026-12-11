"""Coordinator behaviour with Home Assistant's test harness and mocked HTTP."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest
from aiohttp import ClientError
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.untappd import coordinator as coordinator_module
from custom_components.untappd.const import CONF_COOKIE, CONF_USERNAME, DOMAIN
from custom_components.untappd.coordinator import UntappdCoordinator, async_fetch_beer_page, async_fetch_html

FIXTURES = Path(__file__).parent / "fixtures"
PROFILE_HTML = (FIXTURES / "profile.html").read_text(encoding="utf-8")
BEERS_HTML = (FIXTURES / "beers.html").read_text(encoding="utf-8")  # 3 beers
PROFILE_URL = re.compile(r"https://untappd\.com/user/testuser(\?.*)?$")
FIRST_PAGE_URL = re.compile(r"https://untappd\.com/user/testuser/beers.*")
NEXT_PAGE_URL = re.compile(r"https://untappd\.com/profile/more_beer/testuser/3.*")


def _make_coordinator(hass: HomeAssistant, *, cookie: str | None) -> UntappdCoordinator:
    data = {CONF_USERNAME: "testuser"}
    if cookie:
        data[CONF_COOKIE] = cookie
    entry = MockConfigEntry(domain=DOMAIN, data=data)
    entry.add_to_hass(hass)
    return UntappdCoordinator(hass, entry)


async def test_login_redirect_without_cookie_is_not_an_auth_failure(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, status=302, headers={"Location": "https://untappd.com/login"})
    with pytest.raises(ValueError, match="unexpected_redirect"):
        await async_fetch_html(hass, "https://untappd.com/user/testuser")


async def test_login_redirect_with_cookie_asks_for_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, status=302, headers={"Location": "https://untappd.com/login"})
    with pytest.raises(ConfigEntryAuthFailed):
        await async_fetch_html(hass, "https://untappd.com/user/testuser", cookie="a=b")


async def test_beer_history_failure_keeps_profile_data(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, exc=ClientError("boom"))
    coordinator = _make_coordinator(hass, cookie="a=b")

    data = await coordinator._async_update_data()

    assert data.stats["total"] == 1321
    assert data.beer_stats == {}  # no full sync yet, so no statistics


async def test_expired_cookie_on_beer_history_still_asks_for_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, status=302, headers={"Location": "https://untappd.com/login"})
    coordinator = _make_coordinator(hass, cookie="a=b")

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_corrupt_cache_is_discarded(hass: HomeAssistant, hass_storage: dict) -> None:
    hass_storage["untappd.testuser.beers"] = {
        "version": 1,
        "key": "untappd.testuser.beers",
        "data": {"synced": "2026-11-01T00:00:00+00:00", "beers": [{"unexpected": 1}]},
    }
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator.async_load_library()

    assert coordinator._beers == {}
    assert coordinator._last_full_sync is None


async def test_full_sync_cut_short_keeps_the_old_library(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "PAGE_DELAY", 0)
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    aioclient_mock.get(NEXT_PAGE_URL, text="<html></html>")  # an empty page ends the walk
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator._async_full_sync(expected=1227)  # the profile says 1227 unique beers, only 3 came back

    assert coordinator._beers == {}
    assert coordinator._last_full_sync is None


async def test_full_sync_matching_the_profile_replaces_the_library(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "PAGE_DELAY", 0)
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    aioclient_mock.get(NEXT_PAGE_URL, text="<html></html>")
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator._async_full_sync(expected=3)

    assert len(coordinator._beers) == 3
    assert coordinator._last_full_sync is not None
    assert coordinator._last_total is None  # the newest page is read again on the next poll


async def test_newest_beer_page_is_only_read_when_the_total_changed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    coordinator = _make_coordinator(hass, cookie="a=b")
    coordinator._last_full_sync = coordinator_module.dt_util.utcnow()  # no full sync needed

    def beer_page_requests() -> int:
        return sum(1 for call in aioclient_mock.mock_calls if "/beers" in str(call[1]))

    await coordinator._async_update_data()
    await coordinator._async_update_data()  # same total: no second request
    assert beer_page_requests() == 1

    aioclient_mock.clear_requests()
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML.replace("1,321", "1,322"))
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    await coordinator._async_update_data()  # one more check-in: read the page again
    assert beer_page_requests() == 1


async def test_failed_beer_page_is_retried_on_the_next_poll(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, exc=ClientError("boom"))
    coordinator = _make_coordinator(hass, cookie="a=b")
    coordinator._last_full_sync = coordinator_module.dt_util.utcnow()

    await coordinator._async_update_data()

    assert coordinator._last_total is None  # the failed read must not count as done


@pytest.mark.parametrize(
    ("header", "expected"),
    [(None, 3600), ("abc", 3600), ("5", 900), ("1800", 1800), ("999999", 21600)],
)
def test_retry_after_is_kept_within_bounds(header: str | None, expected: int) -> None:
    assert coordinator_module._retry_after_seconds(header) == expected


@pytest.mark.parametrize("status", [403, 429])
async def test_rate_limit_status_raises_rate_limited(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    aioclient_mock.get(PROFILE_URL, status=status, headers={"Retry-After": "1800"})
    with pytest.raises(coordinator_module.RateLimitedError) as err:
        await async_fetch_html(hass, "https://untappd.com/user/testuser")
    assert err.value.retry_after == 1800


async def test_rate_limit_stops_further_requests(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, status=429)
    coordinator = _make_coordinator(hass, cookie=None)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    requests = aioclient_mock.call_count
    with pytest.raises(UpdateFailed, match="backing off"):
        await coordinator._async_update_data()

    assert aioclient_mock.call_count == requests  # nothing was sent while backing off


async def test_failed_full_sync_resumes_where_it_stopped(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(coordinator_module, "PAGE_DELAY", 0)
    beers = coordinator_module.parse_beers(BEERS_HTML)
    offsets: list[int] = []
    outcomes = iter([beers[:2], ClientError("boom"), beers[2:], []])

    async def fake_page(hass, username, cookie, user_agent, offset=0):
        offsets.append(offset)
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(coordinator_module, "async_fetch_beer_page", fake_page)
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator._async_full_sync(expected=3)  # fails on the second page
    assert coordinator._last_full_sync is None
    await coordinator._async_full_sync(expected=3)  # continues at offset 2, does not start over

    assert offsets == [0, 2, 2, 3]
    assert len(coordinator._beers) == 3
    assert coordinator._sync_beers == {}


async def test_rate_limit_on_beer_page_keeps_the_sensors_available(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, status=429)
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator.async_refresh()
    requests = aioclient_mock.call_count
    await coordinator.async_refresh()  # backing off: nothing is sent, the last data stays

    assert coordinator.last_update_success
    assert coordinator.data.stats["total"] == 1321
    assert aioclient_mock.call_count == requests


async def test_newest_beer_page_is_read_again_after_some_hours(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    coordinator = _make_coordinator(hass, cookie="a=b")
    coordinator._last_full_sync = coordinator_module.dt_util.utcnow()
    await coordinator._async_update_data()

    coordinator._last_page_read -= timedelta(hours=7)  # same total, but the last read is old
    await coordinator._async_update_data()

    assert sum(1 for call in aioclient_mock.mock_calls if "/beers" in str(call[1])) == 2


async def test_incomplete_full_sync_waits_before_trying_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coordinator_module, "PAGE_DELAY", 0)
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    aioclient_mock.get(NEXT_PAGE_URL, text="<html></html>")
    coordinator = _make_coordinator(hass, cookie="a=b")

    await coordinator._async_full_sync(expected=1227)
    assert coordinator._sync_not_before is not None
    await coordinator._async_update_data()  # stale, but cooling down: no new walk

    assert not coordinator._syncing


async def test_beer_pagination_sends_xhr_headers_only_for_subsequent_pages(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(FIRST_PAGE_URL, text=BEERS_HTML)
    aioclient_mock.get(NEXT_PAGE_URL, text=BEERS_HTML)

    await async_fetch_beer_page(hass, "testuser", "a=b", None, offset=0)
    await async_fetch_beer_page(hass, "testuser", "a=b", None, offset=3)

    first_headers = aioclient_mock.mock_calls[0][3]
    next_headers = aioclient_mock.mock_calls[1][3]
    assert "X-Requested-With" not in first_headers
    assert "Referer" not in first_headers
    assert next_headers["X-Requested-With"] == "XMLHttpRequest"
    assert next_headers["Referer"] == "https://untappd.com/user/testuser/beers?sort=date"
    assert next_headers["Cookie"] == "a=b"
    assert "User-Agent" in next_headers


async def test_extra_headers_cannot_override_cookie_or_user_agent(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)

    await async_fetch_html(
        hass,
        "https://untappd.com/user/testuser",
        cookie="a=b",
        user_agent="real-ua",
        extra_headers={"Cookie": "evil=1", "User-Agent": "evil-ua", "X-Requested-With": "XMLHttpRequest"},
    )

    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Cookie"] == "a=b"
    assert headers["User-Agent"] == "real-ua"
    assert headers["X-Requested-With"] == "XMLHttpRequest"


@pytest.mark.parametrize(
    "body",
    ['{"error": "rate_limited"}', "<html><head><title>Just a moment...</title></head></html>"],
)
async def test_bad_reply_on_later_beer_page_raises_unreadable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body: str
) -> None:
    aioclient_mock.get(NEXT_PAGE_URL, text=body)

    with pytest.raises(ValueError, match="beer_history_unreadable"):
        await async_fetch_beer_page(hass, "testuser", "a=b", None, offset=3)
