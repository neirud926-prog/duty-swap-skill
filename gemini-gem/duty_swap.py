#!/usr/bin/env python3
"""Zero-dependency staff duty roster parser and swap solver.

Uses only the Python 3 standard library so the same single file runs identically
in local Agent Skill harnesses (Antigravity / Claude Code / Codex) and in
Gemini Chat Code Execution without pip install.
"""

from __future__ import annotations

import argparse
import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import shutil
import sys
from typing import NamedTuple
import xml.etree.ElementTree as ET
import zipfile


OOXML_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

PH_VERTICAL_SLEEPING_ROW_OFFSET = 3
SUMMARY_STAFF_COL = "AI"
SUMMARY_STAFF_ROWS = range(4, 40)

MAX_LEVEL2_WEEKDAY_PARTNERS = 4
MAX_LEVEL2_WEEKEND_PARTNERS = 3
MAX_2FOR1_PAIRS_PER_PARTNER = 2
TARGET_MIN_OPTIONS = 3
MAX_LEVEL2_NIGHT_OPTIONS = 8
MAX_LEVEL3_OPTIONS = 6

SCORE_BASE = 50.0
SCORE_PREFER_BONUS = 50.0
SCORE_SAME_MONTH_BONUS = 20.0
SCORE_RECENCY_MAX_BONUS = 15.0
SCORE_NO_PAYBACK_BONUS = 35.0
SCORE_STREAK_SAFE_BONUS = 10.0
SCORE_STREAK_SIX_BONUS = 2.0
SCORE_STREAK_EXCEPTION_PENALTY = 5.0
SCORE_NON_ADJACENT_BONUS = 8.0
SCORE_KEEP_WEEKEND_BONUS = 8.0
SCORE_DIRECT_NON_FAVOR_BONUS = 10.0
SCORE_FAVOR_PENALTY = 45.0
SCORE_EXCEPTION_NOTE_PENALTY = 3.0
SCORE_NIGHT_FOR_NIGHT_BONUS = 25.0
SCORE_NON_NIGHT_COMBO_PENALTY = 18.0
SHIFT_DUTY_BONUS_THRESHOLD = 25.0
SCORE_BONUS_DROP_PENALTY = 30.0
SCORE_COWORKER_PREFER_BONUS = 20.0
MAX_LEVEL3_9636_OPTIONS = 6

WEEKDAY_NIGHT_STARTS = {calendar.MONDAY, calendar.TUESDAY, calendar.WEDNESDAY, calendar.THURSDAY}
CROSS_WEEKEND_NIGHT_STARTS = {calendar.FRIDAY, calendar.SUNDAY}

MONTH_MAP = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

DAY_BLOCKS = [
    ("Sun", "A", ["A", "B", "C"]),
    ("Mon", "E", ["D", "E", "F", "G", "H"]),
    ("Tue", "J", ["I", "J", "K", "L", "M"]),
    ("Wed", "O", ["N", "O", "P", "Q", "R"]),
    ("Thu", "T", ["S", "T", "U", "V", "W"]),
    ("Fri", "Y", ["X", "Y", "Z", "AA", "AB"]),
    ("Sat", "AD", ["AC", "AD", "AE", "AF", "AG"]),
]

DATE_COL_BY_DOW = {dow: dcol for dow, dcol, _ in DAY_BLOCKS}

SHIFT_HOURS: dict[str, float] = {
    "9-5": 8.0,
    "10-6": 8.0,
    "1-9": 8.0,
    "9-6": 9.0,
    "9-6:36pm": 9.6,
    "9-1": 4.0,
    "9-9": 12.0,
    "Night": 3.0,
    "Sleeping": 9.0,
    "Off": 0.0,
    "AL": 0.0,
    "ALA": 0.0,
    "AH": 0.0,
    "SR": 0.0,
    "SL": 0.0,
    "BUSY": 0.0,
}

WORKING_SHIFTS = {"9-5", "10-6", "1-9", "9-6", "9-6:36pm", "9-1", "9-9", "Night", "Sleeping"}
LEAVE_OR_OFF = {"Off", "AL", "ALA", "AH", "SR", "SL", "BUSY"}
WEEKDAY_SPECIALS = {"9-6", "9-6:36pm", "1-9", "10-6"}
WEEKEND_SHIFTS = {"9-5", "1-9", "9-1"}

TRUE_REST_SHIFTS = {"Off", "SR"}
SR_RELOCATE_WINDOW_DAYS = 30
DEFAULT_DATA_DIR = Path.home() / ".duty-swap"


class RichRun(NamedTuple):
    text: str
    has_rpr: bool
    rpr_strike: bool


class SharedStringEntry(NamedTuple):
    plain: str
    runs: tuple[RichRun, ...]


class OoxmlTables(NamedTuple):
    shared_strings: list[SharedStringEntry]
    struck_xfs: set[int]
    sheets: dict[str, str]


class SheetGrid(NamedTuple):
    grid: dict[tuple[int, str], str]
    struck: dict[tuple[int, str], list[str]]


class StaffMention(NamedTuple):
    staff: str
    annotation: str


class SwapLeg(NamedTuple):
    dt: date
    orig_after: str
    partner_after: str


@dataclass
class DayAssignment:
    shift: str
    is_ph: bool = False
    is_sat_ph_sunday: bool = False
    half_leave: str = ""
    busy_note: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def is_working(self) -> bool:
        return self.shift in WORKING_SHIFTS

    @property
    def is_available_for_work(self) -> bool:
        if self.shift in {"AL", "ALA", "AH", "SR", "SL", "BUSY"}:
            return False
        if self.half_leave or self.busy_note:
            return False
        return True

    @property
    def hours(self) -> float:
        if self.is_ph or self.is_sat_ph_sunday:
            return 0.0
        return SHIFT_HOURS.get(self.shift, 0.0)


@dataclass
class RosterData:
    year: int
    source_file: str
    staff: list[str]
    aliases: dict[str, str]
    ph_dates: set[date]
    schedule: dict[date, dict[str, DayAssignment]]
    leave_slots: dict[date, list[str]]
    strike_audit: dict[date, list[str]]
    sat_ph_sundays: set[date] = field(default_factory=set)
    profile: str = "profile_a"
    auxiliary_staff: set[str] = field(default_factory=set)

    @property
    def swap_eligible_staff(self) -> list[str]:
        return [s for s in self.staff if s not in self.auxiliary_staff]

    def resolve_staff(self, name: str) -> str | None:
        key = re.sub(r"\s+", " ", name.strip()).lower()
        if not key:
            return None
        if key in self.aliases:
            return self.aliases[key]
        for s in self.staff:
            if s.lower() == key:
                return s
        collapsed = re.sub(r"([a-z])\1+", r"\1", key)
        collapsed_matches = [s for s in self.staff if re.sub(r"([a-z])\1+", r"\1", s.lower()) == collapsed]
        if len(collapsed_matches) == 1:
            return collapsed_matches[0]
        matches = [s for s in self.staff if key in s.lower().split()]
        if len(matches) == 1:
            return matches[0]
        return None


@dataclass
class SwapRow:
    dt: date
    orig_staff: str
    orig_before: str
    orig_after: str
    orig_hours: float
    partner_staff: str
    partner_before: str
    partner_after: str
    partner_hours: float


@dataclass
class SwapForm:
    orig_staff: str
    partner_staff: str
    rows: list[SwapRow]
    orig_total_before: float
    orig_total_after: float
    partner_total_before: float
    partner_total_after: float
    hours_balanced: bool


@dataclass
class SwapOption:
    level: int
    category: str
    score: float
    partners: list[str]
    forms: list[SwapForm]
    summary: str
    consecutive_ok: bool
    consecutive_notes: list[str] = field(default_factory=list)
    sr_reminders: list[str] = field(default_factory=list)
    shift_hour_warnings: list[str] = field(default_factory=list)
    coworker_notes: list[str] = field(default_factory=list)
    is_favor: bool = False
    verified: bool = False
    verification_checks: list[str] = field(default_factory=list)


def shift_hours(shift: str, is_ph: bool, is_sat_ph_sunday: bool = False) -> float:
    if is_ph or is_sat_ph_sunday:
        return 0.0
    return SHIFT_HOURS.get(shift, 0.0)


def shift_duty_hours(shift: str, dt: date, is_ph: bool) -> float:
    if shift not in WORKING_SHIFTS:
        return 0.0
    if dt.weekday() == calendar.SUNDAY or is_ph:
        return SHIFT_HOURS.get(shift, 0.0)
    if shift in {"1-9", "9-9"}:
        return 1.0
    if shift == "Night":
        return 3.0
    if shift == "Sleeping":
        return 8.0
    return 0.0


def _col_to_idx(col: str) -> int:
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx


def _split_ref(ref: str) -> tuple[str, int]:
    m = re.match(r"^([A-Z]+)(\d+)$", ref)
    if not m:
        raise ValueError(f"Invalid cell ref: {ref}")
    return m.group(1), int(m.group(2))


def _element_has_strike(parent: ET.Element | None) -> bool:
    if parent is None:
        return False
    st = parent.find("m:strike", OOXML_NS)
    if st is None:
        return False
    return st.attrib.get("val", "1").strip().lower() not in {"0", "false"}


def _extract_runs(container: ET.Element) -> SharedStringEntry:
    runs = container.findall("m:r", OOXML_NS)
    if runs:
        parsed_runs: list[RichRun] = []
        for r in runs:
            t_el = r.find("m:t", OOXML_NS)
            txt = (t_el.text or "") if t_el is not None else ""
            rpr = r.find("m:rPr", OOXML_NS)
            parsed_runs.append(RichRun(text=txt, has_rpr=rpr is not None, rpr_strike=_element_has_strike(rpr)))
        return SharedStringEntry(plain="", runs=tuple(parsed_runs))
    txt = "".join(t.text or "" for t in container.findall(".//m:t", OOXML_NS))
    return SharedStringEntry(plain=txt, runs=())


def _resolve_cell_runs(entry: SharedStringEntry, cell_is_struck: bool) -> tuple[str, list[str]]:
    # In OOXML, a rich-text <r> without <rPr> inherits strike formatting from the cell's <xf> font;
    # a run with <rPr> overrides the cell font (so absent <strike/> inside <rPr> means unstruck).
    if entry.runs:
        active_parts: list[str] = []
        struck_parts: list[str] = []
        for run in entry.runs:
            is_struck = run.rpr_strike if run.has_rpr else cell_is_struck
            if is_struck:
                if run.text.strip():
                    struck_parts.append(run.text.strip())
            else:
                active_parts.append(run.text)
        return "".join(active_parts), struck_parts
    if cell_is_struck:
        st = [entry.plain.strip()] if entry.plain.strip() else []
        return "", st
    return entry.plain, []


def _load_ooxml_tables(zf: zipfile.ZipFile) -> OoxmlTables:
    shared_strings: list[SharedStringEntry] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", OOXML_NS):
            shared_strings.append(_extract_runs(si))

    struck_xfs: set[int] = set()
    if "xl/styles.xml" in zf.namelist():
        styles = ET.fromstring(zf.read("xl/styles.xml"))
        fonts = styles.findall("m:fonts/m:font", OOXML_NS)
        xfs = styles.findall("m:cellXfs/m:xf", OOXML_NS)
        for idx, xf in enumerate(xfs):
            font_id = int(xf.attrib.get("fontId", 0))
            if 0 <= font_id < len(fonts) and _element_has_strike(fonts[font_id]):
                struck_xfs.add(idx)

    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rmap = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
    sheets: dict[str, str] = {}
    for sh in wb.findall(".//m:sheet", OOXML_NS):
        name = sh.attrib["name"]
        rid = sh.attrib.get(REL_ATTR, "")
        if rid in rmap:
            target = rmap[rid].lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            sheets[name] = target
    return OoxmlTables(shared_strings=shared_strings, struck_xfs=struck_xfs, sheets=sheets)


_STRUCTURAL_HEADERS = {
    "sleeping", "9-6", "9-6:36pm", "9-6:36", "9-5", "1-9", "night",
    "9-1", "10-6", "day off", "s/l", "queuing priority",
}


def _read_sheet_grid(
    zf: zipfile.ZipFile,
    target: str,
    shared_strings: list[SharedStringEntry],
    struck_xfs: set[int],
) -> SheetGrid:
    ws = ET.fromstring(zf.read(target))
    grid: dict[tuple[int, str], str] = {}
    struck: dict[tuple[int, str], list[str]] = {}
    for row in ws.findall(".//m:sheetData/m:row", OOXML_NS):
        for c in row.findall("m:c", OOXML_NS):
            col, rnum = _split_ref(c.attrib["r"])
            t = c.attrib.get("t")
            s = c.attrib.get("s")
            cell_is_struck = s is not None and int(s) in struck_xfs
            v = c.find("m:v", OOXML_NS)
            active = ""
            st_list: list[str] = []
            if v is not None and v.text is not None:
                if t == "s":
                    active, st_list = _resolve_cell_runs(shared_strings[int(v.text)], cell_is_struck)
                else:
                    active, st_list = _resolve_cell_runs(SharedStringEntry(plain=v.text, runs=()), cell_is_struck)
            else:
                is_el = c.find("m:is", OOXML_NS)
                if is_el is not None:
                    active, st_list = _resolve_cell_runs(_extract_runs(is_el), cell_is_struck)
            active_clean = re.sub(r"\s+", " ", active).strip()
            if active_clean:
                grid[(rnum, col)] = active_clean
            elif st_list:
                st_joined = re.sub(r"\s+", " ", " ".join(st_list)).strip()
                if st_joined.lower() in _STRUCTURAL_HEADERS:
                    grid[(rnum, col)] = st_joined
                    st_list = []
            if st_list:
                struck[(rnum, col)] = st_list
    return SheetGrid(grid=grid, struck=struck)


def _build_aliases(staff: list[str]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for s in staff:
        aliases[s.lower()] = s

    initial_buckets: dict[str, list[str]] = defaultdict(list)
    prefix_buckets: dict[str, list[str]] = defaultdict(list)
    for s in staff:
        parts = s.split()
        if len(parts) >= 2:
            initials = "".join(p[0].lower() for p in parts if p)
            if len(initials) >= 2:
                initial_buckets[initials].append(s)
        elif len(s) >= 5:
            prefix_buckets[s[:3].lower()].append(s)

    for key, owners in initial_buckets.items():
        if len(owners) == 1 and key not in aliases:
            aliases[key] = owners[0]
    for key, owners in prefix_buckets.items():
        if len(owners) == 1 and key not in aliases:
            aliases[key] = owners[0]
    return aliases


def _is_damerau_levenshtein_1(a: str, b: str) -> bool:
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        return (
            len(diffs) == 2
            and diffs[1] == diffs[0] + 1
            and a[diffs[0]] == b[diffs[1]]
            and a[diffs[1]] == b[diffs[0]]
        )
    shorter, longer = (a, b) if la < lb else (b, a)
    i = j = 0
    skipped = False
    while i < len(shorter) and j < len(longer):
        if shorter[i] == longer[j]:
            i += 1
            j += 1
        elif not skipped:
            skipped = True
            j += 1
        else:
            return False
    return True


def _extract_staff_mentions(text: str, staff: list[str], aliases: dict[str, str]) -> list[StaffMention]:
    if not text:
        return []
    cleaned = text.strip()
    if not cleaned:
        return []
    keys = sorted(aliases.keys(), key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in keys) + r")(?![A-Za-z])(?:\s*(\([^)]*(?:\)|$)))?",
        re.IGNORECASE,
    )
    results: list[StaffMention] = []
    matched_spans: list[tuple[int, int]] = []
    for m in pattern.finditer(cleaned):
        canon = aliases[m.group(1).lower()]
        annot = (m.group(2) or "").strip()
        if re.fullmatch(r"\(\s*\)", annot):
            annot = ""
        results.append(StaffMention(staff=canon, annotation=annot))
        matched_spans.append((m.start(), m.end()))

    collapsed_map: dict[str, list[str]] = defaultdict(list)
    single_word_staff: list[str] = []
    for s in staff:
        if " " not in s and len(s) >= 4:
            collapsed_map[re.sub(r"([a-z])\1+", r"\1", s.lower())].append(s)
        if " " not in s and len(s) >= 5:
            single_word_staff.append(s)
    unique_collapsed = {k: v[0] for k, v in collapsed_map.items() if len(v) == 1}
    for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]{4,})(?![A-Za-z])(?:\s*(\([^)]*(?:\)|$)))?", cleaned):
        if any(a <= m.start() < b or a < m.end() <= b for a, b in matched_spans):
            continue
        tok = m.group(1).lower()
        if tok in aliases:
            continue
        annot2 = (m.group(2) or "").strip()
        if re.fullmatch(r"\(\s*\)", annot2):
            annot2 = ""
        ckey = re.sub(r"([a-z])\1+", r"\1", tok)
        if ckey in unique_collapsed:
            results.append(StaffMention(staff=unique_collapsed[ckey], annotation=annot2))
            matched_spans.append((m.start(), m.end()))
            continue
        if len(tok) >= 5:
            dl_matches = [s for s in single_word_staff if s[0].lower() == tok[0] and _is_damerau_levenshtein_1(tok, s.lower())]
            if len(dl_matches) == 1:
                results.append(StaffMention(staff=dl_matches[0], annotation=annot2))
                matched_spans.append((m.start(), m.end()))
    return results


def _detect_week_rows(grid: dict[tuple[int, str], str], days_in_month: int) -> list[int]:
    date_cols = [dcol for _, dcol, _ in DAY_BLOCKS]
    week_rows: list[int] = []
    max_row = max((r for r, _ in grid), default=0)
    for r in range(4, max_row + 1):
        vals = [
            int(grid[(r, col)])
            for col in date_cols
            if grid.get((r, col), "").isdigit() and 1 <= int(grid[(r, col)]) <= days_in_month
        ]
        if not vals:
            continue
        if week_rows and r - week_rows[-1] < 14:
            continue
        has_header_below = any(
            grid.get((rr, col)) in {"Sleeping", "9-6", "9-6:36pm", "9-6:36", "9-5", "1-9", "Night", "9-1"}
            for rr in range(r + 1, min(r + 12, max_row + 1))
            for _, _, cols in DAY_BLOCKS
            for col in cols
        )
        if has_header_below:
            week_rows.append(r)
    return week_rows


def _resolve_week_dates(
    grid: dict[tuple[int, str], str],
    r_start: int,
    yr: int,
    mo: int,
    days_in_month: int,
) -> dict[str, date]:
    """Map dow_name -> calendar date for a week row, tolerating single-cell date typos."""
    dow_to_py = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    sun_offset = {"Sun": 0, "Mon": 1, "Tue": 2, "Wed": 3, "Thu": 4, "Fri": 5, "Sat": 6}
    votes: dict[date, int] = defaultdict(int)
    populated_dows: list[str] = []
    for dow_name, dcol, _ in DAY_BLOCKS:
        raw = grid.get((r_start, dcol), "")
        if not raw.isdigit():
            continue
        populated_dows.append(dow_name)
        day_num = int(raw)
        if 1 <= day_num <= days_in_month:
            dt = date(yr, mo, day_num)
            if dt.weekday() == dow_to_py[dow_name]:
                sun_dt = dt - timedelta(days=sun_offset[dow_name])
                votes[sun_dt] += 1
    if not votes:
        return {}
    best_sun = max(votes.items(), key=lambda kv: kv[1])[0]
    resolved: dict[str, date] = {}
    for dow_name in populated_dows:
        dt = best_sun + timedelta(days=sun_offset[dow_name])
        if dt.year == yr and dt.month == mo:
            resolved[dow_name] = dt
    return resolved


def _apply_shift(assign: DayAssignment, shift_code: str, note: str = "") -> None:
    if note:
        assign.notes.append(note)
    if assign.shift == "9-1" and shift_code == "1-9":
        assign.shift = "9-9"
        return
    if assign.shift == "1-9" and shift_code == "9-1":
        assign.shift = "9-9"
        return
    assign.shift = shift_code


_AUX_RESERVED_WORDS = {
    "sleeping", "night", "day", "off", "name", "sunday", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "al", "ala", "ah", "sr", "sl",
    "senior", "queuing", "priority", "meeting", "training", "whole", "half",
    "actual", "reserve", "total", "am", "pm",
}


def _discover_auxiliary_staff(
    month_grids: list[tuple[int, int, str, SheetGrid]],
    base_staff: list[str],
    base_aliases: dict[str, str],
) -> list[str]:
    counts: dict[str, int] = defaultdict(int)
    base_low = {s.lower() for s in base_staff}
    all_day_cols = {c for _, _, cols in DAY_BLOCKS for c in cols}
    for _, _, _, sg in month_grids:
        for (r, c), txt in sg.grid.items():
            if r < 5 or c not in all_day_cols:
                continue
            cleaned = re.sub(r"\([^)]*\)", " ", txt)
            for chunk in re.split(r"\s{2,}|[,;/]", cleaned):
                tok = chunk.strip()
                if not tok or not re.match(r"^[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?$", tok):
                    continue
                low = tok.lower()
                if low in base_low or low in base_aliases or any(w in _AUX_RESERVED_WORDS for w in low.split()):
                    continue
                if any(_is_damerau_levenshtein_1(low, b) for b in base_low):
                    continue
                counts[tok] += 1
    return sorted(name for name, cnt in counts.items() if cnt >= 3)


def parse_roster_xlsx(xlsx_path: str | Path) -> RosterData:
    path = Path(xlsx_path)
    if not path.exists():
        raise FileNotFoundError(f"Roster workbook not found: {path}")

    with zipfile.ZipFile(path) as zf:
        shared_strings, struck_xfs, sheets = _load_ooxml_tables(zf)

        base_staff: list[str] = []
        if "Balance" in sheets:
            bal_grid, _ = _read_sheet_grid(zf, sheets["Balance"], shared_strings, struck_xfs)
            for r in range(2, 100):
                name = bal_grid.get((r, "A"), "").strip()
                if name and not name.lower().startswith("total"):
                    base_staff.append(name)

        month_sheets: list[tuple[int, int, str]] = []
        for sname in sheets:
            m = re.match(r"^([A-Z][a-z]{2})(\d{2})$", sname)
            if m and m.group(1) in MONTH_MAP:
                month_sheets.append((2000 + int(m.group(2)), MONTH_MAP[m.group(1)], sname))
        if not month_sheets:
            raise ValueError("No monthly sheets (e.g. Jan27..Dec27) found in workbook.")
        month_sheets.sort()
        year = month_sheets[0][0]

        month_grids: list[tuple[int, int, str, SheetGrid]] = [
            (yr, mo, sname, _read_sheet_grid(zf, sheets[sname], shared_strings, struck_xfs))
            for yr, mo, sname in month_sheets
        ]

        if not base_staff:
            g0 = month_grids[0][3].grid
            for r in SUMMARY_STAFF_ROWS:
                n = g0.get((r, SUMMARY_STAFF_COL), "").strip()
                if n:
                    base_staff.append(n)
        base_staff = sorted(dict.fromkeys(base_staff))
        base_aliases = _build_aliases(base_staff)

        has_9636 = any(
            val in {"9-6:36pm", "9-6:36"}
            for _, _, _, sg in month_grids
            for val in sg.grid.values()
        )
        profile = "profile_b" if has_9636 else "profile_a"
        aux_list = _discover_auxiliary_staff(month_grids, base_staff, base_aliases) if profile == "profile_b" else []
        auxiliary_staff = set(aux_list)
        staff = sorted(dict.fromkeys(base_staff + aux_list))
        aliases = _build_aliases(staff)
        multi_staff = profile == "profile_b"

        ph_dates: set[date] = set()
        schedule: dict[date, dict[str, DayAssignment]] = {}
        leave_slots: dict[date, list[str]] = defaultdict(list)
        strike_audit: dict[date, list[str]] = defaultdict(list)

        for yr, mo, _, sheet_data in month_grids:
            grid, struck = sheet_data.grid, sheet_data.struck
            days_in_month = calendar.monthrange(yr, mo)[1]
            week_rows = _detect_week_rows(grid, days_in_month)
            max_row = max((r for r, _ in grid), default=0)

            for w_idx, r_start in enumerate(week_rows):
                r_end = week_rows[w_idx + 1] if w_idx + 1 < len(week_rows) else max_row + 1
                week_dates = _resolve_week_dates(grid, r_start, yr, mo, days_in_month)
                week_queue_row = next(
                    (
                        rr
                        for rr in range(r_start + 1, r_end)
                        for dn, _, bcols in DAY_BLOCKS
                        if dn not in {"Sun", "Sat"}
                        for bc in bcols
                        if grid.get((rr, bc), "") == "QUEUING PRIORITY"
                    ),
                    None,
                )
                week_senior_row = next(
                    (
                        rr
                        for rr in range(r_start + 1, r_end)
                        for dn, _, bcols in DAY_BLOCKS
                        if dn not in {"Sun", "Sat"}
                        for bc in bcols
                        if grid.get((rr, bc), "").upper().startswith("SENIOR")
                    ),
                    None,
                )
                week_meeting_row = next(
                    (
                        rr
                        for rr in range(r_start + 1, r_end)
                        for dn, _, bcols in DAY_BLOCKS
                        if dn not in {"Sun", "Sat"}
                        for bc in bcols
                        if "MEETING" in grid.get((rr, bc), "") and "TRAINING" in grid.get((rr, bc), "")
                    ),
                    None,
                )
                for dow_name, dcol, cols in DAY_BLOCKS:
                    if dow_name not in week_dates:
                        continue
                    dt = week_dates[dow_name]

                    for rr in range(r_start, r_end):
                        for cc in cols:
                            if (rr, cc) in struck:
                                strike_audit[dt].extend(struck[(rr, cc)])

                    is_sun = dow_name == "Sun"
                    is_sat = dow_name == "Sat"
                    is_weekday = not is_sun and not is_sat
                    is_ph = (not is_sun) and (grid.get((r_start + PH_VERTICAL_SLEEPING_ROW_OFFSET, dcol)) == "Sleeping")
                    if is_ph:
                        ph_dates.add(dt)

                    default_shift = "9-5" if (is_weekday and not is_ph) else "Off"
                    day_map = {s: DayAssignment(shift=default_shift, is_ph=is_ph) for s in staff}

                    if is_sun or is_ph:
                        _parse_vertical_day(
                            grid, r_start, r_end, dcol, cols, day_map, staff, aliases, is_ph, multi_staff=multi_staff
                        )
                    elif is_sat:
                        _parse_saturday(
                            grid,
                            r_start,
                            r_end,
                            dcol,
                            cols,
                            day_map,
                            leave_slots[dt],
                            staff,
                            aliases,
                            week_queue_row=week_queue_row,
                            week_senior_row=week_senior_row,
                            multi_staff=multi_staff,
                        )
                    else:
                        _parse_weekday(
                            grid,
                            r_start,
                            r_end,
                            dcol,
                            cols,
                            day_map,
                            leave_slots[dt],
                            staff,
                            aliases,
                            week_queue_row=week_queue_row,
                            week_senior_row=week_senior_row,
                            week_meeting_row=week_meeting_row,
                            multi_staff=multi_staff,
                        )

                    schedule[dt] = day_map

        sat_ph_sundays: set[date] = set()
        for dt, day_map in schedule.items():
            if dt.weekday() == calendar.SUNDAY and (dt - timedelta(days=1)) in ph_dates:
                sat_ph_sundays.add(dt)
                for assign in day_map.values():
                    assign.is_sat_ph_sunday = True

        return RosterData(
            year=year,
            source_file=str(path),
            staff=staff,
            aliases=aliases,
            ph_dates=ph_dates,
            schedule=schedule,
            leave_slots=dict(leave_slots),
            strike_audit=dict(strike_audit),
            sat_ph_sundays=sat_ph_sundays,
            profile=profile,
            auxiliary_staff=auxiliary_staff,
        )


