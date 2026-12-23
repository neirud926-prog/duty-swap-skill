# Strict SR Window, Multi-Step Swap Tiers (Level 0–3), and Explicit Session Memory

Newly acquired `SR`-generating shifts (`Sat Night + Sun Sleeping` and `Sat-PH Sunday`) are now **hard-gated** on having a confirmed spare `Day Off` inside the asymmetric **SR booking window**: earlier in the **same calendar month** (`1st..origin-1`) or within **30 days forward** (`origin+1..origin+30`), never in a prior month. Swapping an `SR`-generating shift away releases its paired `SR` slot back to a regular `Off` day. When Level 0–1 yields fewer than 3 verified options, the solver automatically expands into **Level 2** (3-party hour bridges, helper shift-clears, and 30-day `SR` `Day Off` creation) and **Level 3** (multi-day equal-hour combos such as `9-6 × 4 ↔ 8h × 4 + 9-1`), prioritizing `Night ↔ Night` swaps ahead of non-`Night` equal-hour swaps. Multi-swap planning state is managed via explicit bilingual session commands (`reset`, `lock #N`, `status`, `more`, `update`) rather than implicit chat carryover, and responses use a zero-thought-leak, iPhone-friendly 4-column table layout.

## Considered Options

- **Keep soft `SR` reminder on newly acquired `Sat Night + Sun Sleeping` shifts**: rejected because real-roster testing showed both parties could end up with zero legal `Day Off` slots to book their `SR`, making the proposed swap unworkable in practice.
- **Restrict `SR` strictly to forward-only `+1..+30` days**: rejected because operational practice (and existing roster entries) explicitly permits taking an advance `SR` earlier in the **same calendar month** (e.g., early April for a mid-April weekend Night), while forbidding cross-month backward booking into the previous month.
- **Show all Level 0–3 options and full chain-of-thought on every turn**: rejected because mobile (iPhone) users found long analytical prose cluttered and hard to scan; showing 3–5 verified options in a compact 4-column table and prompting before expanding harder tiers (unless Level 0–1 has `< 3` options) keeps answers actionable.
- **Let the LLM implicitly remember prior swaps across turns in one chat**: rejected because unconfirmed swaps from earlier turns silently polluted later queries; an explicit **Pending Swap Overlay** controlled by `lock #N` and `reset` makes multi-swap planning deterministic.

## Consequences

- `check_consecutive_days` and `verify_swap_option` enforce the exact `[same-month-1st .. origin+30d]` `SR` window on both newly acquired and existing `SR` obligations, and ignore an existing `SR` lock when its originating weekend shift is swapped away.
- Options whose `+30d` `SR` window extends into an unpublished future roster month (or require deferring an hour gap to a future roster) are never marked `verified: true`; they appear only as a lowest-priority, explicitly labeled fallback when Level 0–3 cannot meet the target count.
- `duty_swap.py` supports `--level` / `--max-level`, Night-for-Night ranking priority, and persistent session overlay commands (`lock`, `reset`, `status`) that both CLI and Gemini Skills / Gem instructions invoke consistently.
