---
title: Macro Headline Quality Ranking - Plan
type: fix
date: 2026-12-22
topic: macro-headline-quality-ranking
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Macro Headline Quality Ranking - Plan

## Goal Capsule

- **Objective:** Readers of the German-language market briefings see five genuinely market-moving macro and broad-equity headlines each morning instead of routine oil/gold price wires, recurring daily market roundups, and retail clickbait.
- **Means:** Tighten the existing deterministic headline ranking stage with configurable suppression, shock-gating, bilingual macro keywords, event-level deduplication, and quiet-day backfill, without adding a model call or changing feeds or schedules.
- **Product authority:** Settled through brainstorm on 2026-12-22; briefing reliability, portfolio-movers attribution, feed changes, regional quotas, and per-run audit artifacts are outside active scope.
- **Open blockers:** None.

---

## Product Contract

### Summary

Replace the current keyword-biased headline selection with a stricter, config-driven deterministic policy that applies to both morning and evening market briefings on the existing feeds and schedule.
It permanently excludes recurring daily roundup pages and low-signal retail filler, drops routine gold and oil price-tick wires, caps concrete commodity shocks at one slot, demotes single-company energy deals, scores missing macro releases and German terms fairly before translation, tightens same-event deduplication, and backfills quiet days to five clean headlines.

### Problem Frame

Across 44 delivered `morning-finance` briefings archived on `mama` (`2026-10-05` to `2026-12-22`, 220 headlines), 76 headlines (34.5%) and 20 of 44 `#1` slots (45.5%) covered oil/energy or gold/metals; 23 briefings carried two or more commodity headlines and 11 carried three or four.
Even `evening-market` (41 briefings, 205 headlines, `2026-10-02` to `2026-12-21`) carried 54 commodity headlines (26.3%).
Part of the oil volume reflects the active Oct-Dec 2026 Iran war and Strait of Hormuz shock, and the share eased from 43.3% in October to 24.7% in December for morning runs (34.3% to 14.7% evening).

However, the deterministic ranker itself systematically tilts the Top 5 toward low-signal commodity wires and away from core macro news.
Plain `"oil"` carries the same `+0.15` high-impact bonus as `"fed"`, `"rate hike"`, `"war"`, and `"recession"`, and `"energy"` gets `0.7` breadth (matching broad equities), allowing Bloomberg's recurring daily oil roundup page to take 6 morning and 3 evening slots and outscore US payrolls (`0.565` vs `0.540` at equal recency).
Meanwhile, 19 of 22 morning gold headlines piggyback on Fed, rate, inflation, or yield keywords so routine price wraps tie US CPI and ECB rate hikes (`0.580`).
Because `--lang de` briefings rank titles before translation with English-only keywords, German macro stories lacking shared spellings such as `"Inflation"` or `"Fed"` drop to `general` (`0.435`), and 5.5% of morning headlines (12/220) were personal-finance advice, listicles, crash-hype, pundits, or standalone crypto pieces.

### Key Decisions

- **Deterministic ranking scope over model-based curation** — Keep deterministic ranking on the existing feeds and schedule with no extra model call, leaving reliability and portfolio attribution out of scope. Governs R1-R10. (session-settled: user-approved — chosen over commodity-only patch, rubric-guided model picker, and broader feed/briefing redesign: clears all observed Top-5 noise without adding model latency or nondeterminism) `[cb:3833]`
- **Drop routine commodity recaps with a 1-slot shock cap** — Suppress routine gold/oil price-tick wires and recurring daily roundups outright rather than merely demoting them, keeping at most one concrete supply, policy, or geopolitics shock. Governs R2, R3, R4. (session-settled: user-directed — chosen over max-1-normally-with-2nd-shock-escape, hard-cap-1-always, and soft-demote-only: removes daily price-tick filler even on Fed-adjacent wire days while preserving real supply shocks) `[cb:3832]`
- **Strict macro focus for filler and single-company energy stories** — Suppress retail advice, listicles, crash-hype, pundit pieces, and standalone crypto drama, and demote single-company energy deals unless tied to a real shock. Governs R5, R6. (session-settled: user-approved — chosen over advice/listicles-only and advice-plus-hype without energy-deal demotion: stops company oil/gas deals from bypassing the commodity filter) `[cb:3833]`
- **Backfill quiet days to five clean stories** — Keep the `Top 5 Schlagzeilen` heading full on slow mornings using the next-best non-excluded candidates rather than shrinking the list. Governs R9. (session-settled: user-approved — chosen over shrinking the list to 3-4 items and allowing pure-price commodity threshold breaks into backfill: preserves format consistency without reintroducing filler)
- **Config-driven policy matching repository precedent** — Store keyword lists, suppression patterns, shock markers, and caps in JSON configuration rather than hardcoding them in the ranker, mirroring `docs/plans/2026-05-05-001-fix-portfolio-headline-quality-ranking-plan.md`. Governs R10.
- **Shared behavior across morning and evening briefings** — Both briefing runs call the same headline selector, so both receive the updated policy rather than branching by time of day. Governs R1-R10.

