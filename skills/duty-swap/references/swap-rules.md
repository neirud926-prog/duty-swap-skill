# Staff Duty Swap Rules

Authoritative rule reference for the monthly Leave & Relief Shift Calendar (`.xlsx`) workbook.

## 1. Working Hours Table

Any shift worked on a **Public Holiday (`PH`)** counts **0 h** toward regular working hours (the working staff member earns 1 **Alternative Holiday (`AH`)**).

Any shift worked on a **Sat-PH Sunday** (a Sunday immediately following a Saturday `PH`, where nobody has a regular Saturday `Day Off`) also counts **0 h** toward regular working hours and earns 1 **Substituted Rest Day (`SR`)** — it does **not** balance a regular 8 h or 4 h weekend shift.

| Shift Code | Time | Regular Day Hours | On PH / Sat-PH Sun | Notes |
|---|---|---:|---:|---|
| `9-5` | 09:00–17:00 | 8 h | 0 h | Default weekday Regular Day (required to apply for AL) |
| `10-6` | 10:00–18:00 | 8 h | 0 h | Weekday shift; can direct-swap with weekday `9-5` with no payback |
| `1-9` | 13:00–21:00 | 8 h | 0 h | Weekday or weekend evening shift |
| `9-6` | 09:00–18:00 | 9 h | 0 h | Weekday only (`Profile A`); must balance with 9 h weekday shifts |
| `9-6:36pm` | 09:00–18:36 | 9.6 h | 0 h | Weekday only (`Profile B`, `+1.6 h` vs `9-5`); L1 reciprocal `9-6:36pm ↔ 9-6:36pm`, L3 `5 × 9-6:36pm (48 h) ↔ 5 × 9-5 (40 h) + 8 h` |
| `9-1` | 09:00–13:00 | 4 h | 0 h | Weekend half-day shift |
| `9-9` | 09:00–21:00 | 12 h | 0 h | Valid weekend merge of `9-1` + `1-9` on the same Sat or Sun |
| `Night` | 21:00–24:00 | 3 h | 0 h | Always coupled with next-day `Sleeping` |
| `Sleeping` | 00:00–09:00 | 9 h | 0 h | Post-`Night` shift; cannot combine with any other shift on same day |
| `Off` / `SR` | — | 0 h | 0 h | **True Rest Day** (non-PH `Off` or `SR`); satisfies weekly Rest Day |
| `AL` / `ALA` / `AH` / `SL` | — | 0 h | 0 h | Leave (red font = approved, black font = marked/assumed taken); **does NOT count as a weekly Rest Day** |

## 2. Roster Profiles, Default Unlisted Status & Strikethrough

- **Auto-Detected Roster Profiles**:
  - **`Profile A`**: Uses `9-6` / `10-6` weekday shifts and tracks monthly **Shift Duty Hours** (`>= 25 h` bonus threshold).
  - **`Profile B`**: Uses `9-6:36pm` (`9.6 h`), supports multi-staff shift slots, explicit Saturday `Day Off` rows, vertical weekday `PH` layouts, and relief/auxiliary staff outside the `Balance` tab (tracked for coworker lookups, excluded from default swap partner candidates). Monthly 25 h shift bonus does not apply.
- **Non-PH Weekday** (Mon–Fri): Regular Day (`9-5`, 8 h).
- **Saturday / Sunday**: Rest Day (`Off`).
- **Public Holiday (`PH`)**: `PH Off` (0 h; holiday, NOT a weekly Rest Day).
- **`PMH` row & `SENIOR` header rows**: Do not mark staff as `AL`.
- **Strikethrough (OOXML run inheritance)**: Superseded history. Rich-text runs without `<rPr>` inherit strikeout from the cell's `<xf>` font, while runs with `<rPr>` override it. Explicit full-day leave (`AL`, `ALA`, `AH`, `SR`) overrides any stale unstruck shift name.

## 3. Hard Swap Rules