def _pick_last_active(
    mentions: list[tuple[str, str]],
    full_day_leave_staff: set[str],
) -> tuple[str, str] | None:
    """In single-assignee slots, clerks append replacements below/right and sometimes forget to strike old names."""
    eligible = [(p, a) for p, a in mentions if p not in full_day_leave_staff]
    if eligible:
        return eligible[-1]
    if mentions:
        return mentions[-1]
    return None


def _parse_vertical_day(
    grid: dict[tuple[int, str], str],
    r_start: int,
    r_end: int,
    dcol: str,
    cols: list[str],
    day_map: dict[str, DayAssignment],
    staff: list[str],
    aliases: dict[str, str],
    is_ph: bool,
    multi_staff: bool = False,
) -> None:
    label_rows: list[tuple[int, str]] = []
    for r in range(r_start + 1, r_end):
        val = grid.get((r, dcol), "")
        if val in {"Sleeping", "9-1", "9-5", "1-9", "Night", "S/L"}:
            label_rows.append((r, val))

    for idx, (lr, label) in enumerate(label_rows):
        nxt_r = label_rows[idx + 1][0] if idx + 1 < len(label_rows) else r_end
        mentions: list[tuple[str, str]] = []
        for rr in range(lr + 1, nxt_r):
            for cc in cols:
                txt = grid.get((rr, cc), "")
                if not txt or txt in {"Sleeping", "9-1", "9-5", "1-9", "Night", "S/L", "PMH"}:
                    continue
                mentions.extend(_extract_staff_mentions(txt, staff, aliases))
        if label == "S/L":
            for person, annot in mentions:
                low_a = annot.lower()
                if "sr" in low_a or "ah" in low_a:
                    if annot:
                        day_map[person].notes.append(annot)
                else:
                    day_map[person].shift = "SL"
                    if annot:
                        day_map[person].notes.append(annot)
        elif multi_staff:
            for person, annot in mentions:
                _apply_shift(day_map[person], label, annot)
        else:
            picked = _pick_last_active(mentions, set())
            if picked:
                _apply_shift(day_map[picked[0]], label, picked[1])


def _extract_leave_row_entries(
    grid: dict[tuple[int, str], str],
    row: int,
    dcol: str,
    cols: list[str],
    staff: list[str],
    aliases: dict[str, str],
    scan_extra_cols: bool,
) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    dcol_idx = cols.index(dcol) if dcol in cols else 0
    consumed_next = False
    txt_main = grid.get((row, dcol), "")
    if txt_main and txt_main not in {"QUEUING PRIORITY", "Name"} and not txt_main.upper().startswith("SENIOR"):
        main_mentions = _extract_staff_mentions(txt_main, staff, aliases)
        if main_mentions and dcol_idx + 1 < len(cols):
            adj_txt = grid.get((row, cols[dcol_idx + 1]), "")
            if adj_txt and not _extract_staff_mentions(adj_txt, staff, aliases) and re.match(r"^\(?(?:SR|AH|ALA)\b", adj_txt, re.IGNORECASE):
                last_p, last_a = main_mentions[-1]
                adj_wrapped = adj_txt if adj_txt.startswith("(") else f"({adj_txt})"
                merged_a = f"{last_a} {adj_wrapped}".strip() if last_a else adj_wrapped
                main_mentions[-1] = StaffMention(staff=last_p, annotation=merged_a)
                consumed_next = True
        for person, annot in main_mentions:
            entries.append((person, annot))

    if scan_extra_cols:
        start_extra = dcol_idx + (2 if consumed_next else 1)
        for cc in cols[start_extra:]:
            txt = grid.get((row, cc), "")
            if not txt or txt in {"QUEUING PRIORITY", "Name"} or txt.upper().startswith("SENIOR"):
                continue
            for person, annot in _extract_staff_mentions(txt, staff, aliases):
                entries.append((person, annot))
    return entries


def _parse_leave_entry(
    person: str,
    annot: str,
    assign: DayAssignment,
    is_sat: bool,
    preserve_major_shift: bool = False,
) -> None:
    low = annot.lower()
    if "compen" in low:
        assign.busy_note = f"{person} {annot}".strip()
        assign.notes.append(annot)
        return
    if "(am)" in low:
        assign.half_leave = "AM"
        assign.notes.append(annot)
        if is_sat:
            if assign.shift == "9-9":
                assign.shift = "1-9"
            elif assign.shift not in {"Sleeping", "1-9", "Night"} and not (preserve_major_shift and assign.shift == "9-5"):
                assign.shift = "AL"
        return
    if "(pm)" in low:
        assign.half_leave = "PM"
        assign.notes.append(annot)
        return
    if "ala" in low:
        assign.shift = "ALA"
        assign.notes.append(annot)
        return
    if "ah" in low:
        assign.shift = "AH"
        assign.notes.append(annot)
        return
    if "sr" in low and "sr on" not in low:
        assign.shift = "SR"
        assign.notes.append(annot)
        return
    if preserve_major_shift and (
        assign.shift in {"Sleeping", "Night", "1-9", "9-6", "9-6:36pm", "10-6", "9-9"}
        or (is_sat and assign.shift == "9-5")
    ):
        assign.notes.append("AL-slot-marked")
        if annot:
            assign.notes.append(annot)
        return
    if assign.shift not in {"ALA", "AH", "SR", "SL"}:
        assign.shift = "AL"
    if annot:
        assign.notes.append(annot)


def _normalize_header_shift(lbl: str) -> str | None:
    if lbl in {"Sleeping", "9-6", "9-6:36pm", "1-9", "Night", "9-5"}:
        return lbl
    if lbl == "9-6:36":
        return "9-6:36pm"
    return None


def _parse_weekday(
    grid: dict[tuple[int, str], str],
    r_start: int,
    r_end: int,
    dcol: str,
    cols: list[str],
    day_map: dict[str, DayAssignment],
    day_leaves: list[str],
    staff: list[str],
    aliases: dict[str, str],
    week_queue_row: int | None = None,
    week_senior_row: int | None = None,
    week_meeting_row: int | None = None,
    multi_staff: bool = False,
) -> None:
    shift_hdr_row = None
    col_shift_map: dict[str, str] = {}
    for r in range(r_start + 1, r_end):
        if grid.get((r, dcol)) == "Sleeping":
            shift_hdr_row = r
            for cc in cols:
                norm = _normalize_header_shift(grid.get((r, cc), ""))
                if norm:
                    col_shift_map[cc] = norm
            break

    queue_row = week_queue_row
    senior_row = week_senior_row
    pmh_row = None
    ten_six_col = None
    ten_six_row = None
    row_91 = None
    row_dayoff = None
    row_sl = None
    meeting_row = week_meeting_row

    for r in range(r_start + 1, r_end):
        for cc in cols:
            v = grid.get((r, cc), "")
            if v == "QUEUING PRIORITY" and queue_row is None:
                queue_row = r
            elif v.upper().startswith("SENIOR") and senior_row is None:
                senior_row = r
            elif v == "PMH" and pmh_row is None:
                pmh_row = r
            elif v == "10-6" and ten_six_row is None:
                ten_six_row = r
                ten_six_col = cc
            elif v == "9-1" and row_91 is None:
                row_91 = r
            elif v == "Day Off" and row_dayoff is None:
                row_dayoff = r
            elif v == "S/L" and row_sl is None:
                row_sl = r
            elif "MEETING" in v and "TRAINING" in v and meeting_row is None:
                meeting_row = r

    leave_end = min(x for x in [senior_row, queue_row, shift_hdr_row, r_end] if x is not None)
    wkday_leaves: list[tuple[str, str]] = []
    full_day_leave_staff: set[str] = set()
    for r in range(r_start + 1, leave_end):
        for person, annot in _extract_leave_row_entries(grid, r, dcol, cols, staff, aliases, scan_extra_cols=multi_staff):
            day_leaves.append(f"{person}{annot}")
            wkday_leaves.append((person, annot))
            low = annot.lower()
            if "(am)" not in low and "(pm)" not in low and "compen" not in low:
                full_day_leave_staff.add(person)

    if not multi_staff and queue_row is not None and shift_hdr_row is not None and queue_row < shift_hdr_row:
        for r in range(queue_row + 1, shift_hdr_row):
            txt = grid.get((r, dcol), "")
            if not txt:
                continue
            for person, annot in _extract_staff_mentions(txt, staff, aliases):
                low = annot.lower()
                if "(am)" in low or "(pm)" in low:
                    day_leaves.append(f"{person}{annot}")
                    wkday_leaves.append((person, annot))

    if shift_hdr_row is not None:
        shift_end = min(
            x for x in [pmh_row, ten_six_row, row_91, row_dayoff, row_sl, meeting_row, r_end]
            if x is not None and x > shift_hdr_row
        )
        for cc, sh_code in col_shift_map.items():
            mentions: list[tuple[str, str]] = []
            for r in range(shift_hdr_row + 1, shift_end):
                txt = grid.get((r, cc), "")
                if txt:
                    mentions.extend(_extract_staff_mentions(txt, staff, aliases))
            if pmh_row is not None and cc != dcol and (ten_six_row != pmh_row or cc != ten_six_col):
                txt = grid.get((pmh_row, cc), "")
                if txt and txt not in {"PMH", "10-6"}:
                    mentions.extend(_extract_staff_mentions(txt, staff, aliases))
            if multi_staff:
                for person, annot in mentions:
                    _apply_shift(day_map[person], sh_code, annot)
            else:
                picked = _pick_last_active(mentions, full_day_leave_staff)
                if picked:
                    _apply_shift(day_map[picked[0]], sh_code, picked[1])

    if ten_six_row is not None and ten_six_col is not None:
        end_106 = meeting_row if (meeting_row is not None and meeting_row > ten_six_row) else r_end
        mentions_106: list[tuple[str, str]] = []
        for r in range(ten_six_row + 1, end_106):
            txt = grid.get((r, ten_six_col), "")
            if txt:
                mentions_106.extend(_extract_staff_mentions(txt, staff, aliases))
        picked_106 = _pick_last_active(mentions_106, full_day_leave_staff)
        if picked_106:
            _apply_shift(day_map[picked_106[0]], "10-6", picked_106[1])

    eff_meeting_row = meeting_row
    if eff_meeting_row is None and row_sl is not None:
        eff_meeting_row = row_sl
    if eff_meeting_row is None and pmh_row is not None:
        eff_meeting_row = pmh_row + 4
    if eff_meeting_row is not None:
        for r in range(eff_meeting_row + 1, r_end):
            for cc in cols:
                txt = grid.get((r, cc), "")
                if not txt or txt in {"S/L", "PMH"}:
                    continue
                low = txt.lower()
                for person, annot in _extract_staff_mentions(txt, staff, aliases):
                    if "sl" in low or "s/l" in low or "sick" in low:
                        day_map[person].shift = "SL"
                    day_map[person].busy_note = txt
                    day_map[person].notes.append(txt)

    for person, annot in wkday_leaves:
        _parse_leave_entry(person, annot, day_map[person], is_sat=False, preserve_major_shift=True)


def _parse_saturday(
    grid: dict[tuple[int, str], str],
    r_start: int,
    r_end: int,
    dcol: str,
    cols: list[str],
    day_map: dict[str, DayAssignment],
    day_leaves: list[str],
    staff: list[str],
    aliases: dict[str, str],
    week_queue_row: int | None = None,
    week_senior_row: int | None = None,
    multi_staff: bool = False,
) -> None:
    shift_hdr_row = None
    col_shift_map: dict[str, str] = {}
    row_91 = None
    row_dayoff = None
    row_sl = None

    for r in range(r_start + 1, r_end):
        v = grid.get((r, dcol), "")
        if v == "Sleeping" and shift_hdr_row is None:
            shift_hdr_row = r
            for cc in cols:
                lbl = grid.get((r, cc), "")
                if lbl in {"Sleeping", "9-5", "1-9", "Night"}:
                    col_shift_map[cc] = lbl
        elif v == "9-1" and row_91 is None:
            row_91 = r
        elif v == "Day Off" and row_dayoff is None:
            row_dayoff = r
        elif grid.get((r, cols[0]), "") == "S/L" or v == "S/L":
            row_sl = r

    if multi_staff:
        leave_end = min(
            x for x in [week_senior_row, week_queue_row, r_start + 3, shift_hdr_row, r_end]
            if x is not None
        )
    else:
        leave_end = shift_hdr_row if shift_hdr_row is not None else r_end
    sat_leave_entries: list[tuple[str, str]] = []
    sat_full_leave_staff: set[str] = set()
    for r in range(r_start + 1, leave_end):
        for person, annot in _extract_leave_row_entries(grid, r, dcol, cols, staff, aliases, scan_extra_cols=True):
            day_leaves.append(f"{person}{annot}")
            sat_leave_entries.append((person, annot))
            low = annot.lower()
            if "(am)" not in low and "(pm)" not in low and "compen" not in low:
                sat_full_leave_staff.add(person)

    if shift_hdr_row is not None:
        end_full = row_91 if row_91 is not None else (row_dayoff or r_end)
        for cc, sh_code in col_shift_map.items():
            mentions: list[tuple[str, str]] = []
            for r in range(shift_hdr_row + 1, end_full):
                txt = grid.get((r, cc), "")
                if txt:
                    mentions.extend(_extract_staff_mentions(txt, staff, aliases))
            if row_91 is not None and cc != dcol:
                txt = grid.get((row_91, cc), "")
                if txt:
                    mentions.extend(_extract_staff_mentions(txt, staff, aliases))
            if multi_staff:
                for person, annot in mentions:
                    _apply_shift(day_map[person], sh_code, annot)
            else:
                picked = _pick_last_active(mentions, sat_full_leave_staff)
                if picked:
                    _apply_shift(day_map[picked[0]], sh_code, picked[1])

    if row_91 is not None:
        end_91 = row_dayoff if row_dayoff is not None else (row_sl or r_end)
        for r in range(row_91 + 1, end_91):
            for cc in cols:
                txt = grid.get((r, cc), "")
                if not txt or txt == "9-1":
                    continue
                for person, annot in _extract_staff_mentions(txt, staff, aliases):
                    _apply_shift(day_map[person], "9-1", annot)

    if row_dayoff is not None:
        end_do = row_sl if row_sl is not None else r_end
        for r in range(row_dayoff + 1, end_do):
            for cc in cols:
                txt = grid.get((r, cc), "")
                if not txt or txt == "Day Off":
                    continue
                for person, annot in _extract_staff_mentions(txt, staff, aliases):
                    low_a = annot.lower()
                    if "sr" in low_a and "sr on" not in low_a:
                        day_map[person].shift = "SR"
                        day_map[person].notes.append(annot)
                    elif day_map[person].shift == "Off":
                        if annot:
                            day_map[person].notes.append(annot)

    if row_sl is not None:
        for cc in cols[1:]:
            txt = grid.get((row_sl, cc), "")
            if not txt or txt == "S/L":
                continue
            for person, annot in _extract_staff_mentions(txt, staff, aliases):
                day_map[person].shift = "SL"
                if annot:
                    day_map[person].notes.append(annot)

    for person, annot in sat_leave_entries:
        _parse_leave_entry(person, annot, day_map[person], is_sat=True, preserve_major_shift=True)


def _is_true_rest_day(roster: RosterData, staff_name: str, d: date, shift: str) -> bool:
    if shift not in TRUE_REST_SHIFTS:
        return False
    if d in roster.ph_dates and shift == "Off":
        return False
    return True


def _published_roster_cutoff(roster: RosterData) -> date | None:
    if len(roster.staff) < 8:
        return None
    latest: date | None = None
    for d, day_map in roster.schedule.items():
        if d.weekday() < 5:
            continue
        if any(a.shift in WORKING_SHIFTS for a in day_map.values()):
            if latest is None or d > latest:
                latest = d
    if latest is None:
        return None
    wk_mon = latest - timedelta(days=latest.weekday())
    return wk_mon + timedelta(days=6)


def _sr_window_bounds(origin_date: date) -> tuple[date, date]:
    return date(origin_date.year, origin_date.month, 1), origin_date + timedelta(days=SR_RELOCATE_WINDOW_DAYS)


def _find_sr_origin_date(
    roster: RosterData,
    staff_name: str,
    sr_date: date,
    get_shift,
) -> date:
    rec = roster.schedule.get(sr_date, {}).get(staff_name)
    if rec:
        for note in rec.notes:
            m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", note)
            if m:
                day_n, mon_n = int(m.group(1)), int(m.group(2))
                yr_raw = m.group(3)
                yr_n = roster.year if not yr_raw else (2000 + int(yr_raw) if len(yr_raw) == 2 else int(yr_raw))
                try:
                    cand = date(yr_n, mon_n, day_n)
                    if (cand <= sr_date and (sr_date - cand).days <= SR_RELOCATE_WINDOW_DAYS + 7) or (
                        cand > sr_date and cand.year == sr_date.year and cand.month == sr_date.month
                    ):
                        if cand.weekday() == calendar.SUNDAY and get_shift(cand) == "Sleeping" and get_shift(cand - timedelta(days=1)) == "Night":
                            return cand - timedelta(days=1)
                        return cand
                except ValueError:
                    pass
    for back in range(1, SR_RELOCATE_WINDOW_DAYS + 1):
        d = sr_date - timedelta(days=back)
        if d.weekday() == calendar.SATURDAY and get_shift(d) == "Night" and get_shift(d + timedelta(days=1)) == "Sleeping":
            return d
        if d in roster.sat_ph_sundays and get_shift(d) in WORKING_SHIFTS:
            return d
    month_end_day = calendar.monthrange(sr_date.year, sr_date.month)[1]
    cur = sr_date + timedelta(days=1)
    month_end = date(sr_date.year, sr_date.month, month_end_day)
    while cur <= month_end:
        if cur.weekday() == calendar.SATURDAY and get_shift(cur) == "Night" and get_shift(cur + timedelta(days=1)) == "Sleeping":
            return cur
        if cur in roster.sat_ph_sundays and get_shift(cur) in WORKING_SHIFTS:
            return cur
        cur += timedelta(days=1)
    return sr_date - timedelta(days=7)


def _released_sr_dates(
    roster: RosterData,
    staff_name: str,
    overrides: dict[date, str],
) -> set[date]:
    if not overrides:
        return set()

    def get_before(d: date) -> str:
        rec = roster.schedule.get(d, {}).get(staff_name)
        return rec.shift if rec else "Off"

    def get_after(d: date) -> str:
        if d in overrides:
            return overrides[d]
        return get_before(d)

    swapped_away_origins: set[date] = set()
    touched_dates = set(overrides.keys())
    for d in list(touched_dates):
        touched_dates.add(d - timedelta(days=1))
        touched_dates.add(d + timedelta(days=1))
    for d in touched_dates:
        if d.weekday() == calendar.SATURDAY:
            was_sat_night = get_before(d) == "Night" and get_before(d + timedelta(days=1)) == "Sleeping"
            now_sat_night = get_after(d) == "Night" and get_after(d + timedelta(days=1)) == "Sleeping"
            if was_sat_night and not now_sat_night:
                swapped_away_origins.add(d)
                swapped_away_origins.add(d + timedelta(days=1))
        if d in roster.sat_ph_sundays:
            if get_before(d) in WORKING_SHIFTS and get_after(d) not in WORKING_SHIFTS:
                swapped_away_origins.add(d)

    if not swapped_away_origins:
        return set()

    released: set[date] = set()
    for origin in swapped_away_origins:
        win_start, win_end = _sr_window_bounds(origin)
        cur = win_start
        while cur <= win_end:
            if get_before(cur) == "SR":
                sr_orig = _find_sr_origin_date(roster, staff_name, cur, get_before)
                if sr_orig in swapped_away_origins or abs((sr_orig - origin).days) <= 1:
                    released.add(cur)
            cur += timedelta(days=1)
    return released


def _find_available_sr_day_off(
    roster: RosterData,
    staff_name: str,
    origin_date: date,
    excluded_week_mons: set[date],
    get_shift,
    get_before_shift,
    released_sr_days: set[date],
) -> tuple[date | None, bool]:
    win_start, win_end = _sr_window_bounds(origin_date)
    origin_wk_mon = origin_date - timedelta(days=origin_date.weekday())
    cutoff = _published_roster_cutoff(roster)
    hit_unpublished = False

    candidate_weeks: list[date] = []
    seen_weeks: set[date] = set()
    cur = win_start
    while cur <= win_end:
        wk_mon = cur - timedelta(days=cur.weekday())
        if wk_mon != origin_wk_mon and wk_mon not in excluded_week_mons and wk_mon not in seen_weeks:
            seen_weeks.add(wk_mon)
            candidate_weeks.append(wk_mon)
        cur += timedelta(days=1)

    candidate_weeks.sort(key=lambda wm: (0 if wm > origin_wk_mon else 1, abs((wm - origin_wk_mon).days)))

    for wk_mon in candidate_weeks:
        wk_days = [wk_mon + timedelta(days=i) for i in range(7)]
        sat_d = wk_mon + timedelta(days=5)
        sun_d = wk_mon + timedelta(days=6)
        if sat_d not in roster.schedule or sun_d not in roster.schedule:
            if wk_mon > origin_wk_mon:
                hit_unpublished = True
            continue
        if cutoff is not None and sun_d > cutoff:
            hit_unpublished = True
            continue

        other_active_srs = 0
        for d in wk_days:
            if d in released_sr_days:
                continue
            if get_shift(d) == "SR" or get_before_shift(d) == "SR":
                if get_shift(d) == "SR":
                    sr_orig = _find_sr_origin_date(roster, staff_name, d, get_before_shift)
                    if abs((sr_orig - origin_date).days) > 1:
                        other_active_srs += 1

        true_rests = [d for d in wk_days if d in roster.schedule and _is_true_rest_day(roster, staff_name, d, get_shift(d))]
        if len(true_rests) >= 2 + other_active_srs:
            for d in true_rests:
                if win_start <= d <= win_end and (get_shift(d) == "Off" or d in released_sr_days or get_shift(d) == "SR"):
                    return d, hit_unpublished

    return None, hit_unpublished


