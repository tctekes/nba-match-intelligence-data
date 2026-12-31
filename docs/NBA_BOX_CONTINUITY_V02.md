# Accepted candidate box continuity v2

The season universe still requires ESPN final scoreboards and a coherent BSL games/standings capture. No change to Model C, limits, forecast locks or production. This addresses per-game box outages.

* BSL game present → ESPN summary, or NBA official final scorer report if the summary is unavailable.
* BSL game delayed → ESPN team release with NBA Stats release and ESPN summary as before. NBA Stats independently covers seven fields and player turnovers. ESPN decomposition plus summary covers total turnovers.
* Missing ESPN release game → ESPN summary vs NBA final PDF. Missing NBA release match or missing ESPN summary → ESPN release vs NBA final PDF. Existing validated conflicts remain exclusions. Two NBA feeds or two ESPN feeds alone cannot validate a game.
* Compare both teams and all eight fields, including FGA and total turnovers. A disagreement excludes both rows. Ambiguous identity, invalid reports, insufficient independent evidence or excess quarantine volume block publication.

Raw release hashes, per-game ESPN summary and NBA report receipts for recovery are stored under data_provenance.fallback. fallback_source_shas contains two family manifest digests for recovered games. See box_continuity.restore for serialization. nba_reports includes BSL audits using a PDF too.

Use Python 3.12 with pypdf==5.9.0. Run python -B -m unittest research.test_espn_first_continuity from root and python -B -m unittest from tools/task08. Only a successful candidate workflow and independent index readback establish freshness.