1. **General Equal-Hour Swap Rule (Exact Working Hours Balance)**: Any swap combination across one or more dates is allowed as long as every involved staff member's total working hours after the swap equal their total working hours before the swap (net change `0 h`) and all availability, rest-day, `SR`, coupling, and streak invariants below hold. Any custom equal-hour proposal can be counter-checked via `duty_swap.py verify`.
2. **No Past Dates**: Never propose swapping into a date earlier than today.
3. **Weekday vs Weekend Compatibility & Fair-Payback Priority**:
   - **Weekday `9-6` (9 h) / `9-6:36pm` (9.6 h)**: Weekday only; L1 prioritizes reciprocal same-shift swaps (`9-6 ↔ 9-6` or `9-6:36pm ↔ 9-6:36pm`). Level 3 supports exact multi-day hour balancing (`4 × 9-6 ↔ 4 × 9-5 + 4 h` or `5 × 9-6:36pm (48 h) ↔ 5 × 9-5 (40 h) + 8 h`).
   - **Weekday `10-6` (8 h)**: Can direct-swap on the same day with any available weekday `9-5` colleague (no payback required; not treated as a favor).
   - **Weekday `1-9` (8 h)**: **Fair reciprocal payback (`1-9 ↔ 1-9`) strictly outranks** same-day no-payback favors (`1-9 ↔ 9-5`, `is_favor=True`). Favors only appear after fair payback swaps (or can be hidden with `--no-favor`).
   - **Weekend Sat ↔ Sun (Non-PH, Non-Sat-PH-Sun)**: Interchangeable whenever working hours balance (1-for-1, `9-1 × 2 ↔ 9-5`, or `9-1 + 1-9 → 9-9`).
   - **Public Holiday (`PH`) or Sat-PH Sunday (0 h)**: Level 0 one-way giveaway to an available `Off` colleague (earns `AH` or `SR`). Cannot balance an 8 h or 4 h regular shift.
4. **Coupled `Night + Sleeping` Block** (never split):
   - **Priority**: `Night ↔ Night` reciprocal swaps are strictly prioritized over non-Night equal-hour combinations (non-Night combos such as `Fri Night + Sat Sleeping (12 h) ↔ Fri 9-5 + Sat 9-1 (12 h)` remain valid and are still shown at lower priority).
   - **Reciprocal Night Block patterns**:
     - Normal 12 h (`3 + 9`): `Mon–Thu` ↔ `Mon–Thu`; `Fri–Sat` / `Sun–Mon` ↔ `Fri–Sat` / `Sun–Mon`; `Sat–Sun` ↔ `Sat–Sun`.
     - Cross-PH partial hours: `(3 h + 0 h)` ↔ `(3 h + 0 h)` only; `(0 h + 9 h)` ↔ `(0 h + 9 h)` only.
     - Double-PH / 0 h `(0 h + 0 h)`: Level 0 giveaway.
5. **Availability**: A staff member cannot work on any day they already hold a shift (except legal Sat/Sun `9-1 + 1-9 → 9-9` merge), `AL`, `ALA`, `AH`, `SR` (unless released by swapping away its originating shift), `S/L`, half-day `(am)`/`(pm)` leave, user-declared planned unavailable dates, or a `MEETING, S/L AND TRAINING` / FU note. `Sleeping` day cannot combine with any other shift; no shift combines with `Night`.
6. **Weekly True Rest Day Invariant (`AL`/`ALA`/`PH` ≠ Rest Day)**:
   - Every Mon–Sun calendar week touched by a swap must retain **at least 1 True Rest Day** (non-PH `Off` or `SR`).
   - Working Saturday (`9-1`/`9-5`/`1-9`) OR taking `AL`/`ALA` on Saturday leaves Sunday as the **only** weekly Rest Day — so Sunday of that same week CANNOT be worked.
   - Only a `Sat Night + Sun Sleeping` week or a `Sat-PH Sunday` working week may have 0 Rest Days in that week because both explicitly earn a compensated `SR`.
7. **Strict Asymmetric `SR` Gate & Release Rule**:
   - **Legal `SR` Window**: Any newly acquired `Sat Night + Sun Sleeping` or `Sat-PH Sunday` shift MUST have a confirmed spare `Day Off` (a week with ≥ 2 True Rest Days) in the **published** roster within either:
     - **Same calendar month backward** (`date(origin.year, origin.month, 1)` through `origin - 1` — never the previous calendar month), OR
     - **+1 to +30 days forward** (`origin + 1` through `origin + 30`).
   - **Hard Gate**: If no spare `Day Off` exists in the legal window (including when the 30-day window extends into an unpublished future roster month), the swap is **rejected** — unless a Level 2 helper swap creates a spare `Day Off` inside the legal window.
   - **Existing `SR` Protection & Release**: A week containing an existing `SR` requires **2 True Rest Days** unless relocated within its legal window. Swapping **away** an `SR`-generating shift releases its paired `SR` slot back to regular `Off`.