def _has_spare_day_off_within_30d(
    roster: RosterData,
    staff_name: str,
    origin_date: date,
    excluded_week_mon: date,
    get_shift,
) -> date | None:
    def get_before(d: date) -> str:
        rec = roster.schedule.get(d, {}).get(staff_name)
        return rec.shift if rec else "Off"

    spare, _ = _find_available_sr_day_off(
        roster, staff_name, origin_date, {excluded_week_mon}, get_shift, get_before, set()
    )
    return spare


def check_consecutive_days(
    roster: RosterData,
    staff_name: str,
    overrides: dict[date, str],
    focus_dates: list[date],
) -> tuple[bool, list[str], list[str]]:
    """Validate consecutive working days (<7 with exceptions), Weekly True Rest Day (AL/ALA/PH != RD),
    and strict same-month backward / +30d forward SR booking & release rules.

    Returns (is_ok, notes, sr_reminders).
    """
    if not focus_dates:
        return True, [], []

    min_d = min(focus_dates) - timedelta(days=14)
    max_d = max(focus_dates) + timedelta(days=14)

    all_days: list[date] = []
    cur = min_d
    while cur <= max_d:
        all_days.append(cur)
        cur += timedelta(days=1)

    def get_before_shift(d: date) -> str:
        day_rec = roster.schedule.get(d)
        if day_rec and staff_name in day_rec:
            return day_rec[staff_name].shift
        return "Off"

    released_sr = _released_sr_dates(roster, staff_name, overrides)

    def get_shift(d: date) -> str:
        if d in overrides:
            return overrides[d]
        sh = get_before_shift(d)
        if sh == "SR" and d in released_sr:
            return "Off"
        return sh

    notes: list[str] = []
    sr_reminders: list[str] = []

    touched_week_mons = sorted({fd - timedelta(days=fd.weekday()) for fd in focus_dates})
    for wk_mon in touched_week_mons:
        wk_days = [wk_mon + timedelta(days=i) for i in range(7)]
        if not all(d in roster.schedule for d in wk_days):
            continue
        rest_before = sum(1 for d in wk_days if _is_true_rest_day(roster, staff_name, d, get_before_shift(d)))
        rest_after = sum(1 for d in wk_days if _is_true_rest_day(roster, staff_name, d, get_shift(d)))
        if rest_after >= rest_before:
            continue

        sat_d = wk_mon + timedelta(days=5)
        sun_d = wk_mon + timedelta(days=6)
        is_sat_sun_night_week = get_shift(sat_d) == "Night" and get_shift(sun_d) == "Sleeping"
        is_sat_ph_sun_work = sun_d in roster.sat_ph_sundays and get_shift(sun_d) in WORKING_SHIFTS

        if rest_after < 1 and not is_sat_sun_night_week and not is_sat_ph_sun_work:
            return (
                False,
                [
                    f"{staff_name}: week {wk_mon.isoformat()}..{sun_d.isoformat()} has 0 true Rest Days "
                    "(AL/ALA/PH do not count as a weekly Rest Day)"
                ],
                [],
            )

        active_sr_days = [
            d for d in wk_days
            if d not in released_sr and (get_before_shift(d) == "SR" or get_shift(d) == "SR")
        ]
        if active_sr_days and rest_after < 2:
            origin = _find_sr_origin_date(roster, staff_name, active_sr_days[0], get_before_shift)
            win_start, win_end = _sr_window_bounds(origin)
            spare, hit_unpub = _find_available_sr_day_off(
                roster, staff_name, origin, {wk_mon}, get_shift, get_before_shift, released_sr
            )
            if spare is None:
                unpub_tag = " (window enters unpublished future roster)" if hit_unpub else ""
                return (
                    False,
                    [
                        f"{staff_name}: week {wk_mon.isoformat()}..{sun_d.isoformat()} holds SR ({active_sr_days[0].isoformat()}) "
                        f"and requires 2 Rest Days; no spare Day Off exists in {win_start.isoformat()}..{win_end.isoformat()}{unpub_tag}"
                    ],
                    [],
                )
            notes.append(
                f"{staff_name}: SR ({active_sr_days[0].isoformat()}) can relocate to spare Day Off on {spare.isoformat()} (within {win_start.isoformat()}..{win_end.isoformat()})"
            )

    new_sr_origins: list[date] = []
    seen_origins: set[date] = set()
    for wk_mon in touched_week_mons:
        sat_d = wk_mon + timedelta(days=5)
        sun_d = wk_mon + timedelta(days=6)
        was_sat_night = get_before_shift(sat_d) == "Night" and get_before_shift(sun_d) == "Sleeping"
        now_sat_night = get_shift(sat_d) == "Night" and get_shift(sun_d) == "Sleeping"
        if now_sat_night and not was_sat_night and sat_d not in seen_origins:
            seen_origins.add(sat_d)
            new_sr_origins.append(sat_d)
        if sun_d in roster.sat_ph_sundays:
            was_work = get_before_shift(sun_d) in WORKING_SHIFTS
            now_work = get_shift(sun_d) in WORKING_SHIFTS
            if now_work and not was_work and sun_d not in seen_origins:
                seen_origins.add(sun_d)
                new_sr_origins.append(sun_d)

    sr_booked_by_origin: dict[date, date] = {}
    used_sr_weeks: set[date] = set()
    for origin in new_sr_origins:
        win_start, win_end = _sr_window_bounds(origin)
        spare, hit_unpub = _find_available_sr_day_off(
            roster, staff_name, origin, used_sr_weeks, get_shift, get_before_shift, released_sr
        )
        if spare is None:
            unpub_tag = " (window enters unpublished future roster)" if hit_unpub else ""
            return (
                False,
                [
                    f"{staff_name}: newly acquired SR shift on {origin.isoformat()} requires a confirmed spare Day Off "
                    f"within {win_start.isoformat()}..{win_end.isoformat()} (same month backward or +30d forward){unpub_tag}"
                ],
                [],
            )
        sr_booked_by_origin[origin] = spare
        used_sr_weeks.add(spare - timedelta(days=spare.weekday()))

    streak: list[date] = []
    streaks: list[list[date]] = []
    for d in all_days:
        sh = get_shift(d)
        if sh in WORKING_SHIFTS:
            streak.append(d)
        else:
            if streak:
                streaks.append(streak)
                streak = []
    if streak:
        streaks.append(streak)

    for st in streaks:
        if not any(fd in st for fd in focus_dates):
            continue
        length = len(st)
        if length <= 6:
            continue

        if length == 7 and st[0].weekday() == calendar.SUNDAY and st[-1].weekday() == calendar.SATURDAY:
            day_before = st[0] - timedelta(days=1)
            day_after = st[-1] + timedelta(days=1)
            before_rest = _is_true_rest_day(roster, staff_name, day_before, get_shift(day_before))
            after_rest = _is_true_rest_day(roster, staff_name, day_after, get_shift(day_after))
            if before_rest and after_rest:
                notes.append(
                    f"{staff_name}: 7-day Sun–Sat exception ({st[0].isoformat()}..{st[-1].isoformat()}, flanked by true Rest Days)"
                )
                continue

        has_sat_sun_night = False
        sat_night_date = None
        for d in st:
            if d.weekday() == calendar.SATURDAY and get_shift(d) == "Night" and get_shift(d + timedelta(days=1)) == "Sleeping":
                has_sat_sun_night = True
                sat_night_date = d
                break

        if has_sat_sun_night and length <= 13 and sat_night_date is not None:
            notes.append(
                f"{staff_name}: Sat–Sun Night Block exception ({length}d streak around {sat_night_date.isoformat()})"
            )
            booked_day = sr_booked_by_origin.get(sat_night_date)
            if booked_day is not None:
                next_mon = sat_night_date + timedelta(days=2)
                if booked_day < next_mon or booked_day >= next_mon + timedelta(days=7):
                    sr_reminders.append(
                        f"{staff_name}: SR for {sat_night_date.isoformat()} Sat Night confirmed on Day Off {booked_day.isoformat()}"
                    )
            continue

        return False, [f"{staff_name}: {length} consecutive working days ({st[0].isoformat()}..{st[-1].isoformat()}) violates <7-day rule"], []

    for origin, booked_day in sr_booked_by_origin.items():
        if origin in roster.sat_ph_sundays:
            sr_reminders.append(
                f"{staff_name}: SR for {origin.isoformat()} Sat-PH Sunday confirmed on Day Off {booked_day.isoformat()}"
            )

    return True, notes, sr_reminders


def _max_streak_touching(roster: RosterData, staff_name: str, overrides: dict[date, str], focus_dates: list[date]) -> int:
    if not focus_dates:
        return 0
    min_d = min(focus_dates) - timedelta(days=14)
    max_d = max(focus_dates) + timedelta(days=14)
    cur = min_d
    best = 0
    streak: list[date] = []
    while cur <= max_d:
        sh = overrides.get(cur)
        if sh is None:
            day_rec = roster.schedule.get(cur)
            sh = day_rec[staff_name].shift if (day_rec and staff_name in day_rec) else "Off"
        if sh in WORKING_SHIFTS:
            streak.append(cur)
        else:
            if streak and any(fd in streak for fd in focus_dates):
                best = max(best, len(streak))
            streak = []
        cur += timedelta(days=1)
    if streak and any(fd in streak for fd in focus_dates):
        best = max(best, len(streak))
    return best


def _is_adjacent_to_sensitive(roster: RosterData, staff_name: str, d: date) -> bool:
    for delta in (-1, 1):
        nd = d + timedelta(days=delta)
        rec = roster.schedule.get(nd, {}).get(staff_name)
        if rec and rec.shift in {"AL", "ALA", "AH", "SR", "Night", "Sleeping"}:
            return True
    return False


def _breaks_2day_weekend(roster: RosterData, staff_name: str, overrides: dict[date, str]) -> bool:
    for d, new_sh in overrides.items():
        if new_sh not in WORKING_SHIFTS:
            continue
        if d.weekday() == calendar.SATURDAY:
            sun = d + timedelta(days=1)
            old_sat = roster.schedule.get(d, {}).get(staff_name, DayAssignment("Off")).shift
            sun_sh = overrides.get(sun, roster.schedule.get(sun, {}).get(staff_name, DayAssignment("Off")).shift)
            if old_sat not in WORKING_SHIFTS and sun_sh not in WORKING_SHIFTS:
                return True
        elif d.weekday() == calendar.SUNDAY:
            sat = d - timedelta(days=1)
            old_sun = roster.schedule.get(d, {}).get(staff_name, DayAssignment("Off")).shift
            sat_sh = overrides.get(sat, roster.schedule.get(sat, {}).get(staff_name, DayAssignment("Off")).shift)
            if old_sun not in WORKING_SHIFTS and sat_sh not in WORKING_SHIFTS:
                return True
    return False


def _build_form(
    roster: RosterData,
    staff_a: str,
    staff_b: str,
    legs: list[SwapLeg | tuple[date, str, str]],
) -> SwapForm:
    rows: list[SwapRow] = []
    a_tot_before = 0.0
    a_tot_after = 0.0
    b_tot_before = 0.0
    b_tot_after = 0.0
    normalized = [leg if isinstance(leg, SwapLeg) else SwapLeg(*leg) for leg in legs]
    for leg in sorted(normalized, key=lambda x: x.dt):
        dt, a_after, b_after = leg.dt, leg.orig_after, leg.partner_after
        is_ph = dt in roster.ph_dates
        is_sat_ph_sun = dt in roster.sat_ph_sundays
        a_before = roster.schedule[dt][staff_a].shift
        b_before = roster.schedule[dt][staff_b].shift
        ha_before = shift_hours(a_before, is_ph, is_sat_ph_sun)
        ha_after = shift_hours(a_after, is_ph, is_sat_ph_sun)
        hb_before = shift_hours(b_before, is_ph, is_sat_ph_sun)
        hb_after = shift_hours(b_after, is_ph, is_sat_ph_sun)
        a_tot_before += ha_before
        a_tot_after += ha_after
        b_tot_before += hb_before
        b_tot_after += hb_after
        rows.append(
            SwapRow(
                dt=dt,
                orig_staff=staff_a,
                orig_before=a_before,
                orig_after=a_after,
                orig_hours=ha_before,
                partner_staff=staff_b,
                partner_before=b_before,
                partner_after=b_after,
                partner_hours=hb_before,
            )
        )
    a_tot_before = round(a_tot_before, 2)
    a_tot_after = round(a_tot_after, 2)
    b_tot_before = round(b_tot_before, 2)
    b_tot_after = round(b_tot_after, 2)
    balanced = (
        abs((a_tot_after - a_tot_before)) < 1e-6
        and abs((b_tot_after - b_tot_before)) < 1e-6
    )
    return SwapForm(
        orig_staff=staff_a,
        partner_staff=staff_b,
        rows=rows,
        orig_total_before=a_tot_before,
        orig_total_after=a_tot_after,
        partner_total_before=b_tot_before,
        partner_total_after=b_tot_after,
        hours_balanced=balanced,
    )


def _score_option(
    roster: RosterData,
    target_date: date,
    partners: list[str],
    partner_overrides: dict[str, dict[date, str]],
    payback_dates: list[date],
    prefer: set[str],
    is_favor: bool,
    consecutive_notes: list[str],
    category: str,
) -> float:
    score = SCORE_BASE
    for p in partners:
        if p in prefer:
            score += SCORE_PREFER_BONUS
    if payback_dates:
        furthest = max(abs((d - target_date).days) for d in payback_dates)
        if all(d.month == target_date.month and d.year == target_date.year for d in payback_dates):
            score += SCORE_SAME_MONTH_BONUS
        score += SCORE_RECENCY_MAX_BONUS * max(0.0, 1.0 - furthest / 90.0)
    elif not is_favor:
        score += SCORE_NO_PAYBACK_BONUS

    for p, ov in partner_overrides.items():
        fdates = list(ov.keys())
        max_st = _max_streak_touching(roster, p, ov, fdates)
        if max_st <= 5:
            score += SCORE_STREAK_SAFE_BONUS
        elif max_st == 6:
            score += SCORE_STREAK_SIX_BONUS
        else:
            score -= SCORE_STREAK_EXCEPTION_PENALTY
        if not any(_is_adjacent_to_sensitive(roster, p, d) for d in fdates):
            score += SCORE_NON_ADJACENT_BONUS
        if not _breaks_2day_weekend(roster, p, ov):
            score += SCORE_KEEP_WEEKEND_BONUS

    if category == "same_day_direct" and not is_favor:
        score += SCORE_DIRECT_NON_FAVOR_BONUS
    elif is_favor:
        score -= SCORE_FAVOR_PENALTY
    if category in {
        "reciprocal_night_block",
        "reciprocal_night_with_bridge",
        "night_sr_dayoff_chain",
        "night_helper_clear",
        "three_party_hour_bridge",
        "level3_multiday_96_bridge",
    }:
        score += SCORE_NIGHT_FOR_NIGHT_BONUS
    elif category == "equal_hour_night_combo":
        score -= SCORE_NON_NIGHT_COMBO_PENALTY
    if consecutive_notes:
        score -= SCORE_EXCEPTION_NOTE_PENALTY
    return round(score, 1)


def _night_pattern_class(d_night: date) -> str:
    wd = d_night.weekday()
    if wd in WEEKDAY_NIGHT_STARTS:
        return "wk-wk"
    if wd in CROSS_WEEKEND_NIGHT_STARTS:
        return "cross-wknd"
    return "sat-sun"


def _staff_can_swap_day(roster: RosterData, staff_name: str, dt: date, required_shift: str) -> bool:
    rec = roster.schedule.get(dt, {}).get(staff_name)
    if rec is None:
        return False
    if not rec.is_available_for_work:
        return False
    return rec.shift == required_shift


def _validate_and_make_option(
    roster: RosterData,
    level: int,
    category: str,
    target_date: date,
    forms: list[SwapForm],
    overrides_by_staff: dict[str, dict[date, str]],
    payback_dates: list[date],
    prefer: set[str],
    summary: str,
    is_favor: bool = False,
    allow_cycle_balance: bool = False,
) -> SwapOption | None:
    if not allow_cycle_balance:
        if not all(f.hours_balanced for f in forms):
            return None
    else:
        deltas: dict[str, float] = defaultdict(float)
        for f in forms:
            deltas[f.orig_staff] += f.orig_total_after - f.orig_total_before
            deltas[f.partner_staff] += f.partner_total_after - f.partner_total_before
        if any(abs(v) > 1e-6 for v in deltas.values()):
            return None
    all_notes: list[str] = []
    all_sr: list[str] = []
    for st, ov in overrides_by_staff.items():
        ok, nts, srs = check_consecutive_days(roster, st, ov, list(ov.keys()))
        if not ok:
            return None
        all_notes.extend(nts)
        all_sr.extend(srs)

    req_staff = forms[-1].orig_staff if (level >= 2 and not allow_cycle_balance and forms) else (forms[0].orig_staff if forms else "")
    partners = list(dict.fromkeys(f.partner_staff for f in forms if f.partner_staff != req_staff))
    for f in forms:
        if f.orig_staff != req_staff and f.orig_staff not in partners:
            partners.append(f.orig_staff)
    partner_ov = {p: overrides_by_staff[p] for p in partners if p in overrides_by_staff}
    score = _score_option(
        roster=roster,
        target_date=target_date,
        partners=partners,
        partner_overrides=partner_ov,
        payback_dates=payback_dates,
        prefer=prefer,
        is_favor=is_favor,
        consecutive_notes=all_notes,
        category=category,
    )
    return SwapOption(
        level=level,
        category=category,
        score=score,
        partners=partners,
        forms=forms,
        summary=summary,
        consecutive_ok=True,
        consecutive_notes=all_notes,
        sr_reminders=all_sr,
        is_favor=is_favor,
    )


def parse_unavailable_dates(specs: list[str] | str | None) -> set[date]:
    if not specs:
        return set()
    items = [x.strip() for x in specs.split(",") if x.strip()] if isinstance(specs, str) else [str(x).strip() for x in specs if str(x).strip()]
    out: set[date] = set()
    for item in items:
        if ".." in item:
            a_str, b_str = item.split("..", 1)
            d1, d2 = _parse_user_date(a_str), _parse_user_date(b_str)
            cur = min(d1, d2)
            end = max(d1, d2)
            while cur <= end:
                out.add(cur)
                cur += timedelta(days=1)
        else:
            out.add(_parse_user_date(item))
    return out


def parse_avoid_months(specs: list[str] | str | set[int] | set[tuple[int, int]] | None, default_year: int) -> set[tuple[int, int]]:
    if not specs:
        return set()
    if isinstance(specs, set):
        out_s: set[tuple[int, int]] = set()
        for entry in specs:
            if isinstance(entry, tuple) and len(entry) == 2:
                out_s.add((int(entry[0]), int(entry[1])))
            else:
                out_s.add((default_year, int(entry)))
        return out_s
    items = [x.strip() for x in specs.split(",") if x.strip()] if isinstance(specs, str) else [str(x).strip() for x in specs if str(x).strip()]
    out: set[tuple[int, int]] = set()
    for item in items:
        m_ym = re.match(r"^(\d{4})[-/](\d{1,2})$", item)
        if m_ym:
            yr, mo = int(m_ym.group(1)), int(m_ym.group(2))
            if not 1 <= mo <= 12:
                raise ValueError(f"Invalid month in '{item}'.")
            out.add((yr, mo))
            continue
        if item.isdigit():
            mo = int(item)
            if not 1 <= mo <= 12:
                raise ValueError(f"Invalid month number '{item}'.")
            out.add((default_year, mo))
            continue
        abbr = item[:3].capitalize()
        if abbr in MONTH_MAP:
            out.add((default_year, MONTH_MAP[abbr]))
            continue
        raise ValueError(f"Unsupported month format '{item}'. Use 1..12, YYYY-MM, or Jan..Dec.")
    return out


def parse_avoid_shifts(specs: list[str] | str | set[str] | None) -> set[str]:
    if not specs:
        return set()
    if isinstance(specs, set):
        items = [str(x).strip() for x in specs if str(x).strip()]
    elif isinstance(specs, str):
        items = [x.strip() for x in specs.split(",") if x.strip()]
    else:
        items = [str(x).strip() for x in specs if str(x).strip()]
    canon_map = {k.lower(): k for k in WORKING_SHIFTS}
    out: set[str] = set()
    for item in items:
        key = item.lower()
        if key not in canon_map:
            raise ValueError(f"Unknown shift '{item}' in --avoid-shifts. Valid: {', '.join(sorted(WORKING_SHIFTS))}")
        code = canon_map[key]
        out.add(code)
        if code in {"Night", "Sleeping"}:
            out.add("Night")
            out.add("Sleeping")
    return out


def _clone_roster_with_unavailable(
    roster: RosterData,
    staff_name: str,
    unavailable_dates: set[date],
    keep_dates: set[date],
) -> RosterData:
    if not unavailable_dates:
        return roster
    new_schedule: dict[date, dict[str, DayAssignment]] = {}
    for dt, day_map in roster.schedule.items():
        if dt in unavailable_dates and dt not in keep_dates and staff_name in day_map:
            old = day_map[staff_name]
            cloned_day = dict(day_map)
            cloned_day[staff_name] = DayAssignment(
                shift="AL",
                is_ph=old.is_ph,
                is_sat_ph_sunday=old.is_sat_ph_sunday,
                half_leave=old.half_leave,
                busy_note="user_planned_unavailable",
                notes=list(old.notes) + ["(planned unavailable)"],
            )
            new_schedule[dt] = cloned_day
        else:
            new_schedule[dt] = day_map
    return RosterData(
        year=roster.year,
        source_file=roster.source_file,
        staff=roster.staff,
        aliases=roster.aliases,
        ph_dates=roster.ph_dates,
        schedule=new_schedule,
        leave_slots=roster.leave_slots,
        strike_audit=roster.strike_audit,
        sat_ph_sundays=roster.sat_ph_sundays,
        profile=roster.profile,
        auxiliary_staff=roster.auxiliary_staff,
    )


def _clone_roster_with_released_sr(
    roster: RosterData,
    staff_name: str,
    released_dates: set[date],
) -> RosterData:
    if not released_dates:
        return roster
    new_schedule: dict[date, dict[str, DayAssignment]] = {}
    for dt, day_map in roster.schedule.items():
        if dt in released_dates and staff_name in day_map and day_map[staff_name].shift == "SR":
            old = day_map[staff_name]
            cloned_day = dict(day_map)
            cloned_day[staff_name] = DayAssignment(
                shift="Off",
                is_ph=old.is_ph,
                is_sat_ph_sunday=old.is_sat_ph_sunday,
                half_leave=old.half_leave,
                busy_note=old.busy_note,
                notes=[n for n in old.notes if "sr" not in n.lower()],
            )
            new_schedule[dt] = cloned_day
        else:
            new_schedule[dt] = day_map
    return RosterData(
        year=roster.year,
        source_file=roster.source_file,
        staff=roster.staff,
        aliases=roster.aliases,
        ph_dates=roster.ph_dates,
        schedule=new_schedule,
        leave_slots=roster.leave_slots,
        strike_audit=roster.strike_audit,
        sat_ph_sundays=roster.sat_ph_sundays,
        profile=roster.profile,
        auxiliary_staff=roster.auxiliary_staff,
    )


def compute_monthly_shift_duty_hours(
    roster: RosterData,
    staff_name: str,
    overrides: dict[date, str] | None = None,
) -> dict[str, float]:
    canon = roster.resolve_staff(staff_name)
    if canon is None:
        raise ValueError(f"Unknown staff '{staff_name}'. Known staff: {', '.join(roster.staff)}")
    ov = overrides or {}
    cutoff = _published_roster_cutoff(roster)
    totals: dict[str, float] = defaultdict(float)
    for dt, day_map in roster.schedule.items():
        if cutoff is not None and dt > cutoff:
            continue
        rec = day_map.get(canon)
        if rec is None:
            continue
        sh = ov.get(dt, rec.shift)
        ym = f"{dt.year:04d}-{dt.month:02d}"
        totals[ym] += shift_duty_hours(sh, dt, dt in roster.ph_dates)
    return {k: round(v, 2) for k, v in sorted(totals.items())}


