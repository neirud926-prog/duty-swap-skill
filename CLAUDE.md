# duty-swap-skill

Public Agent Skill and Gemini Gem Pack for staff duty swapping (`neirud926-prog/duty-swap-skill`).

## Structure

- `skills/duty-swap/` — Antigravity / Claude Code / Codex Agent Skill (`SKILL.md`, zero-dependency `scripts/duty_swap.py`, `references/swap-rules.md`).
- `gemini-gem/` — First-class Gemini Chat / Gem Pack (`GEM_INSTRUCTIONS.md`, `SETUP_GUIDE_NON_DEV.md`, `SWAP_RULES.md`, plus synced `duty_swap.py`).
- `tests/` — Automated `unittest` suite covering OOXML parsing (strikethrough, overflow rows, dynamic aliases, auto-PH detection), swap rules, consecutive-day exceptions, and multi-step search.
- `GLOSSARY.md` and `docs/adr/` — Domain vocabulary and architecture decisions.

## Conventions

- Keep `skills/duty-swap/scripts/duty_swap.py` strictly Python 3 stdlib only (zero third-party dependencies) so Gemini Code Execution runs it directly without `pip install`.
- Follow `writing-for-agents` and `SKILL-MECHANICS.md` for all skill and Gem instruction files.
- Never commit personal staff calendars (`.xlsx`) or sensitive staff data into this public repository.
- Verify all changes with `python3 -m unittest discover -s tests -v`.

## Workflow Rules

Run `dev-workflow` across planning, root-cause debugging, UI edits, and post-dev cleanup (`no-comments` + real verification).

- **Language**: Traditional Chinese prose for dev reports; keep technical terms, paths, symbols, and domain terms in English. End-user skill UX starts in polite English and asks preferred language (Written Chinese / English / Cantonese).
- **Frontend UI**: N/A (Agent Skill, Gemini Gem instructions, and Python CLI).
- **Git Push**: Manual only unless explicitly requested.

## Agent skills

### Issue tracker

GitHub Issues on `neirud926-prog/duty-swap-skill` via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-label triage vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` + `docs/adr/`). See `docs/agents/domain.md`.
