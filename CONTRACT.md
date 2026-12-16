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
`failing_ci_repos`, `hour_ist` (0-23), `month` (1-12), `username`.

## State (living.state.compute_state(activity) -> dict)
Keys: `label` (calm|active|busy|storm), `energy` 0..1, `whale_speed`
(seconds per crossing, lower=faster), `koi_count` int, `koi_gather` 0..1,
`bubble_density` 0..1, `palette` (dawn|day|dusk|night), `season`
(winter|spring|summer|monsoon|autumn — India-aware), `storm` bool,
`festival` (optional; `{id, name, region, date}` anchor date, set by
the CLI preview layer only — see below), `metrics` (echo of inputs),
`simulated` bool.
Rules: energy from commits_7d (0→0.15 floor, saturates ~60); koi gather
from merged_prs_7d; bubbles from contributions_7d; storm iff
failing_ci_repos>0 (label storm overrides); palette from hour_ist
(5-8 dawn, 9-16 day, 17-19 dusk, else night); season from month
(12-2 winter, 3-5 summer, 6-9 monsoon, 10-11 autumn; spring alias not used
— keep the four India seasons + document). Deterministic, pure.

Presets (living.state.PRESETS): calm, busy, storm, night — clearly
simulated inputs, `simulated: true`.

## Render (living.render.render_svg(state, width=900, height=450) -> str)
Self-contained animated SVG (SMIL/CSS animation inside SVG, no external
refs, no scripts). Pixel whale + koi from bitmap maps rendered as rects,
bubbles/plankton count from bubble_density, palette gradients, storm =
dark palette + rain streaks + choppy surface, season accent (e.g. monsoon
rain even without storm? No — season only tints; rain is storm-only, keep
honest mapping). Deterministic for identical state. Valid XML. Includes
`<title>`/`<desc>` describing state + metrics for accessibility.
Whale animation duration = whale_speed; koi positions cluster by koi_gather.

## Fetch (living.fetch.fetch_activity(username, token=None) -> dict)
Real data only: GraphQL contributionsCollection (last 7 days:
totalCommitContributions, totalPullRequestContributions,
totalIssueContributions; contribution calendar sum), merged PRs last 7d
via search API, failing CI: list user's public repos (bounded, most
recently pushed 15), latest workflow run per repo conclusion=failure
counts. hour_ist/month from current Asia/Kolkata time. Network errors
raise; never fabricate. Token from env GITHUB_TOKEN if present.

## CLI (python -m living)
- `generate [--out assets/living.svg] [--state-out assets/state.json]
  [--data snapshot.json | --preset calm|busy|storm|night | --fetch]
  [--username GeltraxGT]
  [--season winter|spring|summer|monsoon|autumn]
  [--festival <id-or-name>] [--date YYYY-MM-DD]`
- Exit 0 ok, 2 usage/input error, 1 runtime failure.
- Preset generation writes simulated:true into state.json.

## Seasons & festivals (slice C, CLI + demo preview layer)
- `living.state` keeps the four-season month mapping (12-2 winter,
  3-5 summer, 6-9 monsoon, 10-11 autumn) and no festival key. The CLI
  preview layer adds, after `compute_state` and without touching
  `state.py`/`render.py`: five seasons, a festival table, and
  `state["festival"] = {id, name, region, date}`.
- CLI preview season from a month: 12-2 winter, 3-4 spring, 5 summer,
  6-9 monsoon, 10-11 autumn. Spring is preview-only; the live panel
  never shows it from real data.
- Festival table (`living/cli.py` `FESTIVALS`, mirrored by hand in
  `web/demo.js` — update both together): 9 festivals, anchor dates for
  2026-27 only (lunar drift; moon-sighted dates can move a day).
  A festival is active within ±2 days of its anchor; overlapping
  windows resolve to the nearest anchor, ties to the earlier anchor.
  A festival overrides the season; precedence is explicit `--season` >
  festival's season > `--date` season, explicit `--festival` >
  `--date` festival.
- `--date` is an IST calendar date (strict YYYY-MM-DD): its month is
  written into the activity (so `metrics.month` follows the preview
  date) and sets season/festival. Overrides change presentation only —
  never activity numbers, never `simulated`. Bad `--date`/`--festival`
  fails (exit 2) before any fetch.
- Preview assets: `assets/seasons/<season>.svg` (5) and
  `assets/festivals/<id>.svg` (9), each generated from the busy preset
  with `--date` on a representative/anchor date, `simulated: true`.
  The renderer tints by season only; no festival motifs are drawn.

## Demo (web/)
Static, no external resources. Shows real current panel
(../assets/living.svg + state.json readout) and preset previews
(../assets/presets/<name>.svg) clearly labelled "simulated preview".
The state readout shows season and, when present, festival
(name/region/date) rows, and tolerates state with neither.
A "Seasons & festivals" section offers a 5-season selector and a
festival selector (data table mirrors `living/cli.py` FESTIVALS) that
load ../assets/seasons/<season>.svg / ../assets/festivals/<id>.svg,
each labelled "simulated preview"; a missing file gets an honest
"preview not generated yet" error state, never a blank box.
Loading state first, never blank. Keyboard accessible.

## Refresh workflow
Schedule every 6 hours + manual dispatch: run generator --fetch, commit
assets/living.svg + assets/state.json only if changed, honest bot message.
CI workflow: unittest on Python 3.10 + 3.12 (scaffold-provided).

## Verification bar
Fresh clone tests green; CI green; Pages 200; SVG valid + animates;
state spot-check vs real API; screenshots/GIF real captures; honest limits
in README (refresh cadence, public data only, palette/season mapping is
artistic, storm = latest-run failure on recently pushed public repos).