def evaluate_shift_duty_bonus_impact(
    roster: RosterData,
    option: SwapOption,
) -> tuple[list[str], float]:
    if roster.profile != "profile_a":
        return [], 0.0
    overrides_by_staff: dict[str, dict[date, str]] = defaultdict(dict)
    touched_months: dict[str, set[str]] = defaultdict(set)
    for form in option.forms:
        for row in form.rows:
            ym = f"{row.dt.year:04d}-{row.dt.month:02d}"
            overrides_by_staff[row.orig_staff][row.dt] = row.orig_after
            overrides_by_staff[row.partner_staff][row.dt] = row.partner_after
            touched_months[row.orig_staff].add(ym)
            touched_months[row.partner_staff].add(ym)

    warnings: list[str] = []
    penalty = 0.0
    for st, ov in overrides_by_staff.items():
        before_map = compute_monthly_shift_duty_hours(roster, st)
        after_map = compute_monthly_shift_duty_hours(roster, st, ov)
        for ym in sorted(touched_months[st]):
            b_h = before_map.get(ym, 0.0)
            a_h = after_map.get(ym, 0.0)
            if b_h >= SHIFT_DUTY_BONUS_THRESHOLD and a_h < SHIFT_DUTY_BONUS_THRESHOLD:
                warnings.append(
                    f"{st} {ym} shift duty hours drop {b_h:g}h -> {a_h:g}h (<{SHIFT_DUTY_BONUS_THRESHOLD:g}h bonus threshold)"
                )
                penalty += SCORE_BONUS_DROP_PENALTY
    return warnings, penalty


def _shifts_overlap_for_coworker(sh_a: str, sh_b: str) -> bool:
    if sh_a not in WORKING_SHIFTS or sh_b not in WORKING_SHIFTS:
        return False
    if sh_a == sh_b:
        return True
    if sh_a == "9-9" and sh_b in {"9-1", "1-9", "9-5"}:
        return True
    if sh_b == "9-9" and sh_a in {"9-1", "1-9", "9-5"}:
        return True
    return False


def find_coworkers(
    roster: RosterData,
    target_date: date,
    shift_filter: str | None = None,
    partner_roster: RosterData | None = None,
) -> dict:
    if target_date not in roster.schedule:
        raise ValueError(f"Date {target_date.isoformat()} is not in this roster workbook ({roster.year}).")
    norm_filter = None
    if shift_filter:
        low = shift_filter.strip().lower()
        for s in WORKING_SHIFTS:
            if s.lower() == low:
                norm_filter = s
                break
        if norm_filter is None:
            raise ValueError(f"Unknown shift '{shift_filter}'. Valid: {', '.join(sorted(WORKING_SHIFTS))}")

    by_shift: dict[str, list[dict]] = defaultdict(list)
    for source_label, r_obj in (("primary", roster), ("partner", partner_roster)):
        if r_obj is None or target_date not in r_obj.schedule:
            continue
        for st, rec in sorted(r_obj.schedule[target_date].items()):
            if rec.shift not in WORKING_SHIFTS:
                continue
            if norm_filter and not _shifts_overlap_for_coworker(rec.shift, norm_filter):
                continue
            by_shift[rec.shift].append({
                "staff": st,
                "roster": source_label,
                "auxiliary": st in r_obj.auxiliary_staff,
            })
    return {
        "date": target_date.isoformat(),
        "dow": target_date.strftime("%a"),
        "is_ph": target_date in roster.ph_dates,
        "shift_filter": norm_filter,
        "partner_roster_loaded": partner_roster is not None,
        "shifts": {k: by_shift[k] for k in sorted(by_shift)},
    }


def _evaluate_coworker_filters(
    roster: RosterData,
    canon: str,
    option: SwapOption,
    avoid_coworkers: list[str],
    prefer_coworkers: list[str],
    partner_roster: RosterData | None = None,
    keep_dates: set[date] | None = None,
) -> tuple[bool, float, list[str]]:
    if not avoid_coworkers and not prefer_coworkers:
        return True, 0.0, []

    def _resolve_targets(raw_names: list[str]) -> set[tuple[str, str]]:
        resolved: set[tuple[str, str]] = set()
        for raw in raw_names:
            for src_lbl, r_obj in (("primary", roster), ("partner", partner_roster)):
                if r_obj is None:
                    continue
                hit = r_obj.resolve_staff(raw)
                if hit:
                    resolved.add((src_lbl, hit))
        return resolved

    avoid_targets = _resolve_targets(avoid_coworkers)
    prefer_targets = _resolve_targets(prefer_coworkers)
    k_dates = keep_dates or set()

    final_ov: dict[str, dict[date, str]] = defaultdict(dict)
    for form in option.forms:
        for row in form.rows:
            final_ov[row.orig_staff][row.dt] = row.orig_after
            final_ov[row.partner_staff][row.dt] = row.partner_after

    canon_acquired = [
        (dt, sh)
        for dt, sh in final_ov.get(canon, {}).items()
        if sh in WORKING_SHIFTS
        and roster.schedule[dt][canon].shift != sh
        and not (dt in k_dates and sh == "9-5" and dt.weekday() < 5 and dt not in roster.ph_dates)
    ]

    bonus = 0.0
    notes: list[str] = []
    for dt, my_sh in canon_acquired:
        for src_lbl, r_obj in (("primary", roster), ("partner", partner_roster)):
            if r_obj is None or dt not in r_obj.schedule:
                continue
            for st, rec in r_obj.schedule[dt].items():
                if src_lbl == "primary" and st == canon:
                    continue
                eff_sh = final_ov[st].get(dt, rec.shift) if src_lbl == "primary" else rec.shift
                if not _shifts_overlap_for_coworker(my_sh, eff_sh):
                    continue
                if (src_lbl, st) in avoid_targets:
                    return False, 0.0, []
                if (src_lbl, st) in prefer_targets:
                    bonus += SCORE_COWORKER_PREFER_BONUS
                    notes.append(f"Paired with {st} on {dt.isoformat()} ({eff_sh})")
    return True, bonus, notes


def plan_al_period(
    roster: RosterData,
    staff_name: str,
    start_date: date,
    end_date: date,
) -> dict:
    canon = roster.resolve_staff(staff_name)
    if canon is None:
        raise ValueError(f"Unknown staff '{staff_name}'. Known staff: {', '.join(roster.staff)}")
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date.")
    days: list[date] = []
    cur = start_date
    while cur <= end_date:
        if cur not in roster.schedule:
            raise ValueError(f"Date {cur.isoformat()} is not in this roster workbook ({roster.year}).")
        days.append(cur)
        cur += timedelta(days=1)

    total_days = len(days)
    periods: list[dict] = []
    idx = 0
    period_num = 1
    while idx < total_days:
        chunk = days[idx : idx + 7]
        day_start_num = idx + 1
        day_end_num = idx + len(chunk)
        full_block = len(chunk) == 7
        sat_days = [d for d in chunk if d.weekday() == calendar.SATURDAY]
        sat_d = sat_days[0] if sat_days else None
        p_info: dict = {
            "period": period_num,
            "day_range": f"Day {day_start_num}–Day {day_end_num}",
            "start_date": chunk[0].isoformat(),
            "end_date": chunk[-1].isoformat(),
            "length_days": len(chunk),
            "ala_eligible": full_block and sat_d is not None,
            "saturday_date": sat_d.isoformat() if sat_d else None,
            "status": "",
            "advice": "",
        }
        if sat_d is None:
            p_info["status"] = "no_saturday_in_period"
            p_info["advice"] = "No Saturday falls in this segment."
        elif not full_block:
            needed_end = start_date + timedelta(days=period_num * 7 - 1)
            p_info["status"] = "incomplete_period_no_ala"
            p_info["advice"] = (
                f"{sat_d.isoformat()} (Sat, Day {day_start_num + (sat_d - chunk[0]).days}) falls inside an incomplete 7-day period; "
                f"ALA is NOT available unless leave extends to {needed_end.isoformat()} (Day {period_num * 7})."
            )
        else:
            sat_rec = roster.schedule[sat_d][canon]
            if sat_d in roster.ph_dates:
                p_info["status"] = "sat_ph_plus_ala_saves_1_day"
                p_info["advice"] = (
                    f"{sat_d.isoformat()} is a Saturday PH: 4h Sat PH credit + 4h ALA = 8h, saving 1 full weekday of AL "
                    f"within {chunk[0].isoformat()}..{chunk[-1].isoformat()}."
                )
            elif sat_rec.shift == "9-1":
                p_info["status"] = "ala_covers_9_1"
                p_info["advice"] = f"ALA (4h) directly covers your {sat_d.isoformat()} 9-1 shift."
            elif sat_rec.shift == "Off":
                p_info["status"] = "sat_off_can_acquire_9_1"
                p_info["advice"] = (
                    f"{sat_d.isoformat()} is already Day Off, so ALA (4h) is unused unless you proactively swap into a "
                    f"9-1 shift on {sat_d.isoformat()} (--mode acquire-9-1) to convert it into ALA (+4h gain)."
                )
            elif sat_rec.shift not in WORKING_SHIFTS:
                p_info["status"] = "sat_already_leave_or_sr"
                p_info["advice"] = f"{sat_d.isoformat()} (Sat) is already marked '{sat_rec.shift}'; no duty swap needed."
            else:
                p_info["status"] = "sat_needs_swap_before_ala"
                p_info["advice"] = (
                    f"You are rostered {sat_rec.shift} on {sat_d.isoformat()} (Sat); swap it to 9-1/Off first."
                )
        periods.append(p_info)
        idx += 7
        period_num += 1

    ala_covered_sats = {
        date.fromisoformat(p["saturday_date"])
        for p in periods
        if p["status"] == "ala_covers_9_1" and p["saturday_date"]
    }

    swaps_needed: list[dict] = []
    for d in days:
        if d in ala_covered_sats:
            continue
        rec = roster.schedule[d][canon]
        is_wknd = d.weekday() >= 5
        is_ph = d in roster.ph_dates
        needs_swap = False
        if is_wknd or is_ph:
            if rec.shift in WORKING_SHIFTS:
                needs_swap = True
        else:
            if rec.shift in WORKING_SHIFTS and rec.shift != "9-5":
                needs_swap = True
        if needs_swap:
            swaps_needed.append({
                "date": d.isoformat(),
                "dow": d.strftime("%a"),
                "shift": rec.shift,
                "hours": rec.hours,
                "is_ph": is_ph,
            })

    return {
        "staff": canon,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_days": total_days,
        "periods": periods,
        "swaps_needed": swaps_needed,
    }


def suggest_shift_hour_topup(
    roster: RosterData,
    staff_name: str,
    year_month: str | None = None,
    today: date | None = None,
    unavailable: list[str] | str | set[date] | None = None,
    top_n: int = 5,
) -> dict:
    canon = roster.resolve_staff(staff_name)
    if canon is None:
        raise ValueError(f"Unknown staff '{staff_name}'. Known staff: {', '.join(roster.staff)}")
    eff_today = today or date.today()
    blocked_dates = unavailable if isinstance(unavailable, set) else parse_unavailable_dates(unavailable)
    work_roster = _clone_roster_with_unavailable(roster, canon, blocked_dates, set())

    monthly_raw = compute_monthly_shift_duty_hours(roster, canon)
    months_report = [
        {
            "month": ym,
            "shift_duty_hours": hrs,
            "threshold": SHIFT_DUTY_BONUS_THRESHOLD,
            "bonus_met": hrs >= SHIFT_DUTY_BONUS_THRESHOLD,
            "deficit": round(max(0.0, SHIFT_DUTY_BONUS_THRESHOLD - hrs), 2),
        }
        for ym, hrs in monthly_raw.items()
    ]

    norm_ym: str | None = None
    t_yr = roster.year
    t_mo = eff_today.month
    if year_month is not None:
        m_ym = re.match(r"^(\d{4})[-/](\d{1,2})$", year_month.strip())
        if not m_ym or not (1 <= int(m_ym.group(2)) <= 12):
            raise ValueError(f"Invalid --month '{year_month}'. Expected YYYY-MM (e.g. 2027-04).")
        t_yr, t_mo = int(m_ym.group(1)), int(m_ym.group(2))
        norm_ym = f"{t_yr:04d}-{t_mo:02d}"

    result: dict = {
        "staff": canon,
        "profile": roster.profile,
        "bonus_applicable": roster.profile == "profile_a",
        "threshold": SHIFT_DUTY_BONUS_THRESHOLD,
        "months": months_report,
        "target_month": norm_ym,
        "topup_options": [],
    }
    if roster.profile != "profile_a":
        return result

    target_ym = norm_ym
    if target_ym is None:
        cur_ym = f"{eff_today.year:04d}-{eff_today.month:02d}"
        for m in months_report:
            if m["month"] >= cur_ym and m["deficit"] > 0:
                target_ym = m["month"]
                t_yr, t_mo = (int(x) for x in target_ym.split("-"))
                break
    result["target_month"] = target_ym
    if not target_ym:
        return result

    cur_hrs = monthly_raw.get(target_ym, 0.0)
    if cur_hrs >= SHIFT_DUTY_BONUS_THRESHOLD:
        return result

    cutoff = _published_roster_cutoff(work_roster)
    target_dates = sorted(
        d for d in work_roster.schedule
        if d.year == t_yr and d.month == t_mo and d >= eff_today and (cutoff is None or d <= cutoff)
    )
    other_dates = sorted(
        d for d in work_roster.schedule
        if d >= eff_today and (cutoff is None or d <= cutoff)
    )
    eligible_partners = [s for s in work_roster.swap_eligible_staff if s != canon]

    candidates_out: list[dict] = []
    seen_pairs: set[tuple] = set()

    for d_gain in target_dates:
        is_ph_g = d_gain in work_roster.ph_dates
        is_sat_ph_g = d_gain in work_roster.sat_ph_sundays
        my_g = work_roster.schedule[d_gain][canon]
        if not my_g.is_available_for_work:
            continue
        for p in eligible_partners:
            p_g = work_roster.schedule[d_gain][p]
            if not p_g.is_available_for_work or p_g.shift not in WORKING_SHIFTS:
                continue
            if p_g.shift in {"Night", "Sleeping"}:
                continue
            gain_s = shift_duty_hours(p_g.shift, d_gain, is_ph_g) - shift_duty_hours(my_g.shift, d_gain, is_ph_g)
            if gain_s <= 0:
                continue

            if my_g.shift == "9-5" and p_g.shift == "1-9" and d_gain.weekday() < 5 and not is_ph_g:
                form = _build_form(work_roster, canon, p, [(d_gain, "1-9", "9-5")])
                opt = SwapOption(
                    level=1, category="shift_hour_topup", score=0.0, partners=[p], forms=[form],
                    summary=f"Take {p}'s {d_gain.isoformat()} 1-9 (in exchange for your 9-5) to gain +{gain_s:g}h shift duty hour in {target_ym}.",
                    consecutive_ok=True,
                )
                passed, _ = verify_swap_option(work_roster, opt, eff_today)
                if passed:
                    warns, _ = evaluate_shift_duty_bonus_impact(roster, opt)
                    key = (p, d_gain, None)
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        candidates_out.append({
                            "partner": p,
                            "gain_shift_duty_hours": gain_s,
                            "new_month_total": round(cur_hrs + gain_s, 2),
                            "reaches_bonus": (cur_hrs + gain_s) >= SHIFT_DUTY_BONUS_THRESHOLD,
                            "partner_bonus_risk": bool(warns),
                            "warnings": warns,
                            "summary": opt.summary,
                            "form_markdown": format_swap_form_md(form, True),
                        })
                continue

            if my_g.shift == "Off" and d_gain.weekday() >= 5 and not is_ph_g and not is_sat_ph_g and p_g.shift in WEEKEND_SHIFTS:
                need_h = p_g.hours
                for d_pay in other_dates:
                    if d_pay == d_gain or d_pay.weekday() < 5 or d_pay in work_roster.ph_dates or d_pay in work_roster.sat_ph_sundays:
                        continue
                    my_p = work_roster.schedule[d_pay][canon]
                    if not my_p.is_available_for_work or my_p.shift not in WEEKEND_SHIFTS or abs(my_p.hours - need_h) > 1e-6:
                        continue
                    if not _staff_can_swap_day(work_roster, p, d_pay, "Off"):
                        continue
                    loss_in_target = (
                        shift_duty_hours(my_p.shift, d_pay, False)
                        if (d_pay.year == t_yr and d_pay.month == t_mo)
                        else 0.0
                    )
                    net_gain = gain_s - loss_in_target
                    if net_gain <= 0:
                        continue
                    form = _build_form(work_roster, canon, p, [(d_gain, p_g.shift, "Off"), (d_pay, "Off", my_p.shift)])
                    opt = SwapOption(
                        level=1, category="shift_hour_topup", score=0.0, partners=[p], forms=[form],
                        summary=(
                            f"Take {p}'s {d_gain.isoformat()} ({d_gain.strftime('%a')}) {p_g.shift} and give your "
                            f"{d_pay.isoformat()} ({d_pay.strftime('%a')}) {my_p.shift} (+{net_gain:g}h shift duty hours in {target_ym})."
                        ),
                        consecutive_ok=True,
                    )
                    passed, _ = verify_swap_option(work_roster, opt, eff_today)
                    if passed:
                        warns, _ = evaluate_shift_duty_bonus_impact(roster, opt)
                        key = (p, d_gain, d_pay)
                        if key not in seen_pairs:
                            seen_pairs.add(key)
                            candidates_out.append({
                                "partner": p,
                                "gain_shift_duty_hours": net_gain,
                                "new_month_total": round(cur_hrs + net_gain, 2),
                                "reaches_bonus": (cur_hrs + net_gain) >= SHIFT_DUTY_BONUS_THRESHOLD,
                                "partner_bonus_risk": bool(warns),
                                "warnings": warns,
                                "summary": opt.summary,
                                "form_markdown": format_swap_form_md(form, True),
                            })
                        break

    candidates_out.sort(key=lambda x: (x["partner_bonus_risk"], not x["reaches_bonus"], -x["gain_shift_duty_hours"], x["partner"]))
    result["topup_options"] = candidates_out[:top_n]
    return result


def verify_swap_option(
    roster: RosterData,
    option: SwapOption,
    today: date,
) -> tuple[bool, list[str]]:
    """Independent post-solve counter-checker re-verifying all hard invariants against the roster.

    Returns (passed, checks_or_failures).
    """
    failures: list[str] = []
    if not option.forms:
        return False, ["no_forms"]

    planned_overrides: dict[str, dict[date, str]] = defaultdict(dict)
    for form in option.forms:
        for row in form.rows:
            planned_overrides[row.orig_staff][row.dt] = row.orig_after
            planned_overrides[row.partner_staff][row.dt] = row.partner_after
    released_sr_by_staff = {
        st: _released_sr_dates(roster, st, ov)
        for st, ov in planned_overrides.items()
    }

    final_overrides: dict[str, dict[date, str]] = defaultdict(dict)
    hour_delta_by_staff: dict[str, float] = defaultdict(float)

    for form in option.forms:
        for row in form.rows:
            if row.dt < today:
                failures.append(f"past_date:{row.dt.isoformat()}")
            if row.dt not in roster.schedule:
                failures.append(f"missing_date:{row.dt.isoformat()}")
                continue
            is_ph = row.dt in roster.ph_dates
            is_sat_ph_sun = row.dt in roster.sat_ph_sundays

            for st, before_sh, after_sh in (
                (row.orig_staff, row.orig_before, row.orig_after),
                (row.partner_staff, row.partner_before, row.partner_after),
            ):
                raw_rec = roster.schedule[row.dt].get(st)
                if raw_rec is None:
                    failures.append(f"unknown_staff:{st}")
                    continue
                is_released_sr = raw_rec.shift == "SR" and row.dt in released_sr_by_staff.get(st, set())
                if not raw_rec.is_available_for_work and not is_released_sr:
                    failures.append(f"unavailable_staff:{st}@{row.dt.isoformat()}({raw_rec.shift})")
                raw_eff_before = "Off" if is_released_sr else raw_rec.shift
                expected_before = final_overrides[st].get(row.dt, raw_eff_before)
                if expected_before != before_sh and not (is_released_sr and before_sh in {"SR", "Off"} and row.dt not in final_overrides[st]):
                    failures.append(f"stale_slot:{st}@{row.dt.isoformat()}(expected={expected_before},got={before_sh})")
                if after_sh not in SHIFT_HOURS:
                    failures.append(f"invalid_shift:{after_sh}")
                if after_sh == "9-9":
                    if row.dt.weekday() < 5 or before_sh not in {"9-1", "1-9", "Off"}:
                        failures.append(f"illegal_9_9_merge:{st}@{row.dt.isoformat()}(from={before_sh})")
                h_before = shift_hours(before_sh, is_ph, is_sat_ph_sun)
                h_after = shift_hours(after_sh, is_ph, is_sat_ph_sun)
                hour_delta_by_staff[st] += h_after - h_before
                final_overrides[st][row.dt] = after_sh

    for st, delta in hour_delta_by_staff.items():
        if abs(delta) > 1e-6:
            failures.append(f"unbalanced_hours:{st}({delta:+g}h)")

    for st, ov in final_overrides.items():
        def eff_shift(d: date, staff_name: str = st) -> str:
            if d in final_overrides[staff_name]:
                return final_overrides[staff_name][d]
            rec = roster.schedule.get(d, {}).get(staff_name)
            if rec is None:
                return "Off"
            if rec.shift == "SR" and d in released_sr_by_staff.get(staff_name, set()):
                return "Off"
            return rec.shift

        check_days: set[date] = set()
        for d in ov:
            check_days.update({d - timedelta(days=1), d, d + timedelta(days=1)})
        for d in sorted(check_days):
            if d not in roster.schedule:
                continue
            sh = eff_shift(d)
            if sh == "Night" and (d + timedelta(days=1)) in roster.schedule and eff_shift(d + timedelta(days=1)) != "Sleeping":
                failures.append(f"broken_night_pair:{st}@{d.isoformat()}")
            if sh == "Sleeping" and (d - timedelta(days=1)) in roster.schedule and eff_shift(d - timedelta(days=1)) != "Night":
                failures.append(f"orphan_sleeping:{st}@{d.isoformat()}")

        ok, msgs, _ = check_consecutive_days(roster, st, ov, list(ov.keys()))
        if not ok:
            failures.extend(msgs)

    if failures:
        return False, failures

    return True, [
        "no_past_dates",
        "raw_slot_availability",
        "hours_balanced_0h",
        "night_sleeping_coupled",
        "weekly_true_rest_day_ok",
        "consecutive_streak_ok",
        "sr_30day_protection_ok",
    ]


def verify_custom_swap(
    roster: RosterData,
    orig_staff: str,
    partner_staff: str,
    legs: list[tuple[date, str, str]],
    today: date | None = None,
    unavailable: list[str] | str | set[date] | None = None,
) -> dict:
    """Verify any custom multi-day equal-hour swap between two staff members via verify_swap_option()."""
    orig_canon = roster.resolve_staff(orig_staff)
    if orig_canon is None:
        raise ValueError(f"Unknown staff '{orig_staff}'. Known staff: {', '.join(roster.staff)}")
    partner_canon = roster.resolve_staff(partner_staff)
    if partner_canon is None:
        raise ValueError(f"Unknown staff '{partner_staff}'. Known staff: {', '.join(roster.staff)}")
    if orig_canon == partner_canon:
        raise ValueError("Original staff and partner staff must be different people.")
    if not legs:
        raise ValueError("At least one swap leg (date, orig_after, partner_after) is required.")

    valid_shifts = WORKING_SHIFTS | {"Off"}
    canon_shift_map = {s.lower(): s for s in valid_shifts}
    canon_shift_map["9-6:36"] = "9-6:36pm"
    normalized_legs: list[tuple[date, str, str]] = []
    for dt, orig_after, partner_after in legs:
        if dt not in roster.schedule:
            raise ValueError(f"Date {dt.isoformat()} is not in this roster workbook ({roster.year}).")
        oa_key = orig_after.strip().lower()
        pa_key = partner_after.strip().lower()
        if oa_key not in canon_shift_map:
            raise ValueError(f"Invalid shift '{orig_after}'. Valid: {', '.join(sorted(valid_shifts))}")
        if pa_key not in canon_shift_map:
            raise ValueError(f"Invalid shift '{partner_after}'. Valid: {', '.join(sorted(valid_shifts))}")
        normalized_legs.append((dt, canon_shift_map[oa_key], canon_shift_map[pa_key]))

    normalized_legs.sort(key=lambda x: x[0])
    eff_today = today or date.today()
    keep_dates = {
        dt
        for dt, oa, _ in normalized_legs
        if (oa == "Off" and roster.schedule[dt][orig_canon].shift != "Off")
        or (
            oa == "9-5"
            and dt.weekday() < 5
            and dt not in roster.ph_dates
            and roster.schedule[dt][orig_canon].shift not in {"Off", "9-5"}
        )
    }
    blocked_dates = unavailable if isinstance(unavailable, set) else parse_unavailable_dates(unavailable)
    work_roster = _clone_roster_with_unavailable(roster, orig_canon, blocked_dates, keep_dates)

    form = _build_form(work_roster, orig_canon, partner_canon, normalized_legs)
    opt = SwapOption(
        level=1,
        category="custom_equal_hour",
        score=0.0,
        partners=[partner_canon],
        forms=[form],
        summary=f"Custom swap between {orig_canon} and {partner_canon} across {len(normalized_legs)} date(s).",
        consecutive_ok=False,
    )
    passed, checks_or_failures = verify_swap_option(work_roster, opt, eff_today)

    consecutive_notes: list[str] = []
    sr_reminders: list[str] = []
    if passed:
        orig_ov = {dt: oa for dt, oa, _ in normalized_legs}
        partner_ov = {dt: pa for dt, _, pa in normalized_legs}
        _, n1, s1 = check_consecutive_days(work_roster, orig_canon, orig_ov, list(orig_ov.keys()))
        _, n2, s2 = check_consecutive_days(work_roster, partner_canon, partner_ov, list(partner_ov.keys()))
        consecutive_notes = n1 + n2
        sr_reminders = s1 + s2

    return {
        "verified": passed,
        "checks": checks_or_failures if passed else [],
        "failures": [] if passed else checks_or_failures,
        "orig_staff": orig_canon,
        "partner_staff": partner_canon,
        "today": eff_today.isoformat(),
        "orig_total_before": form.orig_total_before,
        "orig_total_after": form.orig_total_after,
        "partner_total_before": form.partner_total_before,
        "partner_total_after": form.partner_total_after,
        "hours_balanced": form.hours_balanced,
        "consecutive_notes": consecutive_notes,
        "sr_reminders": sr_reminders,
        "form_markdown": format_swap_form_md(form, passed) if passed else "",
        "rows": [
            {
                "date": r.dt.isoformat(),
                "dow": r.dt.strftime("%a"),
                "orig_staff": r.orig_staff,
                "orig_before": r.orig_before,
                "orig_after": r.orig_after,
                "orig_hours": r.orig_hours,
                "partner_staff": r.partner_staff,
                "partner_before": r.partner_before,
                "partner_after": r.partner_after,
                "partner_hours": r.partner_hours,
            }
            for r in form.rows
        ],
    }


