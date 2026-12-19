"""Live check against the real Untappd profile page. Runs with every `pytest`; skip it with `pytest -m 'not live'`.

    pytest                                  # checks the default profile, caliel__
    UNTAPPD_LIVE_USER=<public name> pytest  # checks another public profile

It sends one request with the integration's own User-Agent. A 403, a 429, a 5xx or no network skips
the test, because those say nothing about the markup. A page that loads but no longer parses fails:
that is the signal that the markup changed. A 404 fails too, because the username is wrong.

The Home Assistant test plugin blocks every socket except 127.0.0.1 for each test, with pytest-socket.
The test lifts both the socket block and the host allowlist to reach the network. The plugin sets
them again before the next test.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.request

import pytest
from test_parser import parser

pytestmark = pytest.mark.live

USER = os.environ.get("UNTAPPD_LIVE_USER") or "caliel__"
CHECKIN_FIELDS = ("beer", "brewery", "checkin_time", "url", "beer_url", "image")


def _fetch(username: str) -> str:
    request = urllib.request.Request(
        parser.profile_url(username, int(time.time())),
        headers={"User-Agent": sys.modules["untappd_pkg.const"].USER_AGENT, "Accept-Language": "en"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        if err.code in (403, 429) or err.code >= 500:
            pytest.skip(f"Untappd blocked or down (HTTP {err.code}); markup not checked")
        raise
    except OSError as err:  # URLError, timeouts and connections dropped while reading
        pytest.skip(f"Untappd unreachable ({err}); markup not checked")


def test_live_profile_still_parses() -> None:
    from pytest_socket import _remove_restrictions  # undoes disable_socket and socket_allow_hosts

    _remove_restrictions()
    try:
        data = parser.parse_profile(_fetch(USER), USER)
    except ValueError as err:
        pytest.fail(f"The profile page loaded but no longer parses, the markup probably changed: {err}")

    assert set(data.stats) >= {"total", "unique", "badges", "friends"}, data.stats
    if not data.checkins:
        pytest.skip("profile has no check-ins to check")
    for checkin in data.checkins:
        missing = [f for f in CHECKIN_FIELDS if getattr(checkin, f) is None]
        assert checkin.checkin_id.isdigit()
        assert not missing, f"check-in {checkin.checkin_id}: fields not parsed: {missing}"
