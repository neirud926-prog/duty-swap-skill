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
| `9-6` | 09:00–18:00 | 9 h | 0 h | Weekday only; must swap with 9 h weekday shift |
| `9-1` | 09:00–13:00 | 4 h | 0 h | Weekend half-day shift |
| `9-9` | 09:00–21:00 | 12 h | 0 h | Valid weekend merge of `9-1` + `1-9` on the same Sat or Sun |
| `Night` | 21:00–24:00 | 3 h | 0 h | Always coupled with next-day `Sleeping` |
| `Sleeping` | 00:00–09:00 | 9 h | 0 h | Post-`Night` shift; cannot combine with any other shift on same day |
| `Off` / `SR` | — | 0 h | 0 h | **True Rest Day** (non-PH `Off` or `SR`); satisfies weekly Rest Day |
| `AL` / `ALA` / `AH` / `SL` | — | 0 h | 0 h | Leave (red font = approved, black font = marked/assumed taken); **does NOT count as a weekly Rest Day** |

## 2. Default Unlisted Status & Strikethrough

- **Non-PH Weekday** (Mon–Fri): Regular Day (`9-5`, 8 h).
- **Saturday**: Rest Day (`Off`, because unlisted staff cover Sunday).
- **Sunday**: Rest Day (`Off`).
- **Public Holiday (`PH`)**: `PH Off` (0 h; holiday, NOT a weekly Rest Day).
- **`PMH` row**: Skip completely; does not affect shift availability.
- **Strikethrough (OOXML run inheritance)**: Superseded history. Rich-text runs without `<rPr>` inherit strikeout from the cell's `<xf>` font, while runs with `<rPr>` override it. Only active unstruck text (and the last active name in an overflow row beneath a struck cell) is active. Explicit full-day leave (`AL`, `ALA`, `AH`, `SR`) overrides any stale unstruck shift name.

## 3. Hard Swap Rules

1. **General Equal-Hour Swap Rule (Exact Working Hours Balance)**: Any swap combination across one or more dates is allowed as long as every involved staff member's total working hours after the swap equal their total working hours before the swap (net change `0 h`) and all availability, rest-day, `SR`, coupling, and streak invariants below hold. Concrete swap patterns listed below (such as `10-6 ↔ 9-5`, `9-1 × 2 ↔ 9-5`, `9-1 + 1-9 → 9-9`, or `Fri Night + Sat Sleeping ↔ Fri 9-5 + Sat 9-1`) are **illustrative examples**, not a closed list — any custom equal-hour proposal can be counter-checked via `duty_swap.py verify` (or `verify_custom_swap()`).
2. **No Past Dates**: Never propose swapping into a date earlier than today.
3. **Weekday vs Weekend Compatibility (with Illustrative Examples)**:
   - **Weekday `9-6` (9 h)**: Weekday only; must balance with 9 h weekday shifts (e.g., reciprocal weekday `9-6`).
   - **Weekday `10-6` (8 h)**: Example — can direct-swap on the same day with any available weekday `9-5` colleague (no payback required).
   - **Weekday `1-9` (8 h)**: Example — reciprocal future weekday `1-9` swap (fair), or same-day direct swap with weekday `9-5` (favor, 8 h = 8 h).
   - **Weekend Sat ↔ Sun (Non-PH, Non-Sat-PH-Sun)**: Interchangeable whenever working hours balance — examples include 1-for-1 (`9-5 ↔ 1-9`), 2-for-1 (`9-1 × 2 = 8 h` ↔ `9-5` or `1-9`), and same-day merges (`9-1` + `1-9` → `9-9`, 12 h).
   - **Public Holiday (`PH`) or Sat-PH Sunday (0 h)**: Can be given away one-way (Level 0) to any available colleague on `Off`; recipient earns `AH` (PH) or `SR` (Sat-PH Sunday). Cannot balance an 8 h or 4 h regular shift.