def _solve_acquire_9_1(
    roster: RosterData,
    canon: str,
    target_date: date,
    candidates: list[str],
    candidate_dates: list[date],
    prefer_set: set[str],
) -> list[SwapOption]:
    out: list[SwapOption] = []
    cutoff = _published_roster_cutoff(roster)
    wknd_dates = [
        d for d in candidate_dates
        if d != target_date and d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
        and (cutoff is None or d <= cutoff)
    ]
    for p in candidates:
        if not _staff_can_swap_day(roster, p, target_date, "9-1"):
            continue
        for d2 in wknd_dates:
            if not (_staff_can_swap_day(roster, canon, d2, "9-1") and _staff_can_swap_day(roster, p, d2, "Off")):
                continue
            form = _build_form(roster, canon, p, [(target_date, "9-1", "Off"), (d2, "Off", "9-1")])
            ov = {canon: {target_date: "9-1", d2: "Off"}, p: {target_date: "Off", d2: "9-1"}}
            opt = _validate_and_make_option(
                roster=roster,
                level=1,
                category="acquire_9_1_for_ala",
                target_date=target_date,
                forms=[form],
                overrides_by_staff=ov,
                payback_dates=[d2],
                prefer=prefer_set,
                summary=(
                    f"Acquire {p}'s {target_date.isoformat()} 9-1 (4h) to convert into ALA (+4h gain); "
                    f"{p} covers your {d2.isoformat()} 9-1 (4h)."
                ),
            )
            if opt:
                out.append(opt)
    return out


