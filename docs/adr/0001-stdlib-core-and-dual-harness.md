# Zero-Dependency Python Stdlib Core with Dual-Harness Packaging

We implemented the Excel parser, constraint validator, and swap solver as a single zero-dependency Python 3 script (`skills/duty-swap/scripts/duty_swap.py`) using only `zipfile` and `xml.etree.ElementTree`, and packaged it for both Gemini Chat Gems (`gemini-gem/`) and Agent Skill harnesses (`skills/duty-swap/`). Most colleagues are non-developers who use consumer Gemini web or mobile chat rather than Antigravity, and Gemini's built-in Python Code Execution sandbox runs stdlib scripts directly on uploaded `.xlsx` files without `pip install` or local shell setup.

## Considered Options

- **Require `openpyxl` and `ortools`**: rejected because non-developer users on consumer Gemini chat or fresh laptops hit install friction, and `openpyxl` strips or complicates rich-text strikethrough runs differently across versions.
- **Pure-prompt Gemini Gem without Python execution**: rejected because LLMs misread multi-column calendar grids, miss cell-level vs rich-text strikethrough formatting, and miscalculate consecutive-day streaks across month boundaries.
- **Antigravity-only skill**: rejected because the majority of staff interact via Gemini chat and cannot install local skill repositories.

## Consequences

- `duty_swap.py` stays self-contained in one file so non-developers only upload one script plus one rules file into a Gemini Gem.
- Any Excel parsing edge case must be handled directly on OOXML (`sharedStrings.xml`, `styles.xml`, `sheet*.xml`) and covered by automated unit tests against real calendar exports.