### Requirements

**Suppression and commodity gating**

- R1. Permanently exclude recurring daily roundup and ticker pages (such as Bloomberg's `"Latest Oil Market News and Analysis for <Date>"`) from both Top-5 selection and quiet-day backfill.
- R2. Treat oil, crude, Brent, WTI, diesel, gasoline, LNG, gold, silver, copper, and bullion as commodity-related news, and drop routine price-movement recaps unless the headline also contains a configured concrete supply, policy, or geopolitics shock signal (such as OPEC decisions, IEA reserve releases, embargoes, sanctions, or Strait of Hormuz/tanker attacks).
- R3. Cap commodity-related headlines (including energy shocks) at 1 slot in the Top 5 under all normal and shock conditions.
- R4. Remove plain `"oil"` from the top-tier shock bonus and keep commodity-only breadth below macro and broad-equity categories so non-shock commodity terms cannot match central-bank or index-wide impact scores.

**Filler and single-company policy**

- R5. Permanently exclude personal-finance advice, wealth calculators, retirement how-tos, stock listicles, sensationalist crash-hype, retail pundit commentary (such as Peter Schiff or Jim Cramer pieces), and standalone crypto price drama from both Top-5 selection and quiet-day backfill.
- R6. Keep institutional macro and rates commentary (such as JPMorgan, Goldman Sachs, BofA, Citi, or macro-focused investor statements on central-bank policy) eligible, and demote single-company energy M&A or drilling/asset stories via the existing single-company penalty unless paired with a concrete shock signal per R2.

**Macro parity and deduplication**

- R7. Add missing English macro release terms (such as `payrolls`, `nonfarm`, `jobs`, `employment`, `pce`, `ism`, `pmi`, `retail sales`, `cpi`, `ppi`) and equivalent German macro, central-bank, rates, equity, tariff, and conflict terms so German-language headlines compete fairly before translation.
- R8. Tighten deduplication across the five selected slots so two headlines covering the same underlying event or speaker remark (for example, two Reuters items on the same CPI print or two BlackRock Rieder quotes on one Fed hike) cannot occupy two Top-5 slots.

**Quiet-day backfill and configuration**

- R9. When fewer than five headlines pass the strict eligibility and cap rules, backfill remaining slots deterministically up to five from demoted non-excluded candidates (preferring broad equity, macro, tech, FX, and then single-company energy deals), never re-admitting permanently excluded items from R1 or R5 and never falling through to the legacy pre-ranking group selector when clean candidates exist.
- R10. Load suppression patterns, shock markers, bilingual category/impact keywords, category caps, and penalty weights from JSON configuration with safe code defaults so future tuning does not require code edits.

### Key Flows

```mermaid
flowchart TB
  A[Raw DE + EN RSS headlines] --> B[Permanent exclusion gate: R1 roundups, R5 filler]
  B --> C[Event-level deduplication: R8]
  C --> D[Bilingual classify + score: R4, R6, R7]
  D --> E{Commodity item: R2}
  E -->|Routine price recap| F[Withhold from strict pool]
  E -->|Concrete shock signal| G[Strict pool, max 1 slot: R3]
  E -->|Non-commodity| H[Strict pool]
  G --> I[Source cap + diversity + trim to 5]
  H --> I
  I -->|Less than 5| J[Backfill from clean demoted pool: R9]
  I -->|5 items| K[Top 5 Schlagzeilen]
  J --> K
```

- F1. Normal morning or evening briefing selection
  - **Trigger:** `select_top_headlines()` invokes `rank_headlines()` on mixed German and English RSS candidates before translation.
  - **Steps:** Apply permanent exclusions (R1, R5), deduplicate same-event candidates (R8), classify and score using bilingual macro keywords and updated commodity/single-company rules (R4, R6, R7), withhold routine commodity recaps from the strict pool while gating concrete shocks to 1 slot (R2, R3), apply the existing source cap and diversity quota, and return up to five headlines.
  - **Outcome:** Five distinct, non-boilerplate headlines prioritized around central banks, macro releases, geopolitics, and broad equities.
- F2. Quiet-day fallback
  - **Trigger:** Strict pool produces fewer than five eligible headlines after exclusions, deduplication, and the 1-slot commodity cap.
  - **Steps:** Fill remaining slots up to five from demoted non-excluded candidates in priority order (broad equity, macro, tech, FX, single-company energy deals) while keeping R1 and R5 permanently excluded (R9).
  - **Outcome:** The heading remains `Top 5 Schlagzeilen` with the cleanest available candidates and no legacy fallback leak.

### Acceptance Examples

- AE1. **Covers R1, R4.**
  - **Given:** Candidate list contains Bloomberg's `"Latest Oil Market News and Analysis for Dec. 22"` alongside `"US payrolls add 250,000 jobs, unemployment falls to 3.9%"` and `"S&P 500 falls 1.2% on broad tech selloff"`.
  - **When:** `rank_headlines()` selects Top 5 (including when only four other clean items exist).
  - **Then:** The Bloomberg roundup is absent from both `must_read` and quiet-day backfill, and both payrolls and the S&P 500 headline outrank non-shock oil stories.
- AE2. **Covers R2, R3.**
  - **Given:** Candidate list contains `"Gold extends losses as dollar firms ahead of US inflation data"`, `"Oil prices slip on demand concerns"`, `"IEA accelerates release of 20M barrels of diesel reserves"`, and `"Iran intensifies attacks on tankers in Strait of Hormuz"`.
  - **When:** `rank_headlines()` runs.
  - **Then:** Both routine price-tick recaps are withheld, and at most one of the two concrete shock stories enters the Top 5.
- AE3. **Covers R5, R6.**
  - **Given:** Candidate list contains `"Bin ich schon reich? Dieser Rechner liefert die Antwort"`, `"Peter Schiff: Jetzt könnten Aktien, Banken und Immobilien abstürzen"`, `"Bitcoin verliert weiter – und könnte unter 50.000 Dollar rutschen"`, `"JPMorgan expects three Fed rate hikes as inflation persists"`, and `"Diamondback closes $5B Permian drilling deal"`.
  - **When:** `rank_headlines()` runs.
  - **Then:** The calculator, Peter Schiff hype, and standalone Bitcoin headline are permanently excluded; JPMorgan's Fed-hike outlook stays eligible; and the Diamondback deal receives the single-company demotion.
- AE4. **Covers R7.**
  - **Given:** Candidate list contains `"Deutsche Konjunktur: BIP schrumpft im dritten Quartal"` (`Tagesschau`) and a routine English energy headline at equal recency.
  - **When:** `rank_headlines()` scores both before translation.
  - **Then:** The German GDP headline classifies as `macro` and outranks the routine energy item instead of falling into `general`.
- AE5. **Covers R8.**
  - **Given:** Candidate list contains two outlets reporting the same BlackRock Rieder quote on the Fed rate hike (or the same September CPI print) with moderately reworded titles.
  - **When:** `rank_headlines()` selects Top 5.
  - **Then:** Only the higher-scored item occupies a Top-5 slot.
- AE6. **Covers R9.**
  - **Given:** Only three headlines clear the strict pool on a holiday morning, plus three demoted non-excluded headlines and two permanently excluded advice/roundup pages.
  - **When:** `rank_headlines()` selects Top 5.
  - **Then:** Two slots backfill from the demoted clean candidates to return five items, and neither excluded item enters.

### Success Criteria

- Replaying the archived 44 `morning-finance` briefings (220 headlines) and 41 `evening-market` briefings (205 headlines) drops all 9 Bloomberg daily oil roundup pages and all obvious personal-finance/calculator/listicle/crash-hype entries, while reducing commodity-related Top-5 appearances sharply relative to the 34.5% morning / 26.3% evening baseline.
- At equal recency, core English and German macro releases (US CPI, US payrolls, ECB/EZB rate decision, German GDP/BIP) outscore routine gold/oil wires and non-shock single-company energy deals.
- Existing ranking unit tests continue to pass (unless an assertion explicitly encoded the removed `"oil"` bonus, updated intentionally with justification), with new regression tests covering R1-R10 and AE1-AE6.
- Both morning and evening briefings execute with zero added LLM calls and zero change to schedule or feed timeout budgets.

### Scope Boundaries

- **Deferred for later:**
  - Briefing reliability fixes (the 4 failed `[timeout]`/`[empty]` morning runs and the `2026-10-24` to `2026-11-08` archive gap).
  - Portfolio-movers attribution quality (for example, `"Keine Bewegungen mit bestätigtem Auslöser"`).
  - Per-run `"why selected/dropped"` audit artifacts for debugging future ranking complaints.
  - Adding, removing, or reweighting RSS feeds, or introducing fixed regional quotas (US vs EU/DE vs Japan).
- **Outside this plan's identity:**
  - Replacing deterministic ranking with an LLM headline curator.
  - Changing cron schedules, WhatsApp delivery wrappers, section filtering, or message layout.
  - Suppressing institutional macro/rates research or genuine non-energy AI/equity market shocks.

### Dependencies and Assumptions

- **Replay limitation:** Archived evidence files in `~/.local/state/market-briefing-evidence/` on `mama` contain only the delivered Top-5 headlines, not the original raw RSS pools; replay checks prove exclusion/classification/scoring parity on real titles but cannot reconstruct which replacement headlines would have been promoted from the unseen raw pool.
- **Live checkout caveat:** `~/projects/skills/personal/finance-news` on `mama` currently has uncommitted local changes in `scripts/summarize.py` and `scripts/translate_portfolio.py`; planning and deployment must preserve or reconcile those edits rather than overwriting them blindly.
- **Assumption:** Keeping the existing `source_cap=2` and diversity quota (`macro`, `equity_broad`, `geopolitics`) remains desirable alongside the new 1-slot commodity cap.
- **Assumption:** Routine commodity threshold moves (for example, `"Gold drops below $3,500"` without a supply/policy/geopolitics shock) are intentionally withheld from both the strict pool and quiet-day backfill, per the chosen strict commodity policy and backfill rule.

### Outstanding Questions

- **Deferred to Planning:** Exact keyword lists (English and German), regex/phrase patterns for permanent exclusions and routine commodity price-tick detection, and exact token/similarity threshold for event-level deduplication (calibrated against the archived 425 headlines plus unit fixtures).
- **Deferred to Planning:** Exact priority ordering and score penalty values for quiet-day backfill and single-company energy M&A demotion, plus whether `select_top_headlines()` needs a guard so an empty strict pool with clean demoted items never falls back to `group_headlines()`.
- **Deferred to Planning:** Whether existing `config/config.json` hosts the new policy section or a sibling config file (matching `config/portfolio_benchmarks.json`) is cleaner.

### Sources and Research

- `scripts/ranking.py` (`deduplicate_headlines`, `score_market_impact`, `score_breadth`, `apply_source_cap`, `ensure_diversity`, `rank_headlines`) — current deterministic scorer where plain `"oil"` gets `+0.15` (`high_impact`), `"energy"` gets `0.7` breadth, `normalize_title()` strips German umlauts, deduplication runs before scoring, and keywords are English-only.
- `scripts/summarize.py` (`select_top_headlines`, `group_headlines`, `score_headline_group`) — shared selector invoked by both morning and evening `--lang de` briefings before translation.
- `config/config.json` — current RSS feed definitions, `source_weights`, `headline_sources_by_lang`, and German/English section headings.
- `config/portfolio_benchmarks.json` — dedicated sibling config precedent for JSON-driven quality scoring rules.
- `tests/test_ranking.py` — existing deterministic ranking unit tests.
- `docs/plans/2026-05-05-001-fix-portfolio-headline-quality-ranking-plan.md` — repository precedent for JSON-configurable quality rules and two-stage gate-plus-scoring selection.
- `mama:~/.local/state/market-briefing-evidence/` — 44 `morning-finance` (220 headlines, `2026-10-05` to `2026-12-22`) and 41 `evening-market` (205 headlines, `2026-10-02` to `2026-12-21`) delivered briefings analyzed on 2026-12-22.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Dedicated `config/headline_ranking.json` sibling config** — Store all ranking weights, bilingual category/impact terms, permanent exclusion patterns, commodity/shock markers, energy-company markers, and slot caps in `config/headline_ranking.json` (with safe code defaults when absent), matching `config/portfolio_benchmarks.json` and keeping `config/config.json` focused on feeds and translations. Governs R10.
- KTD2. **Unicode-safe normalization and score-first event deduplication** — Preserve Unicode letters/digits in `normalize_title()`, strip trailing outlet tags (`- Reuters`, `| Bloomberg`) before comparing, score items before deduplication so the strongest headline survives, and merge same-event variants using both `SequenceMatcher` similarity and content-token/anchor overlap. Governs R7, R8.
- KTD3. **Two-pool selection with strict commodity gate and clean backfill** — Classify candidates into `excluded` (R1, R5), `routine_commodity` (R2 without shock), `commodity_shock` (R2 with shock, capped at 1 slot via R3), `demoted_energy_company` (R6 single-company deal/project without shock), and `strict` clean candidates; backfill underfilled Top 5 deterministically from demoted non-excluded candidates (`equity_broad`, `macro`, `tech`, `fx`, then `energy_company`) without letting R1/R5 or routine commodity recaps back in. Governs R1-R6, R9.
- KTD4. **Guard `select_top_headlines()` legacy fallback** — Add `policy_applied: True` to `rank_headlines()` output so `select_top_headlines()` skips the legacy `group_headlines()` fallback whenever the policy ran on a non-empty input pool. Governs R9.
- KTD5. **Preserve existing live `mama` edits** — Branch off `origin/main` (`26ae899`) in a clean worktree on `zeppola`; do not overwrite uncommitted local edits in `mama:~/projects/skills/personal/finance-news`.

### High-Level Design

1. `config/headline_ranking.json` defines `weights`, `caps` (`source_cap: 2`, `commodity_cap: 1`, `must_read_count: 5`, `scan_count: 5`), `thresholds` (`dedupe_similarity: 0.62`, `dedupe_token_jaccard: 0.45`, `dedupe_anchor_overlap: 3`, `must_read_min_score: 0.4`, `scan_min_score: 0.25`), `categories` (EN+DE regex/term rules), `impact` (`high`, `medium`, `broad_earnings_context`, without plain `"oil"`), `exclusions` (`daily_roundups`, `personal_finance_and_hype`), `commodity` (`terms_patterns`, `shock_patterns`, `lead_patterns`, `exclude_false_positives`, `energy_company_patterns`), `backfill_category_order`, and `source_credibility`.
2. `scripts/ranking.py` stays well under 500 lines (split policy loading/matching into `scripts/headline_policy.py` so both modules stay crisp, typed, and single-purpose).
3. `scripts/summarize.py` changes only the fallback guard in `select_top_headlines()` (`if not selected and not ranked.get("policy_applied"):`).

---

## Implementation Units

### U1. Policy config and matcher module
- **Goal:** Create `config/headline_ranking.json` and `scripts/headline_policy.py` holding JSON loading with safe defaults, Unicode-safe normalization, regex compilation, exclusion/commodity/shock/energy-deal classification, and bilingual category/impact matching.
- **Files:** `config/headline_ranking.json`, `scripts/headline_policy.py`.
- **Covers:** R1, R2, R4, R5, R6, R7, R10.

### U2. Deterministic ranker rewrite and fallback guard
- **Goal:** Update `scripts/ranking.py` to apply permanent exclusions, score-first event deduplication, bilingual classification/scoring without top-tier plain `"oil"`, energy-company demotion, 1-slot commodity shock cap, and deterministic quiet-day backfill; add `policy_applied` guard in `scripts/summarize.py`.
- **Files:** `scripts/ranking.py`, `scripts/summarize.py`.
- **Covers:** R1-R10.

### U3. Unit tests and archived-briefing replay verification
- **Goal:** Update/extend `tests/test_ranking.py` to prove R1-R10 and AE1-AE6 (plus `select_top_headlines()` fallback guard in `tests/test_summarize.py`), and run a replay script against the 44 archived morning and 41 archived evening briefings on `mama` to verify zero false positives or escaped roundups/filler.
- **Files:** `tests/test_ranking.py`, `tests/test_summarize.py`.
- **Covers:** R1-R10, AE1-AE6.

---

## Verification Contract

| Check | Command | Expected |
|---|---|---|
| Full unit tests + coverage | `uv run pytest tests/ --cov=scripts --cov-report=term-missing --cov-fail-under=30` | Pass (all existing + new ranking/summarize tests) |
| Lint changed files | `uv run ruff check scripts/headline_policy.py scripts/ranking.py scripts/summarize.py tests/test_ranking.py tests/test_summarize.py` | Clean |
| Diff hygiene | `git diff --check` | Clean |
| Replay evaluation | Python replay over `mama:~/.local/state/market-briefing-evidence/` (44 morning + 41 evening delivered briefings) | 0 daily oil roundups, 0 personal-finance/calculator/hype leaks, max 1 commodity shock per briefing, clean macro/equity wins |

---

## Definition of Done

- All requirements R1-R10 and acceptance examples AE1-AE6 implemented and tested.
- `uv run pytest tests/` passes with coverage `>= 30%`, `ruff check` clean on changed files, `git diff --check` clean.
- Replay check against the archived 425 headlines confirms expected suppressions and no unintended macro drops (any real-headline false positive fixed before PR).
- Committed, pushed, PR opened and linked, and CI decided.
