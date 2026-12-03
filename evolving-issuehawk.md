# Plan: Evolving IssueHawk (LFX / GSoC & Dynamic Growth Engine)

## Executive Summary
Upgrade IssueHawk from a static "good first issue" beginner scraper into an evolving, adaptive open-source career accelerator that tracks developer progression, curates high-impact contributions from premier foundations (CNCF, Linux Foundation/LFX, Apache, GSoC), and evaluates issues using a High-Impact Portfolio Rubric.

---

## Decisions & Architectural Strategy
1. **Hybrid Progression Engine**: Track developer skill tier (`apprentice` -> `contributor` -> `core_contributor` -> `mentorship_ready`), automatically syncing GitHub merged PRs while supporting CLI commands (`--progress`, `--complete <url>`, `--sync-profile`).
2. **Foundation Registry & High-Impact Search**: Remove hardcoded `label:"good first issue"`. Introduce a curated registry of top open-source foundations (CNCF, LFX, Apache, GSoC) and dynamic GitHub queries using tier-appropriate labels (`help wanted`, `enhancement`, `lfx-mentorship`, `gsoc`, `RFC`, `core`).
3. **High-Impact Portfolio Rubric**: Gemini 2.5 Flash prompt evaluates architectural depth (multi-file logic, API design, concurrency, performance), portfolio/CV value, and maintainer responsiveness, filtering out trivial single-line changes.
4. **Rich Terminal & Newsletter Polish**: Update CLI reports, Rich viewer, and HTML newsletter with progression status badges, foundation tags (`[CNCF]`, `[LFX]`, `[Apache]`), and portfolio impact scores.

---

## How the Portfolio Rubric Works

Defined in `tools/profile.py` (`build_system_prompt`) and enforced via structured JSON output in `tools/llm.py` (`IssueScore` / `score_issues`), the rubric scores candidates in batches of 10 using `gemini-2.5-flash`.

### 1. Scored Dimensions & Ranking
Each issue is evaluated across two `1–10` numeric scales plus structured guidance:
* **`score` (1–10 — Overall Profile Fit):** Alignment with the developer's stack, preferred languages, progression tier, target foundations, and strategic focus.
  * `9–10`: Exemplary Portfolio Opportunity (core subsystem/architecture in target stack or premier foundation).
  * `7–8`: Solid Impact Contribution (non-trivial bug fix, feature module, or performance improvement).
  * `4–6`: Marginal / Moderate (routine patch with limited portfolio uplift).
  * `1–3`: Poor / Reject (trivial typos, docs-only edits, dependency bumps, or off-stack work).
* **`impact_score` (1–10 — Portfolio & Mentorship Uplift):** Estimates how strongly a merged PR signals engineering craftsmanship to an LFX or GSoC mentor (`1` = 1-line typo/comment, `10` = headline LFX-ready subsystem feature).
* **Qualitative Outputs:** `portfolio_rationale` (1-sentence CV/mentorship uplift summary), `explanation` (why it matches stack & tier), `implementation_hint` (where to start in the codebase), and `difficulty` (`beginner`, `intermediate`, or `advanced`).
* **Thresholding & Ranking:** Issues below `profile.min_score` (default `6`) are negative-cached as `skipped_low_score` for 14 days in `data/memory.db`; passing issues are ranked descending by `(score * 1.5) + impact_score`.

### 2. What "Architectural Depth" Means in Practice
Rather than counting lines changed or hunting for `"good first issue"` tags, the rubric rewards:
* **Multi-file & subsystem logic:** Changes spanning interfaces, state transitions, or module boundaries rather than single-line guards.
* **Concurrency & performance:** Async streaming, backpressure, rate limiting, memory buffer handling, or hot-path optimizations.
* **API & data-structure design:** Extending public contracts, schemas, or execution graphs with clear edge-case handling.
* **Maintainer signal:** Issues with clear design boundaries or active mentor/maintainer discussion.

### 3. Example: High-Impact Issue vs. Trivial Typo Fix

| Dimension | High-Impact Issue (`kubernetes/kubernetes` / `langgraph`) | Trivial Typo Fix (`any/repo`) |
|---|---|---|
| **Sample Issue** | *"Implement adaptive rate-limiting and retry backoff for distributed streaming runner"* | *"Fix spelling typo in README installation section"* |
| **Engineering Scope** | Multi-file controller/work-queue logic, concurrency, token replenishment under throttling | Single-line Markdown edit, zero runtime or architectural impact |
| **`score` (1–10)** | `9–10` (matches backend/async stack & CNCF target) | `1–2` (explicitly penalized by `avoid` preferences & rubric) |
| **`impact_score` (1–10)** | `9–10` (strong LFX/GSoC portfolio anchor) | `1` (no mentorship or engineering signal) |
| **Pipeline Outcome** | Ranked near top, included in report, email, and webhooks | Filtered below `min_score` (`6`), negative-cached for 14 days |

---

## Actionable Task Breakdown

### Task 1: Foundation & Program Registry (`tools/registry.py`)
- Create curated registry of LFX, CNCF, Apache, and top GSoC repositories and organizations.
- Define queries, priority labels, and foundation metadata tags.
- **Verification**: Unit tests verifying registry structure and queries.

### Task 2: Profile & Progression Schema (`profile.yaml` & `tools/profile.py`)
- Extend `DeveloperProfile` schema: `github_username`, `tier` (`apprentice`, `contributor`, `core_contributor`, `mentorship_ready`), `target_foundations`, `xp`, `track`.
- Update `profile.yaml` with realistic intermediate-to-advanced settings targeting LFX/GSoC.
- **Verification**: `load_profile()` parses new fields with backward-compatible defaults.

### Task 3: Developer Evolution Engine (`tools/evolution.py` & `tools/memory.py`)
- Add database schema migrations in `memory.db` for user milestones, completed issues, and XP logs.
- Implement GitHub API sync to fetch user's merged PRs (`author:{username} type:pr is:merged`).
- Implement tier graduation logic and CLI milestone handlers (`mark_issue_completed`, `get_developer_stats`).
- **Verification**: Unit tests for XP calculation, tier upgrades, and database tracking.

### Task 4: Dynamic Search & Collector Refactor (`tools/github_api.py` & `tools/scraper.py`)
- Remove hardcoded `good first issue` query constraints.
- Dynamically build queries based on active `tier` and `target_foundations`.
- Add queries targeting foundation repositories and high-impact labels (`help wanted`, `lfx-mentorship`, `gsoc`, `enhancement`, `RFC`).
- **Verification**: Collector returns diverse candidate issues matching the developer's tier.

### Task 5: High-Impact Portfolio Rubric (`tools/llm.py`)
- Revise system prompt in `tools/profile.py` / `tools/llm.py` to assess architectural depth and CV/mentorship uplift.
- Update `IssueScore` schema with `impact_score` (1-10) and `portfolio_rationale`.
- **Verification**: Gemini prompt validation test with sample issues.

### Task 6: CLI & Reporter Integration (`main.py`, `tools/reporter.py`, `tools/viewer.py`)
- Add CLI flags: `--progress`, `--complete <url>`, `--sync-profile`.
- Update report generator, HTML newsletter, and Rich terminal viewer to display developer tier, foundation tags, and portfolio impact badges.
- **Verification**: `uv run python main.py --progress` and `uv run pytest` pass cleanly.

### Task 7: Full Test Suite & Validation
- Update existing tests (`test_profile.py`, `test_memory.py`, `test_triage.py`, `test_dispatchers.py`) and add `test_evolution.py`.
- Run `uv run pytest` and verify end-to-end functionality.