def find_swaps(
    roster: RosterData,
    staff_name: str,
    target_date: date,
    today: date | None = None,
    prefer: list[str] | None = None,
    avoid: list[str] | None = None,
    unavailable: list[str] | str | set[date] | None = None,
    avoid_months: list[str] | str | set[int] | set[tuple[int, int]] | None = None,
    avoid_shifts: list[str] | str | set[str] | None = None,
    window_days: int | None = None,
    top_n: int = 5,
    max_level: int | None = None,
    include_favor: bool = True,
    include_auxiliary: bool = False,
    mode: str = "swap-away",
    partner_roster: RosterData | None = None,
    avoid_coworkers: list[str] | None = None,
    prefer_coworkers: list[str] | None = None,
) -> dict:
    canon = roster.resolve_staff(staff_name)
    if canon is None:
        raise ValueError(f"Unknown staff '{staff_name}'. Known staff: {', '.join(roster.staff)}")
    if target_date not in roster.schedule:
        raise ValueError(f"Date {target_date.isoformat()} is not in this roster workbook ({roster.year}).")

    eff_today = today or date.today()
    prefer_set = {roster.resolve_staff(x) for x in (prefer or [])} - {None}
    avoid_set = {roster.resolve_staff(x) for x in (avoid or [])} - {None}
    avoid_set.add(canon)

    raw_assign = roster.schedule[target_date][canon]
    keep_dates = {target_date}
    if raw_assign.shift == "Night":
        keep_dates.add(target_date + timedelta(days=1))
    elif raw_assign.shift == "Sleeping":
        keep_dates.add(target_date - timedelta(days=1))

    blocked_dates = unavailable if isinstance(unavailable, set) else parse_unavailable_dates(unavailable)
    blocked_months = parse_avoid_months(avoid_months, roster.year)
    blocked_shifts = parse_avoid_shifts(avoid_shifts)
    work_roster = _clone_roster_with_unavailable(roster, canon, blocked_dates, keep_dates)

    assign = work_roster.schedule[target_date][canon]
    is_ph = target_date in work_roster.ph_dates
    is_sat_ph_sun = target_date in work_roster.sat_ph_sundays
    is_wknd = target_date.weekday() >= 5

    released_target_ov: dict[date, str] = {}
    if mode == "swap-away":
        if assign.shift in {"Night", "Sleeping"}:
            dn_tmp = target_date if assign.shift == "Night" else target_date - timedelta(days=1)
            ds_tmp = dn_tmp + timedelta(days=1)
            if dn_tmp.weekday() == calendar.SATURDAY and ds_tmp in work_roster.schedule:
                released_target_ov = {dn_tmp: "Off", ds_tmp: "Off"}
        elif is_sat_ph_sun and assign.shift in WORKING_SHIFTS:
            released_target_ov = {target_date: "Off"}
    canon_released_srs = _released_sr_dates(work_roster, canon, released_target_ov)
    solve_roster = _clone_roster_with_released_sr(work_roster, canon, canon_released_srs)

    result_meta = {
        "staff": canon,
        "profile": roster.profile,
        "mode": mode,
        "target_date": target_date.isoformat(),
        "weekday": target_date.strftime("%a"),
        "current_shift": assign.shift,
        "hours": assign.hours,
        "is_ph": is_ph,
        "is_sat_ph_sunday": is_sat_ph_sun,
        "leave_slots_on_date": work_roster.leave_slots.get(target_date, []),
        "unavailable_dates_count": len(blocked_dates),
        "avoid_months": sorted(f"{yr:04d}-{mo:02d}" for yr, mo in blocked_months),
        "avoid_shifts": sorted(blocked_shifts),
        "released_sr_dates": sorted(d.isoformat() for d in canon_released_srs),
        "today": eff_today.isoformat(),
        "effective_max_level": 1 if max_level is None else max_level,
        "has_more_advanced": False,
        "options": [],
        "fallbacks": [],
        "notice": "",
    }

    if target_date < eff_today:
        result_meta["notice"] = f"Target date {target_date.isoformat()} is in the past (today={eff_today.isoformat()})."
        return result_meta

    if mode == "acquire-9-1":
        if target_date.weekday() != calendar.SATURDAY or is_ph:
            result_meta["notice"] = f"acquire-9-1 requires a non-PH Saturday (got {target_date.isoformat()} {target_date.strftime('%a')})."
            return result_meta
        if assign.shift != "Off":
            result_meta["notice"] = f"{canon} is '{assign.shift}' on {target_date.isoformat()} — acquire-9-1 applies when you are Day Off on Saturday."
            return result_meta
    else:
        if assign.shift in LEAVE_OR_OFF:
            result_meta["notice"] = f"{canon} is already '{assign.shift}' on {target_date.isoformat()} — no duty swap required."
            return result_meta
        if assign.shift == "9-5" and not is_wknd and not is_ph:
            result_meta["notice"] = (
                f"{canon} is already on Regular Day (9-5) on {target_date.isoformat()} — "
                "no shift swap is needed to apply for Annual Leave."
            )
            return result_meta

    if window_days is None:
        if mode == "acquire-9-1" or is_wknd or assign.shift in {"Night", "Sleeping"}:
            window_days = 90
        elif assign.shift in {"1-9", "9-6:36pm"}:
            window_days = 60
        else:
            window_days = 35

    search_start = max(eff_today, target_date - timedelta(days=window_days))
    search_end = target_date + timedelta(days=window_days)
    candidate_dates = sorted(
        d for d in solve_roster.schedule
        if search_start <= d <= search_end
        and d >= eff_today
        and (d.year, d.month) not in blocked_months
    )
    pool_staff = solve_roster.staff if include_auxiliary else solve_roster.swap_eligible_staff
    candidates = [s for s in pool_staff if s not in avoid_set]
    avoid_cw = list(avoid_coworkers or [])
    prefer_cw = list(prefer_coworkers or [])

    def _matches_user_filters(opt: SwapOption) -> bool:
        if not include_favor and opt.is_favor:
            return False
        for form in opt.forms:
            for row in form.rows:
                if row.orig_staff != canon:
                    continue
                if row.dt not in keep_dates and (row.dt.year, row.dt.month) in blocked_months:
                    return False
                if row.orig_after in blocked_shifts:
                    return False
        return True

    def _run_for_level(cap_lvl: int) -> tuple[list[SwapOption], list[dict]]:
        raw_opts: list[SwapOption] = []
        raw_fb: list[dict] = []
        if mode == "acquire-9-1":
            raw_opts.extend(_solve_acquire_9_1(solve_roster, canon, target_date, candidates, candidate_dates, prefer_set))
        elif assign.shift in {"Night", "Sleeping"}:
            d_night = target_date if assign.shift == "Night" else target_date - timedelta(days=1)
            d_sleep = d_night + timedelta(days=1)
            if d_night not in solve_roster.schedule or d_sleep not in solve_roster.schedule:
                result_meta["notice"] = f"Cannot resolve full Night+Sleeping pair ({d_night}..{d_sleep}) within this workbook."
                return [], []
            result_meta["coupled_block"] = [d_night.isoformat(), d_sleep.isoformat()]
            n_opts, n_fb = _solve_night_block(
                solve_roster, canon, d_night, d_sleep, candidates, candidate_dates, prefer_set, eff_today, max_level=cap_lvl
            )
            raw_opts.extend(n_opts)
            raw_fb.extend(n_fb)
        elif is_ph or is_sat_ph_sun:
            raw_opts.extend(
                _solve_ph_giveaway(solve_roster, canon, target_date, assign.shift, candidates, prefer_set, is_sat_ph_sun)
            )
        elif assign.shift in WEEKDAY_SPECIALS and not is_wknd:
            raw_opts.extend(
                _solve_weekday_special(
                    solve_roster, canon, target_date, assign.shift, candidates, candidate_dates, prefer_set, max_level=cap_lvl
                )
            )
        elif is_wknd and assign.shift in WEEKEND_SHIFTS:
            raw_opts.extend(
                _solve_weekend_shift(solve_roster, canon, target_date, assign.shift, candidates, candidate_dates, prefer_set, max_level=cap_lvl)
            )
        ver: list[SwapOption] = []
        for opt in raw_opts:
            if opt.level > cap_lvl:
                continue
            if not _matches_user_filters(opt):
                continue
            passed, checks = verify_swap_option(work_roster, opt, eff_today)
            if not passed:
                continue
            cw_ok, cw_bonus, cw_notes = _evaluate_coworker_filters(
                work_roster, canon, opt, avoid_cw, prefer_cw, partner_roster=partner_roster, keep_dates=keep_dates
            )
            if not cw_ok:
                continue
            sh_warns, sh_pen = evaluate_shift_duty_bonus_impact(roster, opt)
            opt.shift_hour_warnings = sh_warns
            opt.coworker_notes = cw_notes
            opt.score = round(opt.score + cw_bonus - sh_pen, 1)
            opt.verified = True
            opt.verification_checks = checks
            ver.append(opt)
        return ver, raw_fb

    def _dedupe(ver_list: list[SwapOption], cap: int) -> list[SwapOption]:
        ver_list.sort(key=lambda o: (o.level, 1 if o.is_favor else 0, -o.score, o.partners[0] if o.partners else ""))
        out_list: list[SwapOption] = []
        seen_keys: set[tuple] = set()
        partner_counts: dict[tuple[int, tuple[str, ...]], int] = defaultdict(int)
        for opt in ver_list:
            key = (
                opt.level,
                opt.category,
                tuple(opt.partners),
                tuple((r.dt, r.orig_after, r.partner_after) for f in opt.forms for r in f.rows),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            pk = (opt.level, tuple(opt.partners))
            if partner_counts[pk] >= 2:
                continue
            partner_counts[pk] += 1
            out_list.append(opt)
            if len(out_list) >= cap:
                break
        return out_list

    if max_level is not None:
        ver_opts, fallbacks = _run_for_level(max_level)
        deduped = _dedupe(ver_opts, top_n)
        result_meta["effective_max_level"] = max_level
        result_meta["has_more_advanced"] = max_level < 3
    else:
        ver_opts, fallbacks = _run_for_level(2)
        l01 = _dedupe([o for o in ver_opts if o.level <= 1], top_n)
        if len(l01) >= TARGET_MIN_OPTIONS and not prefer_set:
            deduped = l01
            result_meta["effective_max_level"] = 1
            result_meta["has_more_advanced"] = True
        else:
            deduped = _dedupe(ver_opts, top_n)
            result_meta["effective_max_level"] = 2
            result_meta["has_more_advanced"] = True
            if len(deduped) < TARGET_MIN_OPTIONS:
                ver_opts3, fallbacks = _run_for_level(3)
                deduped = _dedupe(ver_opts3, top_n)
                result_meta["effective_max_level"] = 3
                result_meta["has_more_advanced"] = False

    result_meta["options"] = deduped
    if len(deduped) < TARGET_MIN_OPTIONS and fallbacks:
        seen_fb: set[tuple] = set()
        uniq_fb: list[dict] = []
        for fb in fallbacks:
            k = (fb.get("partner"), tuple(fb.get("dates", [])))
            if k not in seen_fb:
                seen_fb.add(k)
                uniq_fb.append(fb)
        result_meta["fallbacks"] = uniq_fb[:3]
    return result_meta


def _solve_ph_giveaway(
    roster: RosterData,
    canon: str,
    target_date: date,
    shift_code: str,
    candidates: list[str],
    prefer_set: set[str],
    is_sat_ph_sun: bool = False,
) -> list[SwapOption]:
    out: list[SwapOption] = []
    credit_label = "SR (Sunday after Saturday PH)" if is_sat_ph_sun else "1 AH (PH)"
    category = "sat_ph_sunday_giveaway" if is_sat_ph_sun else "ph_giveaway"
    for p in candidates:
        if not _staff_can_swap_day(roster, p, target_date, "Off"):
            continue
        form = _build_form(roster, canon, p, [(target_date, "Off", shift_code)])
        ov = {canon: {target_date: "Off"}, p: {target_date: shift_code}}
        opt = _validate_and_make_option(
            roster=roster,
            level=0,
            category=category,
            target_date=target_date,
            forms=[form],
            overrides_by_staff=ov,
            payback_dates=[],
            prefer=prefer_set,
            summary=f"Give 0h {shift_code} ({target_date.isoformat()}) to {p} ({p} earns {credit_label}).",
        )
        if opt:
            out.append(opt)
    return out


def _solve_weekday_special(
    roster: RosterData,
    canon: str,
    target_date: date,
    shift_code: str,
    candidates: list[str],
    candidate_dates: list[date],
    prefer_set: set[str],
    max_level: int = 2,
) -> list[SwapOption]:
    out: list[SwapOption] = []
    sh_h = SHIFT_HOURS[shift_code]

    if abs(sh_h - 8.0) < 1e-6:
        is_favor = shift_code == "1-9"
        for p in candidates:
            if not _staff_can_swap_day(roster, p, target_date, "9-5"):
                continue
            form = _build_form(roster, canon, p, [(target_date, "9-5", shift_code)])
            ov = {canon: {target_date: "9-5"}, p: {target_date: shift_code}}
            tag = "No payback needed (10-6 ↔ 9-5 same-day direct)" if not is_favor else "Same-day direct cover (no payback / favor — hours 8h=8h)"
            opt = _validate_and_make_option(
                roster=roster,
                level=1,
                category="same_day_direct",
                target_date=target_date,
                forms=[form],
                overrides_by_staff=ov,
                payback_dates=[],
                prefer=prefer_set,
                summary=f"Swap {target_date.isoformat()} {shift_code} with {p}'s 9-5. {tag}.",
                is_favor=is_favor,
            )
            if opt:
                out.append(opt)

    if shift_code in {"9-6", "9-6:36pm", "1-9"}:
        for p in candidates:
            if not _staff_can_swap_day(roster, p, target_date, "9-5"):
                continue
            for d2 in candidate_dates:
                if d2 == target_date or d2.weekday() >= 5 or d2 in roster.ph_dates:
                    continue
                if not _staff_can_swap_day(roster, p, d2, shift_code):
                    continue
                if not _staff_can_swap_day(roster, canon, d2, "9-5"):
                    continue
                form = _build_form(
                    roster,
                    canon,
                    p,
                    [(target_date, "9-5", shift_code), (d2, shift_code, "9-5")],
                )
                ov = {
                    canon: {target_date: "9-5", d2: shift_code},
                    p: {target_date: shift_code, d2: "9-5"},
                }
                opt = _validate_and_make_option(
                    roster=roster,
                    level=1,
                    category="reciprocal_same_shift",
                    target_date=target_date,
                    forms=[form],
                    overrides_by_staff=ov,
                    payback_dates=[d2],
                    prefer=prefer_set,
                    summary=f"Reciprocal {shift_code} swap with {p}: {p} takes your {target_date.isoformat()} {shift_code}, you take {p}'s {d2.isoformat()} {shift_code}.",
                )
                if opt:
                    out.append(opt)

    busy_partners = [
        p for p in candidates
        if roster.schedule[target_date][p].is_available_for_work
        and roster.schedule[target_date][p].shift in WEEKDAY_SPECIALS
        and roster.schedule[target_date][p].shift != shift_code
    ]
    ordered_busy = sorted(busy_partners, key=lambda x: (x not in prefer_set, x))[:MAX_LEVEL2_WEEKDAY_PARTNERS]
    helpers = [c for c in candidates if _staff_can_swap_day(roster, c, target_date, "9-5")]

    for b in ordered_busy:
        b_shift = roster.schedule[target_date][b].shift
        clear_form = None
        clear_helper = None
        clear_ov: dict[str, dict[date, str]] = {}
        if b_shift in {"10-6", "1-9"}:
            for c in helpers:
                if c == b:
                    continue
                if b_shift == "10-6":
                    clear_form = _build_form(roster, b, c, [(target_date, "9-5", "10-6")])
                    clear_helper = c
                    clear_ov = {c: {target_date: "10-6"}}
                    break
                for d_bc in candidate_dates:
                    if d_bc == target_date or d_bc.weekday() >= 5 or d_bc in roster.ph_dates:
                        continue
                    if _staff_can_swap_day(roster, c, d_bc, "1-9") and _staff_can_swap_day(roster, b, d_bc, "9-5"):
                        clear_form = _build_form(roster, b, c, [(target_date, "9-5", "1-9"), (d_bc, "1-9", "9-5")])
                        clear_helper = c
                        clear_ov = {b: {d_bc: "1-9"}, c: {target_date: "1-9", d_bc: "9-5"}}
                        break
                if clear_form:
                    break
        elif b_shift in {"9-6", "9-6:36pm"}:
            for c in helpers:
                if c == b:
                    continue
                for d_bc in candidate_dates:
                    if d_bc == target_date or d_bc.weekday() >= 5 or d_bc in roster.ph_dates:
                        continue
                    if _staff_can_swap_day(roster, c, d_bc, b_shift) and _staff_can_swap_day(roster, b, d_bc, "9-5"):
                        clear_form = _build_form(roster, b, c, [(target_date, "9-5", b_shift), (d_bc, b_shift, "9-5")])
                        clear_helper = c
                        clear_ov = {b: {d_bc: b_shift}, c: {target_date: b_shift, d_bc: "9-5"}}
                        break
                if clear_form:
                    break

        if not clear_form or not clear_helper:
            continue

        if shift_code == "10-6":
            f2 = SwapForm(
                orig_staff=canon,
                partner_staff=b,
                rows=[SwapRow(target_date, canon, "10-6", "9-5", 8.0, b, "9-5", "10-6", 8.0)],
                orig_total_before=8.0, orig_total_after=8.0,
                partner_total_before=8.0, partner_total_after=8.0,
                hours_balanced=True,
            )
            ov = {
                canon: {target_date: "9-5"},
                b: {**clear_ov.get(b, {}), target_date: "10-6"},
                clear_helper: clear_ov[clear_helper],
            }
            opt = _validate_and_make_option(
                roster=roster,
                level=2,
                category="two_step_chain",
                target_date=target_date,
                forms=[clear_form, f2],
                overrides_by_staff=ov,
                payback_dates=[],
                prefer=prefer_set,
                summary=f"2-step chain via {clear_helper} & {b}: Step 1 {clear_helper} covers {b}'s {b_shift} on {target_date.isoformat()}; Step 2 {b} takes your 10-6.",
            )
            if opt:
                out.append(opt)
        else:
            for d2 in candidate_dates:
                if d2 == target_date or d2.weekday() >= 5 or d2 in roster.ph_dates:
                    continue
                if d2 in clear_ov.get(b, {}):
                    continue
                if not (_staff_can_swap_day(roster, b, d2, shift_code) and _staff_can_swap_day(roster, canon, d2, "9-5")):
                    continue
                h_sh = SHIFT_HOURS[shift_code]
                f2 = SwapForm(
                    orig_staff=canon,
                    partner_staff=b,
                    rows=[
                        SwapRow(target_date, canon, shift_code, "9-5", h_sh, b, "9-5", shift_code, 8.0),
                        SwapRow(d2, canon, "9-5", shift_code, 8.0, b, shift_code, "9-5", h_sh),
                    ],
                    orig_total_before=h_sh + 8.0, orig_total_after=8.0 + h_sh,
                    partner_total_before=8.0 + h_sh, partner_total_after=h_sh + 8.0,
                    hours_balanced=True,
                )
                ov = {
                    canon: {target_date: "9-5", d2: shift_code},
                    b: {**clear_ov.get(b, {}), target_date: shift_code, d2: "9-5"},
                    clear_helper: clear_ov[clear_helper],
                }
                opt = _validate_and_make_option(
                    roster=roster,
                    level=2,
                    category="two_step_chain",
                    target_date=target_date,
                    forms=[clear_form, f2],
                    overrides_by_staff=ov,
                    payback_dates=[d2],
                    prefer=prefer_set,
                    summary=(
                        f"2-step chain via {clear_helper} & {b}: Step 1 {clear_helper} clears {b}'s {b_shift} on {target_date.isoformat()}; "
                        f"Step 2 reciprocal {shift_code} swap with {b} ({target_date.isoformat()} ↔ {d2.isoformat()})."
                    ),
                )
                if opt:
                    out.append(opt)
                    break

    if max_level >= 3 and shift_code == "9-6:36pm":
        cutoff = _published_roster_cutoff(roster)
        wknd_dates = [
            d for d in candidate_dates
            if d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
            and (cutoff is None or d <= cutoff)
        ]
        l3_added = 0
        for p in sorted(candidates, key=lambda x: (x not in prefer_set, x)):
            if not _staff_can_swap_day(roster, p, target_date, "9-5"):
                continue
            extra_9636 = [
                d for d in candidate_dates
                if d != target_date and d.weekday() < 5 and d not in roster.ph_dates
                and _staff_can_swap_day(roster, canon, d, "9-6:36pm")
                and _staff_can_swap_day(roster, p, d, "9-5")
            ]
            if len(extra_9636) < 4:
                continue
            extra_9636.sort(key=lambda d: (abs((d - target_date).days), d))
            five_days = [target_date] + extra_9636[:4]
            base_legs = [(d, "9-5", "9-6:36pm") for d in five_days]
            base_c_ov = {d: "9-5" for d in five_days}
            base_p_ov = {d: "9-6:36pm" for d in five_days}
            matched_p = False

            for dw in wknd_dates:
                pr = roster.schedule[dw][p]
                if not (pr.is_available_for_work and pr.shift in {"9-5", "1-9"} and abs(pr.hours - 8.0) < 1e-6):
                    continue
                if not _staff_can_swap_day(roster, canon, dw, "Off"):
                    continue
                form_l3 = _build_form(roster, canon, p, base_legs + [(dw, pr.shift, "Off")])
                opt_l3 = _validate_and_make_option(
                    roster=roster,
                    level=3,
                    category="level3_multiday_9636_bridge",
                    target_date=target_date,
                    forms=[form_l3],
                    overrides_by_staff={canon: {**base_c_ov, dw: pr.shift}, p: {**base_p_ov, dw: "Off"}},
                    payback_dates=extra_9636[:4] + [dw],
                    prefer=prefer_set,
                    summary=(
                        f"Multi-day 9-6:36pm combo with {p}: {p} covers five 9-6:36pm shifts ({', '.join(d.strftime('%d/%m') for d in five_days)}, 48h); "
                        f"you cover five 9-5s (40h) + {p}'s {dw.isoformat()} {pr.shift} (8h)."
                    ),
                )
                if opt_l3:
                    out.append(opt_l3)
                    l3_added += 1
                    matched_p = True
                    break

            if not matched_p:
                p_4h = [
                    dw for dw in wknd_dates
                    if _staff_can_swap_day(roster, p, dw, "9-1") and _staff_can_swap_day(roster, canon, dw, "Off")
                ]
                for i in range(len(p_4h)):
                    for j in range(i + 1, len(p_4h)):
                        d1, d2 = p_4h[i], p_4h[j]
                        form_l3 = _build_form(roster, canon, p, base_legs + [(d1, "9-1", "Off"), (d2, "9-1", "Off")])
                        opt_l3 = _validate_and_make_option(
                            roster=roster,
                            level=3,
                            category="level3_multiday_9636_bridge",
                            target_date=target_date,
                            forms=[form_l3],
                            overrides_by_staff={
                                canon: {**base_c_ov, d1: "9-1", d2: "9-1"},
                                p: {**base_p_ov, d1: "Off", d2: "Off"},
                            },
                            payback_dates=extra_9636[:4] + [d1, d2],
                            prefer=prefer_set,
                            summary=(
                                f"Multi-day 9-6:36pm combo with {p}: {p} covers five 9-6:36pm shifts ({', '.join(d.strftime('%d/%m') for d in five_days)}, 48h); "
                                f"you cover five 9-5s (40h) + two 9-1 shifts ({d1.strftime('%d/%m')}, {d2.strftime('%d/%m')}, 8h)."
                            ),
                        )
                        if opt_l3:
                            out.append(opt_l3)
                            l3_added += 1
                            matched_p = True
                            break
                    if matched_p:
                        break
            if l3_added >= MAX_LEVEL3_9636_OPTIONS:
                break

    return out


def _find_sr_creator_step(
    roster: RosterData,
    staff_needing_sr: str,
    origin_date: date,
    candidates: list[str],
    candidate_dates: list[date],
    existing_ov: dict[date, str],
    excluded_staff: set[str],
) -> tuple[str, date, date, SwapForm, dict[str, dict[date, str]]] | None:
    win_start, win_end = _sr_window_bounds(origin_date)
    origin_wk_mon = origin_date - timedelta(days=origin_date.weekday())
    cutoff = _published_roster_cutoff(roster)
    wknd_pool = [
        d for d in candidate_dates
        if d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
        and (cutoff is None or d <= cutoff)
    ]

    sr_window_wknds = [
        d for d in wknd_pool
        if win_start <= d <= win_end
        and (d - timedelta(days=d.weekday())) != origin_wk_mon
        and d not in existing_ov
    ]

    for d_clear in sr_window_wknds:
        rec = roster.schedule[d_clear][staff_needing_sr]
        if not rec.is_available_for_work or rec.shift not in WEEKEND_SHIFTS:
            continue
        wk_mon = d_clear - timedelta(days=d_clear.weekday())
        wk_days = [wk_mon + timedelta(days=i) for i in range(7)]
        if (wk_mon + timedelta(days=5)) not in roster.schedule or (wk_mon + timedelta(days=6)) not in roster.schedule:
            continue
        rest_if_cleared = sum(
            1 for wd in wk_days
            if wd in roster.schedule and _is_true_rest_day(
                roster,
                staff_needing_sr,
                wd,
                "Off" if wd == d_clear else existing_ov.get(wd, roster.schedule[wd][staff_needing_sr].shift),
            )
        )
        if rest_if_cleared < 2:
            continue

        clear_sh = rec.shift
        clear_h = rec.hours
        for helper in candidates:
            if helper == staff_needing_sr or helper in excluded_staff:
                continue
            if not _staff_can_swap_day(roster, helper, d_clear, "Off"):
                continue
            for d_pay in wknd_pool:
                if d_pay == d_clear or d_pay in existing_ov:
                    continue
                if (d_pay - timedelta(days=d_pay.weekday())) in {wk_mon, origin_wk_mon}:
                    continue
                h_rec = roster.schedule[d_pay][helper]
                if not h_rec.is_available_for_work or h_rec.shift not in WEEKEND_SHIFTS:
                    continue
                if abs(h_rec.hours - clear_h) > 1e-6:
                    continue
                if not _staff_can_swap_day(roster, staff_needing_sr, d_pay, "Off"):
                    continue
                test_need_ov = {**existing_ov, d_clear: "Off", d_pay: h_rec.shift}
                ok_n, _, _ = check_consecutive_days(roster, staff_needing_sr, test_need_ov, list(test_need_ov.keys()))
                if not ok_n:
                    continue
                helper_ov = {d_clear: clear_sh, d_pay: "Off"}
                ok_h, _, _ = check_consecutive_days(roster, helper, helper_ov, [d_clear, d_pay])
                if not ok_h:
                    continue
                form_sr = _build_form(
                    roster,
                    staff_needing_sr,
                    helper,
                    [(d_clear, "Off", clear_sh), (d_pay, h_rec.shift, "Off")],
                )
                return helper, d_clear, d_pay, form_sr, {
                    staff_needing_sr: {d_clear: "Off", d_pay: h_rec.shift},
                    helper: helper_ov,
                }
    return None


def _find_three_party_hour_bridge(
    roster: RosterData,
    staff_owing: str,
    staff_owed: str,
    gap_h: float,
    candidates: list[str],
    candidate_dates: list[date],
    base_ov_by_staff: dict[str, dict[date, str]],
) -> tuple[str, date, date, str, str, SwapForm, SwapForm, dict[str, dict[date, str]]] | None:
    cutoff = _published_roster_cutoff(roster)
    wknd_dates = [
        d for d in candidate_dates
        if d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
        and (cutoff is None or d <= cutoff)
    ]
    owing_base = base_ov_by_staff.get(staff_owing, {})
    owed_base = base_ov_by_staff.get(staff_owed, {})

    def _eff_owed_shift(d: date) -> tuple[bool, str, float]:
        if d in owed_base:
            sh = owed_base[d]
            if sh in WEEKEND_SHIFTS:
                h = shift_hours(sh, d in roster.ph_dates, d in roster.sat_ph_sundays)
                return True, sh, h
            return False, sh, 0.0
        rec = roster.schedule[d][staff_owed]
        if rec.is_available_for_work and rec.shift in WEEKEND_SHIFTS:
            return True, rec.shift, rec.hours
        return False, rec.shift, 0.0

    def _eff_owing_is_off(d: date) -> bool:
        if d in owing_base:
            return owing_base[d] == "Off"
        return _staff_can_swap_day(roster, staff_owing, d, "Off")

    owed_shifts: list[tuple[date, str]] = []
    for d in wknd_dates:
        ok_sh, sh, h = _eff_owed_shift(d)
        if ok_sh and abs(h - gap_h) < 1e-6:
            owed_shifts.append((d, sh))
    if not owed_shifts:
        return None

    for helper in candidates:
        if helper in {staff_owing, staff_owed}:
            continue
        helper_shifts = [
            (d, roster.schedule[d][helper].shift)
            for d in wknd_dates
            if roster.schedule[d][helper].is_available_for_work
            and roster.schedule[d][helper].shift in WEEKEND_SHIFTS
            and abs(roster.schedule[d][helper].hours - gap_h) < 1e-6
            and _eff_owing_is_off(d)
        ]
        if not helper_shifts:
            continue
        for d_take, take_sh in helper_shifts:
            for d_give, give_sh in owed_shifts:
                if d_give == d_take:
                    continue
                if not _staff_can_swap_day(roster, helper, d_give, "Off"):
                    continue
                helper_ov = {d_take: "Off", d_give: give_sh}
                ok_h, _, _ = check_consecutive_days(roster, helper, helper_ov, [d_take, d_give])
                if not ok_h:
                    continue
                owing_ov = {**owing_base, d_take: take_sh}
                ok_ow, _, _ = check_consecutive_days(roster, staff_owing, owing_ov, list(owing_ov.keys()))
                if not ok_ow:
                    continue
                owed_ov = {**owed_base, d_give: "Off"}
                ok_od, _, _ = check_consecutive_days(roster, staff_owed, owed_ov, list(owed_ov.keys()))
                if not ok_od:
                    continue
                take_h = shift_hours(take_sh, d_take in roster.ph_dates, d_take in roster.sat_ph_sundays)
                give_h = shift_hours(give_sh, d_give in roster.ph_dates, d_give in roster.sat_ph_sundays)
                f_owing_c = SwapForm(
                    orig_staff=staff_owing,
                    partner_staff=helper,
                    rows=[SwapRow(d_take, staff_owing, "Off", take_sh, 0.0, helper, take_sh, "Off", take_h)],
                    orig_total_before=0.0,
                    orig_total_after=take_h,
                    partner_total_before=take_h,
                    partner_total_after=0.0,
                    hours_balanced=False,
                )
                f_owed_c = SwapForm(
                    orig_staff=staff_owed,
                    partner_staff=helper,
                    rows=[SwapRow(d_give, staff_owed, give_sh, "Off", give_h, helper, "Off", give_sh, 0.0)],
                    orig_total_before=give_h,
                    orig_total_after=0.0,
                    partner_total_before=0.0,
                    partner_total_after=give_h,
                    hours_balanced=False,
                )
                return (
                    helper,
                    d_take,
                    d_give,
                    take_sh,
                    give_sh,
                    f_owing_c,
                    f_owed_c,
                    {
                        staff_owing: {d_take: take_sh},
                        staff_owed: {d_give: "Off"},
                        helper: helper_ov,
                    },
                )
    return None


def _find_multiday_96_bridge(
    roster: RosterData,
    staff_owing: str,
    staff_owed: str,
    gap_h: float,
    candidate_dates: list[date],
    occupied_dates: set[date],
) -> list[tuple[date, str, str]] | None:
    count = int(round(gap_h))
    if count <= 0 or count > 6 or abs(gap_h - count) > 1e-6:
        return None
    legs: list[tuple[date, str, str]] = []
    for d in candidate_dates:
        if d in occupied_dates or d.weekday() >= 5 or d in roster.ph_dates:
            continue
        if _staff_can_swap_day(roster, staff_owed, d, "9-6") and _staff_can_swap_day(roster, staff_owing, d, "9-5"):
            legs.append((d, "9-6", "9-5"))
            if len(legs) == count:
                return legs
    return None


def _solve_night_block(
    roster: RosterData,
    canon: str,
    d_night: date,
    d_sleep: date,
    candidates: list[str],
    candidate_dates: list[date],
    prefer_set: set[str],
    eff_today: date,
    max_level: int = 2,
) -> tuple[list[SwapOption], list[dict]]:
    out: list[SwapOption] = []
    fallbacks: list[dict] = []
    h1 = shift_hours("Night", d_night in roster.ph_dates, d_night in roster.sat_ph_sundays)
    h2 = shift_hours("Sleeping", d_sleep in roster.ph_dates, d_sleep in roster.sat_ph_sundays)
    total_h = h1 + h2
    pat_cls = _night_pattern_class(d_night)
    cutoff = _published_roster_cutoff(roster)
    wknd_dates = [
        d for d in candidate_dates
        if d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
        and (cutoff is None or d <= cutoff)
    ]

    if total_h == 0.0:
        for p in candidates:
            if not (_staff_can_swap_day(roster, p, d_night, "Off") and _staff_can_swap_day(roster, p, d_sleep, "Off")):
                continue
            form = _build_form(roster, canon, p, [(d_night, "Off", "Night"), (d_sleep, "Off", "Sleeping")])
            ov = {canon: {d_night: "Off", d_sleep: "Off"}, p: {d_night: "Night", d_sleep: "Sleeping"}}
            opt = _validate_and_make_option(
                roster=roster,
                level=0,
                category="ph_giveaway",
                target_date=d_night,
                forms=[form],
                overrides_by_staff=ov,
                payback_dates=[],
                prefer=prefer_set,
                summary=f"Give 0h Night+Sleeping ({d_night.isoformat()}–{d_sleep.isoformat()}) to {p} ({p} earns AH/SR).",
            )
            if opt:
                out.append(opt)
        return out, fallbacks

    if abs(total_h - 12.0) < 1e-6:
        for p in candidates:
            r1 = roster.schedule[d_night][p]
            r2 = roster.schedule[d_sleep][p]
            if not (r1.is_available_for_work and r2.is_available_for_work):
                continue
            if r1.shift in {"Night", "Sleeping"} or r2.shift in {"Night", "Sleeping"}:
                continue
            if abs((r1.hours + r2.hours) - 12.0) < 1e-6:
                form = _build_form(roster, canon, p, [(d_night, r1.shift, "Night"), (d_sleep, r2.shift, "Sleeping")])
                ov = {canon: {d_night: r1.shift, d_sleep: r2.shift}, p: {d_night: "Night", d_sleep: "Sleeping"}}
                opt = _validate_and_make_option(
                    roster=roster,
                    level=1,
                    category="equal_hour_night_combo",
                    target_date=d_night,
                    forms=[form],
                    overrides_by_staff=ov,
                    payback_dates=[],
                    prefer=prefer_set,
                    summary=(
                        f"Same-dates 12h non-Night combo with {p}: {p} covers {d_night.isoformat()}–{d_sleep.isoformat()} Night+Sleeping (12h), "
                        f"you cover {p}'s {r1.shift} + {r2.shift} (12h)."
                    ),
                )
                if opt:
                    out.append(opt)

    l2_added = 0
    l3_added = 0
    ordered_candidates = sorted(candidates, key=lambda x: (x not in prefer_set, x))

    for d2_n in candidate_dates:
        d2_s = d2_n + timedelta(days=1)
        if d2_n == d_night or d2_n < eff_today or d2_s not in roster.schedule:
            continue
        if abs((d2_n - d_night).days) <= 1:
            continue
        c_h1 = shift_hours("Night", d2_n in roster.ph_dates, d2_n in roster.sat_ph_sundays)
        c_h2 = shift_hours("Sleeping", d2_s in roster.ph_dates, d2_s in roster.sat_ph_sundays)
        if abs(c_h1 - h1) > 1e-6 or abs(c_h2 - h2) > 1e-6:
            continue
        if total_h == 12.0 and _night_pattern_class(d2_n) != pat_cls:
            continue

        for p in ordered_candidates:
            if not (_staff_can_swap_day(roster, p, d2_n, "Night") and _staff_can_swap_day(roster, p, d2_s, "Sleeping")):
                continue
            p_released_sr = (
                _released_sr_dates(roster, p, {d2_n: "Off", d2_s: "Off"})
                if d2_n.weekday() == calendar.SATURDAY
                else set()
            )
            p_work = _clone_roster_with_released_sr(roster, p, p_released_sr) if p_released_sr else roster
            p_r1 = p_work.schedule[d_night][p]
            p_r2 = p_work.schedule[d_sleep][p]
            a_r1 = p_work.schedule[d2_n][canon]
            a_r2 = p_work.schedule[d2_s][canon]
            if not (p_r1.is_available_for_work and p_r2.is_available_for_work and a_r1.is_available_for_work and a_r2.is_available_for_work):
                continue
            if any(x.shift in {"Night", "Sleeping"} for x in (p_r1, p_r2, a_r1, a_r2)):
                continue

            hour_diff = (p_r1.hours + p_r2.hours) - (a_r1.hours + a_r2.hours)
            base_legs = [
                (d_night, p_r1.shift, "Night"),
                (d_sleep, p_r2.shift, "Sleeping"),
                (d2_n, "Night", a_r1.shift),
                (d2_s, "Sleeping", a_r2.shift),
            ]
            base_canon_ov = {d_night: p_r1.shift, d_sleep: p_r2.shift, d2_n: "Night", d2_s: "Sleeping"}
            base_p_ov = {d_night: "Night", d_sleep: "Sleeping", d2_n: a_r1.shift, d2_s: a_r2.shift}

            if abs(hour_diff) < 1e-6:
                form = _build_form(p_work, canon, p, base_legs)
                ov = {canon: base_canon_ov, p: base_p_ov}
                opt = _validate_and_make_option(
                    roster=p_work,
                    level=1,
                    category="reciprocal_night_block",
                    target_date=d_night,
                    forms=[form],
                    overrides_by_staff=ov,
                    payback_dates=[d2_n],
                    prefer=prefer_set,
                    summary=(
                        f"Reciprocal Night+Sleeping swap with {p}: {p} covers {d_night.isoformat()}–{d_sleep.isoformat()} ({int(h1)}+{int(h2)}h), "
                        f"you cover {p}'s {d2_n.isoformat()}–{d2_s.isoformat()} ({int(c_h1)}+{int(c_h2)}h)."
                    ),
                )
                if opt:
                    out.append(opt)
                    continue

                if max_level >= 2 and l2_added < MAX_LEVEL2_NIGHT_OPTIONS:
                    ok_c, msgs_c, _ = check_consecutive_days(p_work, canon, base_canon_ov, list(base_canon_ov.keys()))
                    ok_p, msgs_p, _ = check_consecutive_days(p_work, p, base_p_ov, list(base_p_ov.keys()))
                    sr_fail_c = (not ok_c) and all("confirmed spare Day Off" in m for m in msgs_c)
                    sr_fail_p = (not ok_p) and all("confirmed spare Day Off" in m for m in msgs_p)
                    if (sr_fail_c or ok_c) and (sr_fail_p or ok_p) and (sr_fail_c or sr_fail_p):
                        extra_forms: list[SwapForm] = []
                        merged_ov: dict[str, dict[date, str]] = {canon: dict(base_canon_ov), p: dict(base_p_ov)}
                        extra_notes: list[str] = []
                        extra_paybacks: list[date] = [d2_n]
                        used_helpers: set[str] = {canon, p}
                        feasible = True
                        if sr_fail_p:
                            step_p = _find_sr_creator_step(p_work, p, d_night, ordered_candidates, candidate_dates, merged_ov[p], used_helpers)
                            if step_p:
                                h_p, dc_p, dp_p, f_p, ov_p = step_p
                                extra_forms.append(f_p)
                                merged_ov[p].update(ov_p[p])
                                merged_ov[h_p] = ov_p[h_p]
                                used_helpers.add(h_p)
                                extra_paybacks.append(dp_p)
                                extra_notes.append(f"{h_p} covers {p}'s {dc_p.isoformat()} to create SR Day Off (payback {dp_p.isoformat()})")
                            else:
                                feasible = False
                        if feasible and sr_fail_c:
                            step_c = _find_sr_creator_step(p_work, canon, d2_n, ordered_candidates, candidate_dates, merged_ov[canon], used_helpers)
                            if step_c:
                                h_c, dc_c, dp_c, f_c, ov_c = step_c
                                extra_forms.append(f_c)
                                merged_ov[canon].update(ov_c[canon])
                                merged_ov[h_c] = ov_c[h_c]
                                extra_paybacks.append(dp_c)
                                extra_notes.append(f"{h_c} covers your {dc_c.isoformat()} to create SR Day Off (payback {dp_c.isoformat()})")
                            else:
                                feasible = False
                        if feasible and extra_forms:
                            opt_sr = _validate_and_make_option(
                                roster=p_work,
                                level=2,
                                category="night_sr_dayoff_chain",
                                target_date=d_night,
                                forms=extra_forms + [form],
                                overrides_by_staff=merged_ov,
                                payback_dates=extra_paybacks,
                                prefer=prefer_set,
                                summary=(
                                    f"Multi-step Night+Sleeping + SR Day Off swap with {p}: "
                                    f"{'; '.join(extra_notes)}; then swap {d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()}."
                                ),
                            )
                            if opt_sr:
                                out.append(opt_sr)
                                l2_added += 1
                                continue
                        elif any("unpublished future roster" in m for m in msgs_c + msgs_p):
                            fallbacks.append({
                                "category": "pending_next_roster_fallback",
                                "partner": p,
                                "dates": [d_night.isoformat(), d_sleep.isoformat(), d2_n.isoformat(), d2_s.isoformat()],
                                "reason": "30-day SR window extends into unpublished future roster month",
                                "verified": False,
                            })
                continue

            if p_r1.shift == "9-9" and a_r1.shift == "Off" and a_r2.shift == "Off" and max_level >= 2 and l2_added < MAX_LEVEL2_NIGHT_OPTIONS:
                f_main_99 = SwapForm(
                    orig_staff=canon,
                    partner_staff=p,
                    rows=[
                        SwapRow(d_night, canon, "Night", "Off", h1, p, "Off", "Night", 0.0),
                        SwapRow(d_sleep, canon, "Sleeping", "Off", h2, p, "Off", "Sleeping", 0.0),
                        SwapRow(d2_n, canon, "Off", "Night", 0.0, p, "Night", "Off", c_h1),
                        SwapRow(d2_s, canon, "Off", "Sleeping", 0.0, p, "Sleeping", "Off", c_h2),
                    ],
                    orig_total_before=12.0, orig_total_after=12.0,
                    partner_total_before=12.0, partner_total_after=12.0,
                    hours_balanced=True,
                )
                for helper in ordered_candidates:
                    if helper in {canon, p}:
                        continue
                    if not _staff_can_swap_day(p_work, helper, d_night, "Off"):
                        continue
                    helper_matched = False
                    for d_h in wknd_dates:
                        if d_h in {d_night, d_sleep, d2_n, d2_s}:
                            continue
                        h_rec = p_work.schedule[d_h][helper]
                        if not h_rec.is_available_for_work or h_rec.shift != "9-9":
                            continue
                        if not _staff_can_swap_day(p_work, p, d_h, "Off"):
                            continue
                        f_clear = _build_form(p_work, p, helper, [(d_night, "Off", "9-9"), (d_h, "9-9", "Off")])
                        ov_clr = {
                            canon: {d_night: "Off", d_sleep: "Off", d2_n: "Night", d2_s: "Sleeping"},
                            p: {d_night: "Night", d_sleep: "Sleeping", d2_n: "Off", d2_s: "Off", d_h: "9-9"},
                            helper: {d_night: "9-9", d_h: "Off"},
                        }
                        opt_clr = _validate_and_make_option(
                            roster=p_work,
                            level=2,
                            category="night_helper_clear",
                            target_date=d_night,
                            forms=[f_clear, f_main_99],
                            overrides_by_staff=ov_clr,
                            payback_dates=[d2_n, d_h],
                            prefer=prefer_set,
                            summary=(
                                f"2-step Night swap via {helper} & {p}: Step 1 {helper} swaps {p}'s {d_night.isoformat()} 9-9 with {d_h.isoformat()}; "
                                f"Step 2 reciprocal Night+Sleeping swap ({d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()})."
                            ),
                        )
                        if opt_clr:
                            out.append(opt_clr)
                            l2_added += 1
                            helper_matched = True
                            break
                    if not helper_matched and l2_added < MAX_LEVEL2_NIGHT_OPTIONS:
                        h8_list = [
                            (d, p_work.schedule[d][helper].shift)
                            for d in wknd_dates
                            if d not in {d_night, d_sleep, d2_n, d2_s}
                            and p_work.schedule[d][helper].is_available_for_work
                            and p_work.schedule[d][helper].shift in WEEKEND_SHIFTS
                            and abs(p_work.schedule[d][helper].hours - 8.0) < 1e-6
                            and _staff_can_swap_day(p_work, p, d, "Off")
                        ]
                        h4_list = [
                            (d, p_work.schedule[d][helper].shift)
                            for d in wknd_dates
                            if d not in {d_night, d_sleep, d2_n, d2_s}
                            and p_work.schedule[d][helper].is_available_for_work
                            and p_work.schedule[d][helper].shift in WEEKEND_SHIFTS
                            and abs(p_work.schedule[d][helper].hours - 4.0) < 1e-6
                            and _staff_can_swap_day(p_work, p, d, "Off")
                        ]
                        for d8, sh8 in h8_list:
                            for d4, sh4 in h4_list:
                                if d8 == d4:
                                    continue
                                f_clear = _build_form(
                                    p_work,
                                    p,
                                    helper,
                                    [(d_night, "Off", "9-9"), (d8, sh8, "Off"), (d4, sh4, "Off")],
                                )
                                ov_clr = {
                                    canon: {d_night: "Off", d_sleep: "Off", d2_n: "Night", d2_s: "Sleeping"},
                                    p: {d_night: "Night", d_sleep: "Sleeping", d2_n: "Off", d2_s: "Off", d8: sh8, d4: sh4},
                                    helper: {d_night: "9-9", d8: "Off", d4: "Off"},
                                }
                                opt_clr = _validate_and_make_option(
                                    roster=p_work,
                                    level=2,
                                    category="night_helper_clear",
                                    target_date=d_night,
                                    forms=[f_clear, f_main_99],
                                    overrides_by_staff=ov_clr,
                                    payback_dates=[d2_n, d8, d4],
                                    prefer=prefer_set,
                                    summary=(
                                        f"2-step Night swap via {helper} & {p}: Step 1 {helper} takes {p}'s {d_night.isoformat()} 9-9 (12h) "
                                        f"for {d8.isoformat()} {sh8} + {d4.isoformat()} {sh4}; "
                                        f"Step 2 reciprocal Night+Sleeping swap ({d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()})."
                                    ),
                                )
                                if opt_clr:
                                    out.append(opt_clr)
                                    l2_added += 1
                                    helper_matched = True
                                    break
                            if helper_matched:
                                break
                    if l2_added >= MAX_LEVEL2_NIGHT_OPTIONS:
                        break
                continue

            if abs(hour_diff) not in {4.0, 8.0}:
                continue

            gap_mag = abs(hour_diff)
            canon_owes_p = hour_diff < 0
            occupied = {d_night, d_sleep, d2_n, d2_s}
            found_l1_bridge = False
            for d_bal in wknd_dates:
                if d_bal in occupied:
                    continue
                if canon_owes_p:
                    if not (_staff_can_swap_day(p_work, canon, d_bal, "Off") and p_work.schedule[d_bal][p].is_available_for_work and abs(p_work.schedule[d_bal][p].hours - gap_mag) < 1e-6 and p_work.schedule[d_bal][p].shift in WEEKEND_SHIFTS):
                        continue
                    b_sh = p_work.schedule[d_bal][p].shift
                    bal_leg = (d_bal, b_sh, "Off")
                    c_ov = {**base_canon_ov, d_bal: b_sh}
                    p_ov = {**base_p_ov, d_bal: "Off"}
                else:
                    if not (_staff_can_swap_day(p_work, p, d_bal, "Off") and p_work.schedule[d_bal][canon].is_available_for_work and abs(p_work.schedule[d_bal][canon].hours - gap_mag) < 1e-6 and p_work.schedule[d_bal][canon].shift in WEEKEND_SHIFTS):
                        continue
                    c_sh = p_work.schedule[d_bal][canon].shift
                    bal_leg = (d_bal, "Off", c_sh)
                    c_ov = {**base_canon_ov, d_bal: "Off"}
                    p_ov = {**base_p_ov, d_bal: c_sh}
                form_b = _build_form(p_work, canon, p, base_legs + [bal_leg])
                opt_b = _validate_and_make_option(
                    roster=p_work,
                    level=1,
                    category="reciprocal_night_with_bridge",
                    target_date=d_night,
                    forms=[form_b],
                    overrides_by_staff={canon: c_ov, p: p_ov},
                    payback_dates=[d2_n, d_bal],
                    prefer=prefer_set,
                    summary=(
                        f"Reciprocal Night+Sleeping swap with {p} + {int(gap_mag)}h balance on {d_bal.isoformat()}: "
                        f"{d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()}."
                    ),
                )
                if opt_b:
                    out.append(opt_b)
                    found_l1_bridge = True
                    break
            if found_l1_bridge:
                continue

            found_l2_bridge = False
            if max_level >= 2 and l2_added < MAX_LEVEL2_NIGHT_OPTIONS:
                owing = canon if canon_owes_p else p
                owed = p if canon_owes_p else canon
                bridge = _find_three_party_hour_bridge(
                    p_work,
                    owing,
                    owed,
                    gap_mag,
                    ordered_candidates,
                    candidate_dates,
                    {canon: base_canon_ov, p: base_p_ov},
                )
                if bridge:
                    helper, d_take, d_give, take_sh, give_sh, f_ow_c, f_od_c, ov_br = bridge
                    f_main_raw = _build_form(p_work, canon, p, base_legs)
                    ov_3p = {
                        canon: {**base_canon_ov, **ov_br.get(canon, {})},
                        p: {**base_p_ov, **ov_br.get(p, {})},
                        helper: ov_br[helper],
                    }
                    opt_3p = _validate_and_make_option(
                        roster=p_work,
                        level=2,
                        category="three_party_hour_bridge",
                        target_date=d_night,
                        forms=[f_main_raw, f_ow_c, f_od_c],
                        overrides_by_staff=ov_3p,
                        payback_dates=[d2_n, d_take, d_give],
                        prefer=prefer_set,
                        summary=(
                            f"3-staff Night swap ({p} & {helper}): swap {d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()} with {p}, "
                            f"and balance {int(gap_mag)}h via {helper} ({d_take.isoformat()} {take_sh} / {d_give.isoformat()} {give_sh})."
                        ),
                        allow_cycle_balance=True,
                    )
                    if opt_3p:
                        out.append(opt_3p)
                        l2_added += 1
                        found_l2_bridge = True

            found_l3_bridge = False
            if not found_l2_bridge and max_level >= 3 and l3_added < MAX_LEVEL3_OPTIONS and abs(gap_mag - 4.0) < 1e-6:
                owing = canon if canon_owes_p else p
                owed = p if canon_owes_p else canon
                legs_96 = _find_multiday_96_bridge(p_work, owing, owed, gap_mag, candidate_dates, occupied)
                if legs_96:
                    extra_legs = [
                        (d, oa, pa) if canon_owes_p else (d, pa, oa)
                        for d, oa, pa in legs_96
                    ]
                    form_l3 = _build_form(p_work, canon, p, base_legs + extra_legs)
                    c_ov3 = dict(base_canon_ov)
                    p_ov3 = dict(base_p_ov)
                    for d, oa, pa in extra_legs:
                        c_ov3[d] = oa
                        p_ov3[d] = pa
                    opt_l3 = _validate_and_make_option(
                        roster=p_work,
                        level=3,
                        category="level3_multiday_96_bridge",
                        target_date=d_night,
                        forms=[form_l3],
                        overrides_by_staff={canon: c_ov3, p: p_ov3},
                        payback_dates=[d2_n] + [d for d, _, _ in extra_legs],
                        prefer=prefer_set,
                        summary=(
                            f"Multi-day Night swap with {p}: {d_night.isoformat()}–{d_sleep.isoformat()} ↔ {d2_n.isoformat()}–{d2_s.isoformat()}, "
                            f"balancing 4h via four weekday 9-6 ↔ 9-5 swaps ({', '.join(d.strftime('%d/%m') for d, _, _ in extra_legs)})."
                        ),
                    )
                    if opt_l3:
                        out.append(opt_l3)
                        l3_added += 1
                        found_l3_bridge = True

            if not found_l2_bridge and not found_l3_bridge:
                ok_c, _, _ = check_consecutive_days(p_work, canon, base_canon_ov, list(base_canon_ov.keys()))
                ok_p, _, _ = check_consecutive_days(p_work, p, base_p_ov, list(base_p_ov.keys()))
                if ok_c and ok_p:
                    fallbacks.append({
                        "category": "pending_next_roster_fallback",
                        "partner": p,
                        "dates": [d_night.isoformat(), d_sleep.isoformat(), d2_n.isoformat(), d2_s.isoformat()],
                        "hour_gap": hour_diff,
                        "reason": f"Rest & SR pass; {int(gap_mag)}h hour gap cannot close in current published roster (defer to next roster)",
                        "verified": False,
                    })

    return out, fallbacks


def _solve_weekend_shift(
    roster: RosterData,
    canon: str,
    target_date: date,
    shift_code: str,
    candidates: list[str],
    candidate_dates: list[date],
    prefer_set: set[str],
    max_level: int = 2,
) -> list[SwapOption]:
    out: list[SwapOption] = []
    sh_h = SHIFT_HOURS[shift_code]
    wknd_dates = [
        d for d in candidate_dates
        if d != target_date and d.weekday() >= 5 and d not in roster.ph_dates and d not in roster.sat_ph_sundays
    ]

    for p in candidates:
        if not _staff_can_swap_day(roster, p, target_date, "Off"):
            continue
        for d2 in wknd_dates:
            p_rec = roster.schedule[d2][p]
            if not p_rec.is_available_for_work or p_rec.shift not in WEEKEND_SHIFTS:
                continue
            if abs(p_rec.hours - sh_h) > 1e-6:
                continue
            if not _staff_can_swap_day(roster, canon, d2, "Off"):
                continue
            form = _build_form(roster, canon, p, [(target_date, "Off", shift_code), (d2, p_rec.shift, "Off")])
            ov = {canon: {target_date: "Off", d2: p_rec.shift}, p: {target_date: shift_code, d2: "Off"}}
            opt = _validate_and_make_option(
                roster=roster,
                level=1,
                category="reciprocal_weekend_1for1",
                target_date=target_date,
                forms=[form],
                overrides_by_staff=ov,
                payback_dates=[d2],
                prefer=prefer_set,
                summary=(
                    f"1-for-1 weekend swap with {p}: {p} covers your {target_date.strftime('%a')} {target_date.isoformat()} {shift_code} ({int(sh_h)}h), "
                    f"you cover {p}'s {d2.strftime('%a')} {d2.isoformat()} {p_rec.shift} ({int(p_rec.hours)}h)."
                ),
            )
            if opt:
                out.append(opt)

    if abs(sh_h - 8.0) < 1e-6:
        for p in candidates:
            if not _staff_can_swap_day(roster, p, target_date, "Off"):
                continue
            p_91_dates = [
                d2 for d2 in wknd_dates
                if _staff_can_swap_day(roster, p, d2, "9-1") and _staff_can_swap_day(roster, canon, d2, "Off")
            ]
            found_for_p = 0
            for i in range(len(p_91_dates)):
                for j in range(i + 1, len(p_91_dates)):
                    d2, d3 = p_91_dates[i], p_91_dates[j]
                    form = _build_form(
                        roster,
                        canon,
                        p,
                        [(target_date, "Off", shift_code), (d2, "9-1", "Off"), (d3, "9-1", "Off")],
                    )
                    ov = {
                        canon: {target_date: "Off", d2: "9-1", d3: "9-1"},
                        p: {target_date: shift_code, d2: "Off", d3: "Off"},
                    }
                    opt = _validate_and_make_option(
                        roster=roster,
                        level=1,
                        category="weekend_2for1",
                        target_date=target_date,
                        forms=[form],
                        overrides_by_staff=ov,
                        payback_dates=[d2, d3],
                        prefer=prefer_set,
                        summary=(
                            f"2-for-1 weekend swap with {p}: {p} covers your {target_date.isoformat()} {shift_code} (8h), "
                            f"you cover {p}'s two 9-1 shifts on {d2.isoformat()} & {d3.isoformat()} (4h+4h=8h)."
                        ),
                    )
                    if opt:
                        out.append(opt)
                        found_for_p += 1
                        if found_for_p >= MAX_2FOR1_PAIRS_PER_PARTNER:
                            break
                if found_for_p >= MAX_2FOR1_PAIRS_PER_PARTNER:
                    break

    if shift_code in {"1-9", "9-1"}:
        needed_base = "9-1" if shift_code == "1-9" else "1-9"
        for p in candidates:
            if not _staff_can_swap_day(roster, p, target_date, needed_base):
                continue
            for d2 in wknd_dates:
                p_rec = roster.schedule[d2][p]
                if not p_rec.is_available_for_work or p_rec.shift not in WEEKEND_SHIFTS:
                    continue
                if abs(p_rec.hours - sh_h) > 1e-6:
                    continue
                if not _staff_can_swap_day(roster, canon, d2, "Off"):
                    continue
                form = _build_form(
                    roster,
                    canon,
                    p,
                    [(target_date, "Off", "9-9"), (d2, p_rec.shift, "Off")],
                )
                ov = {canon: {target_date: "Off", d2: p_rec.shift}, p: {target_date: "9-9", d2: "Off"}}
                opt = _validate_and_make_option(
                    roster=roster,
                    level=1,
                    category="weekend_merge_9_9",
                    target_date=target_date,
                    forms=[form],
                    overrides_by_staff=ov,
                    payback_dates=[d2],
                    prefer=prefer_set,
                    summary=(
                        f"Weekend 9-9 merge with {p}: {p} combines {needed_base}+{shift_code} → 9-9 (12h) on {target_date.isoformat()}, "
                        f"and you cover {p}'s {d2.isoformat()} {p_rec.shift} ({int(sh_h)}h)."
                    ),
                )
                if opt:
                    out.append(opt)
                    break

    busy_b = [
        p for p in candidates
        if roster.schedule[target_date][p].is_available_for_work
        and roster.schedule[target_date][p].shift in WEEKEND_SHIFTS
        and roster.schedule[target_date][p].shift != shift_code
    ]
    ordered_b = sorted(busy_b, key=lambda x: (x not in prefer_set, x))[:MAX_LEVEL2_WEEKEND_PARTNERS]
    off_helpers = [c for c in candidates if _staff_can_swap_day(roster, c, target_date, "Off")]

    for b in ordered_b:
        b_sh = roster.schedule[target_date][b].shift
        b_h = SHIFT_HOURS[b_sh]
        step1 = None
        for c in off_helpers:
            if c == b:
                continue
            for d_bc in wknd_dates:
                c_rec = roster.schedule[d_bc][c]
                if not c_rec.is_available_for_work or c_rec.shift not in WEEKEND_SHIFTS or abs(c_rec.hours - b_h) > 1e-6:
                    continue
                if not _staff_can_swap_day(roster, b, d_bc, "Off"):
                    continue
                f1 = _build_form(roster, b, c, [(target_date, "Off", b_sh), (d_bc, c_rec.shift, "Off")])
                step1 = (c, d_bc, c_rec.shift, f1)
                break
            if step1:
                break
        if not step1:
            continue
        c, d_bc, c_sh, f1 = step1

        for d2 in wknd_dates:
            if d2 == d_bc:
                continue
            b_rec = roster.schedule[d2][b]
            if not b_rec.is_available_for_work or b_rec.shift not in WEEKEND_SHIFTS or abs(b_rec.hours - sh_h) > 1e-6:
                continue
            if not _staff_can_swap_day(roster, canon, d2, "Off"):
                continue
            f2 = SwapForm(
                orig_staff=canon,
                partner_staff=b,
                rows=[
                    SwapRow(target_date, canon, shift_code, "Off", sh_h, b, "Off", shift_code, 0.0),
                    SwapRow(d2, canon, "Off", b_rec.shift, 0.0, b, b_rec.shift, "Off", b_rec.hours),
                ],
                orig_total_before=sh_h, orig_total_after=b_rec.hours,
                partner_total_before=b_rec.hours, partner_total_after=sh_h,
                hours_balanced=True,
            )
            ov = {
                canon: {target_date: "Off", d2: b_rec.shift},
                b: {target_date: shift_code, d_bc: c_sh, d2: "Off"},
                c: {target_date: b_sh, d_bc: "Off"},
            }
            opt = _validate_and_make_option(
                roster=roster,
                level=2,
                category="two_step_chain",
                target_date=target_date,
                forms=[f1, f2],
                overrides_by_staff=ov,
                payback_dates=[d2, d_bc],
                prefer=prefer_set,
                summary=(
                    f"2-step weekend chain via {c} & {b}: Step 1 {c} swaps {b}'s {target_date.isoformat()} {b_sh} with {d_bc.isoformat()} {c_sh}; "
                    f"Step 2 {b} swaps your {target_date.isoformat()} {shift_code} with {b}'s {d2.isoformat()} {b_rec.shift}."
                ),
            )
            if opt:
                out.append(opt)
                break

    if max_level >= 3 and abs(sh_h - 4.0) < 1e-6:
        l3_cnt = 0
        for p in sorted(candidates, key=lambda x: (x not in prefer_set, x)):
            if not _staff_can_swap_day(roster, p, target_date, "Off"):
                continue
            legs_96 = _find_multiday_96_bridge(roster, canon, p, 4.0, candidate_dates, {target_date})
            if not legs_96:
                continue
            all_legs = [(target_date, "Off", shift_code)] + legs_96
            form_l3 = _build_form(roster, canon, p, all_legs)
            c_ov = {target_date: "Off"}
            p_ov = {target_date: shift_code}
            for d, oa, pa in legs_96:
                c_ov[d] = oa
                p_ov[d] = pa
            opt_l3 = _validate_and_make_option(
                roster=roster,
                level=3,
                category="level3_multiday_96_bridge",
                target_date=target_date,
                forms=[form_l3],
                overrides_by_staff={canon: c_ov, p: p_ov},
                payback_dates=[d for d, _, _ in legs_96],
                prefer=prefer_set,
                summary=(
                    f"Multi-day 4h swap with {p}: {p} covers your {target_date.isoformat()} 9-1 (4h); "
                    f"you take {p}'s four weekday 9-6 shifts ({', '.join(d.strftime('%d/%m') for d, _, _ in legs_96)}) (+4h)."
                ),
            )
            if opt_l3:
                out.append(opt_l3)
                l3_cnt += 1
                if l3_cnt >= MAX_LEVEL3_OPTIONS:
                    break

    return out


def format_swap_form_md(form: SwapForm, consecutive_ok: bool) -> str:
    lines = [
        "**Shift duty swapping**",
        "",
        "| Date | Original staff (Duty) | Working hour | Changed with (Duty) | Working hour |",
        "|---|---|---:|---|---:|",
    ]
    for r in form.rows:
        d_str = r.dt.strftime("%d/%m/%Y (%a)")
        o_label = f"{r.orig_staff} ({r.orig_before} → {r.orig_after})"
        p_label = f"{r.partner_staff} ({r.partner_before} → {r.partner_after})"
        lines.append(f"| {d_str} | {o_label} | {r.orig_hours:g} | {p_label} | {r.partner_hours:g} |")
    lines.append(
        f"| **Working hours balance** | **{form.orig_staff}** (before {form.orig_total_before:g}h / after {form.orig_total_after:g}h) | **{form.orig_total_after - form.orig_total_before:+g}h** "
        f"| **{form.partner_staff}** (before {form.partner_total_before:g}h / after {form.partner_total_after:g}h) | **{form.partner_total_after - form.partner_total_before:+g}h** |"
    )
    chk_h = "☑" if form.hours_balanced else "☐"
    chk_c = "☑" if consecutive_ok else "☐"
    lines.append("")
    lines.append(f"{chk_h} Working hour balance checked    {chk_c} No working >=7 consecutive days")
    lines.append("☐ Updated by ___________________  Date: ___________________")
    return "\n".join(lines)


def _config_path(data_dir: Path) -> Path:
    return data_dir / "config.json"


def _load_config(data_dir: Path) -> dict:
    cp = _config_path(data_dir)
    if cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))
    return {}


