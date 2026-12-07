<p align="center">
  <img src="assets/icon@2x.png" alt="Untappd for Home Assistant" width="160">
</p>

<h1 align="center">Untappd for Home Assistant</h1>

<p align="center">
  A Home Assistant integration that shows Untappd profile stats and recent check-ins,
  and fires an event for every new check-in.
</p>

<p align="center">
  <a href="https://github.com/calielc/untappd-ha/releases"><img alt="Release" src="https://img.shields.io/github/v/release/calielc/untappd-ha"></a>
  <img alt="Home Assistant" src="https://img.shields.io/badge/Home%20Assistant-2024.11%2B-41BDF5?logo=homeassistant&logoColor=white">
  <a href="https://hacs.xyz/docs/faq/custom_repositories/"><img alt="HACS" src="https://img.shields.io/badge/HACS-custom-orange"></a>
  <img alt="IoT class" src="https://img.shields.io/badge/IoT-cloud%20polling-informational">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

> **Heads up:** Untappd no longer gives out API access without a commercial agreement, so
> this integration reads Untappd's web pages. It can break when Untappd changes its HTML,
> and it may go against Untappd's terms of service. Keep the polling rate low. This project
> is not affiliated with Untappd.

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Entities](#entities)
- [Events](#events)
- [Examples](#examples)
- [Tips and troubleshooting](#tips-and-troubleshooting)
- [Diagnostics](#diagnostics)
- [Development](#development)

## Features

- **No login needed.** Enter a username and the public profile is read: total check-ins,
  unique beers, badges, friends and the 5 most recent check-ins.
- **Check-in events.** An event entity fires `new_checkin` for every new check-in, with
  the beer, brewery, rating, venue and comment, ready for your own automations.
- **Recent check-ins with labels.** Each of the 5 recent check-ins is a sensor with the
  beer label as its picture.
- **Shared calendar.** One calendar with the check-ins of every user you added.
- **Refresh button.** Press it to read the profile now, without waiting for the next update.
- **Happy hour.** A faster update interval in the evening, the normal one the rest of the
  day.
- **Beer-history statistics (optional).** With a session cookie from your browser you also
  get averages, top styles and breweries, highest rated and strongest beers, and new beers
  per period.
- **More than one user.** Add an entry per username, for friends or anyone with a public
  profile.

## How it works

1. **Profile page.** On every update the integration reads
   `untappd.com/user/<username>`. Untappd caches this page for hours, so each request adds
   a unique query string to get a fresh copy.
2. **Check-ins.** The page lists the 5 latest check-ins. A check-in that was not on the
   page before fires the `new_checkin` event. Check-ins already on the page at start-up do
   not fire, so a restart never replays old ones.
3. **Beer history (with a cookie).** The signed-in beer-history pages are read 25 beers at
   a time, 1.5 seconds apart. The history is cached on disk, the newest page is read on
   every update only when your check-in total changed, and the full history is read again once a week.
   If Untappd answers 403 or 429, the integration pauses its requests for 15 minutes to 6 hours
   (it follows the `Retry-After` header when there is one) and the sensors keep their last values.
   A restart or an options change ends the pause.

## Requirements

- Home Assistant 2024.11 or newer (2026.3 or newer to show the integration's icon).
- An Untappd username with a **public** profile.
- Optional: a browser signed in to untappd.com, to copy the session cookie for the
  beer-history statistics.

## Installation

### Marketplace (recommended)

[![Open your Home Assistant instance and open a repository inside the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=calielc&repository=untappd-ha&category=integration)

1. Select the button above, or open the Marketplace and search for **Untappd**.
2. Select **Download**.
3. Restart Home Assistant if it asks you to.

Not in the Marketplace search yet? It is waiting to be added to the default list. Until then,
the button above adds it for you, or add it by hand: open the menu (three dots), select
**Custom repositories** and add `https://github.com/calielc/untappd-ha` with the type
**Integration**.

### Manual

1. Download `untappd.zip` from the
   [latest release](https://github.com/calielc/untappd-ha/releases/latest).
2. Unzip it into `custom_components/untappd` in your Home Assistant configuration folder.
3. Restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=untappd)

Or set it up by hand:

1. Go to **Settings → Devices & services → Add integration** and select **Untappd**.
2. Enter the **Untappd username**.
3. Optional: paste a **session cookie** and your browser's **User-Agent** (see
   [Session cookie](#session-cookie)). Leave them empty for the public profile only.

Add one entry per username. Each user gets their own device, sensors, event entity and
update interval. Every entry is a separate request to Untappd, so keep intervals gentle.

### Update interval and happy hour

Change these with the entities below, or select **Configure** on the integration entry:

| Option | Default | Range |
| --- | --- | --- |
| Update interval | 30 minutes | 5 to 1440 |
| Happy-hour update interval | 15 minutes | 5 to 1440 |
| Happy hour starts | 17:00 | |
| Happy hour ends | 01:00 | |

| Entity | Setting |
| --- | --- |
| `number.untappd_<username>_update_interval` | Update interval |
| `number.untappd_<username>_happy_hour_update_interval` | Happy-hour update interval |
| `time.untappd_<username>_happy_hour_starts` | Happy hour starts |
| `time.untappd_<username>_happy_hour_ends` | Happy hour ends |

They are configuration entities, so they sit under the device's **Configuration** section.
Changing one reloads the entry, which makes one request to Untappd.

The happy-hour interval applies only inside the happy-hour window, which may cross
midnight. Set both intervals to the same value to turn it off.

### Session cookie

Untappd's login page uses a CAPTCHA, so the integration cannot sign in for you. Instead:

1. Sign in to untappd.com in your browser.
2. Open the developer tools → **Network**, reload the page and select any `untappd.com`
   request.
3. Copy the value of the **`Cookie`** request header and paste it into the setup form. If
   requests get blocked, also paste the value of your browser's `User-Agent` header.

When the cookie expires, Home Assistant shows a **re-authentication** prompt where you
paste a fresh one. The cookie is stored in your Home Assistant configuration, so protect
that configuration like a password store.

> The cookie mode reads the website's own pages with your session. It is more likely to go
> against Untappd's terms than the public-profile mode. The beer-history page of the
> configured username is read with your session, so what you get depends on what Untappd
> shows your account for that user. It has only been tried with the signed-in user's own
> history. Use it at your own risk.

## Entities

Each username is one device, **Untappd &lt;username&gt;**. Entity IDs follow that name, for
example `sensor.untappd_<username>_total_check_ins`.

### Refresh button

`button.untappd_<username>_refresh` reads the profile right away. Presses within a few seconds of
each other are merged into one request, and during a rate-limit pause (see How it works) it
sends nothing.

### Public profile

| Entity | Description |
| --- | --- |
| **Total check-ins** | All-time check-ins. |
| **Unique beers** | Distinct beers. |
| **Badges** | Badges earned. |
| **Friends** | Friend count. |
| **Last check-in** | Time of the last check-in. Attributes: beer, brewery, rating, venue, comment, links and the beer label as picture. |
| **Last beer** | Name of the last beer checked in. |
| **Last rating** | Rating of the last check-in. |
| **Recent check-in 1** to **5** | "Beer by Brewery" for each of the 5 latest check-ins, with the same attributes as *Last check-in*. |
| **Check-in** (event) | Fires `new_checkin` for each new check-in. See [Events](#events). |

### Beer history (needs a session cookie)

| Entity | Description |
| --- | --- |
| **Average rating** / **Average global rating** | Your mean rating, and the community mean for the same beers. |
| **Rated beers** | Beers you rated. Attribute: the rating distribution. |
| **Average ABV** / **Average IBU** | Means over your beer history. |
| **Unique breweries** / **Unique styles** | Distinct counts. |
| **Top style** / **Top brewery** | The most checked-in. Attribute: the top 10. |
| **Highest rated beer** | Attribute: your top 5. |
| **Strongest beer** | The highest ABV. |
| **New beers this year** / **New beers last 30 days** | Beers first checked in during the period. |

These sensors stay empty until the first full sync finishes, which takes about 1 to 2
minutes for most histories.

## Calendar

`calendar.untappd_check_ins` holds the check-ins of **all** configured users in one calendar. Each
event is titled `username: beer (rating★)`, with the venue as location and the brewery, comment and
link in the description. A check-in is shown as 30 minutes long.

The public profile only lists the latest check-ins, so the calendar starts with those and grows from
then on; older history cannot be read. It is kept in Home Assistant across restarts, and deleting a
user removes their check-ins.

## Events

The **Check-in** event entity fires `new_checkin` once per new check-in, oldest first.
The event data is also on the entity's attributes:

| Field | Example | Description |
| --- | --- | --- |
| `checkin_id` | `1498273645` | Untappd's ID of the check-in. |
| `beer` | `Tripel Karmeliet` | The beer. |
| `brewery` | `Brouwerij Bosteels` | The brewery. |
| `rating` | `4.25` | Your rating, empty when not rated. |
| `venue` | `Café de Dyck` | The venue, empty when none. |
| `comment` | `Great on tap` | The comment, empty when none. |
| `url` | `https://untappd.com/user/…/checkin/…` | Link to the check-in. |

## Examples

Notify on every new check-in:

```yaml
triggers:
  - trigger: state
    entity_id: event.untappd_<username>_check_in
actions:
  - action: notify.notify
    data:
      message: >
        {{ trigger.to_state.attributes.beer }} by
        {{ trigger.to_state.attributes.brewery }}
        ({{ trigger.to_state.attributes.rating }}★)
```

Show the recent check-ins with their beer labels on a dashboard:

```yaml
type: entities
title: Recent check-ins
entities:
  - sensor.untappd_<username>_recent_check_in_1
  - sensor.untappd_<username>_recent_check_in_2
  - sensor.untappd_<username>_recent_check_in_3
  - sensor.untappd_<username>_recent_check_in_4
  - sensor.untappd_<username>_recent_check_in_5
```

Count check-ins per week with a **Utility meter** helper: use **Total check-ins** as the
input sensor and set the meter cycle to **Weekly**.

## Tips and troubleshooting

- **"The profile could not be read".** The profile is private, or Untappd changed its page.
  Private profiles cannot be read.
- **A check-in event was missed.** The profile page lists only the 5 latest check-ins, so
  more than 5 check-ins between two updates means the older ones never fire. A shorter
  happy-hour interval helps.
- **Beer-history sensors stay empty.** The first sync takes 1 to 2 minutes. If they stay
  empty, the cookie may have expired; Home Assistant then shows a re-authentication prompt.
- **"Untappd may be blocking the request".** Paste your browser's `User-Agent` together
  with the cookie.
- **Very large histories.** The sync reads at most 200 pages, so the beer-history
  statistics cover the latest 5,000 beers.

## Diagnostics

**Settings → Devices & services → Untappd → ⋮ → Download diagnostics** gives the parsed
stats, the last check-in and the update status. The username, the cookie and the check-in's
link, venue and comment are left out.

## Development

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```

`parser.py`, `beers.py` and `schedule.py` have no Home Assistant imports, so their tests
run on plain Python against saved pages in `tests/fixtures`. CI runs the same checks plus
[hassfest](https://developers.home-assistant.io/blog/2020/04/16/hassfest/) and the HACS
validation on every push and pull request.

### Releases

Every pull request is squash merged into `main`, and every merge makes a release with a
new [semantic version](https://semver.org/). The pull request title picks the version, in
the [Conventional Commits](https://www.conventionalcommits.org/) form:

| Title | Version | Example |
| --- | --- | --- |
| `feat!: ...` or a `BREAKING CHANGE:` line | major | 1.0.0 → 2.0.0 |
| `feat: ...` | minor | 1.0.0 → 1.1.0 |
| `fix: ...`, `docs: ...`, `ci: ...` or any other type | patch | 1.0.0 → 1.0.1 |

A check rejects titles that do not have this form. The release workflow writes the version
into the manifest of the release zip.

## License

[MIT](LICENSE)
