# Living README

A pixel ocean panel — whale, koi, bubbles — that reacts to **real
GitHub activity**. Commit a lot and the whale speeds up; merge pull
requests and the koi gather; break CI and a storm rolls in. Part of the
Crazy Concepts series by [GeltraxGT](https://github.com/GeltraxGT).

**Live demo:** https://geltraxgt.github.io/living-readme/

![The real panel, generated from GeltraxGT activity](docs/screenshots/panel-real.gif)

*Above: the real panel at generation time (busy week, dusk in IST,
winter). It is regenerated from live data every six hours — the
current version is [`assets/living.svg`](assets/living.svg), with its
state readout in [`assets/state.json`](assets/state.json).*

## How the ocean maps to activity

Everything is derived from public GitHub data for the last 7 days.
Nothing is hand-picked and nothing is backdated.

| Ocean | Real signal | Mapping |
|---|---|---|
| Whale speed | Commits (7d) | Energy 0.15 floor → 1.0 at ~60 commits; crossing 48s → 14s |
| Label | Commits (7d) | `calm` <10, `active` 10–29, `busy` 30+; `storm` overrides |
| Koi gathering | Merged PRs (7d) | Scatter → tight school, saturating at 5 merges |
| Koi count | Open PRs | Baseline school of 3 + 1 per open PR, capped at 10 |
| Bubbles / plankton | Contributions (7d) | Density saturates at 80 |
| Palette | Clock (Asia/Kolkata) | dawn 5–8, day 9–16, dusk 17–19, night otherwise |
| Season tint | Month (India-aware) | winter Dec–Feb, summer Mar–May, monsoon Jun–Sep, autumn Oct–Nov — the live panel's four-season mapping; the demo/CLI preview layer adds spring (Mar–Apr) as a fifth season, see below |
| Storm | Failing CI | Latest workflow run failed on any of the 15 most recently pushed public repos → dark palette, rain, choppy surface |

Rain is storm-only. Monsoon tints the water; it does not fake weather.

## Simulated previews

The four preset panels are **simulated** — generated from fixed inputs
so you can see states a quiet week won't show you. They are labelled
"simulated preview" in the image, its accessible description, and the
demo page.

| Calm (simulated) | Storm (simulated) | Night (simulated) |
|---|---|---|
| ![Calm preset](docs/screenshots/preset-calm.png) | ![Storm preset](docs/screenshots/preset-storm.png) | ![Night preset](docs/screenshots/preset-night.png) |

![Demo page](docs/screenshots/demo.png)

## Seasons & festivals

The demo page has a **Seasons & festivals** section: five season
buttons and a festival selector, each showing a simulated preview of
the same busy week in that tint. A festival overrides the season for
two days either side of its day.

| Winter (simulated) | Spring (simulated) | Diwali (simulated) |
|---|---|---|
| ![Winter season preview](docs/screenshots/season-winter.png) | ![Spring season preview](docs/screenshots/season-spring.png) | ![Diwali festival preview](docs/screenshots/festival-diwali.png) |

![Seasons demo](docs/screenshots/demo-seasons.png)

Festival dates are the main day of each festival, verified against
published Indian festival calendars. Only 2026–27 are listed: lunar
festivals drift ~11 days a year, so other years need new anchor dates
rather than arithmetic. Moon-sighted dates (notably Eid al-Fitr) can
move by a day; where two festival windows overlap (Onam and Raksha
Bandhan in August 2026) the nearest anchor day wins.

| Festival | Region | 2026 | 2027 |
|---|---|---|---|
| Makar Sankranti | Pan-India | 14 Jan | 14 Jan |
| Holi | Pan-India | 4 Mar | 22 Mar |
| Eid al-Fitr | Pan-India | 20 Mar | 10 Mar |
| Onam | Kerala | 26 Aug | 12 Sep |
| Raksha Bandhan | North India | 28 Aug | 17 Aug |
| Janmashtami | Pan-India | 4 Sep | 25 Aug |
| Durga Puja (Maha Ashtami) | West Bengal | 19 Oct | 7 Oct |
| Diwali | Pan-India | 8 Nov | 29 Oct |
| Christmas | Pan-India | 25 Dec | 25 Dec |

Generate the preview assets with the CLI — one busy week, dated:

```bash
python -m living generate --preset busy --date 2026-01-20 --out assets/seasons/winter.svg --state-out /tmp/winter.json
python -m living generate --preset busy --date 2026-11-08 --out assets/festivals/diwali.svg --state-out /tmp/diwali.json
python -m living generate --preset busy --season spring --out assets/seasons/spring.svg --state-out /tmp/spring.json
python -m living generate --preset busy --festival "Eid al-Fitr" --out assets/festivals/eid-al-fitr.svg --state-out /tmp/eid.json
```

`--date YYYY-MM-DD` computes the season (winter Dec–Feb, spring
Mar–Apr, summer May, monsoon Jun–Sep, autumn Oct–Nov) and the festival
from the date; `--season` and `--festival` (id or name) override
explicitly. Overrides change only the season/festival presentation —
never the activity numbers, never `simulated` — and the state readout
shows a `festival` row (name, region, anchor date) when one is set.
The preview SVGs are season tints of the same panel; no festival
motifs are drawn, and the demo's festival table is a hand-kept mirror
of `living/cli.py` `FESTIVALS`.

## Run it yourself

```bash
python -m living generate --fetch --username GeltraxGT   # real data (needs GITHUB_TOKEN for GraphQL)
python -m living generate --preset storm                  # simulated preview
python -m living generate --preset busy --date 2026-11-08  # Diwali preview (simulated)
python -m living generate --data snapshot.json            # from an activity snapshot
python3 -m unittest discover -s tests -v                  # 113 tests, stdlib only
```

Exit codes: `0` ok, `2` usage/input error, `1` runtime failure.
Fetch failures raise — the panel is never fabricated on error.

A GitHub Actions workflow (`.github/workflows/refresh.yml`) regenerates
`assets/living.svg` + `assets/state.json` every six hours and commits
only if they changed, with an honest bot message.

## Architecture

- `living/state.py` — pure, deterministic activity → ocean-state mapping.
- `living/fetch.py` — real GraphQL/Search/Actions data, bounded; errors raise.
- `living/render.py` — original pixel whale/koi bitmaps rendered as rects
  into a self-contained SMIL-animated SVG (no scripts, no external refs).
- `living/cli.py` — the `generate` command above, plus `--season` /
  `--festival` / `--date` preview overrides and the `FESTIVALS` table.
- `web/` — static demo: real panel + state readout + labelled presets
  + seasons/festivals preview selectors, loading state first,
  keyboard accessible, no external resources.

Binding build contract: [`CONTRACT.md`](CONTRACT.md).

## Honest limits

- Refresh cadence is six hours, not real-time; the panel is a snapshot.
- Public data only, one account; private activity is invisible to it.
- Palette/season/energy mappings are artistic choices, fixed and
  documented above — not measurements of anything physical.
- Spring (Mar–Apr) exists only in the CLI/demo preview layer; the
  live panel's state mapping keeps the four India seasons.
- Festival dates are preview aids, not a calendar: lunar dates drift
  year to year, moon-sighted dates can move by a day, and regional
  observance can differ by a day. Only 2026–27 anchors are tabulated.
- "Storm" means the *latest* run failed on a recently pushed public
  repo; a repo fixed an hour ago still storms until its next run, and
  repos outside the recent-15 window are not checked.
- Commit counts are GitHub's contribution accounting, with its quirks.
- SMIL animation in an `<img>` can't honour `prefers-reduced-motion`;
  the demo page can, and the SVG carries a full text description.

## Profile-integration proposal (not applied)

The live GeltraxGT profile is **not** modified by this repo. Proposal,
for the owner's call: embed the panel under the existing profile
panels, e.g.

```markdown
[![Living README — pixel ocean reacting to real GitHub activity](https://raw.githubusercontent.com/GeltraxGT/living-readme/main/assets/living.svg)](https://geltraxgt.github.io/living-readme/)
```

The six-hour refresh in this repo keeps it current automatically; the
profile would only carry the image link.

## What it could become

- A panel per repo (each project's own weather), or a fleet view.
- Tide from review latency; currents from branch activity.
- Seasonal creatures/events tied to real milestones (100th merged PR
  hatches a golden koi — earned, never farmed).
- The same state engine driving Repo Pet / Agent Swarm Theatre scenes.

## Crazy Concepts series

Ask My Repos · Commit Archaeologist · CI Healer · Paper-to-Playable ·
Agent Swarm Theatre · Agent Arena · Idea Incubator · Bug Zoo ·
Agent Factory · Codebase Time Machine · Decision Memory ·
Skill Composer · **Living README** · Repo Pet · Commit Composer

MIT licensed. Original pixel art, drawn in code.
