"""Data update coordinator for Untappd."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from datetime import time as dtime
from urllib.parse import quote

from aiohttp import ClientError, ClientTimeout
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .beers import Beer, beer_from_dict, beer_to_dict, compute_stats, library_is_complete, parse_beers
from .const import (
    BACKOFF_DEFAULT,
    BACKOFF_MAX,
    BACKOFF_MIN,
    BASE_URL,
    BEER_PAGE_MAX_AGE,
    BROWSER_USER_AGENT,
    CONF_COOKIE,
    CONF_HAPPY_END,
    CONF_HAPPY_INTERVAL,
    CONF_HAPPY_START,
    CONF_SCAN_INTERVAL,
    CONF_USER_AGENT,
    CONF_USERNAME,
    DEFAULT_HAPPY_END,
    DEFAULT_HAPPY_INTERVAL,
    DEFAULT_HAPPY_START,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FULL_SYNC_INTERVAL,
    MAX_PAGES,
    PAGE_DELAY,
    SYNC_RETRY_INTERVAL,
    USER_AGENT,
)
from .parser import ProfileData, parse_profile, profile_url
from .schedule import pick_interval_minutes

_LOGGER = logging.getLogger(__name__)

_REDIRECTS = (301, 302, 303, 307, 308)
_RATE_LIMITED = (403, 429)
_TIMEOUT = ClientTimeout(total=30)


class RateLimitedError(ValueError):
    """Untappd answered 403 or 429: stop sending requests for retry_after seconds."""

    def __init__(self, status: int, retry_after: int) -> None:
        super().__init__(f"rate_limited:{status}")
        self.retry_after = retry_after


def _retry_after_seconds(header: str | None) -> int:
    """Seconds to back off, from a Retry-After header in seconds, kept within sane bounds."""
    if header and header.strip().isdigit():
        return max(BACKOFF_MIN, min(int(header), BACKOFF_MAX))
    return BACKOFF_DEFAULT


async def async_fetch_html(
    hass: HomeAssistant,
    url: str,
    *,
    cookie: str | None = None,
    user_agent: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> str:
    """GET a page.

    Raises RateLimitedError (a ValueError) for 403 or 429, ValueError for 404 or an unexpected
    redirect, ConfigEntryAuthFailed when a
    cookie was sent but Untappd sends us to the login page, and ClientError/TimeoutError
    for network problems.
    """
    headers = dict(extra_headers) if extra_headers else {}
    headers["User-Agent"] = user_agent or USER_AGENT
    headers["Accept-Language"] = "en"
    if cookie:
        headers["Cookie"] = cookie
    session = async_get_clientsession(hass)
    async with session.get(url, headers=headers, timeout=_TIMEOUT, allow_redirects=False) as resp:
        if resp.status in _REDIRECTS:
            if cookie and "/login" in resp.headers.get("Location", ""):
                raise ConfigEntryAuthFailed("Untappd session cookie is missing or expired")
            raise ValueError(f"unexpected_redirect:{resp.status}")
        if resp.status == 404:
            raise ValueError("user_not_found")
        if resp.status in _RATE_LIMITED:
            raise RateLimitedError(resp.status, _retry_after_seconds(resp.headers.get("Retry-After")))
        resp.raise_for_status()
        return await resp.text()


async def async_fetch_profile(hass: HomeAssistant, username: str) -> ProfileData:
    """Fetch and parse a public profile."""
    html = await async_fetch_html(hass, profile_url(username, int(time.time())))
    return parse_profile(html, username)


async def async_fetch_beer_page(
    hass: HomeAssistant, username: str, cookie: str, user_agent: str | None, offset: int = 0
) -> list[Beer]:
    """Fetch one page (25 beers) of the logged-in beer history, newest first."""
    first_page_url = f"{BASE_URL}/user/{quote(username, safe='')}/beers?sort=date"
    url = f"{BASE_URL}/profile/more_beer/{quote(username, safe='')}/{offset}?sort=date" if offset else first_page_url
    extra_headers = {"X-Requested-With": "XMLHttpRequest", "Referer": first_page_url} if offset else None
    html = await async_fetch_html(
        hass, url, cookie=cookie, user_agent=user_agent or BROWSER_USER_AGENT, extra_headers=extra_headers
    )
    beers = parse_beers(html)
    unreadable_later_page = html.lstrip().startswith("{") or "<title" in html.lower()
    if not beers and "beer-item" not in html and (not offset or unreadable_later_page):
        # Not redirected to login, yet no beer list: most likely a bot-protection or error page.
        raise ValueError("beer_history_unreadable")
    return beers


class UntappdCoordinator(DataUpdateCoordinator[ProfileData]):
    """Poll the profile page, plus the beer history when a session cookie is set."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        options = entry.options
        self._normal_minutes: int = options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        self._happy_minutes: int = options.get(CONF_HAPPY_INTERVAL, DEFAULT_HAPPY_INTERVAL)
        self._happy_start = dtime.fromisoformat(options.get(CONF_HAPPY_START, DEFAULT_HAPPY_START))
        self._happy_end = dtime.fromisoformat(options.get(CONF_HAPPY_END, DEFAULT_HAPPY_END))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.data[CONF_USERNAME]}",
            update_interval=timedelta(minutes=self._current_minutes()),
        )
        self.username: str = entry.data[CONF_USERNAME]
        self.cookie: str | None = entry.data.get(CONF_COOKIE) or None
        self.user_agent: str | None = entry.data.get(CONF_USER_AGENT) or None
        self._beers: dict[str, Beer] = {}
        self._last_full_sync: datetime | None = None
        self._syncing = False
        self._last_total: int | None = None  # check-in total when the newest beer page was last read
        self._last_page_read: datetime | None = None
        self._sync_not_before: datetime | None = None  # set after an incomplete full sync
        self._backoff_until: datetime | None = None
        self._sync_beers: dict[str, Beer] = {}  # pages of an unfinished full sync, resumed on the next try
        self._sync_offset = 0
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.{self.username.lower()}.beers")

    def _current_minutes(self) -> int:
        """Local time decides: faster polling during happy hour, normal otherwise."""
        return pick_interval_minutes(
            dt_util.now().time(), self._normal_minutes, self._happy_minutes, self._happy_start, self._happy_end
        )

    async def async_load_library(self) -> None:
        """Restore the cached beer history so a restart does not need a full re-sync."""
        if not self.cookie:
            return
        stored = await self._store.async_load()
        if not stored:
            return
        try:
            self._beers = {b["bid"]: beer_from_dict(b) for b in stored.get("beers", [])}
            if synced := stored.get("synced"):
                self._last_full_sync = dt_util.parse_datetime(synced)
        except (KeyError, TypeError, ValueError, AttributeError):
            # A damaged cache must not stop the integration: start empty and sync again.
            _LOGGER.warning("Untappd beer cache for %s is unreadable, starting a new full sync", self.username)
            self._beers = {}
            self._last_full_sync = None

    async def _async_update_data(self) -> ProfileData:
        # The next refresh is scheduled after this one, using the interval set here.
        self.update_interval = timedelta(minutes=self._current_minutes())
        # While Untappd rate-limits us, send nothing and keep showing the last data.
        if self._backing_off():
            return self._data_or_fail(f"backing off until {self._backoff_until}")
        try:
            data = await async_fetch_profile(self.hass, self.username)
        except RateLimitedError as err:
            self._start_backoff(err)
            return self._data_or_fail(f"Untappd rate limit: {err}")
        except (ClientError, TimeoutError, ValueError) as err:
            raise UpdateFailed(f"Could not read Untappd data: {err}") from err
        if self.cookie:
            # The beer history is a bonus: when it fails, the profile sensors and events keep working.
            try:
                await self._async_refresh_beers(data)
            except RateLimitedError as err:
                self._start_backoff(err)
                self._apply_stats(data)
            except (ClientError, TimeoutError, ValueError) as err:
                _LOGGER.warning("Untappd beer history for %s could not be read: %s", self.username, err)
                self._apply_stats(data)
        return data

    def _data_or_fail(self, reason: str) -> ProfileData:
        if self.data is None:
            raise UpdateFailed(reason)
        return self.data

    def _backing_off(self) -> bool:
        return self._backoff_until is not None and dt_util.utcnow() < self._backoff_until

    def _start_backoff(self, err: RateLimitedError) -> None:
        self._backoff_until = dt_util.utcnow() + timedelta(seconds=err.retry_after)
        _LOGGER.warning(
            "Untappd answered %s for %s; no requests until %s", err, self.username, self._backoff_until.isoformat()
        )

    async def _async_refresh_beers(self, data: ProfileData) -> None:
        # The newest page keeps recent beers current between full syncs. It only needs reading when the
        # check-in total moved; a rating edited on an old beer waits for the next full sync.
        # It is also read every few hours regardless, so an expired cookie is noticed.
        now = dt_util.utcnow()
        total = data.stats.get("total")
        page_old = self._last_page_read is None or now - self._last_page_read > BEER_PAGE_MAX_AGE
        if total is None or total != self._last_total or not self._beers or page_old:
            for beer in await async_fetch_beer_page(self.hass, self.username, self.cookie, self.user_agent):
                self._beers[beer.bid] = beer
            self._last_total = total
            self._last_page_read = now
        self._apply_stats(data)

        stale = self._last_full_sync is None or now - self._last_full_sync > FULL_SYNC_INTERVAL
        cooling_down = self._sync_not_before is not None and now < self._sync_not_before
        if stale and not cooling_down and not self._syncing and not self._backing_off():
            self._syncing = True
            self.config_entry.async_create_background_task(
                self.hass, self._async_full_sync(self._expected_beers(data)), name=f"untappd full sync {self.username}"
            )

    @staticmethod
    def _expected_beers(data: ProfileData) -> int | None:
        """The unique-beer count of the profile, capped at what MAX_PAGES can reach."""
        unique = data.stats.get("unique")
        return None if unique is None else min(unique, MAX_PAGES * 25)

    def _apply_stats(self, data: ProfileData) -> None:
        # Stats from a partial library would be misleading, so wait for the first full sync.
        data.beer_stats = compute_stats(self._beers.values()) if self._last_full_sync else {}

    async def _async_full_sync(self, expected: int | None) -> None:
        """Walk the whole beer history, politely.

        The result replaces the library only when it holds about as many beers as the profile
        reports (expected). A page that came back empty or unreadable halfway would otherwise
        save a partial library and show wrong statistics for a week.

        When a request fails, the pages read so far are kept and the next try continues from there.
        """
        try:
            beers = self._sync_beers
            for _ in range(MAX_PAGES):
                if self._backing_off():
                    return  # keep the pages read so far and continue after the backoff
                page = await async_fetch_beer_page(
                    self.hass, self.username, self.cookie, self.user_agent, self._sync_offset
                )
                if not page:
                    break
                for beer in page:
                    beers[beer.bid] = beer
                self._sync_offset += len(page)
                await asyncio.sleep(PAGE_DELAY)
            self._sync_beers, self._sync_offset = {}, 0
            if not library_is_complete(len(beers), expected):
                _LOGGER.warning(
                    "Untappd full sync for %s found %d beers, the profile reports %s; keeping the old library",
                    self.username,
                    len(beers),
                    expected,
                )
                self._sync_not_before = dt_util.utcnow() + SYNC_RETRY_INTERVAL
                return
            self._beers = beers
            self._last_full_sync = dt_util.utcnow()
            self._sync_not_before = None
            self._last_total = None  # re-read the newest page, for beers checked in during the walk
            await self._store.async_save(
                {"synced": self._last_full_sync.isoformat(), "beers": [beer_to_dict(b) for b in beers.values()]}
            )
            _LOGGER.debug("Untappd full sync for %s finished: %d beers", self.username, len(beers))
            if self.data:
                self._apply_stats(self.data)
                self.async_set_updated_data(self.data)
        except ConfigEntryAuthFailed:
            self.config_entry.async_start_reauth(self.hass)
        except RateLimitedError as err:
            self._start_backoff(err)
        except (ClientError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Untappd full sync for %s failed, will retry: %s", self.username, err)
        finally:
            self._syncing = False