8. **No Working >= 7 Consecutive Days**:
   - Standard cap: **<= 6 consecutive working days**.
   - **Exception 1 (`Sun–Sat` 7 days)**: Allowed when the 7-day span runs exactly Sunday through Saturday with True Rest Days on both the preceding Saturday and the following Sunday.
   - **Exception 2 (`Sat Night` + `Sun Sleeping`)**: Allowed up to 13 consecutive days when compensated by a confirmed `SR` within its legal same-month / +30-day window.

## 4. Annual Leave Allowance (`ALA`), Monthly Shift Duty Hours & Coworkers

- **`ALA` 7-Day Periods (`plan-al`)**:
  - Continuous leave is partitioned into 7-day blocks (`Day 1–7`, `Day 8–14`, ...). Each full 7-day block grants one 4 h `ALA` usable only on the Saturday inside that block (`Day 8` Saturday in an 8–13 day leave is **not** eligible unless extended to `Day 14`).
  - If the Saturday inside `Day 1–7` is a **`PH`**, its 4 h Saturday `PH` credit combines with 4 h `ALA` (`8 h` total) to **save 1 full weekday of AL** inside `Day 1–7`.
  - If `Day 1` Saturday is a regular `Day Off`, `ALA` is unused unless the user proactively acquires a `9-1` on `Day 1` (`--mode acquire-9-1`) to convert to `ALA` (+4 h gain).
- **Monthly Shift Duty Hours (`>= 25 h` Bonus — `Profile A` Only)**:
  - `20:00–08:00` counts 1 h/hr (`1-9`/`9-9` Mon–Sat = 1 h, `Night` = 3 h, `Sleeping` Mon–Sat = 8 h); Sundays & `PH` count full `00:00–24:00` (`9-1` = 4 h, `9-5`/`1-9` = 8 h, `9-9` = 12 h, `Night` = 3 h, `Sleeping` = 9 h).
  - Any swap dropping requester or partner from `>= 25 h` to `< 25 h` in any touched month receives a soft ranking penalty and explicit warning tag (never hard-blocked). Use `shift-hours` to inspect monthly totals and find verified top-up swaps.
- **Opt-In Cross-Roster Coworkers (`import-partner`, `coworkers`)**:
  - Strictly on demand. Match by same shift on the same date (or overlapping shift hours for `9-9`). `--avoid-coworker` excludes conflicting payback shifts; `--prefer-coworker` boosts matching payback shifts.

## 5. Mandatory Independent Counter-Check, Tiers & Session Memory

Every verified option MUST pass `verify_swap_option()` independently against the effective roster:
1. `no_past_dates`
2. `raw_slot_availability`
3. `hours_balanced_0h`
4. `night_sleeping_coupled`
5. `weekly_true_rest_day_ok` (`AL`/`ALA`/`PH` ≠ RD)
6. `consecutive_streak_ok` (`<= 6` or valid exception)
7. `sr_30day_protection_ok` (strict asymmetric same-month backward or +30-day forward window)

### Difficulty Tiers (`Level 0–3`) & Auto-Expansion
- **Level 0 (Easiest)**: 0 h `PH` or `Sat-PH Sunday` one-way giveaway.
- **Level 1 (Easy — 1 Colleague)**: 1-colleague equal-hour swaps (fair reciprocal payback strictly ahead of `1-9` favors; `Night ↔ Night` prioritized over non-Night combos; `10-6 ↔ 9-5`; `9-1 × 2 ↔ 9-5`; `9-9` merges; `acquire-9-1`).
- **Level 2 (Advanced — Multi-Step / 2–3+ Colleagues)**: Helper clears a busy shift (including `9-9` via `9-9` or `8 h + 4 h`), helper creates a spare `Day Off` inside the legal `SR` window, or 3-staff net-zero hour-bridge cycle.
- **Level 3 (Hard — Multi-Day Equal-Hour Combo)**: Multi-day differential balancing (`4 × 9-6 ↔ 4 × 9-5 + 4 h`, or `5 × 9-6:36pm (48 h) ↔ 5 × 9-5 (40 h) + 8 h`).

Default search targets **3–5 verified options**: stops at Level 0–1 when `>= 3` verified options exist (and prompts whether the user wants deeper Level 2–3 options), and auto-expands to Level 2 → Level 3 when `< 3` verified options exist. Use `lock`, `status`, and `reset` to manage explicit session overlays.