4. **Coupled `Night + Sleeping` Block** (never split):
   - **Example — Same-dates 12 h direct swap**: `Fri Night (3 h) + Sat Sleeping (9 h)` ↔ `Fri 9-5 (8 h) + Sat 9-1 (4 h)` (12 h = 12 h, no future payback).
   - **Example — Reciprocal Night Block**:
     - Normal 12 h (`3 + 9`): `Mon–Thu` ↔ `Mon–Thu`; `Fri–Sat` / `Sun–Mon` ↔ `Fri–Sat` / `Sun–Mon`; `Sat–Sun` ↔ `Sat–Sun`.
     - Cross-PH partial hours: `(3 h + 0 h)` ↔ `(3 h + 0 h)` only; `(0 h + 9 h)` ↔ `(0 h + 9 h)` only.
     - Double-PH / 0 h `(0 h + 0 h)`: Level 0 giveaway.
5. **Availability**: A staff member cannot work on any day they already hold a shift (except legal Sat/Sun `9-1 + 1-9 → 9-9` merge), `AL`, `ALA`, `AH`, `SR`, `S/L`, half-day `(am)`/`(pm)` leave, user-declared planned unavailable dates, or a `MEETING, S/L AND TRAINING` / FU note. `Sleeping` day cannot combine with any other shift; no shift combines with `Night`.
6. **Weekly True Rest Day Invariant (`AL`/`ALA`/`PH` ≠ Rest Day)**:
   - Every Mon–Sun calendar week touched by a swap must retain **at least 1 True Rest Day** (non-PH `Off` or `SR`).
   - Working Saturday (`9-1`/`9-5`/`1-9`) OR taking `AL`/`ALA` on Saturday leaves Sunday as the **only** weekly Rest Day — so Sunday of that same week CANNOT be worked.
   - Only a `Sat Night + Sun Sleeping` week or a `Sat-PH Sunday` working week may have 0 Rest Days in that week because both explicitly earn a compensated `SR`.
7. **SR Double-Rest & 30-Day Forward Relocation**:
   - A week containing an `SR` (compensated Rest Day from an earlier `Sat–Sun Night Block` or `Sat-PH Sunday`) requires **2 True Rest Days** (`SR` + that week's own regular Rest Day).
   - Neither the `SR` day nor its companion Rest Day may be worked unless the staff member has a spare `Day Off` (a week with ≥ 2 True Rest Days) within **+1 to +30 days forward** of the originating weekend shift to absorb the relocated `SR`.
8. **No Working >= 7 Consecutive Days**:
   - Standard cap: **<= 6 consecutive working days**.
   - **Exception 1 (`Sun–Sat` 7 days)**: Allowed when the 7-day span runs exactly Sunday through Saturday with True Rest Days on both the preceding Saturday and the following Sunday.
   - **Exception 2 (`Sat Night` + `Sun Sleeping`)**: Allowed up to 13 consecutive days when compensated by an `SR` within 30 days forward.

## 4. Mandatory Independent Counter-Check & Ranking

Every candidate option MUST pass `verify_swap_option()` independently against the raw roster before being shown to the user:
1. `no_past_dates`
2. `raw_slot_availability` (re-checks active shifts, strikethroughs, leaves, and user-blocked dates)
3. `hours_balanced_0h` (includes PH = 0 h and Sat-PH Sunday = 0 h)
4. `night_sleeping_coupled`
5. `weekly_true_rest_day_ok` (`AL`/`ALA`/`PH` ≠ RD)
6. `consecutive_streak_ok` (`<= 6` or valid exception)
7. `sr_30day_protection_ok`

Verified options sort strictly **Easiest → Hardest** (`Level 0` → `Level 1` → `Level 2`), then by weighted score within each tier (`+50` preferred colleague, `+20` same month, `+15` closer date, `+10` streak ≤ 5 d, `+8` non-adjacent to AL/Night/Sleeping, `+8` keeps 2-day weekend). Default search window: 35 days weekdays, 90 days (1–3 months) weekends/Night Blocks.