def _save_config(data_dir: Path, cfg: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    _config_path(data_dir).write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def cmd_setup(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    cfg = _load_config(data_dir)
    cfg.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
    if args.staff:
        cfg["default_staff"] = args.staff
    if args.lang:
        cfg["preferred_language"] = args.lang
    _save_config(data_dir, cfg)
    print(json.dumps({
        "status": "ok",
        "data_dir": str(data_dir),
        "python_version": sys.version.split()[0],
        "external_dependencies": "none (Python stdlib only)",
        "roster_imported": bool(cfg.get("roster_path") and Path(cfg["roster_path"]).exists()),
        "config": cfg,
    }, indent=2, ensure_ascii=False))
    return 0


SESSION_RESET_KEYS = ("pending_swaps", "unavailable", "avoid_months", "avoid_shifts", "prefer", "avoid")


def _apply_pending_swaps(roster: RosterData, pending_swaps: list[dict]) -> RosterData:
    if not pending_swaps:
        return roster
    cur_roster = roster
    for entry in pending_swaps:
        orig = cur_roster.resolve_staff(str(entry.get("orig_staff", "")))
        partner = cur_roster.resolve_staff(str(entry.get("partner_staff", "")))
        legs_raw = entry.get("legs") or []
        if not orig or not partner or not legs_raw:
            continue
        ov_orig: dict[date, str] = {}
        ov_partner: dict[date, str] = {}
        for leg in legs_raw:
            dt = _parse_user_date(str(leg["date"]))
            if dt not in cur_roster.schedule:
                continue
            ov_orig[dt] = str(leg["orig_after"])
            ov_partner[dt] = str(leg["partner_after"])
        if not ov_orig:
            continue
        for st, ov in ((orig, ov_orig), (partner, ov_partner)):
            rel = _released_sr_dates(cur_roster, st, ov)
            if rel:
                cur_roster = _clone_roster_with_released_sr(cur_roster, st, rel)
        new_schedule: dict[date, dict[str, DayAssignment]] = {}
        for dt, day_map in cur_roster.schedule.items():
            if dt in ov_orig or dt in ov_partner:
                cloned = dict(day_map)
                for st, ov in ((orig, ov_orig), (partner, ov_partner)):
                    if dt in ov and st in cloned:
                        old = cloned[st]
                        cloned[st] = DayAssignment(
                            shift=ov[dt],
                            is_ph=old.is_ph,
                            is_sat_ph_sunday=old.is_sat_ph_sunday,
                            half_leave="",
                            busy_note="",
                            notes=list(old.notes) + ["locked_swap"],
                        )
                new_schedule[dt] = cloned
            else:
                new_schedule[dt] = day_map
        cur_roster = RosterData(
            year=cur_roster.year,
            source_file=cur_roster.source_file,
            staff=cur_roster.staff,
            aliases=cur_roster.aliases,
            ph_dates=cur_roster.ph_dates,
            schedule=new_schedule,
            leave_slots=cur_roster.leave_slots,
            strike_audit=cur_roster.strike_audit,
            sat_ph_sundays=cur_roster.sat_ph_sundays,
            profile=cur_roster.profile,
            auxiliary_staff=cur_roster.auxiliary_staff,
        )
    return cur_roster


def _load_effective_roster(args: argparse.Namespace) -> tuple[RosterData, list[dict]]:
    roster = parse_roster_xlsx(_resolve_xlsx(args))
    if getattr(args, "no_pending", False):
        return roster, []
    cfg = _load_config(Path(args.data_dir))
    pending = list(cfg.get("pending_swaps", []))
    if not pending:
        return roster, []
    return _apply_pending_swaps(roster, pending), pending


def _load_optional_partner_roster(args: argparse.Namespace) -> RosterData | None:
    p_xlsx = getattr(args, "partner_xlsx", None)
    if p_xlsx:
        return parse_roster_xlsx(Path(p_xlsx).expanduser().resolve())
    cfg = _load_config(Path(args.data_dir))
    rp = cfg.get("partner_roster_path")
    if rp and Path(rp).exists():
        return parse_roster_xlsx(Path(rp))
    return None


def cmd_import(args: argparse.Namespace) -> int:
    src = Path(args.xlsx).expanduser().resolve()
    roster = parse_roster_xlsx(src)
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    dst = data_dir / f"roster_{roster.year}.xlsx"
    shutil.copy2(src, dst)
    cfg = _load_config(data_dir)
    prev_pending = len(cfg.get("pending_swaps", []))
    cfg["roster_path"] = str(dst)
    cfg["roster_original_name"] = src.name
    cfg["roster_year"] = roster.year
    cfg["roster_profile"] = roster.profile
    cfg["imported_at"] = datetime.now().isoformat(timespec="seconds")
    cfg["staff_count"] = len(roster.swap_eligible_staff)
    cfg["auxiliary_staff_count"] = len(roster.auxiliary_staff)
    cfg["ph_count"] = len(roster.ph_dates)
    cfg["pending_swaps"] = []
    _save_config(data_dir, cfg)
    print(json.dumps({
        "status": "imported",
        "saved_to": str(dst),
        "original_name": src.name,
        "year": roster.year,
        "profile": roster.profile,
        "staff_count": len(roster.swap_eligible_staff),
        "staff": roster.swap_eligible_staff,
        "auxiliary_staff": sorted(roster.auxiliary_staff),
        "ph_count": len(roster.ph_dates),
        "ph_dates": sorted(d.isoformat() for d in roster.ph_dates),
        "total_days_parsed": len(roster.schedule),
        "cleared_stale_pending_swaps": prev_pending,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_import_partner(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    cfg = _load_config(data_dir)
    if args.clear:
        cfg.pop("partner_roster_path", None)
        cfg.pop("partner_roster_original_name", None)
        cfg.pop("partner_roster_profile", None)
        _save_config(data_dir, cfg)
        print(json.dumps({"status": "cleared_partner_roster"}, indent=2, ensure_ascii=False))
        return 0
    if not args.xlsx:
        raise ValueError("Provide a partner .xlsx path or pass --clear.")
    src = Path(args.xlsx).expanduser().resolve()
    partner = parse_roster_xlsx(src)
    data_dir.mkdir(parents=True, exist_ok=True)
    dst = data_dir / f"partner_roster_{partner.year}.xlsx"
    shutil.copy2(src, dst)
    cfg["partner_roster_path"] = str(dst)
    cfg["partner_roster_original_name"] = src.name
    cfg["partner_roster_profile"] = partner.profile
    _save_config(data_dir, cfg)
    print(json.dumps({
        "status": "partner_imported",
        "saved_to": str(dst),
        "original_name": src.name,
        "year": partner.year,
        "profile": partner.profile,
        "staff_count": len(partner.staff),
        "auxiliary_staff": sorted(partner.auxiliary_staff),
    }, indent=2, ensure_ascii=False))
    return 0


def _resolve_xlsx(args: argparse.Namespace) -> Path:
    if getattr(args, "xlsx", None):
        return Path(args.xlsx).expanduser().resolve()
    cfg = _load_config(Path(args.data_dir))
    rp = cfg.get("roster_path")
    if rp and Path(rp).exists():
        return Path(rp)
    raise FileNotFoundError("No roster calendar imported yet. Run 'import <path.xlsx>' or pass --xlsx <path.xlsx>.")


def cmd_status(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    cfg = _load_config(data_dir)
    rp = cfg.get("roster_path")
    exists = bool(rp and Path(rp).exists())
    prp = cfg.get("partner_roster_path")
    partner_exists = bool(prp and Path(prp).exists())
    age_days = None
    if exists and cfg.get("imported_at"):
        dt = datetime.fromisoformat(cfg["imported_at"])
        age_days = (datetime.now() - dt).days
    pending = cfg.get("pending_swaps", [])
    compact_pending = [
        {
            "id": p.get("id"),
            "label": p.get("label", ""),
            "orig_staff": p.get("orig_staff"),
            "partner_staff": p.get("partner_staff"),
            "dates": [lg.get("date") for lg in p.get("legs", [])],
            "locked_at": p.get("locked_at"),
        }
        for p in pending
    ]
    print(json.dumps({
        "data_dir": str(data_dir),
        "roster_ready": exists,
        "roster_original_name": cfg.get("roster_original_name"),
        "roster_year": cfg.get("roster_year"),
        "roster_profile": cfg.get("roster_profile"),
        "partner_roster_ready": partner_exists,
        "partner_roster_original_name": cfg.get("partner_roster_original_name") if partner_exists else None,
        "imported_at": cfg.get("imported_at"),
        "age_days": age_days,
        "default_staff": cfg.get("default_staff"),
        "preferred_language": cfg.get("preferred_language"),
        "pending_swaps_count": len(compact_pending),
        "pending_swaps": compact_pending,
        "saved_filters": {
            k: cfg[k] for k in ("unavailable", "avoid_months", "avoid_shifts", "prefer", "avoid") if k in cfg
        },
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_lock(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    roster, existing_pending = _load_effective_roster(args)
    today = _parse_user_date(args.today) if args.today else date.today()
    legs = [_parse_leg_spec(raw) for raw in args.leg]
    res = verify_custom_swap(
        roster=roster,
        orig_staff=args.orig,
        partner_staff=args.partner,
        legs=legs,
        today=today,
        unavailable=args.unavailable,
    )
    if not res["verified"]:
        if args.json:
            print(json.dumps({"locked": False, **res}, indent=2, ensure_ascii=False))
        else:
            print(f"Cannot lock swap ({res['orig_staff']} <-> {res['partner_staff']}): verification failed.")
            for fail in res["failures"]:
                print(f"  - {fail}")
        return 1

    cfg = _load_config(data_dir)
    pending = list(cfg.get("pending_swaps", []))
    entry_id = f"lock-{len(pending) + 1}"
    entry = {
        "id": entry_id,
        "label": args.label or f"{res['orig_staff']} <-> {res['partner_staff']} ({', '.join(r['date'] for r in res['rows'])})",
        "orig_staff": res["orig_staff"],
        "partner_staff": res["partner_staff"],
        "locked_at": datetime.now().isoformat(timespec="seconds"),
        "legs": [
            {
                "date": r["date"],
                "orig_after": r["orig_after"],
                "partner_after": r["partner_after"],
            }
            for r in res["rows"]
        ],
    }
    pending.append(entry)
    cfg["pending_swaps"] = pending
    _save_config(data_dir, cfg)
    payload = {
        "locked": True,
        "entry": entry,
        "pending_swaps_count": len(pending),
        "previously_applied": len(existing_pending),
        "verified": True,
        "checks": res["checks"],
        "form_markdown": res["form_markdown"],
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Locked {entry_id}: {entry['label']} (total pending swaps: {len(pending)})")
        print(res["form_markdown"])
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    cfg = _load_config(data_dir)
    cleared_pending = len(cfg.get("pending_swaps", []))
    cleared_keys = [k for k in SESSION_RESET_KEYS if k in cfg and cfg[k]]
    for k in SESSION_RESET_KEYS:
        cfg.pop(k, None)
    _save_config(data_dir, cfg)
    payload = {
        "status": "reset",
        "cleared_pending_swaps": cleared_pending,
        "cleared_keys": cleared_keys,
        "roster_preserved": bool(cfg.get("roster_path") and Path(cfg["roster_path"]).exists()),
        "roster_original_name": cfg.get("roster_original_name"),
        "roster_year": cfg.get("roster_year"),
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"Session reset: cleared {cleared_pending} locked swap(s) and session filters. "
            f"Active roster preserved: {cfg.get('roster_original_name') or 'none'}."
        )
    return 0


def _parse_user_date(s: str) -> date:
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format '{s}'. Use YYYY-MM-DD or DD/MM/YYYY.")


def cmd_inspect(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    canon = roster.resolve_staff(args.staff)
    if canon is None:
        raise ValueError(f"Unknown staff '{args.staff}'. Known: {', '.join(roster.staff)}")
    dt = _parse_user_date(args.date)
    if dt not in roster.schedule:
        raise ValueError(f"Date {dt.isoformat()} not found in {roster.year} roster.")
    rec = roster.schedule[dt][canon]
    window = []
    for delta in range(-7, 8):
        d = dt + timedelta(days=delta)
        if d in roster.schedule:
            r = roster.schedule[d][canon]
            window.append({
                "date": d.isoformat(),
                "dow": d.strftime("%a"),
                "shift": r.shift,
                "hours": r.hours,
                "is_ph": r.is_ph,
                "notes": r.notes,
            })
    print(json.dumps({
        "staff": canon,
        "profile": roster.profile,
        "date": dt.isoformat(),
        "dow": dt.strftime("%a"),
        "shift": rec.shift,
        "hours": rec.hours,
        "is_ph": rec.is_ph,
        "available": rec.is_available_for_work,
        "notes": rec.notes,
        "pending_swaps_applied": len(applied_pending),
        "leave_slots_on_date": roster.leave_slots.get(dt, []),
        "strikethrough_ignored_on_date": roster.strike_audit.get(dt, []),
        "surrounding_15_days": window,
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_plan_al(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    d_start = _parse_user_date(args.start)
    d_end = _parse_user_date(args.end)
    res = plan_al_period(roster, args.staff, d_start, d_end)
    res["pending_swaps_applied"] = len(applied_pending)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    print(f"AL / ALA Plan for {res['staff']}: {res['start_date']} .. {res['end_date']} ({res['total_days']} days)")
    for p in res["periods"]:
        print(f"  Period {p['period']} ({p['day_range']}, {p['start_date']}..{p['end_date']}): {p['advice']}")
    if res["swaps_needed"]:
        print("Swaps required before AL:")
        for sw in res["swaps_needed"]:
            print(f"  - {sw['date']} ({sw['dow']}): {sw['shift']} ({sw['hours']:g}h)")
    else:
        print("No duty swaps required in this range.")
    return 0


def cmd_shift_hours(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    today = _parse_user_date(args.today) if args.today else date.today()
    res = suggest_shift_hour_topup(
        roster=roster,
        staff_name=args.staff,
        year_month=args.month,
        today=today,
        unavailable=args.unavailable,
        top_n=args.top,
    )
    res["pending_swaps_applied"] = len(applied_pending)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    print(f"Shift Duty Hours for {res['staff']} (profile={res['profile']}, threshold={res['threshold']:g}h)")
    if not res["bonus_applicable"]:
        print("Monthly 25h shift duty bonus does not apply to this roster profile.")
        return 0
    for m in res["months"]:
        tag = "BONUS MET" if m["bonus_met"] else f"need +{m['deficit']:g}h"
        print(f"  {m['month']}: {m['shift_duty_hours']:g}h ({tag})")
    if res["topup_options"]:
        print(f"\nVerified top-up swap ideas for {res['target_month']}:")
        for idx, opt in enumerate(res["topup_options"], 1):
            print(f"  #{idx} (+{opt['gain_shift_duty_hours']:g}h -> {opt['new_month_total']:g}h): {opt['summary']}")
            for w in opt["warnings"]:
                print(f"     [Warning] {w}")
    return 0


def cmd_coworkers(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    partner_roster = _load_optional_partner_roster(args)
    dt = _parse_user_date(args.date)
    res = find_coworkers(roster, dt, shift_filter=args.shift, partner_roster=partner_roster)
    res["pending_swaps_applied"] = len(applied_pending)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    print(f"Coworkers on {res['date']} ({res['dow']}) | PH={res['is_ph']} | Partner roster={res['partner_roster_loaded']}")
    for sh, members in res["shifts"].items():
        labels = [f"{m['staff']} ({m['roster']}{', aux' if m['auxiliary'] else ''})" for m in members]
        print(f"  {sh}: {', '.join(labels)}")
    return 0


def cmd_find(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    partner_roster = _load_optional_partner_roster(args) if (args.avoid_coworker or args.prefer_coworker or args.partner_xlsx) else None
    dt = _parse_user_date(args.date)
    today = _parse_user_date(args.today) if args.today else date.today()
    prefer = [x.strip() for x in args.prefer.split(",") if x.strip()] if args.prefer else []
    avoid = [x.strip() for x in args.avoid.split(",") if x.strip()] if args.avoid else []
    avoid_cw = [x.strip() for x in args.avoid_coworker.split(",") if x.strip()] if args.avoid_coworker else []
    prefer_cw = [x.strip() for x in args.prefer_coworker.split(",") if x.strip()] if args.prefer_coworker else []

    res = find_swaps(
        roster=roster,
        staff_name=args.staff,
        target_date=dt,
        today=today,
        prefer=prefer,
        avoid=avoid,
        unavailable=args.unavailable,
        avoid_months=args.avoid_months,
        avoid_shifts=args.avoid_shifts,
        window_days=args.window,
        top_n=args.top,
        max_level=args.max_level,
        include_favor=not args.no_favor,
        include_auxiliary=args.include_auxiliary,
        mode=args.mode,
        partner_roster=partner_roster,
        avoid_coworkers=avoid_cw,
        prefer_coworkers=prefer_cw,
    )
    res["pending_swaps_applied"] = len(applied_pending)

    diff_labels = {
        0: "Level 0 (Easiest - 0h Giveaway)",
        1: "Level 1 (Easy - 1 Colleague)",
        2: "Level 2 (Advanced - Multi-Step / 2-3+ Colleagues)",
        3: "Level 3 (Hard - Multi-Day Equal-Hour Combo)",
    }

    if args.json:
        serial = dict(res)
        serial["options"] = [
            {
                "rank": idx,
                "level": o.level,
                "difficulty": diff_labels[o.level],
                "category": o.category,
                "score": o.score,
                "partners": o.partners,
                "summary": o.summary,
                "is_favor": o.is_favor,
                "verified": o.verified,
                "verification_checks": o.verification_checks,
                "consecutive_ok": o.consecutive_ok,
                "consecutive_notes": o.consecutive_notes,
                "sr_reminders": o.sr_reminders,
                "shift_hour_warnings": o.shift_hour_warnings,
                "coworker_notes": o.coworker_notes,
                "forms_markdown": [format_swap_form_md(f, o.consecutive_ok) for f in o.forms],
                "forms": [
                    {
                        "orig_staff": f.orig_staff,
                        "partner_staff": f.partner_staff,
                        "orig_total_before": f.orig_total_before,
                        "orig_total_after": f.orig_total_after,
                        "partner_total_before": f.partner_total_before,
                        "partner_total_after": f.partner_total_after,
                        "hours_balanced": f.hours_balanced,
                        "rows": [
                            {
                                "date": r.dt.isoformat(),
                                "dow": r.dt.strftime("%a"),
                                "orig_staff": r.orig_staff,
                                "orig_before": r.orig_before,
                                "orig_after": r.orig_after,
                                "orig_hours": r.orig_hours,
                                "partner_staff": r.partner_staff,
                                "partner_before": r.partner_before,
                                "partner_after": r.partner_after,
                                "partner_hours": r.partner_hours,
                            }
                            for r in f.rows
                        ],
                    }
                    for f in o.forms
                ],
            }
            for idx, o in enumerate(res["options"], start=1)
        ]
        print(json.dumps(serial, indent=2, ensure_ascii=False))
        return 0

    print(
        f"Staff: {res['staff']} | Date: {res['target_date']} ({res['weekday']}) | "
        f"Current Shift: {res['current_shift']} ({res['hours']:g}h) | PH: {res['is_ph']} | Sat-PH Sunday: {res['is_sat_ph_sunday']}"
    )
    if applied_pending:
        print(f"Pending locked swaps applied: {len(applied_pending)}")
    if res["leave_slots_on_date"]:
        print(f"Leave slots already booked on {res['target_date']}: {', '.join(res['leave_slots_on_date'])}")
    if res["notice"]:
        print(f"\nNote: {res['notice']}")
        return 0
    if not res["options"]:
        print("\nNo valid swaps found within the current window. Try increasing --window (e.g. --window 150) or --max-level 3.")
        if res.get("fallbacks"):
            print("\nUnverified fallbacks (pending next roster):")
            for fb in res["fallbacks"]:
                print(f"  - {fb['partner']} ({', '.join(fb['dates'])}): {fb['reason']}")
        return 0

    for idx, opt in enumerate(res["options"], start=1):
        diff_lbl = diff_labels[opt.level]
        v_tag = "VERIFIED" if opt.verified else "UNVERIFIED"
        print(f"\n=== Option #{idx} [{diff_lbl} | Score {opt.score} | {v_tag}] ===")
        print(opt.summary)
        for nt in opt.consecutive_notes:
            print(f"  [Rest/Streak Check] {nt}")
        for sr in opt.sr_reminders:
            print(f"  [SR Confirmed] {sr}")
        for sw in opt.shift_hour_warnings:
            print(f"  [Shift Hour Bonus Risk] {sw}")
        for cw in opt.coworker_notes:
            print(f"  [Coworker Match] {cw}")
        for f_idx, form in enumerate(opt.forms, start=1):
            if len(opt.forms) > 1:
                print(f"\n--- Form {f_idx} of {len(opt.forms)} ---")
            print(format_swap_form_md(form, opt.consecutive_ok))
    if res.get("has_more_advanced"):
        print("\nTip: More advanced multi-step options may exist — rerun with --max-level 3 to view them.")
    return 0


def _parse_leg_spec(spec: str) -> tuple[date, str, str]:
    if ":" not in spec:
        raise ValueError(f"Invalid --leg '{spec}'. Expected DATE:ORIG_AFTER:PARTNER_AFTER (e.g. 2027-01-31:Off:9-5).")
    dt_str, rest = spec.split(":", 1)
    shift_parts = [p.strip() for p in re.split(r":(?!36(?:pm)?(?:\s*:|\s*$))", rest, flags=re.IGNORECASE)]
    if not dt_str.strip() or len(shift_parts) != 2 or not all(shift_parts):
        raise ValueError(f"Invalid --leg '{spec}'. Expected DATE:ORIG_AFTER:PARTNER_AFTER (e.g. 2027-01-31:Off:9-5).")
    norm = [
        "9-6:36pm" if s.lower() == "9-6:36" else s
        for s in shift_parts
    ]
    return _parse_user_date(dt_str.strip()), norm[0], norm[1]


def cmd_verify(args: argparse.Namespace) -> int:
    roster, applied_pending = _load_effective_roster(args)
    today = _parse_user_date(args.today) if args.today else date.today()
    legs = [_parse_leg_spec(raw) for raw in args.leg]
    res = verify_custom_swap(
        roster=roster,
        orig_staff=args.orig,
        partner_staff=args.partner,
        legs=legs,
        today=today,
        unavailable=args.unavailable,
    )
    res["pending_swaps_applied"] = len(applied_pending)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["verified"] else 1

    status = "VERIFIED" if res["verified"] else "REJECTED"
    print(f"Custom Swap Verification: {status} ({res['orig_staff']} <-> {res['partner_staff']})")
    if res["verified"]:
        print("Checks passed: " + ", ".join(res["checks"]))
        for nt in res["consecutive_notes"]:
            print(f"  [Rest/Streak Check] {nt}")
        for sr in res["sr_reminders"]:
            print(f"  [SR Reminder] {sr}")
        print()
        print(res["form_markdown"])
        return 0

    print("Failures:")
    for fail in res["failures"]:
        print(f"  - {fail}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Staff Duty Swap Solver (zero-dependency stdlib)")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="Directory for saved roster and config")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp_setup = sub.add_parser("setup", help="Initialize local workspace directory and preferences")
    sp_setup.add_argument("--staff", help="Default staff name")
    sp_setup.add_argument("--lang", choices=["en", "zh", "yue"], help="Preferred language")
    sp_setup.set_defaults(func=cmd_setup)

    sp_imp = sub.add_parser("import", help="Validate and import latest roster .xlsx")
    sp_imp.add_argument("xlsx", help="Path to your latest Leave & Relief Shift Calendar .xlsx")
    sp_imp.set_defaults(func=cmd_import)

    sp_impp = sub.add_parser("import-partner", help="Optionally import or clear a secondary partner roster .xlsx for coworker lookups")
    sp_impp.add_argument("xlsx", nargs="?", help="Path to optional secondary roster .xlsx")
    sp_impp.add_argument("--clear", action="store_true", help="Remove saved partner roster")
    sp_impp.set_defaults(func=cmd_import_partner)

    sp_st = sub.add_parser("status", help="Show active roster freshness, pending swaps, and saved settings")
    sp_st.set_defaults(func=cmd_status)

    sp_lock = sub.add_parser("lock", help="Verify and lock a confirmed swap into the session overlay")
    sp_lock.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_lock.add_argument("--orig", required=True, help="Original staff name or alias")
    sp_lock.add_argument("--partner", required=True, help="Partner staff name or alias")
    sp_lock.add_argument("--leg", required=True, action="append", help="Repeatable swap leg: DATE:ORIG_AFTER:PARTNER_AFTER")
    sp_lock.add_argument("--label", help="Optional short label for this locked swap")
    sp_lock.add_argument("--today", help="Reference 'today' date (YYYY-MM-DD)")
    sp_lock.add_argument("--unavailable", help="Comma-separated unavailable dates or ranges for original staff")
    sp_lock.add_argument("--no-pending", action="store_true", help="Ignore previously locked swaps while verifying")
    sp_lock.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_lock.set_defaults(func=cmd_lock)

    sp_rst = sub.add_parser("reset", help="Clear locked pending swaps and session filters while keeping active roster")
    sp_rst.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_rst.set_defaults(func=cmd_reset)

    sp_ins = sub.add_parser("inspect", help="Inspect a staff member's schedule around a date")
    sp_ins.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_ins.add_argument("--staff", required=True, help="Staff name or alias")
    sp_ins.add_argument("--date", required=True, help="Target date (YYYY-MM-DD or DD/MM/YYYY)")
    sp_ins.add_argument("--no-pending", action="store_true", help="Inspect raw roster without pending swap overlay")
    sp_ins.set_defaults(func=cmd_inspect)

    sp_al = sub.add_parser("plan-al", help="Analyze continuous annual leave periods for ALA eligibility, Sat-PH savings, and required swaps")
    sp_al.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_al.add_argument("--staff", required=True, help="Staff name or alias")
    sp_al.add_argument("--start", required=True, help="Leave start date (YYYY-MM-DD or DD/MM/YYYY)")
    sp_al.add_argument("--end", required=True, help="Leave end date (YYYY-MM-DD or DD/MM/YYYY)")
    sp_al.add_argument("--no-pending", action="store_true", help="Inspect raw roster without pending swap overlay")
    sp_al.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_al.set_defaults(func=cmd_plan_al)

    sp_sh = sub.add_parser("shift-hours", help="Check monthly Shift Duty Hours (>=25h bonus threshold) and suggest top-up swaps")
    sp_sh.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_sh.add_argument("--staff", required=True, help="Staff name or alias")
    sp_sh.add_argument("--month", help="Target month YYYY-MM for top-up suggestions (optional)")
    sp_sh.add_argument("--today", help="Reference 'today' date (YYYY-MM-DD)")
    sp_sh.add_argument("--unavailable", help="Comma-separated unavailable dates or ranges")
    sp_sh.add_argument("--top", type=int, default=5, help="Max top-up options (default: 5)")
    sp_sh.add_argument("--no-pending", action="store_true", help="Ignore pending swap overlay")
    sp_sh.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_sh.set_defaults(func=cmd_shift_hours)

    sp_cw = sub.add_parser("coworkers", help="List staff working on a date/shift across primary and optional partner rosters")
    sp_cw.add_argument("--xlsx", help="Explicit primary .xlsx path (optional if imported)")
    sp_cw.add_argument("--partner-xlsx", help="Optional secondary partner .xlsx path")
    sp_cw.add_argument("--date", required=True, help="Date to inspect (YYYY-MM-DD or DD/MM/YYYY)")
    sp_cw.add_argument("--shift", help="Optional shift filter (e.g. Night, 1-9, 9-5)")
    sp_cw.add_argument("--no-pending", action="store_true", help="Ignore pending swap overlay on primary roster")
    sp_cw.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_cw.set_defaults(func=cmd_coworkers)

    sp_find = sub.add_parser("find", help="Find ranked valid duty swap options and Shift Duty Swapping forms")
    sp_find.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_find.add_argument("--partner-xlsx", help="Optional secondary partner .xlsx path for coworker filtering")
    sp_find.add_argument("--staff", required=True, help="Requesting staff name or alias")
    sp_find.add_argument("--date", required=True, help="Date to swap away (or Day 1 Saturday for acquire-9-1)")
    sp_find.add_argument("--mode", choices=["swap-away", "acquire-9-1"], default="swap-away", help="Swap objective mode")
    sp_find.add_argument("--today", help="Reference 'today' date to forbid past swaps (YYYY-MM-DD)")
    sp_find.add_argument("--prefer", help="Comma-separated preferred colleagues to boost")
    sp_find.add_argument("--avoid", help="Comma-separated colleagues to exclude")
    sp_find.add_argument("--avoid-coworker", help="Comma-separated coworkers to avoid working alongside on acquired shifts")
    sp_find.add_argument("--prefer-coworker", help="Comma-separated coworkers to prefer working alongside on acquired shifts")
    sp_find.add_argument("--unavailable", help="Comma-separated planned AL/unavailable dates or ranges (e.g. 2027-01-23..2027-01-31,2027-02-05..2027-02-28)")
    sp_find.add_argument("--avoid-months", help="Comma-separated months to skip for payback shifts (e.g. 2,3 or 2027-02,Mar)")
    sp_find.add_argument("--avoid-shifts", help="Comma-separated shift codes you prefer not to take in return (e.g. Night,1-9,9-6)")
    sp_find.add_argument("--window", type=int, help="Search window in days (default: 35/60 weekday, 90 weekend/night)")
    sp_find.add_argument("--top", type=int, default=5, help="Max options to return (default: 5)")
    sp_find.add_argument("--max-level", type=int, choices=[0, 1, 2, 3], help="Max difficulty tier (0..3; omit for auto-expansion)")
    sp_find.add_argument("--no-favor", action="store_true", help="Exclude 1-9 same-day no-payback favors")
    sp_find.add_argument("--include-auxiliary", action="store_true", help="Include auxiliary non-Balance staff in swap candidates")
    sp_find.add_argument("--no-pending", action="store_true", help="Ignore locked pending swaps in this search")
    sp_find.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_find.set_defaults(func=cmd_find)

    sp_ver = sub.add_parser("verify", help="Verify any custom equal-hour swap combination and output its Swap Form")
    sp_ver.add_argument("--xlsx", help="Explicit .xlsx path (optional if imported)")
    sp_ver.add_argument("--orig", required=True, help="Original staff name or alias")
    sp_ver.add_argument("--partner", required=True, help="Partner staff name or alias")
    sp_ver.add_argument("--leg", required=True, action="append", help="Repeatable swap leg: DATE:ORIG_AFTER:PARTNER_AFTER (e.g. 2027-01-31:Off:9-5)")
    sp_ver.add_argument("--today", help="Reference 'today' date to forbid past swaps (YYYY-MM-DD)")
    sp_ver.add_argument("--unavailable", help="Comma-separated planned AL/unavailable dates or ranges for original staff")
    sp_ver.add_argument("--no-pending", action="store_true", help="Verify against raw roster without pending swap overlay")
    sp_ver.add_argument("--json", action="store_true", help="Output structured JSON")
    sp_ver.set_defaults(func=cmd_verify)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
