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
   - **Hard Gate**: If no spare `Day Off` exists in the legal window (including when the 30-day window extends into an unpublished future roster month), the swap is **rejected** — unless a Level 2 helper swap creates a spare `Day Off` inside the legal window. Unverified next-roster ideas appear only as a separate unverified fallback note.
   - **Existing `SR` Protection & Release**: A week containing an existing `SR` requires **2 True Rest Days** unless relocated within its legal window. If a staff member swaps **away** the `Sat Night + Sun Sleeping` or `Sat-PH Sunday` shift that generated an `SR`, that paired `SR` slot is **released** back to regular `Off` (available for swapping and no longer locking double rest).
8. **No Working >= 7 Consecutive Days**:
   - Standard cap: **<= 6 consecutive working days**.
   - **Exception 1 (`Sun–Sat` 7 days)**: Allowed when the 7-day span runs exactly Sunday through Saturday with True Rest Days on both the preceding Saturday and the following Sunday.
   - **Exception 2 (`Sat Night` + `Sun Sleeping`)**: Allowed up to 13 consecutive days when compensated by a confirmed `SR` within its legal same-month / +30-day window.

## 4. Mandatory Independent Counter-Check, Tiers & Session Memory

Every verified option MUST pass `verify_swap_option()` independently against the effective roster:
1. `no_past_dates`
2. `raw_slot_availability` (re-checks active shifts, strikethroughs, leaves, released `SR` slots, and user-blocked dates)
3. `hours_balanced_0h` (exact `0 h` net change per staff member across single forms or 3-party net-zero cycles; PH = 0 h, Sat-PH Sunday = 0 h)
4. `night_sleeping_coupled`
5. `weekly_true_rest_day_ok` (`AL`/`ALA`/`PH` ≠ RD)
6. `consecutive_streak_ok` (`<= 6` or valid exception)
7. `sr_30day_protection_ok` (strict asymmetric same-month backward or +30-day forward window)

### Difficulty Tiers (`Level 0–3`) & Auto-Expansion
- **Level 0 (Easiest)**: 0 h `PH` or `Sat-PH Sunday` one-way giveaway.
- **Level 1 (Easy — 1 Colleague)**: 1-colleague equal-hour swaps (reciprocal, same-day direct, `9-1 × 2 ↔ 9-5`, `9-9` merge, reciprocal Night + single-date bridge, low-priority non-Night equal-hour combo).
- **Level 2 (Advanced — Multi-Step / 2–3+ Colleagues)**: Helper clears a busy shift (including `9-9` via `9-9` or `8 h + 4 h`), helper creates a spare `Day Off` inside the legal `SR` window, or 3-staff net-zero hour-bridge cycle.
- **Level 3 (Hard — Multi-Day Equal-Hour Combo)**: Multi-day differential balancing (e.g., four weekday `9-6 ↔ 9-5` swaps = 4 h).

Default search targets **3–5 verified options**: stops at Level 0–1 when `>= 3` verified options exist (and prompts whether the user wants deeper Level 2–3 options), and auto-expands to Level 2 → Level 3 when `< 3` verified options exist. Default search window: 35 days weekdays, 90 days weekends/Night Blocks.

### Explicit Session Commands
Prior chat discussions are never assumed committed. Use `duty_swap.py lock` to explicitly overlay a verified swap onto subsequent searches, `duty_swap.py status` to inspect active roster + locked swaps, and `duty_swap.py reset` to clear locked swaps and session filters while keeping the imported `.xlsx` roster. Importing a newer `.xlsx` automatically clears stale locked swaps.
