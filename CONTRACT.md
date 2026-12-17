# Living README — build contract (binding)

Crazy Concepts series, GeltraxGT only. A pixel ocean panel (whale + koi,
original art) that reacts to real GitHub activity. The live profile is NOT
modified by this repo; profile integration is a proposal for the owner.

## Slices
- A (state): `living/state.py`, `living/fetch.py`, `tests/test_state.py`
- B (render): `living/render.py`, `tests/test_render.py`
- C (demo+cli): `living/cli.py`, `living/__main__.py`, `web/`,
  `.github/workflows/refresh.yml`, `tests/test_cli.py`
Coordinator: repo, scaffold, PR sequencing, generated assets, README,
screenshots/GIF, Pages, final verification.

## Activity input (dict, all optional, defaults 0)
`commits_7d`, `contributions_7d`, `merged_prs_7d`, `open_prs`,
`failing_ci_repos`, `hour_ist` (0-23), `minute_ist` (0-59),
`month` (1-12), `day_of_month` (1-31, alias `day`), `year`, `username`,
`language_mix` (list of `{language, color, bytes, share}`, re-fetched
from GitHub — never hardcoded), `public_repos`, `total_repos`.

## State (living.state.compute_state(activity) -> dict)
Keys: `label` (calm|active|busy|storm), `energy` 0..1, `whale_speed`
(seconds per crossing, lower=faster), `koi_count` int, `koi_school`
(one entry per koi: `{language, color, share, scale}`), `koi_gather` 0..1,
`turtle_count` int, `eel_count` int, `plant_count` int,
`language_mix` (top 10, cleaned + re-derived shares), `legend`
(plain-language dict naming what each creature stands for, with the
actual numbers), `bubble_density` 0..1, `palette` (dawn|day|dusk|night),
`time_of_day` (same phase name as `palette`, from hour + minute),
`time_ist` (`"HH:MM"` IST clock string), `minute_ist` (0-59), `season`
(winter|spring|summer|monsoon|autumn — India-aware), `festival` (active
festival entry from the fixed table, or null), `festival_window`
(its +/-2-day active window, or null), `storm` bool,
`metrics` (echo of inputs, incl. `minute_ist` and `public_repos`),
`simulated` bool. `generated_at_utc` / `generated_at_ist` are NOT
computed here: the CLI stamps them at generation time (real wall-clock,
never a preview --time/--date); `living.state.staleness_minutes(state,
now=None)` reads `generated_at_utc` and returns the age in minutes,
or None when the stamp is missing/unparseable.
Rules: energy from commits_7d (0→0.15 floor, saturates ~60); koi gather
from merged_prs_7d; koi school from the live language mix (top 8
languages: share >=15% -> 3 koi, >=5% -> 2, else 1; cap 12 koi; size
scale 0.7x at a trace to 1.6x for a dominant language; without a mix,
generic koi, 3 + 1 per open PR capped at 10, and the legend says so);
turtles from public_repos (1 per 30, 1..5, fallback 2 when unknown);
eels from commits_7d (1 per 500, 1..4); plants from public_repos
(1 per 20, 3..9, fallback 9 when unknown); bubbles from
contributions_7d; storm iff failing_ci_repos>0 (label storm overrides);
palette/time_of_day from hour_ist + minute_ist, minute-exact
(05:00-08:59 dawn, 09:00-16:59 day, 17:00-19:59 dusk, else night);
season from month (12-2 winter, 3-4 spring, 5-6 summer, 7-9 monsoon,
10-11 autumn — spring is real, summer narrowed; amended from the
original four-season mapping). Deterministic, pure.
Festival: fixed table in `living/festivals.json` (2025-2027 explicit
dates; lunar festivals are looked up, NOT computed; lunar dates are
flagged `approximate` and can shift ~1 day with moon sighting /
panchang). A festival is active from 2 days before its start to 2 days
after its end (multi-day: start-2 to end+2). Lookup needs `year` +
`day_of_month` (alias `day`) in the activity; without them `festival`
is null. Precedence on overlap: an in-range festival beats one that
only reaches the day through its window; ties fall to table order
(India-first). A festival overrides the season for rendering, but the
state carries both — `season` is always the month's season.

