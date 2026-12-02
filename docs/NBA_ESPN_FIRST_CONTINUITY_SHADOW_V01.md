# P0 NBA data continuity — ESPN-first shadow validation (2026-12-02)

## Decision
SHADOW PASS; do not promote the legacy daily pointer yet. The 2026-12-01 aggregate has been published separately under `published/continuity_shadow/index.json`. Frozen Model C, its parameters, historical forecast locks, retrospectives and historical-performance layer are unchanged.

## Root cause and remedy
On 1 Dec the legacy pipeline required an NBA Stats CSV match for every ESPN-only game. BSL and NBA Stats both lagged 30 Nov, making this a correlated release-latency failure, not a demonstrated quota issue. On 2 Dec all three CSVs covered 303 regular games through 30 Nov, while 1 Dec added eight finals. New acquisition uses ESPN CSV, or live ESPN team summaries where CSV is missing; independent full-eight-field verification uses BSL or the NBA official final scorer report PDF. ESPN CSV and live are one source family; NBA Stats is diagnostic, not an independent full-eight gate. Team turnovers are total minus player turnovers in the official PDF; this is compared with ESPN decomposition when supplied. Real conflicts quarantine the entire game. Missing independent verification is a hard failure. No fabricated inputs.

## Actual evidence
- [Initial shadow run](https://github.com/tctekes/nba-match-intelligence-data/actions/runs/46831210226): four historical seasons, 4,920 raw games / 4,895 accepted; accepted game input rows exactly equal the existing historical replay archive. 25 excluded. Nine parser regressions passed.
- [Explicit outage run](https://github.com/tctekes/nba-match-intelligence-data/actions/runs/46831582899): same historical parity; 29 Nov overlap 295 accepted, all 30 teams GP match, maximum ORtg/DRtg/Pace difference zero.
- [Published shadow run](https://github.com/tctekes/nba-match-intelligence-data/actions/runs/46831962828): history, current and gated publication all successful. 311 completed games, 308 accepted, three whole-game quarantines; 30 teams / 616 GP; 622 team box rows examined, eight core fields per team. SHA-256 gate passed; separate snapshot index read back. Existing accepted_candidate_index.json remained at 29 Nov.
- 30 Nov: 7/7 games examined, 5 accepted, 2 quarantined. BKN–OKC recovered. BOS–DAL: BOS FGA 85 vs 84 and OREB 13 vs 11; SAS–MIL: SAS OREB 11 vs 10 and turnovers 11 vs 10. The previous CHA–WAS quarantine remains.
- 1 Dec: 8/8 ESPN live + official PDF, eight accepted despite all three CSVs lagging.

| Counterfactual source mask | 30 Nov | 1 Dec |
|---|---|---|
| No BSL or NBA Stats CSV | 5 pass / 2 quarantine | 8 pass |
| All three CSVs absent | 6 pass / 1 quarantine | 8 pass |
| ESPN Live absent | 5 pass / 2 quarantine | 8 unavailable |

Counterfactual masks use actual acquired game fields; no observed conflict is removed from the real snapshot. These are target-day simulations, not a season-wide transport-outage test.

## Operational gates and limits
Scheduled shadow jobs at 17:23 / 17:53 UTC (20:23 / 20:53 TSİ); exact start time is not guaranteed. Publication requires current cutoff, complete ESPN scoreboard universe, verified source receipts, 30 teams, GP=2×accepted, whole-game exclusions <= min(12, max(1, floor(2% of raw games))), prior snapshot parity, SHA-256, isolated namespace. Independent PDF checks verify known fixtures; an independent complete official schedule universe under a simultaneous CSV outage has not been proven. Full-season BSL outage, long-term scheduler reliability, future PDF schema changes and source revisions remain promotion tests. Current strict prior-day publication gate may need adjustment on no-game days. No production pointer is advanced; the current daily Project will not automatically consume the separate shadow index.

## Promotion criteria
Validate several subsequent closed NBA days at scheduled windows, including no-game day behavior and genuine provider outages; review independent schedule coverage and source revision handling, then explicitly approve consumption of the new index. Do not weaken the verification gates or change the frozen model to improve availability.
