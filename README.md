# duty-swap-skill

Public **Agent Skill** (`skills/duty-swap/`, installable directly in **Gemini Skills**, Antigravity, Claude Code, Cursor, and Codex) with an optional standalone **Gemini Gem Pack** fallback (`gemini-gem/`). Helps staff import their latest Leave & Relief Shift Calendar (`.xlsx`), find ranked legal duty swap options (**Easiest → Hardest**), and generate verified **Shift duty swapping** forms.

Built on a **single zero-dependency Python 3 standard-library engine** (`duty_swap.py`) — no `pip install`, automatic OOXML strikethrough filtering, automatic Public Holiday & Sat-PH Sunday detection, exact working-hours balancing, Weekly True Rest Day & `SR` 30-day checks, and a mandatory independent counter-checker.

---

## Option 1: Install Directly as a Skill (Gemini Skills / Antigravity / Claude Code / Cursor / Codex — Recommended)

If your Gemini account has **Gemini Skills** enabled, no separate Gemini Gem is needed — install the skill directly into your Gemini Skills library from `https://github.com/neirud926-prog/duty-swap-skill` and attach your `.xlsx` roster right in chat.

For CLI / coding-agent harnesses:

```bash
# Via skills CLI (Antigravity / Claude Code / Cursor / Codex)
npx skills add https://github.com/neirud926-prog/duty-swap-skill

# Or clone and symlink into your skill folder
git clone https://github.com/neirud926-prog/duty-swap-skill.git ~/duty-swap-skill
ln -s ~/duty-swap-skill/skills/duty-swap ~/.gemini/skills/duty-swap
```

On first invocation (`/duty-swap`), the skill initializes automatically, guides you to import your up-to-date `.xlsx` roster, asks your preferred language (**English / 書面中文 / 廣東話口語**), grills upfront for your target date, unavailable dates/months, shifts to avoid in return, and colleague preferences, then outputs counter-checked options plus ready-to-write Swap Forms and WhatsApp drafts.

---

## Option 2: Optional Fallback — Standalone Gemini Gem Pack (For Accounts Without Gemini Skills)

For non-developer colleagues whose Gemini interface does not yet include the Skills library, use the 1-minute Gem fallback:

- **[1-Minute Gemini Gem Setup Guide / 非技術同事 1 分鐘設定教學](gemini-gem/SETUP_GUIDE_NON_DEV.md)**
- Paste [`gemini-gem/GEM_INSTRUCTIONS.md`](gemini-gem/GEM_INSTRUCTIONS.md) into a new Gemini Gem.
- Upload [`gemini-gem/duty_swap.py`](gemini-gem/duty_swap.py) and [`gemini-gem/SWAP_RULES.md`](gemini-gem/SWAP_RULES.md) as Gem Knowledge.
- Select **Gemini Pro / Thinking** (high-tier model) and drop in your latest `.xlsx` roster whenever you need a swap.

---

## Standalone CLI Usage

```bash
# 1. Auto-initialize local folder (~/.duty-swap/)
python3 skills/duty-swap/scripts/duty_swap.py setup --staff "Daniel" --lang yue

# 2. Import latest Excel calendar
python3 skills/duty-swap/scripts/duty_swap.py import /path/to/Leave_Relief_Shift_Calendar_2027.xlsx

# 3. Find ranked swap options (Easiest -> Hardest) with preference filters
python3 skills/duty-swap/scripts/duty_swap.py find \
  --staff "Daniel" --date 2027-01-31 \
  --unavailable "2027-01-23..2027-01-31" \
  --avoid-months "2" --avoid-shifts "1-9,Night" \
  --prefer "Alex,Chris"

# 4. Verify any custom equal-hour swap combination and generate its Swap Form
python3 skills/duty-swap/scripts/duty_swap.py verify \
  --orig "Daniel" --partner "Alex" \
  --leg 2027-01-31:Off:9-5 --leg 2027-03-21:9-5:Off
```

---

## Key Rules Enforced

- **General Equal-Hour Swap Rule**: Any swap combination where every involved staff member keeps an exact `0 h` net working-hour change and satisfies availability, Weekly True Rest Day (`AL`/`ALA`/`PH` ≠ RD), `SR` 30-day forward protection, and consecutive-day limits is valid — verify any custom multi-day idea with `duty_swap.py verify`.
- **Exact Working Hours Balance**: `9-5` / `10-6` / `1-9` = **8 h**, `9-6` = **9 h** (weekday only), `9-1` = **4 h**, `9-9` (`9-1` + `1-9`) = **12 h**, `Night` = **3 h**, `Sleeping` = **9 h**, any **PH** or **Sat-PH Sunday** shift = **0 h** (earns `AH` or `SR`).
- **Difficulty Tiers (with illustrative examples — not a closed list)**:
  - **Level 0 (Easiest)**: 0 h `PH` or `Sat-PH Sunday` one-way giveaway.
  - **Level 1 (Easy — 1 Colleague)**: Any legal equal-hour swap with one colleague — for example, `10-6 ↔ 9-5` same-day direct (no payback), `Fri Night + Sat Sleeping (12 h) ↔ Fri 9-5 + Sat 9-1 (12 h)`, reciprocal weekday/weekend/Night swaps, Sat ↔ Sun `9-1 × 2 ↔ 9-5`, or Sat/Sun `9-1 + 1-9 → 9-9` merges.
  - **Level 2 (Harder — 2 Steps / 2 Colleagues)**: Helper clears a busy colleague's shift first so they can swap with you.
- **No Working >= 7 Consecutive Days**: Enforces `<= 6` consecutive working days with the two exceptions (`Sun–Sat` 7-day flanked by True Rest Days, and `Sat Night + Sun Sleeping` with `SR` within 30 days forward).
- **Accurate Excel Parsing**: Resolves rich-text & cell-inherited OOXML strikethroughs, overflow rows (including `PMH` and `9-1` rows), week-wide `QUEUING PRIORITY` waitlists, Saturday `(am)` non-morning preservation, unique single-edit name typos, explicit full-day leave precedence, and automatic PH detection.

---

## Repository Layout

```text
gemini-gem/
  GEM_INSTRUCTIONS.md          Copy-paste Gemini Gem system prompt
  SETUP_GUIDE_NON_DEV.md       1-minute bilingual setup guide for colleagues
  SWAP_RULES.md                Uploadable Gem Knowledge rules reference
  duty_swap.py                 Uploadable zero-dependency Python engine
skills/duty-swap/
  SKILL.md                     Agent Skill definition (Antigravity / Claude / Codex)
  scripts/duty_swap.py         Zero-dependency stdlib Python core
  references/swap-rules.md     Disclosed swap rules reference
tests/
  test_duty_swap.py            Standalone unittest suite
GLOSSARY.md                    Domain vocabulary
docs/adr/                      Architecture decision records
```

## Verification

```bash
python3 -m unittest discover -s tests -v
```
