# Audience-conditional rendering

`build_html.py` produces both audiences from one `analysis-data.json`. This table is what each one shows.

| Aspect | SELF | HR (recruiter v1) |
|---|---|---|
| Opening band / output / team / leak ledgers | rendered | absent |
| Trend ledger | rendered (locked note below 3 snapshots) | absent |
| Badges section | absent (badge data still in analysis-data.json + snapshots) | earned-only cards, criteria + n + window; zero earned → section absent |
| Hero block | Diagnostic letter framing | Practice summary framing |
| Benchmark caveat | rendered (Usage snapshot §01) | rendered (immediately after hero) |
| Identity | subtle signature | full letterhead |
| Peer review | Story format (4 zones + connect-back) | absent |
| Scoring grid | 9 dimensions, overall average, full disclaimer | absent |
| Output ledger (HR) | n/a (SELF has ledger books) | counters + top-3 allowlisted shipped + artifact links; non-public items excluded entirely |
| Try-this-week | §04 | absent |
| Case study | §05, raw project name + sid | § HR-03, redacted label, NO sid |
| Pattern mining / weekly trends / evidence library | rendered | absent |
| Methodology | full footer | scope disclosure: standard version, earned/total badges, rubric location, reproducibility, privacy model |
| sid8 prefixes | shown | never |

Cross-LLM prompt text (e.g. Grok's `prompt_history.jsonl` entries) never renders in any external version of the report — the ledger builders only ever take counts, dates, minutes, and tokens from cross-LLM rows, never raw prompt text, and the whole ledger is gated `audience == "self"` besides.

When adding a new block, ask: does this block convey diagnostic value (SELF) or hiring signal (HR)? If only one, gate it with `if audience == "..."`. If both, ensure HR-side has no sid / private project leak.
