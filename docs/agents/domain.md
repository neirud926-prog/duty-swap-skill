# Domain Docs

How the engineering skills consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root.
- **`docs/adr/`**: read ADRs that touch the area you are about to work in (`0001-stdlib-core-and-dual-harness.md`, `0002-exact-hour-balance-and-consecutive-day-exceptions.md`).

## File structure

Single-context repo:

```
/
├── GLOSSARY.md
├── docs/
│   ├── adr/
│   └── agents/
├── skills/duty-swap/
└── tests/
```

## Use the glossary's vocabulary

Use canonical terms from `GLOSSARY.md` (`Roster Calendar`, `Staff Member`, `Shift Duty`, `Regular Day (9-5)`, `Public Holiday (PH)`, `Sat-PH Sunday`, `Rest Day`, `Substituted Rest Day (SR)`, `Night Block`, `Working Hours Balance`, `Swap Form`) in issue titles, code, and tests.