Presets (living.state.PRESETS): calm, busy, storm, night — clearly
simulated inputs, `simulated: true`.

## Render (living.render.render_svg(state, width=900, height=450) -> str)
Self-contained animated SVG (SMIL/CSS animation inside SVG, no external
refs, no scripts). Pixel whale + koi from bitmap maps rendered as rects,
bubbles/plankton count from bubble_density. The sky is continuous
time-of-day: sky/water gradients interpolate between dawn/day/dusk/night
keyframes by IST hour + minute, the sun arcs 06:00-18:00 and the moon
arcs at night, stars fade in after dark, and the caption shows the
clock (`"19:39 IST · dusk"`). A storm keeps rain + choppy surface but
only darkens the time-of-day sky — storm-day is visibly brighter than
storm-night and the orb still follows the clock. Season drives the base
sky/water colours (blended toward a season hue), a stronger tint
(boosted further in a storm), its own particles (winter snowfall,
spring petals, summer rays, monsoon drizzle — a lighter, slower
particle class than storm rain, skipped entirely while storming —
autumn leaves; spring petals and autumn leaves thicken in a storm)
and the creatures' animation tempo (winter sluggish, summer quick;
never whale_speed/koi_count/koi_gather, which stay honest activity
mappings). A festival overrides the season accent with its own
colours/particles, but never hides storm rain.
Deterministic for identical state. Valid XML. Includes
`<title>`/`<desc>` describing state + metrics for accessibility.
Whale animation duration = whale_speed; each koi swims the whole panel
on its own SMIL animateMotion path (distinct path, speed, direction
and depth lane; no two share a path), in its language's GitHub colour
at its share size; koi_gather tightens the depth band they swim in,
and a deterministic repulsion pass keeps no two koi stacked on one
point at t=0; turtles glide near the seafloor on slow straight paths,
eels slither mid-water on wavy paths; seaweed count = plant_count.

## Fetch (living.fetch.fetch_activity(username, token=None) -> dict)
Real data only: GraphQL contributionsCollection (last 7 days:
totalCommitContributions, totalPullRequestContributions,
totalIssueContributions; contribution calendar sum), merged PRs last 7d
via search API, failing CI: list user's public repos (bounded, most
recently pushed 15), latest workflow run per repo conclusion=failure
counts. hour_ist/minute_ist/month/day_of_month/year from current Asia/Kolkata time.
Language mix: GraphQL repositories+languages, paginated, bounded
to 3 pages / 300 repos; bytes per language aggregated across public
repos, shares re-derived from bytes, sorted by bytes desc; returns
language_mix + public_repos + total_repos. A failure here fails the
whole generation — the panel never falls back to a stale hardcoded mix.
Network errors raise; never fabricate. Token from env GITHUB_TOKEN if present.

## CLI (python -m living)
- `generate [--out assets/living.svg] [--state-out assets/state.json]
  [--data snapshot.json | --preset calm|busy|storm|night | --fetch]
  [--username GeltraxGT]
  [--season winter|spring|summer|monsoon|autumn]
  [--festival <id-or-name>] [--date YYYY-MM-DD] [--time HH:MM]`
  (`--time` sets the IST clock in the generated state for day/night
  previews; bad `--time` fails, exit 2, before any fetch.)
- Exit 0 ok, 2 usage/input error, 1 runtime failure.
- Preset generation writes simulated:true into state.json.
- Every generation stamps `generated_at_utc` (ISO Z) and
  `generated_at_ist` with the real wall-clock time — never the preview
  --time/--date, which only change the panel's clock.

## Seasons & festivals (slices A+B+C, one canonical table)
- `living.state` maps months to five real India seasons (12-2 winter,
  3-4 spring, 5-6 summer, 7-9 monsoon, 10-11 autumn) and carries the
  active festival (`festival` + `festival_window`, or nulls). The CLI
  preview layer only overrides presentation after `compute_state`:
  `--season` / `--festival` / `--date` never touch activity numbers
  or `simulated`, and the festival it writes is the full canonical
  entry (id/name/region/colours/particle/date/end/year), the same
  shape `living.state` writes.
