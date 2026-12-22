# Exact Working Hours Balance, Weekly True Rest Day, Sat-PH Sunday, and SR Relocation

Swap validity is governed by exact Working Hours Balance across swapped dates (with both Public Holiday cells and Sundays immediately following a Saturday PH counting 0 h because they earn `AH`/`SR`), paired with an independent post-solve counter-checker (`verify_swap_option`) enforcing three rest invariants: (1) every Mon–Sun week must retain at least 1 true Rest Day (`Off` or `SR`, never `AL`/`ALA`/`AH`/`PH`/`SL`) except `Sat Night + Sun Sleeping` or `Sat-PH Sunday` weeks, (2) any week holding an `SR` requires 2 true Rest Days unless a spare `Day Off` exists within 30 days forward of the originating weekend shift, and (3) physical consecutive working days are capped at 6 except for a `Sun–Sat` 7-day block flanked by true Rest Days or a `Sat Night + Sun Sleeping` block up to 13 days.

## Considered Options

- **Treat `AL`/`ALA`/`PH` as equivalent to Rest Days**: rejected because taking `ALA` on Saturday still leaves Sunday as the staff member's only mandatory weekly Rest Day, and working a Sunday after a Saturday PH earns an `SR` (0 regular hours) rather than balancing an 8 h weekend shift.
- **Trust solver candidate generation without a second verification pass**: rejected because any subtle parser or edge-case mismatch could surface an illegal swap directly to non-developer users; an independent `verify_swap_option()` gate re-checks all 7 hard invariants against the raw schedule before returning any option.

## Consequences

- Every shift code carries an authoritative hour value (`9-5`/`10-6`/`1-9`: 8 h, `9-6`: 9 h, `9-1`: 4 h, `9-9`: 12 h, `Night`: 3 h, `Sleeping`: 9 h, `PH` / `Sat-PH Sunday` / Off: 0 h).
- User-declared planned leave ranges (`--unavailable`) are applied as `AL` before both solving and counter-checking so planned leave respects the `AL != Rest Day` rule.
- When `Sat Night + Sun Sleeping` triggers Exception 2 without an existing `SR`, the solver surfaces an explicit `SR` 30-day booking reminder on the recommendation.
