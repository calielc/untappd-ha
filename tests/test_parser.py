"""Parser tests. The parser has no Home Assistant imports, so these run with plain pytest."""

from __future__ import annotations

import importlib.util
import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "custom_components" / "untappd"


def _load_parser():
    """Load parser.py without importing the package (its __init__ needs Home Assistant)."""
    pkg = types.ModuleType("untappd_pkg")
    pkg.__path__ = [str(ROOT)]
    sys.modules["untappd_pkg"] = pkg
    for name in ("const", "parser"):
        spec = importlib.util.spec_from_file_location(f"untappd_pkg.{name}", ROOT / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"untappd_pkg.{name}"] = module
        spec.loader.exec_module(module)
    return sys.modules["untappd_pkg.parser"]


parser = _load_parser()
HTML = (Path(__file__).parent / "fixtures" / "profile.html").read_text(encoding="utf-8")


def test_stats() -> None:
    data = parser.parse_profile(HTML, "testuser")
    assert data.stats == {"total": 1321, "unique": 1227, "badges": 1621, "friends": 28}


def test_checkins_in_page_order() -> None:
    data = parser.parse_profile(HTML, "testuser")
    assert [c.checkin_id for c in data.checkins] == ["200", "199"]
    assert data.last_checkin.checkin_id == "200"


def test_full_checkin_fields() -> None:
    c = parser.parse_profile(HTML, "testuser").checkins[0]
    assert c.beer == "Dark Ale & Co."
    assert c.brewery == "Example Brewery"
    assert c.venue == "The Pub"
    assert c.rating == 4.25
    assert c.comment == "Roasty & smooth"
    assert c.checkin_time == datetime(2026, 10, 17, 21, 5, 51, tzinfo=UTC)
    assert c.url == "https://untappd.com/user/testuser/checkin/200"
    assert c.beer_url == "https://untappd.com/b/example-brewery-dark-ale/111"
    assert c.image.endswith("beer-111_sm.jpeg")


def test_checkin_without_venue_comment_or_rating() -> None:
    c = parser.parse_profile(HTML, "testuser").checkins[1]
    assert c.venue is None
    assert c.comment is None
    assert c.rating is None


def test_page_without_stats_raises() -> None:
    with pytest.raises(ValueError, match="No profile stats found"):
        parser.parse_profile("<html><body>Private profile</body></html>", "testuser")


def test_profile_without_checkins() -> None:
    stats_only = HTML.split('<div class="item ')[0] + "</body></html>"
    data = parser.parse_profile(stats_only, "testuser")
    assert data.checkins == []
    assert data.last_checkin is None


def test_profile_url() -> None:
    assert parser.profile_url("testuser") == "https://untappd.com/user/testuser"
    assert parser.profile_url("testuser", 123) == "https://untappd.com/user/testuser?cb=123"


def _item(checkin_id: str, extra: str = "", time: str = "Sat, 17 Oct 2026 21:05:51 +0000") -> str:
    return (
        f'<div class="item " id="checkin_{checkin_id}">'
        f'<p class="text"><a href="/b/x/1">Beer {checkin_id}</a> by <a href="/B">Brewery</a></p>{extra}'
        f'<a href="/c" class="time timezoner track-click">{time}</a></div>'
    )


def _page(*items: str, stats: str = '<span class="stat">5</span><span class="title">Total</span>') -> str:
    return "<html><body>" + stats + "".join(items) + "</body></html>"


def test_three_checkins_keep_their_own_fields() -> None:
    page = _page(
        _item("3", '<div class="caps" data-rating="5"></div>'),
        _item("2"),
        _item("1", '<div class="caps" data-rating="3.5"></div>'),
    )
    data = parser.parse_profile(page, "u")
    assert [(c.checkin_id, c.beer, c.rating) for c in data.checkins] == [
        ("3", "Beer 3", 5.0),
        ("2", "Beer 2", None),
        ("1", "Beer 1", 3.5),
    ]


def test_unparseable_time_gives_no_time() -> None:
    data = parser.parse_profile(_page(_item("1", time="not a date")), "u")
    assert data.checkins[0].checkin_time is None


def test_stat_that_is_not_a_number_is_skipped() -> None:
    stats = (
        '<span class="stat">.</span><span class="title">Weird</span>'
        '<span class="stat">7</span><span class="title">Total</span>'
    )
    assert parser.parse_profile(_page(stats=stats), "u").stats == {"total": 7}


def test_comment_html_is_stripped() -> None:
    comment = '<p class="comment-text">Great <b>beer</b> &amp; friends</p>'
    data = parser.parse_profile(_page(_item("1", comment)), "u")
    assert data.checkins[0].comment == "Great beer & friends"


def test_profile_url_quotes_the_username() -> None:
    assert parser.profile_url("a/b?c") == "https://untappd.com/user/a%2Fb%3Fc"
