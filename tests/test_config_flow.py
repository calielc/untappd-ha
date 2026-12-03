"""Config flow, reauth and the cookie clean-up."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.untappd.config_flow import _clean_cookie
from custom_components.untappd.const import CONF_COOKIE, CONF_USERNAME, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
PROFILE_HTML = (FIXTURES / "profile.html").read_text(encoding="utf-8")
BEERS_HTML = (FIXTURES / "beers.html").read_text(encoding="utf-8")
PROFILE_URL = re.compile(r"https://untappd\.com/user/testuser(\?.*)?$")
BEERS_URL = re.compile(r"https://untappd\.com/user/testuser/beers.*")
LOGIN = {"Location": "https://untappd.com/login"}


@pytest.fixture(autouse=True)
def _no_setup():
    """The flow tests stop at creating the entry; setting it up is covered elsewhere."""
    with patch("custom_components.untappd.async_setup_entry", return_value=True) as setup:
        yield setup


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("  a=b;   c=d ", "a=b; c=d"),
        ("Cookie: a=b; c=d", "a=b; c=d"),
        ("cookie:a=b", "a=b"),
        ("a=b;\nc=d", "a=b; c=d"),
        ("Cookie:   ", None),
    ],
)
def test_clean_cookie(raw: str | None, expected: str | None) -> None:
    assert _clean_cookie(raw) == expected


async def _start(hass: HomeAssistant, user_input: dict):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_username_only(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)

    result = await _start(hass, {CONF_USERNAME: " @testuser "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Untappd (testuser)"
    assert result["data"] == {CONF_USERNAME: "testuser"}


async def test_cookie_is_cleaned_and_stored(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(BEERS_URL, text=BEERS_HTML)

    result = await _start(hass, {CONF_USERNAME: "testuser", CONF_COOKIE: "Cookie: a=b; c=d"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_COOKIE] == "a=b; c=d"


@pytest.mark.parametrize(
    ("mocks", "error"),
    [
        ({"profile": {"status": 404}}, "user_not_found"),
        ({"profile": {"text": "<html>Private profile</html>"}}, "profile_unreadable"),
        ({"profile": {"status": 302, "headers": {"Location": "https://untappd.com/elsewhere"}}}, "profile_unreadable"),
        ({"profile": {"status": 302, "headers": LOGIN}}, "profile_unreadable"),  # no cookie sent: not an auth error
        ({"profile": {"status": 429}}, "cannot_connect"),
        ({"profile": {"status": 500}}, "cannot_connect"),
    ],
)
async def test_username_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mocks: dict, error: str
) -> None:
    aioclient_mock.get(PROFILE_URL, **mocks["profile"])

    result = await _start(hass, {CONF_USERNAME: "testuser"})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_cookie_rejected(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(BEERS_URL, status=302, headers=LOGIN)

    result = await _start(hass, {CONF_USERNAME: "testuser", CONF_COOKIE: "a=b"})

    assert result["errors"] == {"base": "invalid_auth"}


async def test_beer_history_blocked(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(BEERS_URL, text="<html>Just a moment...</html>")

    result = await _start(hass, {CONF_USERNAME: "testuser", CONF_COOKIE: "a=b"})

    assert result["errors"] == {"base": "beer_history_unreadable"}


async def test_same_user_twice_aborts(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: "TestUser"}, unique_id="testuser").add_to_hass(hass)

    result = await _start(hass, {CONF_USERNAME: "@TESTUSER"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_replaces_the_cookie(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: "testuser", CONF_COOKIE: "old=1"}, unique_id="testuser")
    entry.add_to_hass(hass)
    aioclient_mock.get(PROFILE_URL, text=PROFILE_HTML)
    aioclient_mock.get(BEERS_URL, text=BEERS_HTML)

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    empty = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_COOKIE: "   "})
    assert empty["errors"] == {"base": "invalid_auth"}
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_COOKIE: "Cookie: new=2"})

    assert done["type"] is FlowResultType.ABORT
    assert done["reason"] == "reauth_successful"
    assert entry.data[CONF_COOKIE] == "new=2"
