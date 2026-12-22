# duty-swap-skill

Public **Gemini Gem Pack** and **Agent Skill** (`skills/duty-swap/`) that helps staff import their latest Leave & Relief Shift Calendar (`.xlsx`), find ranked legal duty swap options (**Easiest → Hardest**), and generate verified **Shift duty swapping** forms.

Built on a **single zero-dependency Python 3 standard-library engine** (`duty_swap.py`) — no `pip install`, automatic OOXML strikethrough filtering, automatic Public Holiday detection, exact working-hours balancing, and full consecutive-day validation.

---

## Option 1: For Non-Developer Colleagues (Gemini Chat / Gem — Recommended)

No terminal, no coding, no software installation required. Follow the 1-minute bilingual guide:

- **[1-Minute Gemini Gem Setup Guide / 非技術同事 1 分鐘設定教學](gemini-gem/SETUP_GUIDE_NON_DEV.md)**
- Paste [`gemini-gem/GEM_INSTRUCTIONS.md`](gemini-gem/GEM_INSTRUCTIONS.md) into a new Gemini Gem.
- Upload [`gemini-gem/duty_swap.py`](gemini-gem/duty_swap.py) and [`gemini-gem/SWAP_RULES.md`](gemini-gem/SWAP_RULES.md) as Gem Knowledge.
- Select **Gemini Pro / Thinking** (high-tier model) and drop in your latest `.xlsx` roster whenever you need a swap.

---

## Option 2: For Antigravity / Claude Code / Cursor / Codex Users

Install the public skill directly:

```bash
# Via skills CLI (Antigravity / Claude Code / Cursor / Codex)
npx skills add https://github.com/neirud926-prog/duty-swap-skill

# Or clone and symlink into your skill folder
git clone https://github.com/neirud926-prog/duty-swap-skill.git ~/duty-swap-skill
ln -s ~/duty-swap-skill/skills/duty-swap ~/.gemini/skills/duty-swap
```

On first invocation (`/duty-swap`), the skill runs `duty_swap.py setup` automatically, guides you to import your up-to-date `.xlsx` roster, asks your preferred language (**English / 書面中文 / 廣東話口語**), grills for your target date & colleague preferences, and outputs ranked options plus ready-to-write Swap Forms and WhatsApp drafts.

---

## Standalone CLI Usage

```bash
# 1. Auto-initialize local folder (~/.duty-swap/)
python3 skills/duty-swap/scripts/duty_swap.py setup --staff "Daniel" --lang yue

# 2. Import latest Excel calendar
python3 skills/duty-swap/scripts/duty_swap.py import /path/to/Leave_Relief_Shift_Calendar_2027.xlsx

# 3. Find ranked swap options (Easiest -> Hardest)
python3 skills/duty-swap/scripts/duty_swap.py find --staff "Daniel" --date 2027-01-08 --prefer "Alex,Chris"
```

---

## Key Rules Enforced

- **Exact Working Hours Balance**: `9-5` / `10-6` / `1-9` = **8 h**, `9-6` = **9 h** (weekday only), `9-1` = **4 h**, `9-9` (`9-1` + `1-9`) = **12 h**, `Night` = **3 h**, `Sleeping` = **9 h**, any **PH** shift = **0 h** (earns `AH`).
- **Smart Real-World Swaps**:
  - **Level 0 (Easiest)**: PH 0 h one-way giveaway.
  - **Level 1 (Easy — 1 Colleague)**: `10-6 ↔ 9-5` same-day direct (no payback), `Fri Night + Sat Sleeping (12 h) ↔ Fri 9-5 + Sat 9-1 (12 h)`, reciprocal weekday/weekend/Night swaps, Sat ↔ Sun `9-1 × 2 ↔ 9-5`, and Sat/Sun `9-1 + 1-9 → 9-9` merges.
  - **Level 2 (Harder — 2 Steps / 2 Colleagues)**: Helper clears a busy preferred colleague's shift first so they can swap with you.
- **No Working >= 7 Consecutive Days**: Enforces `<= 6` consecutive working days with the two exceptions (`Sun–Sat` 7-day flanked by Rest Days, and `Sat Night + Sun Sleeping` with next-week `SR` reminder).
- **Accurate Excel Parsing**: Strips rich-text & cell-level strikethroughs, reads overflow rows, honors explicit full-day leave precedence, skips `PMH`, detects PHs automatically from the vertical layout, and never proposes past dates.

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
