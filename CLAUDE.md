# Maintaining cc-user-autopsy

`SKILL.md` drives a run: the scripts compute every number, Claude writes the narrative files between steps, and `build_html.py` puts them into one HTML report. Python 3.9+, standard library only at runtime. These are the facts the code does not show on its own.

## Commands

```bash
python3 -m pytest tests/ -q                # the merge gate
node --test tests/chart_layout.test.mjs    # separate suite; changes to js/chart_layout.js need both
python3 scripts/generate_demo_data.py      # synthetic data in /tmp/cc-autopsy-demo/
```

The pipeline steps without the skill are in `README.md` § Running manually.

## Rendering and audiences

- `report_render.py` owns all HTML. `build_html.py` parses arguments, loads files and appends the trend snapshot. `references/audience-rendering.md` is the contract for what the SELF and HR reports each show; every section has an audience gate that matches it.
- HR output carries no session ID and no project name outside the user's allowlist. Anything not allowlisted is redacted by default.
- The HTML is self-contained: no remote fonts or scripts, and all user-derived text is escaped.
- `js/chart_layout.js` has two consumers. `_load_chart_layout_js()` inlines it after stripping the CommonJS export, and `tests/chart_layout.test.mjs` loads it directly. It never touches the DOM or a canvas; it takes a `charWidth` function instead.

## Numbers

- There are two token universes. Activity and cost come from the rotated transcript pool (about 30–60 days); the 9 scores come from the session-meta pool (longer history, partial coverage). The two panels disagreeing is expected, and the report's scope note says so.
- `references/scoring-rubric.md` states the thresholds in `aggregate.py`; the two change together.
- `analysis-data.json` has readers outside this repo. New fields are fine. Deprecations and removals are recorded in `docs/SCHEMA-CHANGES.md` in the same commit, with a two-release window.
- Model rates live in the `PRICING` dict in `aggregate.py`, with a dated comment.

## Text

- UI strings live in `locales.py`. `en` and `zh_TW` share one key set, a missing key raises instead of falling back to English, and zh_TW values contain no em dash. Keys named `chart_*` or `series_*` reach the inline-JS `I18N` const through that naming alone.
- `narrative_zh.py` is authored natively, not translated from `narrative_en.py`. Only the structure has to match.

## Public repo

- No real transcript, session-meta, facet or generated report is ever committed. Tests and `assets/example-output*.html` use synthetic data from `generate_demo_data.py`. The `.gitignore` entries that block those files stay.
- Work lands on `main` through PRs with Conventional Commit subjects.
