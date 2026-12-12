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
| Season tint | Month (India-aware) | winter Dec–Feb, summer Mar–May, monsoon Jun–Sep, autumn Oct–Nov |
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

## Run it yourself

```bash
python -m living generate --fetch --username GeltraxGT   # real data (needs GITHUB_TOKEN for GraphQL)
python -m living generate --preset storm                  # simulated preview
python -m living generate --data snapshot.json            # from an activity snapshot
python3 -m unittest discover -s tests -v                  # 93 tests, stdlib only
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
- `living/cli.py` — the `generate` command above.
- `web/` — static demo: real panel + state readout + labelled presets,
  loading state first, keyboard accessible, no external resources.

Binding build contract: [`CONTRACT.md`](CONTRACT.md).

## Honest limits

- Refresh cadence is six hours, not real-time; the panel is a snapshot.
- Public data only, one account; private activity is invisible to it.
- Palette/season/energy mappings are artistic choices, fixed and
  documented above — not measurements of anything physical.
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
