---
name: duty-swap
description: Help staff import an up-to-date Leave & Relief Shift Calendar (.xlsx), find ranked legal duty swap options (easiest to hardest), and generate a verified Shift Duty Swapping form. Use when a user wants to swap a shift, clear a shift duty to apply for Annual Leave, import/update their roster calendar, or fill out a Shift Duty Swapping form.
---

# Staff Duty Swap Assistant

Guide non-developer staff from importing their latest Leave & Relief Shift Calendar (`.xlsx`) to choosing a verified swap option and copying out a ready-to-submit **Shift duty swapping** form. Always compute and counter-check schedules with [`scripts/duty_swap.py`](scripts/duty_swap.py) — never eyeball cells, assume unlisted shifts, or calculate rest days by hand.

Consult [`references/swap-rules.md`](references/swap-rules.md) when explaining shift rules, working-hour balances, Sat-PH Sundays, Weekly True Rest Days (`AL`/`ALA` ≠ RD), or `SR` 30-day relocation rules.

## Step 1: Polite Greeting, Language Choice & Auto-Setup

On the first turn of a session:

1. Run `python3 <skill_dir>/scripts/duty_swap.py setup` and `python3 <skill_dir>/scripts/duty_swap.py status` silently (zero external packages required).
2. Greet the user in polite **English**, recommend using a capable Thinking / Pro model for multi-step swaps, and ask their preferred language: **English**, **Written Chinese (書面中文)**, or **Cantonese (廣東話口語)**.
3. Report current roster status from `status`:
   - If no roster is imported yet, ask the user to provide or attach the latest Leave & Relief Shift Calendar (`.xlsx`).
   - If a roster is already imported, display its filename, year, and import age (`age_days`), and ask whether to use it or import a newer copy.

Completion criterion: local data directory is initialized, language preference is confirmed, and an up-to-date `.xlsx` roster is verified ready.

## Step 2: Import or Refresh Roster Calendar

When the user supplies a new `.xlsx` file:

1. Run `python3 <skill_dir>/scripts/duty_swap.py import "<path_to_xlsx>"`.
2. Confirm the parsed year, staff count, and auto-detected Public Holiday count, and remind the user that OOXML strikethrough history (including cell-inherited strikes) is automatically ignored.

Completion criterion: `import` exits `0` with `status: "imported"`.

## Step 3: Grill for Swap Objective & Preferences Before Searching

Before running the first swap search, ask in one concise round (in the user's chosen language; skip anything already answered):

1. **Who are you?** (Full name or calendar short name / initials; save via `setup --staff "<name>"` if not set).
2. **Which date do you want to swap away?** (And whether the goal is to apply for Annual Leave — reminder: taking AL requires holding a weekday `9-5` shift).
3. **Are there any dates, date ranges, or whole months you want to avoid working in return?** (e.g., planned AL ranges → `--unavailable "YYYY-MM-DD..YYYY-MM-DD,..."`; busy months → `--avoid-months "2,3"` or `"Feb,Mar"`).
4. **Are there any shift types you prefer NOT to take in return?** (Optional — e.g., no `Night`, no `1-9`, no `9-6`, no `9-9` → `--avoid-shifts "Night,1-9"`).
5. **Who would you prefer to ask first, or avoid asking?** (Optional; "anyone" is fine → `--prefer` / `--avoid`).

Immediately run `python3 <skill_dir>/scripts/duty_swap.py inspect --staff "<name>" --date "<date>"` to verify their exact active shift, PH / Sat-PH Sunday status, and whether AL leave slots on that date are already taken.

- If the user is already on weekday `9-5` or `Off`, inform them immediately that no duty swap is needed and report the date's booked leave slots.

Completion criterion: exact active shift, unavailable dates/months, avoided shifts, and colleague preferences are verified before solving.

## Step 4: Solve & Counter-Check Verify Ranked Options (Easiest → Hardest)

Run:

```bash
python3 <skill_dir>/scripts/duty_swap.py find \
  --staff "<name>" --date "<YYYY-MM-DD>" \
  [--unavailable "YYYY-MM-DD..YYYY-MM-DD,..."] \
  [--avoid-months "2,3"] [--avoid-shifts "Night,1-9"] \
  [--prefer "<A,B>"] [--avoid "<C>"] [--window <days>] --top 8 --json
```

**Mandatory Counter-Check Gate**: Only present options where `verified: true` from `duty_swap.py`'s independent `verify_swap_option()` pass (`no_past_dates`, `raw_slot_availability`, `hours_balanced_0h`, `night_sleeping_coupled`, `weekly_true_rest_day_ok`, `consecutive_streak_ok`, `sr_30day_protection_ok`). If zero verified options appear on a tight weekend date, rerun once with `--window 150` before reporting back; never invent unverified fallback options.

**Custom Equal-Hour Swap Verifier**: Any equal-hour combination that satisfies availability, rest-day, `SR`, and streak rules is legal — the Level 1 patterns below are illustrative examples, not a closed list. If the user (or you) wants to test a specific custom multi-day swap with a colleague, run:

```bash
python3 <skill_dir>/scripts/duty_swap.py verify \
  --orig "<name>" --partner "<colleague>" \
  --leg "<YYYY-MM-DD>:<orig_after>:<partner_after>" \
  [--leg ...] [--unavailable "..."] --json
```

Present verified options in the user's preferred language, grouped strictly **Easiest → Hardest**:

- **Level 0 (Easiest)**: 0 h PH or Sat-PH Sunday one-way giveaway (recipient earns AH or SR).
- **Level 1 (Easy — 1 Colleague)**: Any legal equal-hour swap with one colleague (illustrative examples: same-day direct `10-6 ↔ 9-5`, `12 h` Night+Sleeping ↔ `9-5 + 9-1`, reciprocal swaps, weekend `9-1 × 2 ↔ 9-5`, or `9-1 + 1-9 → 9-9` merges).
- **Level 2 (Harder — 2 Steps / 2 Colleagues)**: Chain swap where a helper clears a busy colleague first.

For each option show: rank number, difficulty tier, colleague(s) involved, exact swapped dates/shifts, score rationale, a brief `Counter-check passed` confirmation, any AL leave-slot notice, and any `Sun–Sat` / `SR` relocation note.

Ask the user which option number(s) they want to pick, or whether they want to test a custom swap idea / adjust filters.

Completion criterion: every displayed option carries `verified: true` from `duty_swap.py find --json` or `duty_swap.py verify --json`.

## Step 5: Output Shift Duty Swapping Form & Colleague Message

Once the user picks an option:

1. Output the verified **Shift duty swapping** table verbatim from `forms_markdown` (including `Working hours balance`, `☑ Working hour balance checked`, `☑ No working >=7 consecutive days`, and `☐ Updated by / Date`). For Level 2 swaps, output both linked forms clearly labeled Form 1 and Form 2.
2. Provide a short, polite, copy-ready WhatsApp message in the user's preferred language tailored to each colleague they need to ask, including the exact dates, shifts, and hour balance.

Completion criterion: user receives both the verified Swap Form(s) and ready-to-send colleague ask message(s).
