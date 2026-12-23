# ADR 0004: Multi-Profile Rosters, ALA Period Planner, Shift Duty Hour Bonus Protection, and On-Demand Coworker Filtering

- **Status**: Accepted
- **Date**: 2026-12-23

## Context

Real-world team testing surfaced five domain gaps:
1. Weekday `1-9` same-day no-payback favors (`is_favor=True`) outscored fair cross-month reciprocal payback swaps because the no-payback bonus outweighed the favor penalty.
2. Multi-day annual leave planning requires modeling `ALA` (4 h Saturday credit per continuous 7-day leave period `Day 1–7`, `Day 8–14`), including Saturday `PH` stacking (`4 h PH + 4 h ALA = 8 h` saving 1 weekday of AL inside `Day 1–7`) and the reverse swap objective of acquiring a Saturday `9-1` on `Day 1` to convert to `ALA`.
3. `Roster Profile A` staff earn a monthly shift allowance bonus when accumulating `>= 25` **Shift Duty Hours** in a calendar month (`20:00–08:00` = 1 h/hr; Sundays and `PH` = full `00:00–24:00`). Swapping without visibility into this threshold can inadvertently drop a colleague (or the requester) below `25 h`.
4. A second team workbook layout (`Roster Profile B`) shares the same 5-column calendar grid but introduces `9-6:36pm` (`9.6 h`, `+1.6 h` over `9-5`), multi-staff shift blocks, explicit Saturday `Day Off` rows, vertical `PH` columns, and relief personnel outside the `Balance` tab, with no 25-hour shift allowance.
5. Staff occasionally want to check or filter who is working alongside them on the same shift across their own roster and an optional **Partner Roster**, strictly on demand.

## Decision

1. **Auto-Detected Roster Profiles (`Profile A` vs `Profile B`)**: Detect the workbook profile automatically from shift headers (`9-6:36pm` -> `Profile B`, otherwise `Profile A`). Keep all public identifiers anonymized. Track non-`Balance` relief staff on shift rows as coworkers only (excluded from automatic swap recommendations unless explicitly enabled).
2. **`9-6:36pm` (`9.6 h`) Solving**: Prioritize Level 1 reciprocal `9-6:36pm ↔ 9-6:36pm` swaps, and add Level 3 multi-day equal-hour balancing (`5 × 9-6:36pm = 48.0 h ↔ 5 × 9-5 (40.0 h) + 8.0 h` weekend shift or `9-1 × 2`).
3. **Fair Payback Strictly Before Favors**: Remove the no-payback bonus from `is_favor=True` swaps and sort/score fair reciprocal payback swaps strictly ahead of `1-9` same-day favors, with an opt-in/opt-out flag (`--include-favor` / `--no-favor`).
4. **ALA 7-Day Planner & Reverse `9-1` Acquisition**: Add `plan-al` analysis for continuous leave ranges (`Day 1–7`, `Day 8–14`, Saturday `PH` `4 h + 4 h` savings, `Day 8` non-eligibility warning) and support acquiring a Saturday `9-1` on a `Day 1` `Day Off` (`--mode acquire-9-1`).
5. **Shift Duty Hour (`>= 25 h`) Soft Protection & `shift-hours` CLI**: Compute monthly Shift Duty Hours for `Profile A` only. Any swap dropping the requester or a partner from `>= 25 h` to `< 25 h` receives a soft ranking penalty and explicit warning tag (never hard-rejected). Expose `shift-hours` to display monthly totals, deficits to `25 h`, and verified top-up swap ideas.
6. **Strictly Opt-In Cross-Roster Coworker Tools**: Add `import-partner`, `coworkers`, and `--avoid-coworker` / `--prefer-coworker` matching by same shift (or overlapping time window for `9-9`), never prompted unless the user requests it.

## Consequences

- Both team workbook layouts work through one zero-dependency stdlib engine without configuration flags.
- Fair payback swaps surface immediately instead of being crowded out by favors.
- Colleagues avoid accidental `< 25 h` bonus losses while still seeing all legal options.
- Single-roster users experience zero extra prompts for cross-roster coworker features.