- Festival table: canonical in `living/festivals.json` (20 festivals,
  2025-2027 explicit dates; lunar festivals are looked up, NOT
  computed; flagged `approximate` when they can shift ~1 day).
  `living/cli.py` reads it through `living.festivals` and keeps no
  separate table; `web/demo.js` mirrors the 20 ids/names/regions
  by hand — update both together. A festival is active from 2 days
  before its start to 2 days after its end (multi-day: start-2 to
  end+2). Precedence on overlap: an in-range festival beats one that
  only reaches the day through its window; ties fall to table order
  (India-first). A festival overrides the season for rendering, but
  the state carries both. CLI precedence is explicit `--season` >
  festival's season > `--date` season, explicit `--festival` >
  `--date` festival; an explicit `--festival` with no `--date`
  anchors at its occurrence nearest today.
- `--date` is an IST calendar date (strict YYYY-MM-DD): its month is
  written into the activity (so `metrics.month` follows the preview
  date) and sets season/festival; a `--date` with no festival on it
  clears any festival the snapshot carried. Overrides change
  presentation only — never activity numbers, never `simulated`.
  Bad `--date`/`--festival` fails (exit 2) before any fetch.
- Preview assets: `assets/seasons/<season>.svg` (5) and
  `assets/festivals/<id>.svg` (20), each generated from the busy
  preset with `--festival` (or `--season`) on a representative
  date, `simulated: true`. The renderer draws the festival's
  colours and particles on top of the season particles.

## Demo (web/)
Static, no external resources. Shows real current panel
(../assets/living.svg + state.json readout) and preset previews
(../assets/presets/<name>.svg) clearly labelled "simulated preview".
A live clock card shows the current IST time, its phase and the time
until the next phase change, ticks every second, re-fetches state.json
each minute and reloads the panel when the generated hour changes;
a small live sky strip (gradient + sun/moon on its arc) is re-rendered
client-side from the visitor's local IST time every second, with
simulated time buttons (06:00 / 12:00 / 18:30 / 23:00) labelled as
simulated. The profile panel itself stays a static SVG — the demo
says so honestly, and shows "generated X min ago" from
`generated_at_utc` (updated every minute; a state with no stamp says
so instead of pretending to be fresh).
The state readout shows season and, when present, festival
(name/region/date) rows, and tolerates state with neither. A legend
section renders `state.json`'s `legend` dict plus the live language
mix with GitHub colour swatches.
A "Seasons & festivals" section offers a 5-season selector and a
festival selector (data table mirrors the canonical 20 festivals in
`living/festivals.json`) that
load ../assets/seasons/<season>.svg / ../assets/festivals/<id>.svg,
each labelled "simulated preview"; a missing file gets an honest
"preview not generated yet" error state, never a blank box.
Loading state first, never blank. Keyboard accessible.

## Refresh workflow
Schedule every 15 minutes + manual dispatch: run generator --fetch,
commit assets/living.svg + assets/state.json only if changed, honest
bot message. Fifteen minutes (not hourly): GitHub scheduled runs are
best-effort and were observed skipping hours on 2026-12-17 (5h/9h
gaps), which left the panel's clock hours stale; a 15-minute cadence
bounds any single missed run. A second workflow, staleness-watch
(schedule twice an hour + manual dispatch), reads the committed
state.json from main and dispatches the refresh workflow only when
its generated_at_utc stamp is older than 45 minutes (or missing);
it never generates or commits anything itself. The profile SVG itself
is still a static snapshot between refreshes — a GitHub README image
cannot tick live (see README).
CI workflow: unittest on Python 3.10 + 3.12 (scaffold-provided).

## Verification bar
Fresh clone tests green; CI green; Pages 200; SVG valid + animates;
state spot-check vs real API; screenshots/GIF real captures; honest limits
in README (refresh cadence, public data only, palette/season mapping is
artistic, storm = latest-run failure on recently pushed public repos).
