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

## Step 3: Grill for Swap Objective, Planned Unavailable Dates & Preferences

Ask in one concise round (in the user's chosen language):

1. **Who are you?** (Full name or calendar short name / initials; save via `setup --staff "<name>"` if not set).
2. **Which date do you want to swap away?** (And whether the goal is to apply for Annual Leave — reminder: taking AL requires holding a weekday `9-5` shift).
3. **Are there any other dates/ranges you plan to take AL or cannot work?** (Optional — pass into `--unavailable "YYYY-MM-DD..YYYY-MM-DD,..."` so the solver blocks them as planned AL!).
4. **Who would you prefer to ask first, or avoid asking?** (Optional; "anyone" is fine).

Immediately run `python3 <skill_dir>/scripts/duty_swap.py inspect --staff "<name>" --date "<date>"` to verify their exact active shift, PH / Sat-PH Sunday status, and whether AL leave slots on that date are already taken.

- If the user is already on weekday `9-5` or `Off`, inform them immediately that no duty swap is needed and report the date's booked leave slots.

Completion criterion: exact active shift, planned unavailable dates, and user preferences are verified from `inspect`.

## Step 4: Solve & Counter-Check Verify Ranked Options (Easiest → Hardest)

Run:

```bash
python3 <skill_dir>/scripts/duty_swap.py find \
  --staff "<name>" --date "<YYYY-MM-DD>" \
  [--unavailable "YYYY-MM-DD..YYYY-MM-DD,..."] \
  [--prefer "<A,B>"] [--avoid "<C>"] [--window <days>] --top 8 --json
```

**Mandatory Counter-Check Gate**: Only present options where `verified: true` from `duty_swap.py`'s independent `verify_swap_option()` pass (`no_past_dates`, `raw_slot_availability`, `hours_balanced_0h`, `night_sleeping_coupled`, `weekly_true_rest_day_ok`, `consecutive_streak_ok`, `sr_30day_protection_ok`). If zero verified options appear on a tight weekend date, rerun once with `--window 150` before reporting back; never invent unverified fallback options.

Present verified options in the user's preferred language, grouped strictly **Easiest → Hardest**:

- **Level 0 (Easiest)**: 0 h PH or Sat-PH Sunday one-way giveaway (recipient earns AH or SR).
- **Level 1 (Easy — 1 Colleague)**: Same-day direct (`10-6 ↔ 9-5`, `12 h` Night+Sleeping ↔ `9-5 + 9-1`), reciprocal swap, weekend `9-1 × 2 ↔ 9-5`, or `9-1 + 1-9 → 9-9` merge.
- **Level 2 (Harder — 2 Steps / 2 Colleagues)**: Chain swap where a helper clears a busy colleague first.

For each option show: rank number, difficulty tier, colleague(s) involved, exact swapped dates/shifts, score rationale, a brief `Counter-check passed` confirmation, any AL leave-slot notice, and any `Sun–Sat` / `SR` relocation note.

Ask the user which option number(s) they want to pick, or whether they want to add unavailable dates / filter by another colleague.

Completion criterion: every displayed option carries `verified: true` from `duty_swap.py find --json`.

## Step 5: Output Shift Duty Swapping Form & Colleague Message

Once the user picks an option:

1. Output the verified **Shift duty swapping** table verbatim from `forms_markdown` (including `Working hours balance`, `☑ Working hour balance checked`, `☑ No working >=7 consecutive days`, and `☐ Updated by / Date`). For Level 2 swaps, output both linked forms clearly labeled Form 1 and Form 2.
2. Provide a short, polite, copy-ready WhatsApp message in the user's preferred language tailored to each colleague they need to ask, including the exact dates, shifts, and hour balance.

Completion criterion: user receives both the verified Swap Form(s) and ready-to-send colleague ask message(s).
