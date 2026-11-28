# Untappd for Home Assistant

Shows [Untappd](https://untappd.com) profile stats and recent check-ins in Home Assistant,
and fires an event for every new check-in.

Untappd no longer gives out public API access without a commercial agreement, so this
integration reads your **public profile page** (`untappd.com/user/<username>`). No login
or credentials are needed.

> **Heads up:** this scrapes a web page. It can break if Untappd changes its HTML, and it
> may go against Untappd's terms of service. Keep the polling rate low. This project is not affiliated with Untappd.

## Entities

| Entity | Description |
| --- | --- |
| Total check-ins | All-time check-ins |
| Unique beers | Distinct beers |
| Badges | Badges earned |
| Friends | Friend count |
| Last check-in | Timestamp, with beer, brewery, venue, rating, comment and links as attributes |
| Last beer | Name of the last beer checked in |
| Last rating | Rating on the last check-in |
| Recent check-in 1 to 5 | Beer and brewery of each of your latest check-ins, with rating, venue, time and picture as attributes (Strava-style cards) |
| Check-in (event) | Fires `new_checkin` for each new check-in |

### Beer-history statistics (optional, needs a session cookie)

| Entity | Description |
| --- | --- |
| Average rating / Average global rating | Your mean rating, and the community mean for the same beers |
| Rated beers | Beers you have rated (rating distribution as an attribute) |
| Average ABV / Average IBU | Means over your beer history |
| Unique breweries / Unique styles | Distinct counts |
| Top style / Top brewery | Most-checked-in, with the top 10 as attributes |
| Highest rated beer | Your top 5 as an attribute |
| Strongest beer | Highest ABV |
| New beers this year / last 30 days | Beers first checked in during the period |

These sensors stay empty until the first full sync finishes (about 1 to 2 minutes, one
page of 25 beers every 1.5 seconds). The history is cached on disk, refreshed from the
newest page on every update and fully re-synced once a day.

## Installation

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories**.
2. Add `https://github.com/calielc/untappd-ha` as category **Integration**.
3. Install **Untappd**, then restart Home Assistant.

### Manual

Copy `custom_components/untappd` into your config's `custom_components` folder and restart.

## Setup

Requires Home Assistant 2024.11 or newer.

Settings → Devices & Services → **Add Integration** → **Untappd**, then enter the
username. The profile must be public.

### Update interval and happy hour

Set these in the integration's options:

| Option | Default |
| --- | --- |
| Update interval | 30 minutes (15 to 1440) |
| Happy-hour update interval | 15 minutes (15 to 1440) |
| Happy hour | 17:00 to 01:00 |

The happy-hour interval applies only inside the happy-hour window, which may cross
midnight. Set both intervals to the same value to turn it off. Untappd caches its pages
for hours, so every request adds a unique query string to get a fresh page.

### Session cookie (optional)

Untappd's login page uses a CAPTCHA, so the integration cannot sign in for you. Instead:

1. Sign in to untappd.com in your browser.
2. Open developer tools → **Network**, reload, and click any `untappd.com` request.
3. Copy the **`Cookie`** request header value and paste it into the setup form. If
   requests get blocked, paste your browser's `User-Agent` header too.

When the cookie expires, Home Assistant shows a **Repair / re-authentication** prompt
where you paste a fresh one. The cookie is stored in your Home Assistant config, so treat
that config like a password store. The beer-history page of the configured username is read
with your session, so what you get depends on what Untappd shows your account for that user.
It has only been tried with the signed-in user's own history.

> This uses the website's own pages with your own session. It is more likely to run
> against Untappd's terms than the public-profile mode and can break whenever the site
> changes. Use it at your own risk.

### Multiple users

Add the integration once per username (Devices & Services → Untappd → **Add entry**).
Each user gets their own device, sensors, event entity and update interval. Every profile
must be public, and each one is a separate request to Untappd, so keep intervals gentle.

## Automation example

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

## Limitations

- The profile page lists only the 5 most recent check-ins, so more than 5 between polls
  means missed events.
- The beer-history sync reads at most 200 pages (5,000 beers).
- It reads the public profile of whatever username you enter, so you can add friends or anyone
  else with a public profile. Private profiles cannot be read.

## Diagnostics

Devices & Services → Untappd → ⋮ → **Download diagnostics** gives the parsed stats, the
last check-in and the update status. The username and cookie are left out.

## License

MIT
