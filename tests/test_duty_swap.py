from __future__ import annotations

from datetime import date, timedelta
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "duty-swap" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import duty_swap as ds  # noqa: E402


def _make_roster(
    staff: list[str],
    start: date,
    num_days: int,
    ph_dates: set[date] | None = None,
    overrides: dict[tuple[date, str], str] | None = None,
    leave_slots: dict[date, list[str]] | None = None,
) -> ds.RosterData:
    ph_dates = ph_dates or set()
    overrides = overrides or {}
    schedule: dict[date, dict[str, ds.DayAssignment]] = {}
    for i in range(num_days):
        d = start + timedelta(days=i)
        is_ph = d in ph_dates
        is_wkday = d.weekday() < 5
        default_sh = "9-5" if (is_wkday and not is_ph) else "Off"
        day_map: dict[str, ds.DayAssignment] = {}
        for s in staff:
            sh = overrides.get((d, s), default_sh)
            day_map[s] = ds.DayAssignment(shift=sh, is_ph=is_ph)
        schedule[d] = day_map
    return ds.RosterData(
        year=start.year,
        source_file="<memory>",
        staff=sorted(staff),
        aliases=ds._build_aliases(staff),
        ph_dates=ph_dates,
        schedule=schedule,
        leave_slots=leave_slots or {},
        strike_audit={},
    )


def _build_minimal_xlsx(path: Path) -> None:
    entries: list[tuple[str, str]] = [
        ("Name", "<si><t>Name</t></si>"),
        ("Alice", "<si><t>Alice</t></si>"),
        ("Bob", "<si><t>Bob</t></si>"),
        ("Mei Ling", "<si><t>Mei Ling</t></si>"),
        ("Kai Ho", "<si><t>Kai Ho</t></si>"),
        ("Sleeping", "<si><t>Sleeping</t></si>"),
        ("9-6", "<si><t>9-6</t></si>"),
        ("1-9", "<si><t>1-9</t></si>"),
        ("Night", "<si><t>Night</t></si>"),
        ("10-6", "<si><t>10-6</t></si>"),
        ("PMH", "<si><t>PMH</t></si>"),
        ("9-5", "<si><t>9-5</t></si>"),
        ("9-1", "<si><t>9-1</t></si>"),
        ("Day Off", "<si><t>Day Off</t></si>"),
        ("struck_alice_ml", "<si><r><rPr><strike/></rPr><t>Alice</t></r><r><t> ML</t></r></si>"),
        ("KH", "<si><t>KH</t></si>"),
        ("MEETING", "<si><t>MEETING, S/L AND TRAINING</t></si>"),
        ("Bob am FU", "<si><t>Bob am FU</t></si>"),
    ]
    idx = {key: i for i, (key, _) in enumerate(entries)}

    def sc(ref: str, key: str, struck: bool = False) -> str:
        s_attr = ' s="1"' if struck else ""
        return f'<c r="{ref}" t="s"{s_attr}><v>{idx[key]}</v></c>'

    def nc(ref: str, num: int) -> str:
        return f'<c r="{ref}"><v>{num}</v></c>'

    shared_strings_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(entries)}" uniqueCount="{len(entries)}">\n'
        + "\n".join(f"  {xml}" for _, xml in entries)
        + "\n</sst>"
    )

    styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><name val="Calibri"/></font>
    <font><strike/><name val="Calibri"/></font>
  </fonts>
  <fills count="1"><fill><patternFill patternType="none"/></fill></fills>
  <borders count="1"><border/></borders>
  <cellXfs count="2">
    <xf fontId="0" fillId="0" borderId="0"/>
    <xf fontId="1" fillId="0" borderId="0"/>
  </cellXfs>
</styleSheet>"""

    wb_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Balance" sheetId="1" r:id="rId1"/>
    <sheet name="Jan27" sheetId="2" r:id="rId2"/>
  </sheets>
</workbook>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
</Relationships>"""

    balance_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        f'<row r="1">{sc("A1", "Name")}</row>'
        f'<row r="2">{sc("A2", "Alice")}</row>'
        f'<row r="3">{sc("A3", "Bob")}</row>'
        f'<row r="4">{sc("A4", "Mei Ling")}</row>'
        f'<row r="5">{sc("A5", "Kai Ho")}</row>'
        "</sheetData></worksheet>"
    )

    jan_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        f'<row r="4">{nc("Y4", 1)}{nc("AD4", 2)}</row>'
        f'<row r="7">{sc("Y7", "Sleeping")}</row>'
        f'<row r="10">{sc("Y10", "9-5")}{sc("AD10", "Sleeping")}{sc("AE10", "9-5")}</row>'
        f'<row r="11">{sc("Y11", "struck_alice_ml")}{sc("AE11", "KH")}</row>'
        f'<row r="23">{nc("A23", 99)}{nc("E23", 4)}{nc("J23", 5)}</row>'
        f'<row r="24">{sc("A24", "Sleeping")}{sc("E24", "Alice")}</row>'
        f'<row r="30">{sc("E30", "Sleeping")}{sc("F30", "9-6")}{sc("G30", "1-9")}{sc("H30", "Night")}{sc("J30", "Sleeping")}</row>'
        f'<row r="31">{sc("F31", "Bob", struck=True)}</row>'
        f'<row r="32">{sc("F32", "KH")}</row>'
        f'<row r="33">{sc("E33", "PMH")}{sc("G33", "10-6")}</row>'
        f'<row r="34">{sc("E34", "Bob")}{sc("G34", "Mei Ling")}</row>'
        f'<row r="37">{sc("E37", "MEETING")}</row>'
        f'<row r="38">{sc("E38", "Bob am FU")}</row>'
        "</sheetData></worksheet>"
    )

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared_strings_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", balance_xml)
        zf.writestr("xl/worksheets/sheet2.xml", jan_xml)


class TestOOXMLParser(unittest.TestCase):
    def test_strikethrough_overflow_ph_aliases_and_typo_healing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "test_2027.xlsx"
            _build_minimal_xlsx(xlsx)
            roster = ds.parse_roster_xlsx(xlsx)

            self.assertEqual(roster.year, 2027)
            self.assertIn(date(2027, 1, 1), roster.ph_dates)
            self.assertEqual(roster.schedule[date(2027, 1, 1)]["Mei Ling"].shift, "9-5")
            self.assertEqual(roster.schedule[date(2027, 1, 1)]["Mei Ling"].hours, 0.0)
            self.assertEqual(roster.schedule[date(2027, 1, 1)]["Alice"].shift, "Off")

            self.assertIn(date(2027, 1, 3), roster.schedule)

            mon4 = roster.schedule[date(2027, 1, 4)]
            self.assertEqual(mon4["Alice"].shift, "AL")
            self.assertEqual(mon4["Kai Ho"].shift, "9-6")
            self.assertEqual(mon4["Mei Ling"].shift, "10-6")
            self.assertFalse(mon4["Bob"].is_available_for_work)
            self.assertEqual(mon4["Bob"].shift, "9-5")

            sat2 = roster.schedule[date(2027, 1, 2)]
            self.assertEqual(sat2["Kai Ho"].shift, "9-5")
            self.assertEqual(sat2["Alice"].shift, "Off")


class TestSwapRulesAndSolver(unittest.TestCase):
    def test_already_regular_day_9_5_needs_no_swap(self) -> None:
        roster = _make_roster(["Alice", "Bob"], date(2027, 1, 4), 14, leave_slots={date(2027, 1, 4): ["Chris", "Jordan"]})
        res = ds.find_swaps(roster, "Alice", date(2027, 1, 4), today=date(2027, 1, 1))
        self.assertIn("no shift swap is needed", res["notice"].lower())
        self.assertEqual(res["leave_slots_on_date"], ["Chris", "Jordan"])

    def test_10_6_same_day_direct_no_payback(self) -> None:
        d = date(2027, 1, 4)
        roster = _make_roster(["Alice", "Bob"], date(2027, 1, 1), 20, overrides={(d, "Alice"): "10-6"})
        res = ds.find_swaps(roster, "Alice", d, today=date(2027, 1, 1))
        self.assertTrue(res["options"])
        opt = res["options"][0]
        self.assertEqual(opt.level, 1)
        self.assertEqual(opt.category, "same_day_direct")
        self.assertFalse(opt.is_favor)
        self.assertEqual(len(opt.forms[0].rows), 1)
        self.assertTrue(opt.forms[0].hours_balanced)

    def test_9_6_strict_9h_weekday_only(self) -> None:
        d1 = date(2027, 1, 4)
        d2 = date(2027, 1, 6)
        roster = _make_roster(
            ["Alice", "Bob", "Carol"],
            date(2027, 1, 1),
            20,
            overrides={(d1, "Alice"): "9-6", (d2, "Bob"): "9-6"},
        )
        res = ds.find_swaps(roster, "Alice", d1, today=date(2027, 1, 1))
        self.assertTrue(res["options"])
        for opt in res["options"]:
            self.assertEqual(opt.partners, ["Bob"])
            self.assertEqual(opt.category, "reciprocal_same_shift")
            self.assertEqual(opt.forms[0].orig_total_before, 17.0)
            self.assertEqual(opt.forms[0].orig_total_after, 17.0)

    def test_fri_night_sat_sleep_12h_direct_combo_with_fri_9_5_sat_9_1(self) -> None:
        fri = date(2027, 1, 8)
        sat = date(2027, 1, 9)
        roster = _make_roster(
            ["Alice", "Bob"],
            date(2027, 1, 1),
            25,
            overrides={
                (fri, "Alice"): "Night",
                (sat, "Alice"): "Sleeping",
                (fri, "Bob"): "9-5",
                (sat, "Bob"): "9-1",
            },
        )
        res = ds.find_swaps(roster, "Alice", sat, today=date(2027, 1, 1))
        self.assertEqual(res["coupled_block"], [fri.isoformat(), sat.isoformat()])
        combo = [o for o in res["options"] if o.category == "equal_hour_night_combo"]
        self.assertEqual(len(combo), 1)
        form = combo[0].forms[0]
        self.assertEqual(form.orig_total_before, 12.0)
        self.assertEqual(form.orig_total_after, 12.0)
        self.assertEqual(form.partner_total_before, 12.0)
        self.assertEqual(form.partner_total_after, 12.0)

    def test_cross_ph_night_3h_matches_only_3h_pattern(self) -> None:
        roster = _make_roster(
            ["Alice", "Bob", "Carol"],
            date(2027, 1, 1),
            25,
            ph_dates={date(2027, 1, 9), date(2027, 1, 12)},
            overrides={
                (date(2027, 1, 8), "Alice"): "Night",
                (date(2027, 1, 9), "Alice"): "Sleeping",
                (date(2027, 1, 11), "Bob"): "Night",
                (date(2027, 1, 12), "Bob"): "Sleeping",
                (date(2027, 1, 13), "Carol"): "Night",
                (date(2027, 1, 14), "Carol"): "Sleeping",
            },
        )
        res = ds.find_swaps(roster, "Alice", date(2027, 1, 8), today=date(2027, 1, 1))
        self.assertTrue(res["options"])
        self.assertTrue(all(o.partners == ["Bob"] for o in res["options"]))

    def test_ph_0h_giveaway_is_level_0(self) -> None:
        ph = date(2027, 1, 1)
        roster = _make_roster(["Alice", "Bob"], date(2027, 1, 1), 14, ph_dates={ph}, overrides={(ph, "Alice"): "9-5"})
        res = ds.find_swaps(roster, "Alice", ph, today=date(2027, 1, 1))
        self.assertEqual(res["options"][0].level, 0)
        self.assertEqual(res["options"][0].category, "ph_giveaway")

    def test_weekend_2for1_and_9_9_merge(self) -> None:
        sat1 = date(2027, 1, 9)
        sat2 = date(2027, 1, 16)
        sun2 = date(2027, 1, 17)
        sat3 = date(2027, 1, 23)
        roster = _make_roster(
            ["Alice", "Bob", "Carol"],
            date(2027, 1, 1),
            35,
            overrides={
                (sat1, "Alice"): "1-9",
                (sat2, "Bob"): "9-1",
                (sat3, "Bob"): "9-1",
                (sat1, "Carol"): "9-1",
                (sun2, "Carol"): "9-5",
            },
        )
        res = ds.find_swaps(roster, "Alice", sat1, today=date(2027, 1, 1))
        cats = {o.category for o in res["options"]}
        self.assertIn("weekend_2for1", cats)
        self.assertIn("weekend_merge_9_9", cats)

    def test_consecutive_7_days_mon_to_sun_rejected(self) -> None:
        roster = _make_roster(["Alice"], date(2027, 1, 1), 30)
        ok, _, _ = ds.check_consecutive_days(
            roster, "Alice", {date(2027, 1, 9): "9-5", date(2027, 1, 10): "9-5"}, [date(2027, 1, 9)]
        )
        self.assertFalse(ok)

    def test_consecutive_7_days_sun_to_sat_exception_allowed(self) -> None:
        roster = _make_roster(["Alice"], date(2027, 1, 1), 30)
        ok, notes, _ = ds.check_consecutive_days(
            roster, "Alice", {date(2027, 1, 10): "9-5", date(2027, 1, 16): "9-1"}, [date(2027, 1, 10)]
        )
        self.assertTrue(ok)
        self.assertTrue(any("Sun–Sat" in n for n in notes))

    def test_consecutive_sat_sun_night_block_emits_sr_reminder_without_double_rest(self) -> None:
        roster = _make_roster(["Alice"], date(2027, 1, 1), 30)
        ok, notes, srs = ds.check_consecutive_days(
            roster,
            "Alice",
            {date(2027, 1, 9): "Night", date(2027, 1, 10): "Sleeping", date(2027, 1, 16): "9-1"},
            [date(2027, 1, 9)],
        )
        self.assertTrue(ok)
        self.assertTrue(any("Sat–Sun Night Block" in n for n in notes))
        self.assertTrue(any("SR" in s for s in srs))

    def test_consecutive_sat_sun_night_block_no_reminder_with_double_rest(self) -> None:
        roster = _make_roster(["Alice"], date(2027, 1, 1), 30)
        ok, _, srs = ds.check_consecutive_days(
            roster,
            "Alice",
            {date(2027, 1, 9): "Night", date(2027, 1, 10): "Sleeping"},
            [date(2027, 1, 9)],
        )
        self.assertTrue(ok)
        self.assertEqual(srs, [])

    def test_level_2_two_step_chain_when_preferred_colleague_busy(self) -> None:
        d1 = date(2027, 1, 4)
        d2 = date(2027, 1, 11)
        roster = _make_roster(
            ["Alice", "Bob", "Carol"],
            date(2027, 1, 1),
            20,
            overrides={
                (d1, "Alice"): "9-6",
                (d1, "Bob"): "10-6",
                (d2, "Bob"): "9-6",
            },
        )
        res = ds.find_swaps(roster, "Alice", d1, today=date(2027, 1, 1), prefer=["Bob"])
        l2 = [o for o in res["options"] if o.level == 2]
        self.assertEqual(len(l2), 1)
        self.assertEqual(len(l2[0].forms), 2)
        self.assertEqual(l2[0].partners, ["Carol", "Bob"])

    def test_no_past_dates_and_avoid_filter(self) -> None:
        d1 = date(2027, 1, 11)
        d_past = date(2027, 1, 4)
        d_future = date(2027, 1, 18)
        roster = _make_roster(
            ["Alice", "Bob", "Carol"],
            date(2027, 1, 1),
            25,
            overrides={
                (d1, "Alice"): "9-6",
                (d_past, "Bob"): "9-6",
                (d_future, "Carol"): "9-6",
            },
        )
        res = ds.find_swaps(roster, "Alice", d1, today=date(2027, 1, 10), avoid=["Carol"])
        self.assertEqual(res["options"], [])

    def test_cli_setup_import_status_and_find_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "state"
            xlsx = Path(tmp) / "Leave_Relief_Shift_Calendar_2027.xlsx"
            _build_minimal_xlsx(xlsx)

            buf = io.StringIO()
            old_stdout = sys.stdout
            try:
                sys.stdout = buf
                self.assertEqual(ds.main(["--data-dir", str(data_dir), "setup", "--staff", "Mei Ling", "--lang", "yue"]), 0)
                setup_out = json.loads(buf.getvalue())
                self.assertEqual(setup_out["status"], "ok")

                buf.seek(0)
                buf.truncate(0)
                self.assertEqual(ds.main(["--data-dir", str(data_dir), "import", str(xlsx)]), 0)
                imp_out = json.loads(buf.getvalue())
                self.assertEqual(imp_out["status"], "imported")
                self.assertEqual(imp_out["year"], 2027)

                buf.seek(0)
                buf.truncate(0)
                self.assertEqual(
                    ds.main(["--data-dir", str(data_dir), "find", "--staff", "ML", "--date", "01/01/2027", "--today", "2027-01-01", "--json"]),
                    0,
                )
                find_out = json.loads(buf.getvalue())
                self.assertEqual(find_out["staff"], "Mei Ling")
                self.assertEqual(find_out["options"][0]["level"], 0)
            finally:
                sys.stdout = old_stdout


    def test_ooxml_cell_strike_inherited_by_run_without_rpr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "strike_inherit_2027.xlsx"
            shared_strings_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="10" uniqueCount="10">
  <si><t>Name</t></si>
  <si><t>Alice</t></si>
  <si><t>Daniel</t></si>
  <si><t>Sleeping</t></si>
  <si><t>9-5</t></si>
  <si><t>1-9</t></si>
  <si><t>Night</t></si>
  <si><t>9-1</t></si>
  <si><t>Day Off</t></si>
  <si><r><t>Alice</t></r><r><rPr><sz val="11"/></rPr><t xml:space="preserve"> Daniel</t></r></si>
</sst>"""
            styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><name val="Arial"/></font>
    <font><strike/><name val="Arial"/></font>
  </fonts>
  <fills count="1"><fill><patternFill patternType="none"/></fill></fills>
  <borders count="1"><border/></borders>
  <cellXfs count="2">
    <xf fontId="0" fillId="0" borderId="0"/>
    <xf fontId="1" fillId="0" borderId="0"/>
  </cellXfs>
</styleSheet>"""
            wb_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Balance" sheetId="1" r:id="rId1"/>
    <sheet name="Mar27" sheetId="2" r:id="rId2"/>
  </sheets>
</workbook>"""
            rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
</Relationships>"""
            bal_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
  <row r="1"><c r="A1" t="s"><v>0</v></c></row>
  <row r="2"><c r="A2" t="s"><v>1</v></c></row>
  <row r="3"><c r="A3" t="s"><v>2</v></c></row>
</sheetData></worksheet>"""
            mar_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
  <row r="42"><c r="AD42"><v>20</v></c></row>
  <row r="48"><c r="AD48" t="s"><v>3</v></c><c r="AE48" t="s"><v>4</v></c><c r="AF48" t="s"><v>5</v></c><c r="AG48" t="s"><v>6</v></c></row>
  <row r="51"><c r="AD51" t="s"><v>7</v></c></row>
  <row r="52"><c r="AF52" t="s" s="1"><v>9</v></c></row>
  <row r="56"><c r="AD56" t="s"><v>8</v></c></row>
</sheetData></worksheet>"""
            with zipfile.ZipFile(xlsx, "w") as zf:
                zf.writestr("xl/sharedStrings.xml", shared_strings_xml)
                zf.writestr("xl/styles.xml", styles_xml)
                zf.writestr("xl/workbook.xml", wb_xml)
                zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
                zf.writestr("xl/worksheets/sheet1.xml", bal_xml)
                zf.writestr("xl/worksheets/sheet2.xml", mar_xml)

            roster = ds.parse_roster_xlsx(xlsx)
            sat20 = roster.schedule[date(2027, 3, 20)]
            self.assertEqual(sat20["Daniel"].shift, "9-1")
            self.assertEqual(sat20["Alice"].shift, "Off")
            self.assertIn("Alice", roster.strike_audit[date(2027, 3, 20)])

    def test_weekly_true_rest_day_blocks_sun_when_sat_is_ala_or_working(self) -> None:
        roster = _make_roster(
            ["Daniel"],
            date(2027, 1, 18),
            14,
            overrides={(date(2027, 1, 23), "Daniel"): "ALA"},
        )
        ok, msgs, _ = ds.check_consecutive_days(
            roster, "Daniel", {date(2027, 1, 24): "9-1"}, [date(2027, 1, 24)]
        )
        self.assertFalse(ok)
        self.assertTrue(any("0 true Rest Days" in m for m in msgs))

    def test_sat_ph_sunday_counts_zero_hours_and_cannot_balance_regular_sunday(self) -> None:
        sat_ph = date(2027, 2, 6)
        sun_after_ph = date(2027, 2, 7)
        reg_sun = date(2027, 1, 31)
        roster = _make_roster(
            ["Daniel", "Bob"],
            date(2027, 1, 25),
            21,
            ph_dates={sat_ph},
            overrides={
                (reg_sun, "Daniel"): "9-5",
                (sun_after_ph, "Bob"): "9-5",
            },
        )
        roster.sat_ph_sundays.add(sun_after_ph)
        for assign in roster.schedule[sun_after_ph].values():
            assign.is_sat_ph_sunday = True

        self.assertEqual(roster.schedule[sun_after_ph]["Bob"].hours, 0.0)
        res = ds.find_swaps(roster, "Daniel", reg_sun, today=date(2027, 1, 25))
        self.assertEqual(res["options"], [])

    def test_sr_week_requires_double_rest_unless_spare_day_off_within_30d_forward(self) -> None:
        overrides_no_spare = {
            (date(2027, 4, 10), "Daniel"): "Night",
            (date(2027, 4, 11), "Daniel"): "Sleeping",
            (date(2027, 4, 17), "Daniel"): "SR",
            (date(2027, 4, 24), "Daniel"): "9-1",
            (date(2027, 5, 1), "Daniel"): "9-1",
            (date(2027, 5, 8), "Daniel"): "1-9",
        }
        roster_no_spare = _make_roster(["Daniel"], date(2027, 4, 5), 42, overrides=overrides_no_spare)
        ok_no, msgs_no, _ = ds.check_consecutive_days(
            roster_no_spare, "Daniel", {date(2027, 4, 18): "9-1"}, [date(2027, 4, 18)]
        )
        self.assertFalse(ok_no)
        self.assertTrue(any("no spare Day Off exists" in m for m in msgs_no))

        overrides_with_spare = dict(overrides_no_spare)
        del overrides_with_spare[(date(2027, 4, 24), "Daniel")]
        roster_spare = _make_roster(["Daniel"], date(2027, 4, 5), 42, overrides=overrides_with_spare)
        ok_yes, notes_yes, _ = ds.check_consecutive_days(
            roster_spare, "Daniel", {date(2027, 4, 18): "9-1"}, [date(2027, 4, 18)]
        )
        self.assertTrue(ok_yes)
        self.assertTrue(any("relocate" in n for n in notes_yes))

    def test_unavailable_ranges_and_independent_verify_counter_check(self) -> None:
        d1 = date(2027, 1, 31)
        d_blocked = date(2027, 2, 14)
        d_open = date(2027, 3, 7)
        roster = _make_roster(
            ["Daniel", "Bob"],
            date(2027, 1, 25),
            60,
            overrides={
                (d1, "Daniel"): "9-5",
                (d_blocked, "Bob"): "9-5",
                (d_open, "Bob"): "9-5",
            },
        )
        res = ds.find_swaps(
            roster,
            "Daniel",
            d1,
            today=date(2027, 1, 25),
            unavailable="2027-02-05..2027-02-28",
        )
        self.assertEqual(len(res["options"]), 1)
        opt = res["options"][0]
        self.assertTrue(opt.verified)
        self.assertIn("weekly_true_rest_day_ok", opt.verification_checks)
        self.assertEqual([r.dt for r in opt.forms[0].rows], [d1, d_open])

        bad_form = ds.SwapForm(
            orig_staff="Daniel",
            partner_staff="Bob",
            rows=[ds.SwapRow(d1, "Daniel", "9-5", "Off", 8.0, "Bob", "Off", "9-5", 0.0)],
            orig_total_before=8.0, orig_total_after=0.0,
            partner_total_before=0.0, partner_total_after=8.0,
            hours_balanced=False,
        )
        bad_opt = ds.SwapOption(1, "tampered", 50.0, ["Bob"], [bad_form], "bad", True)
        passed, reasons = ds.verify_swap_option(roster, bad_opt, date(2027, 1, 25))
        self.assertFalse(passed)
        self.assertTrue(any("unbalanced_hours" in r for r in reasons))


class TestVisualAuditParserRegressions(unittest.TestCase):
    def test_dl1_typo_and_unclosed_paren_extraction(self) -> None:
        staff = ["Alice", "Charlie", "Shirley"]
        aliases = ds._build_aliases(staff)
        self.assertEqual(
            ds._extract_staff_mentions("Ailce", staff, aliases),
            [ds.StaffMention("Alice", "")],
        )
        self.assertEqual(
            ds._extract_staff_mentions("Sheirley", staff, aliases),
            [ds.StaffMention("Shirley", "")],
        )
        self.assertEqual(
            ds._extract_staff_mentions("Shirely(am)", staff, aliases),
            [ds.StaffMention("Shirley", "(am)")],
        )
        self.assertEqual(
            ds._extract_staff_mentions("Charlie(ALA0", staff, aliases),
            [ds.StaffMention("Charlie", "(ALA0")],
        )

    def test_weekday_queue_priority_pmh_overflow_and_specific_leave_preservation(self) -> None:
        staff = ["Alice", "Bob", "Charlie", "David", "Evelyn"]
        aliases = ds._build_aliases(staff)
        grid = {
            (4, "E"): "1",
            (4, "J"): "2",
            (5, "E"): "Alice(AH for 6/2/27)",
            (8, "E"): "QUEUING PRIORITY",
            (9, "E"): "Alice",
            (9, "J"): "Bob",
            (10, "J"): "Evelyn(pm)",
            (11, "J"): "Sleeping",
            (11, "K"): "9-6",
            (11, "L"): "1-9",
            (11, "M"): "Night",
            (12, "J"): "Charlie",
            (12, "K"): "Ailce",
            (12, "M"): "Evelyn",
            (14, "J"): "PMH",
            (14, "L"): "David",
        }
        day_mon = {s: ds.DayAssignment("9-5") for s in staff}
        leaves_mon: list[str] = []
        ds._parse_weekday(grid, 4, 23, "E", ["D", "E", "F", "G", "H"], day_mon, leaves_mon, staff, aliases, week_queue_row=8)
        self.assertEqual(day_mon["Alice"].shift, "AH")

        day_tue = {s: ds.DayAssignment("9-5") for s in staff}
        leaves_tue: list[str] = []
        ds._parse_weekday(grid, 4, 23, "J", ["I", "J", "K", "L", "M"], day_tue, leaves_tue, staff, aliases, week_queue_row=8)
        self.assertEqual(day_tue["Bob"].shift, "9-5")
        self.assertEqual(day_tue["Alice"].shift, "9-6")
        self.assertEqual(day_tue["David"].shift, "1-9")
        self.assertEqual(day_tue["Evelyn"].shift, "Night")
        self.assertEqual(day_tue["Evelyn"].half_leave, "PM")

    def test_saturday_am_leave_preserves_non_morning_shifts_and_ala_specificity(self) -> None:
        staff = ["Alice", "Bob", "Charlie", "David", "Evelyn"]
        aliases = ds._build_aliases(staff)
        grid = {
            (23, "AD"): "9",
            (24, "AD"): "Alice(am)",
            (25, "AD"): "Bob(am)",
            (26, "AD"): "Charlie(am)",
            (27, "AE"): "David(ALA)",
            (28, "AD"): "David",
            (29, "AD"): "Sleeping",
            (29, "AE"): "9-5",
            (29, "AF"): "1-9",
            (29, "AG"): "Night",
            (30, "AD"): "Alice",
            (30, "AE"): "Evelyn",
            (32, "AD"): "9-1",
            (32, "AF"): "Bob",
            (33, "AD"): "Charlie",
            (34, "AF"): "Bob",
            (37, "AD"): "Day Off",
        }
        day_sat = {s: ds.DayAssignment("Off") for s in staff}
        leaves_sat: list[str] = []
        ds._parse_saturday(grid, 23, 42, "AD", ["AC", "AD", "AE", "AF", "AG"], day_sat, leaves_sat, staff, aliases)
        self.assertEqual(day_sat["Alice"].shift, "Sleeping")
        self.assertEqual(day_sat["Alice"].half_leave, "AM")
        self.assertEqual(day_sat["Bob"].shift, "1-9")
        self.assertEqual(day_sat["Bob"].half_leave, "AM")
        self.assertEqual(day_sat["Charlie"].shift, "AL")
        self.assertEqual(day_sat["David"].shift, "ALA")

    def test_profile_a_unswapped_major_shift_preserved_over_tentative_al_slot(self) -> None:
        staff = ["Alice", "Bob", "Charlie", "David"]
        aliases = ds._build_aliases(staff)
        grid = {
            (4, "E"): "11",
            (5, "E"): "Alice",
            (6, "E"): "Charlie",
            (11, "E"): "Sleeping",
            (11, "F"): "9-6",
            (11, "G"): "1-9",
            (11, "H"): "Night",
            (12, "F"): "Alice Bob",
            (12, "G"): "Charlie",
            (12, "H"): "David",
        }
        day_thu = {s: ds.DayAssignment("9-5") for s in staff}
        leaves: list[str] = []
        ds._parse_weekday(grid, 4, 22, "E", ["D", "E", "F", "G", "H"], day_thu, leaves, staff, aliases)
        self.assertEqual(day_thu["Alice"].shift, "AL")
        self.assertEqual(day_thu["Bob"].shift, "9-6")
        self.assertEqual(day_thu["Charlie"].shift, "1-9")
        self.assertIn("AL-slot-marked", day_thu["Charlie"].notes)
        self.assertEqual(day_thu["David"].shift, "Night")


class TestPreferenceFilters(unittest.TestCase):
    def test_avoid_months_and_avoid_shifts_filters(self) -> None:
        d_target = date(2027, 1, 31)
        d_feb_95 = date(2027, 2, 14)
        d_mar_19 = date(2027, 3, 7)
        d_mar_95 = date(2027, 3, 21)
        roster = _make_roster(
            ["Daniel", "Bob", "Chris"],
            date(2027, 1, 25),
            70,
            overrides={
                (d_target, "Daniel"): "9-5",
                (d_feb_95, "Bob"): "9-5",
                (d_mar_19, "Chris"): "1-9",
                (d_mar_95, "Bob"): "9-5",
            },
        )
        res_feb_blocked = ds.find_swaps(
            roster,
            "Daniel",
            d_target,
            today=date(2027, 1, 25),
            avoid_months="Feb",
        )
        payback_dates_feb = {r.dt for o in res_feb_blocked["options"] for f in o.forms for r in f.rows if r.dt != d_target}
        self.assertNotIn(d_feb_95, payback_dates_feb)
        self.assertIn(d_mar_19, payback_dates_feb)
        self.assertEqual(res_feb_blocked["avoid_months"], ["2027-02"])

        res_both = ds.find_swaps(
            roster,
            "Daniel",
            d_target,
            today=date(2027, 1, 25),
            avoid_months="2027-02",
            avoid_shifts="1-9",
        )
        self.assertEqual(len(res_both["options"]), 1)
        self.assertEqual(res_both["avoid_shifts"], ["1-9"])
        self.assertEqual([r.dt for r in res_both["options"][0].forms[0].rows], [d_target, d_mar_95])

    def test_parse_avoid_months_and_shifts_validation(self) -> None:
        self.assertEqual(ds.parse_avoid_months("2,2027-03,Apr", 2027), {(2027, 2), (2027, 3), (2027, 4)})
        self.assertEqual(ds.parse_avoid_shifts("night,1-9"), {"Night", "Sleeping", "1-9"})
        with self.assertRaises(ValueError):
            ds.parse_avoid_months("13", 2027)
        with self.assertRaises(ValueError):
            ds.parse_avoid_shifts("unknown-shift")


class TestCustomSwapVerifier(unittest.TestCase):
    def test_verify_custom_swap_accepts_creative_multi_day_equal_hour_combo(self) -> None:
        d_sun = date(2027, 1, 31)
        d_sat1 = date(2027, 2, 13)
        d_sat2 = date(2027, 2, 27)
        roster = _make_roster(
            ["Daniel", "Bob"],
            date(2027, 1, 25),
            50,
            overrides={
                (d_sun, "Daniel"): "9-5",
                (d_sat1, "Daniel"): "9-1",
                (d_sat2, "Bob"): "9-9",
            },
        )
        res = ds.verify_custom_swap(
            roster,
            "Daniel",
            "Bob",
            legs=[
                (d_sun, "Off", "9-5"),
                (d_sat1, "Off", "9-1"),
                (d_sat2, "9-9", "Off"),
            ],
            today=date(2027, 1, 25),
            unavailable="2027-01-31",
        )
        self.assertTrue(res["verified"])
        self.assertEqual(res["orig_total_before"], 12.0)
        self.assertEqual(res["orig_total_after"], 12.0)
        self.assertEqual(res["partner_total_before"], 12.0)
        self.assertEqual(res["partner_total_after"], 12.0)
        self.assertIn("**Shift duty swapping**", res["form_markdown"])
        self.assertIn("hours_balanced_0h", res["checks"])

        res_blocked_payback = ds.verify_custom_swap(
            roster,
            "Daniel",
            "Bob",
            legs=[
                (d_sun, "Off", "9-5"),
                (d_sat1, "Off", "9-1"),
                (d_sat2, "9-9", "Off"),
            ],
            today=date(2027, 1, 25),
            unavailable="2027-02-27",
        )
        self.assertFalse(res_blocked_payback["verified"])
        self.assertTrue(any("unavailable_staff" in f for f in res_blocked_payback["failures"]))

    def test_verify_custom_swap_rejects_unbalanced_and_weekly_rest_violation(self) -> None:
        d_sat_ala = date(2027, 1, 23)
        d_sun = date(2027, 1, 24)
        d_sun2 = date(2027, 1, 31)
        roster = _make_roster(
            ["Daniel", "Bob"],
            date(2027, 1, 18),
            21,
            overrides={
                (d_sat_ala, "Daniel"): "ALA",
                (d_sun, "Bob"): "9-5",
                (d_sun2, "Daniel"): "9-5",
            },
        )
        res_rest = ds.verify_custom_swap(
            roster,
            "Daniel",
            "Bob",
            legs=[(d_sun2, "Off", "9-5"), (d_sun, "9-5", "Off")],
            today=date(2027, 1, 18),
        )
        self.assertFalse(res_rest["verified"])
        self.assertTrue(any("0 true Rest Days" in f for f in res_rest["failures"]))
        self.assertEqual(res_rest["form_markdown"], "")

        res_unbal = ds.verify_custom_swap(
            roster,
            "Daniel",
            "Bob",
            legs=[(d_sun2, "Off", "9-5")],
            today=date(2027, 1, 18),
        )
        self.assertFalse(res_unbal["verified"])
        self.assertTrue(any("unbalanced_hours" in f for f in res_unbal["failures"]))

    def test_cli_verify_json_pass_and_fail_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "calendar.xlsx"
            data_dir = Path(td) / "data"
            _build_minimal_xlsx(xlsx)

            old_stdout = sys.stdout
            try:
                buf_ok = io.StringIO()
                sys.stdout = buf_ok
                rc_ok = ds.main([
                    "--data-dir", str(data_dir),
                    "verify",
                    "--xlsx", str(xlsx),
                    "--orig", "ML",
                    "--partner", "KH",
                    "--leg", "2027-01-01:Off:9-5",
                    "--today", "2027-01-01",
                    "--json",
                ])
                self.assertEqual(rc_ok, 0)
                payload_ok = json.loads(buf_ok.getvalue())
                self.assertTrue(payload_ok["verified"])
                self.assertIn("**Shift duty swapping**", payload_ok["form_markdown"])

                buf_bad = io.StringIO()
                sys.stdout = buf_bad
                rc_bad = ds.main([
                    "--data-dir", str(data_dir),
                    "verify",
                    "--xlsx", str(xlsx),
                    "--orig", "ML",
                    "--partner", "KH",
                    "--leg", "2027-01-04:Off:9-5",
                    "--today", "2027-01-01",
                    "--json",
                ])
                self.assertEqual(rc_bad, 1)
                payload_bad = json.loads(buf_bad.getvalue())
                self.assertFalse(payload_bad["verified"])
                self.assertTrue(payload_bad["failures"])
            finally:
                sys.stdout = old_stdout


class TestStrictSrWindowAndRelease(unittest.TestCase):
    def test_newly_acquired_sat_night_rejected_without_spare_day_off_and_rejects_prev_month(self) -> None:
        roster = _make_roster(
            ["Daniel"],
            date(2027, 3, 22),
            65,
            overrides={
                (date(2027, 4, 3), "Daniel"): "9-1",
                (date(2027, 4, 10), "Daniel"): "9-1",
                (date(2027, 4, 24), "Daniel"): "9-1",
                (date(2027, 5, 1), "Daniel"): "9-1",
                (date(2027, 5, 8), "Daniel"): "9-1",
                (date(2027, 5, 15), "Daniel"): "9-1",
            },
        )
        ok, msgs, _ = ds.check_consecutive_days(
            roster,
            "Daniel",
            {date(2027, 4, 17): "Night", date(2027, 4, 18): "Sleeping"},
            [date(2027, 4, 17)],
        )
        self.assertFalse(ok)
        self.assertTrue(any("confirmed spare Day Off" in m for m in msgs))

    def test_same_month_backward_spare_day_off_satisfies_sr_requirement(self) -> None:
        roster = _make_roster(
            ["Daniel"],
            date(2027, 3, 29),
            55,
            overrides={
                (date(2027, 4, 10), "Daniel"): "9-1",
                (date(2027, 4, 24), "Daniel"): "9-1",
                (date(2027, 5, 1), "Daniel"): "9-1",
                (date(2027, 5, 8), "Daniel"): "9-1",
                (date(2027, 5, 15), "Daniel"): "9-1",
            },
        )
        ok, _, srs = ds.check_consecutive_days(
            roster,
            "Daniel",
            {date(2027, 4, 17): "Night", date(2027, 4, 18): "Sleeping"},
            [date(2027, 4, 17)],
        )
        self.assertTrue(ok)
        self.assertTrue(any("2027-04-03" in s or "2027-04-04" in s for s in srs))

    def test_swapping_away_sat_night_releases_paired_sr_for_same_month_swap(self) -> None:
        roster = _make_roster(
            ["Daniel", "Bob"],
            date(2027, 4, 1),
            45,
            overrides={
                (date(2027, 4, 3), "Daniel"): "1-9",
                (date(2027, 4, 10), "Daniel"): "Night",
                (date(2027, 4, 11), "Daniel"): "Sleeping",
                (date(2027, 4, 17), "Daniel"): "SR",
                (date(2027, 4, 24), "Daniel"): "9-1",
                (date(2027, 5, 1), "Daniel"): "9-1",
                (date(2027, 5, 8), "Daniel"): "9-1",
                (date(2027, 4, 17), "Bob"): "Night",
                (date(2027, 4, 18), "Bob"): "Sleeping",
                (date(2027, 4, 24), "Bob"): "SR",
            },
        )
        res = ds.verify_custom_swap(
            roster,
            "Daniel",
            "Bob",
            legs=[
                (date(2027, 4, 10), "Off", "Night"),
                (date(2027, 4, 11), "Off", "Sleeping"),
                (date(2027, 4, 17), "Night", "Off"),
                (date(2027, 4, 18), "Sleeping", "Off"),
            ],
            today=date(2027, 4, 1),
        )
        self.assertTrue(res["verified"], f"Expected verified swap using released SR, got {res['failures']}")

    def test_unpublished_future_month_cannot_satisfy_sr_gate(self) -> None:
        staff = [f"Staff{i}" for i in range(1, 9)]
        overrides = {
            (date(2027, 5, 1), "Staff1"): "9-1",
            (date(2027, 5, 8), "Staff2"): "Night",
            (date(2027, 5, 9), "Staff2"): "Sleeping",
        }
        roster = _make_roster(staff, date(2027, 5, 1), 45, overrides=overrides)
        self.assertEqual(ds._published_roster_cutoff(roster), date(2027, 5, 9))
        ok, msgs, _ = ds.check_consecutive_days(
            roster,
            "Staff1",
            {date(2027, 5, 8): "Night", date(2027, 5, 9): "Sleeping"},
            [date(2027, 5, 8)],
        )
        self.assertFalse(ok)
        self.assertTrue(any("unpublished future roster" in m for m in msgs))


class TestMultiStepLevelsAndNightPriority(unittest.TestCase):
    def test_night_for_night_strictly_outranks_non_night_equal_hour_combo(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair", "Casey"],
            date(2027, 4, 1),
            40,
            overrides={
                (date(2027, 4, 9), "Alex"): "Night",
                (date(2027, 4, 10), "Alex"): "Sleeping",
                (date(2027, 4, 16), "Blair"): "Night",
                (date(2027, 4, 17), "Blair"): "Sleeping",
                (date(2027, 4, 9), "Casey"): "9-5",
                (date(2027, 4, 10), "Casey"): "9-1",
            },
        )
        res = ds.find_swaps(roster, "Alex", date(2027, 4, 9), today=date(2027, 4, 1), max_level=1)
        cats = [o.category for o in res["options"]]
        self.assertIn("reciprocal_night_block", cats)
        self.assertIn("equal_hour_night_combo", cats)
        night_opt = next(o for o in res["options"] if o.category == "reciprocal_night_block")
        combo_opt = next(o for o in res["options"] if o.category == "equal_hour_night_combo")
        self.assertGreater(night_opt.score, combo_opt.score)
        self.assertLess(cats.index("reciprocal_night_block"), cats.index("equal_hour_night_combo"))

    def test_level2_sr_dayoff_chain_and_max_level_cap(self) -> None:
        staff = ["Alex", "Blair", "Casey", "Devon"]
        overrides = {
            (date(2027, 4, 3), "Alex"): "9-1",
            (date(2027, 4, 10), "Alex"): "Night",
            (date(2027, 4, 11), "Alex"): "Sleeping",
            (date(2027, 4, 17), "Alex"): "9-1",
            (date(2027, 4, 24), "Alex"): "9-1",
            (date(2027, 5, 1), "Alex"): "9-1",
            (date(2027, 5, 8), "Alex"): "9-1",
            (date(2027, 5, 15), "Alex"): "9-1",
            (date(2027, 5, 22), "Alex"): "9-1",
            (date(2027, 4, 3), "Blair"): "9-1",
            (date(2027, 4, 10), "Blair"): "9-1",
            (date(2027, 4, 17), "Blair"): "9-1",
            (date(2027, 4, 24), "Blair"): "Night",
            (date(2027, 4, 25), "Blair"): "Sleeping",
            (date(2027, 5, 1), "Blair"): "9-1",
            (date(2027, 5, 8), "Blair"): "9-1",
            (date(2027, 5, 15), "Blair"): "9-1",
            (date(2027, 5, 22), "Blair"): "9-1",
            (date(2027, 3, 20), "Casey"): "9-1",
            (date(2027, 3, 27), "Devon"): "9-1",
        }
        roster = _make_roster(staff, date(2027, 3, 15), 75, overrides=overrides)
        res_l1 = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 3, 15), max_level=1)
        self.assertEqual(res_l1["options"], [])
        self.assertEqual(res_l1["effective_max_level"], 1)
        self.assertTrue(res_l1["has_more_advanced"])

        res_auto = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 3, 15))
        sr_chains = [o for o in res_auto["options"] if o.category == "night_sr_dayoff_chain"]
        self.assertTrue(sr_chains, "Expected auto-expansion to discover Level 2 night_sr_dayoff_chain")
        self.assertTrue(all(o.verified for o in sr_chains))
        self.assertEqual(sr_chains[0].level, 2)

    def test_level2_three_party_hour_bridge_and_99_helper_clear(self) -> None:
        staff = ["Alex", "Blair", "Casey", "Devon", "Evan"]
        overrides = {
            (date(2027, 4, 3), "Alex"): "1-9",
            (date(2027, 4, 10), "Alex"): "Night",
            (date(2027, 4, 11), "Alex"): "Sleeping",
            (date(2027, 4, 17), "Alex"): "SR",
            (date(2027, 4, 3), "Blair"): "Night",
            (date(2027, 4, 4), "Blair"): "Sleeping",
            (date(2027, 4, 10), "Blair"): "SR",
            (date(2027, 4, 11), "Casey"): "1-9",
            (date(2027, 4, 17), "Devon"): "Night",
            (date(2027, 4, 18), "Devon"): "Sleeping",
            (date(2027, 4, 24), "Devon"): "SR",
            (date(2027, 4, 10), "Devon"): "9-9",
            (date(2027, 3, 20), "Evan"): "9-5",
            (date(2027, 3, 27), "Evan"): "9-1",
            (date(2027, 4, 25), "Alex"): "9-1",
        }
        roster = _make_roster(staff, date(2027, 3, 15), 55, overrides=overrides)
        res = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 3, 15))
        cats = {o.category for o in res["options"]}
        self.assertIn("three_party_hour_bridge", cats)
        self.assertIn("night_helper_clear", cats)
        for opt in res["options"]:
            self.assertTrue(opt.verified)

    def test_level3_multiday_96_bridge_for_weekend_4h_shift(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair"],
            date(2027, 4, 1),
            35,
            overrides={
                (date(2027, 4, 10), "Alex"): "9-1",
                (date(2027, 4, 5), "Blair"): "9-6",
                (date(2027, 4, 6), "Blair"): "9-6",
                (date(2027, 4, 7), "Blair"): "9-6",
                (date(2027, 4, 8), "Blair"): "9-6",
                (date(2027, 4, 17), "Blair"): "9-5",
                (date(2027, 4, 24), "Blair"): "9-5",
            },
        )
        res = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 4, 1))
        l3 = [o for o in res["options"] if o.category == "level3_multiday_96_bridge"]
        self.assertTrue(l3, "Expected Level 3 4x (9-6 <-> 9-5) bridge for 4h weekend shift")
        self.assertEqual(l3[0].level, 3)
        self.assertTrue(l3[0].verified)
        self.assertEqual(res["effective_max_level"], 3)

    def test_auto_expansion_stops_at_l1_when_three_options_found_and_fallback_marked_unverified(self) -> None:
        staff = ["Alex", "Blair", "Casey", "Devon"]
        roster = _make_roster(
            staff,
            date(2027, 4, 1),
            30,
            overrides={
                (date(2027, 4, 10), "Alex"): "9-1",
                (date(2027, 4, 17), "Blair"): "9-1",
                (date(2027, 4, 17), "Casey"): "9-1",
                (date(2027, 4, 17), "Devon"): "9-1",
            },
        )
        res = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 4, 1))
        self.assertGreaterEqual(len(res["options"]), 3)
        self.assertEqual(res["effective_max_level"], 1)
        self.assertTrue(res["has_more_advanced"])

        staff_fb = [f"S{i}" for i in range(1, 9)]
        roster_fb = _make_roster(
            staff_fb,
            date(2027, 5, 1),
            45,
            overrides={
                (date(2027, 5, 1), "S1"): "9-1",
                (date(2027, 5, 8), "S1"): "Night",
                (date(2027, 5, 9), "S1"): "Sleeping",
                (date(2027, 5, 1), "S2"): "Night",
                (date(2027, 5, 2), "S2"): "Sleeping",
                (date(2027, 5, 9), "S2"): "9-1",
            },
        )
        res_fb = ds.find_swaps(roster_fb, "S1", date(2027, 5, 8), today=date(2027, 5, 1))
        self.assertEqual(res_fb["options"], [])
        self.assertTrue(res_fb["fallbacks"])
        self.assertFalse(res_fb["fallbacks"][0]["verified"])


class TestSessionOverlayCommands(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        old_stdout = sys.stdout
        buf = io.StringIO()
        try:
            sys.stdout = buf
            rc = ds.main(argv)
        finally:
            sys.stdout = old_stdout
        return rc, json.loads(buf.getvalue())

    def test_lock_status_inspect_find_reset_and_import_clear_stale_pending(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "calendar.xlsx"
            data_dir = Path(td) / "data"
            _build_minimal_xlsx(xlsx)

            rc_imp, imp_data = self._run_cli(["--data-dir", str(data_dir), "import", str(xlsx)])
            self.assertEqual(rc_imp, 0)
            self.assertEqual(imp_data["cleared_stale_pending_swaps"], 0)

            rc_bad, bad_data = self._run_cli([
                "--data-dir", str(data_dir),
                "lock",
                "--orig", "ML",
                "--partner", "KH",
                "--leg", "2027-01-04:Off:9-5",
                "--today", "2027-01-01",
                "--json",
            ])
            self.assertEqual(rc_bad, 1)
            self.assertFalse(bad_data["locked"])

            rc_lock, lock_data = self._run_cli([
                "--data-dir", str(data_dir),
                "lock",
                "--orig", "ML",
                "--partner", "KH",
                "--leg", "2027-01-01:Off:9-5",
                "--label", "Jan 1 PH giveaway",
                "--today", "2027-01-01",
                "--json",
            ])
            self.assertEqual(rc_lock, 0)
            self.assertTrue(lock_data["locked"])
            self.assertEqual(lock_data["pending_swaps_count"], 1)

            rc_st, st_data = self._run_cli(["--data-dir", str(data_dir), "status"])
            self.assertEqual(rc_st, 0)
            self.assertEqual(st_data["pending_swaps_count"], 1)
            self.assertEqual(st_data["pending_swaps"][0]["label"], "Jan 1 PH giveaway")

            rc_ins, ins_data = self._run_cli([
                "--data-dir", str(data_dir),
                "inspect",
                "--staff", "ML",
                "--date", "2027-01-01",
            ])
            self.assertEqual(rc_ins, 0)
            self.assertEqual(ins_data["shift"], "Off")
            self.assertEqual(ins_data["pending_swaps_applied"], 1)

            rc_ins_raw, ins_raw = self._run_cli([
                "--data-dir", str(data_dir),
                "inspect",
                "--staff", "ML",
                "--date", "2027-01-01",
                "--no-pending",
            ])
            self.assertEqual(rc_ins_raw, 0)
            self.assertEqual(ins_raw["shift"], "9-5")
            self.assertEqual(ins_raw["pending_swaps_applied"], 0)

            rc_find, find_data = self._run_cli([
                "--data-dir", str(data_dir),
                "find",
                "--staff", "ML",
                "--date", "2027-01-01",
                "--today", "2027-01-01",
                "--json",
            ])
            self.assertEqual(rc_find, 0)
            self.assertEqual(find_data["pending_swaps_applied"], 1)
            self.assertEqual(find_data["current_shift"], "Off")

            rc_rst, rst_data = self._run_cli(["--data-dir", str(data_dir), "reset", "--json"])
            self.assertEqual(rc_rst, 0)
            self.assertEqual(rst_data["cleared_pending_swaps"], 1)
            self.assertTrue(rst_data["roster_preserved"])

            rc_st2, st_data2 = self._run_cli(["--data-dir", str(data_dir), "status"])
            self.assertEqual(rc_st2, 0)
            self.assertEqual(st_data2["pending_swaps_count"], 0)
            self.assertTrue(st_data2["roster_ready"])

            self._run_cli([
                "--data-dir", str(data_dir),
                "lock",
                "--orig", "ML",
                "--partner", "KH",
                "--leg", "2027-01-01:Off:9-5",
                "--today", "2027-01-01",
                "--json",
            ])
            rc_reimp, reimp_data = self._run_cli(["--data-dir", str(data_dir), "import", str(xlsx)])
            self.assertEqual(rc_reimp, 0)
            self.assertEqual(reimp_data["cleared_stale_pending_swaps"], 1)


def _build_profile_b_xlsx(path: Path) -> None:
    entries = [
        "Name", "Alex", "Blair", "Casey", "Devon",
        "Sleeping", "9-6:36pm", "1-9", "Night", "9-5", "9-1", "Day Off",
        "SENIOR LEAD", "QUEUING PRIORITY", "MEETING, S/L AND TRAINING",
        "Robin", "Casey (SR for 2/1/2027)", "Blair (SR on 9/1/2027)",
    ]
    idx = {s: i for i, s in enumerate(entries)}

    def sc(ref: str, key: str) -> str:
        return f'<c r="{ref}" t="s"><v>{idx[key]}</v></c>'

    def nc(ref: str, num: int) -> str:
        return f'<c r="{ref}"><v>{num}</v></c>'

    sst = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(entries)}" uniqueCount="{len(entries)}">'
        + "".join(f"<si><t>{s}</t></si>" for s in entries)
        + "</sst>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="1"><font><name val="Calibri"/></font></fonts>'
        '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellXfs count="1"><xf fontId="0" fillId="0" borderId="0"/></cellXfs>'
        "</styleSheet>"
    )
    wb = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Balance" sheetId="1" r:id="rId1"/><sheet name="Jan27" sheetId="2" r:id="rId2"/></sheets>'
        "</workbook>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        "</Relationships>"
    )
    bal = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        f'<row r="1">{sc("A1", "Name")}</row>'
        f'<row r="2">{sc("A2", "Alex")}</row>'
        f'<row r="3">{sc("A3", "Blair")}</row>'
        f'<row r="4">{sc("A4", "Casey")}</row>'
        f'<row r="5">{sc("A5", "Devon")}</row>'
        "</sheetData></worksheet>"
    )
    jan = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        f'<row r="4">{nc("Y4", 1)}{nc("AD4", 2)}</row>'
        f'<row r="7">{sc("Y7", "Sleeping")}</row>'
        f'<row r="8">{sc("Y8", "Alex")}</row>'
        f'<row r="11">{sc("Y11", "9-5")}</row>'
        f'<row r="12">{sc("Y12", "Robin")}{sc("AD12", "Sleeping")}{sc("AE12", "9-5")}{sc("AF12", "1-9")}{sc("AG12", "Night")}</row>'
        f'<row r="13">{sc("AD13", "Blair")}{sc("AE13", "Robin")}{sc("AF13", "Alex")}{sc("AG13", "Blair (SR on 9/1/2027)")}</row>'
        f'<row r="14">{sc("AG14", "Robin")}</row>'
        f'<row r="15">{sc("AD15", "9-1")}</row>'
        f'<row r="16">{sc("AD16", "Devon")}</row>'
        f'<row r="18">{sc("AD18", "Day Off")}</row>'
        f'<row r="19">{sc("AD19", "Casey (SR for 2/1/2027)")}</row>'
        f'<row r="23">{nc("A23", 3)}{nc("E23", 4)}{nc("J23", 5)}</row>'
        f'<row r="24">{sc("A24", "Sleeping")}</row>'
        f'<row r="25">{sc("A25", "Blair")}{sc("B25", "Robin")}</row>'
        f'<row r="26">{sc("E26", "SENIOR LEAD")}</row>'
        f'<row r="27">{sc("E27", "Devon")}</row>'
        f'<row r="29">{sc("E29", "QUEUING PRIORITY")}</row>'
        f'<row r="31">{sc("E31", "Sleeping")}{sc("F31", "9-6:36pm")}{sc("G31", "1-9")}{sc("H31", "Night")}{sc("J31", "Sleeping")}{sc("K31", "9-6:36pm")}{sc("L31", "1-9")}{sc("M31", "Night")}</row>'
        f'<row r="32">{sc("F32", "Alex")}{sc("G32", "Casey")}{sc("H32", "Blair")}{sc("J32", "Blair")}{sc("K32", "Devon")}</row>'
        f'<row r="33">{sc("G33", "Robin")}{sc("H33", "Robin")}{sc("J33", "Robin")}</row>'
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/sharedStrings.xml", sst)
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/worksheets/sheet1.xml", bal)
        zf.writestr("xl/worksheets/sheet2.xml", jan)


class TestMultiProfileParser(unittest.TestCase):
    def test_profile_b_detection_multistaff_9636_senior_row_and_auxiliary_staff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "profile_b.xlsx"
            _build_profile_b_xlsx(xlsx)
            roster = ds.parse_roster_xlsx(xlsx)

            self.assertEqual(roster.profile, "profile_b")
            self.assertIn("Robin", roster.auxiliary_staff)
            self.assertNotIn("Robin", roster.swap_eligible_staff)
            self.assertIn(date(2027, 1, 1), roster.ph_dates)
            self.assertEqual(roster.schedule[date(2027, 1, 2)]["Blair"].shift, "Night")
            self.assertEqual(roster.schedule[date(2027, 1, 2)]["Robin"].shift, "Night")
            self.assertEqual(roster.schedule[date(2027, 1, 2)]["Casey"].shift, "SR")
            self.assertEqual(roster.schedule[date(2027, 1, 3)]["Blair"].shift, "Sleeping")
            self.assertEqual(roster.schedule[date(2027, 1, 3)]["Robin"].shift, "Sleeping")
            self.assertEqual(roster.schedule[date(2027, 1, 4)]["Alex"].shift, "9-6:36pm")
            self.assertAlmostEqual(roster.schedule[date(2027, 1, 4)]["Alex"].hours, 9.6)
            self.assertEqual(roster.schedule[date(2027, 1, 4)]["Devon"].shift, "9-5")
            self.assertEqual(roster.schedule[date(2027, 1, 4)]["Casey"].shift, "1-9")
            self.assertEqual(roster.schedule[date(2027, 1, 4)]["Robin"].shift, "Night")

            res = ds.find_swaps(roster, "Alex", date(2027, 1, 4), today=date(2027, 1, 1))
            partners = {p for o in res["options"] for p in o.partners}
            self.assertIn("Devon", partners)
            self.assertNotIn("Robin", partners)

            cw = ds.find_coworkers(roster, date(2027, 1, 4), shift_filter="Night")
            night_names = {m["staff"] for m in cw["shifts"].get("Night", [])}
            self.assertEqual(night_names, {"Blair", "Robin"})

    def test_profile_b_visual_audit_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "profile_b_audit.xlsx"
            entries = [
                "Name", "Alex", "Blair", "Casey", "Devon",
                "Sleeping", "9-6:36pm", "1-9", "Night", "9-5", "9-1", "Day Off", "S/L",
                "QUEUING PRIORITY", "SR for 3/1/2027", "AH for 1/1/2027",
                "Devon (2p-5p compen)", "Casey (am)", "Alex (SR on ??)", "Blair (am) meeting",
            ]
            idx = {s: i for i, s in enumerate(entries)}

            def sc(ref: str, key: str, style: int = 0) -> str:
                s_attr = f' s="{style}"' if style else ""
                return f'<c r="{ref}" t="s"{s_attr}><v>{idx[key]}</v></c>'

            def nc(ref: str, num: int) -> str:
                return f'<c r="{ref}"><v>{num}</v></c>'

            sst = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(entries)}" uniqueCount="{len(entries)}">'
                + "".join(f"<si><t>{s}</t></si>" for s in entries)
                + "</sst>"
            )
            styles = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<fonts count="2"><font><name val="Calibri"/></font><font><strike/><name val="Calibri"/></font></fonts>'
                '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
                '<borders count="1"><border/></borders>'
                '<cellXfs count="2"><xf fontId="0" fillId="0" borderId="0"/><xf fontId="1" fillId="0" borderId="0"/></cellXfs>'
                "</styleSheet>"
            )
            wb = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Balance" sheetId="1" r:id="rId1"/><sheet name="Jan27" sheetId="2" r:id="rId2"/></sheets>'
                "</workbook>"
            )
            rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
                "</Relationships>"
            )
            bal = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                f'<row r="1">{sc("A1", "Name")}</row>'
                f'<row r="2">{sc("A2", "Alex")}</row>'
                f'<row r="3">{sc("A3", "Blair")}</row>'
                f'<row r="4">{sc("A4", "Casey")}</row>'
                f'<row r="5">{sc("A5", "Devon")}</row>'
                "</sheetData></worksheet>"
            )
            jan = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                f'<row r="4">{nc("A4", 3)}{nc("E4", 4)}{nc("J4", 5)}{nc("O4", 6)}{nc("AD4", 9)}</row>'
                f'<row r="5">{sc("A5", "Sleeping")}{sc("E5", "Alex")}{sc("F5", "SR for 3/1/2027")}{sc("G5", "Devon (2p-5p compen)")}{sc("J5", "Blair")}{sc("K5", "AH for 1/1/2027")}{sc("L5", "Casey")}{sc("O5", "Alex")}{sc("AD5", "Devon")}</row>'
                f'<row r="6">{sc("A6", "Blair")}{sc("AD6", "Alex")}</row>'
                f'<row r="8">{sc("E8", "QUEUING PRIORITY")}</row>'
                f'<row r="9">{sc("AD9", "Casey (am)")}</row>'
                f'<row r="10">{sc("A10", "S/L")}{sc("E10", "Sleeping", style=1)}{sc("F10", "9-6:36pm")}{sc("G10", "1-9")}{sc("H10", "Night", style=1)}{sc("J10", "Sleeping")}{sc("K10", "9-6:36pm")}{sc("O10", "Sleeping")}{sc("P10", "9-6:36pm")}{sc("AD10", "Sleeping", style=1)}{sc("AE10", "9-5")}{sc("AF10", "1-9")}{sc("AG10", "Night")}</row>'
                f'<row r="11">{sc("A11", "Alex (SR on ??)")}{sc("E11", "Blair")}{sc("F11", "Casey")}{sc("H11", "Devon")}{sc("O11", "Alex")}{sc("AD11", "Blair")}{sc("AE11", "Casey")}{sc("AG11", "Devon")}</row>'
                f'<row r="12">{sc("O12", "9-1")}{sc("AD12", "9-1")}</row>'
                f'<row r="13">{sc("O13", "S/L")}{sc("AD13", "Alex")}</row>'
                f'<row r="14">{sc("O14", "Blair (am) meeting")}</row>'
                "</sheetData></worksheet>"
            )
            with zipfile.ZipFile(xlsx, "w") as zf:
                zf.writestr("xl/workbook.xml", wb)
                zf.writestr("xl/_rels/workbook.xml.rels", rels)
                zf.writestr("xl/sharedStrings.xml", sst)
                zf.writestr("xl/styles.xml", styles)
                zf.writestr("xl/worksheets/sheet1.xml", bal)
                zf.writestr("xl/worksheets/sheet2.xml", jan)

            r = ds.parse_roster_xlsx(xlsx)
            self.assertEqual(r.schedule[date(2027, 1, 3)]["Alex"].shift, "Off")
            self.assertEqual(r.schedule[date(2027, 1, 4)]["Alex"].shift, "SR")
            self.assertEqual(r.schedule[date(2027, 1, 4)]["Blair"].shift, "Sleeping")
            self.assertEqual(r.schedule[date(2027, 1, 4)]["Casey"].shift, "9-6:36pm")
            self.assertEqual(r.schedule[date(2027, 1, 4)]["Devon"].shift, "Night")
            self.assertIn("compen", r.schedule[date(2027, 1, 4)]["Devon"].busy_note)
            self.assertEqual(r.schedule[date(2027, 1, 5)]["Blair"].shift, "AH")
            self.assertEqual(r.schedule[date(2027, 1, 5)]["Casey"].shift, "AL")
            self.assertEqual(r.schedule[date(2027, 1, 6)]["Alex"].shift, "Sleeping")
            self.assertIn("AL-slot-marked", r.schedule[date(2027, 1, 6)]["Alex"].notes)
            self.assertEqual(r.schedule[date(2027, 1, 6)]["Blair"].shift, "9-5")
            self.assertIn("meeting", r.schedule[date(2027, 1, 6)]["Blair"].busy_note)
            self.assertEqual(r.schedule[date(2027, 1, 9)]["Alex"].shift, "AL")
            self.assertEqual(r.schedule[date(2027, 1, 9)]["Blair"].shift, "Sleeping")
            self.assertEqual(r.schedule[date(2027, 1, 9)]["Casey"].shift, "9-5")
            self.assertEqual(r.schedule[date(2027, 1, 9)]["Devon"].shift, "Night")


class TestFairPaybackAlaShiftHoursAnd9636(unittest.TestCase):
    def test_fair_payback_strictly_outranks_1_9_favor_and_no_favor_flag_hides_favors(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair", "Casey"],
            date(2027, 3, 1),
            80,
            overrides={
                (date(2027, 5, 7), "Alex"): "1-9",
                (date(2027, 3, 29), "Blair"): "1-9",
            },
        )
        res = ds.find_swaps(roster, "Alex", date(2027, 5, 7), today=date(2027, 3, 1), top_n=5)
        self.assertTrue(res["options"])
        self.assertEqual(res["options"][0].category, "reciprocal_same_shift")
        self.assertFalse(res["options"][0].is_favor)
        self.assertEqual(res["options"][0].partners, ["Blair"])

        res_no_fav = ds.find_swaps(roster, "Alex", date(2027, 5, 7), today=date(2027, 3, 1), include_favor=False)
        self.assertTrue(all(not o.is_favor for o in res_no_fav["options"]))

    def test_9636_level3_five_days_equals_five_95_plus_8h_weekend(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair"],
            date(2027, 4, 1),
            35,
            overrides={
                (date(2027, 4, 5), "Alex"): "9-6:36pm",
                (date(2027, 4, 6), "Alex"): "9-6:36pm",
                (date(2027, 4, 7), "Alex"): "9-6:36pm",
                (date(2027, 4, 8), "Alex"): "9-6:36pm",
                (date(2027, 4, 9), "Alex"): "9-6:36pm",
                (date(2027, 4, 17), "Blair"): "9-5",
            },
        )
        roster.profile = "profile_b"
        res = ds.find_swaps(roster, "Alex", date(2027, 4, 5), today=date(2027, 4, 1))
        l3 = [o for o in res["options"] if o.category == "level3_multiday_9636_bridge"]
        self.assertTrue(l3, "Expected Level 3 5x 9-6:36pm <-> 5x 9-5 + 8h swap")
        self.assertTrue(l3[0].verified)
        self.assertAlmostEqual(l3[0].forms[0].orig_total_before, 48.0)
        self.assertAlmostEqual(l3[0].forms[0].orig_total_after, 48.0)

    def test_plan_al_period_sat_ph_savings_day8_warning_and_acquire_9_1_mode(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair"],
            date(2027, 4, 1),
            45,
            ph_dates={date(2027, 5, 1)},
            overrides={
                (date(2027, 5, 7), "Alex"): "1-9",
                (date(2027, 5, 8), "Alex"): "1-9",
                (date(2027, 4, 10), "Blair"): "9-1",
                (date(2027, 4, 24), "Alex"): "9-1",
            },
        )
        plan = ds.plan_al_period(roster, "Alex", date(2027, 5, 1), date(2027, 5, 9))
        self.assertEqual(len(plan["periods"]), 2)
        self.assertEqual(plan["periods"][0]["status"], "sat_ph_plus_ala_saves_1_day")
        self.assertEqual(plan["periods"][1]["status"], "incomplete_period_no_ala")
        self.assertFalse(plan["periods"][1]["ala_eligible"])
        self.assertEqual([s["date"] for s in plan["swaps_needed"]], ["2027-05-07", "2027-05-08"])

        plan_off = ds.plan_al_period(roster, "Alex", date(2027, 4, 10), date(2027, 4, 16))
        self.assertEqual(plan_off["periods"][0]["status"], "sat_off_can_acquire_9_1")

        res_acq = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 4, 1), mode="acquire-9-1")
        self.assertTrue(res_acq["options"])
        self.assertEqual(res_acq["options"][0].category, "acquire_9_1_for_ala")
        self.assertTrue(res_acq["options"][0].verified)

    def test_shift_duty_hours_25h_bonus_warning_profile_a_only_and_topup(self) -> None:
        self.assertEqual(ds.shift_duty_hours("1-9", date(2027, 4, 5), False), 1.0)
        self.assertEqual(ds.shift_duty_hours("Night", date(2027, 4, 5), False), 3.0)
        self.assertEqual(ds.shift_duty_hours("Sleeping", date(2027, 4, 6), False), 8.0)
        self.assertEqual(ds.shift_duty_hours("Sleeping", date(2027, 4, 11), False), 9.0)
        self.assertEqual(ds.shift_duty_hours("9-5", date(2027, 4, 11), False), 8.0)
        self.assertEqual(ds.shift_duty_hours("9-5", date(2027, 4, 10), False), 0.0)
        self.assertEqual(ds.shift_duty_hours("9-9", date(2027, 4, 10), False), 1.0)
        self.assertEqual(ds.shift_duty_hours("9-9", date(2027, 4, 11), False), 12.0)

        roster = _make_roster(
            ["Alex", "Blair", "Casey"],
            date(2027, 4, 1),
            45,
            overrides={
                (date(2027, 4, 4), "Blair"): "9-5",
                (date(2027, 4, 11), "Blair"): "9-5",
                (date(2027, 4, 18), "Blair"): "9-5",
                (date(2027, 4, 5), "Blair"): "1-9",
                (date(2027, 4, 6), "Blair"): "1-9",
                (date(2027, 4, 10), "Alex"): "9-5",
                (date(2027, 4, 25), "Casey"): "9-5",
                (date(2027, 4, 17), "Alex"): "9-5",
            },
        )
        totals = ds.compute_monthly_shift_duty_hours(roster, "Blair")
        self.assertEqual(totals["2027-04"], 26.0)

        res_a = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 4, 1), max_level=1)
        blair_opts = [o for o in res_a["options"] if o.partners == ["Blair"]]
        casey_opts = [o for o in res_a["options"] if o.partners == ["Casey"]]
        self.assertTrue(blair_opts and casey_opts)
        self.assertTrue(any("Blair 2027-04" in w and "<25h" in w for w in blair_opts[0].shift_hour_warnings))
        self.assertGreater(casey_opts[0].score, blair_opts[0].score)

        roster.profile = "profile_b"
        res_b = ds.find_swaps(roster, "Alex", date(2027, 4, 10), today=date(2027, 4, 1), max_level=1)
        blair_b = [o for o in res_b["options"] if o.partners == ["Blair"]]
        self.assertTrue(blair_b)
        self.assertEqual(blair_b[0].shift_hour_warnings, [])

        roster.profile = "profile_a"
        topup = ds.suggest_shift_hour_topup(roster, "Alex", year_month="2027-04", today=date(2027, 4, 1))
        self.assertTrue(topup["bonus_applicable"])
        self.assertTrue(topup["topup_options"])
        self.assertGreater(topup["topup_options"][0]["gain_shift_duty_hours"], 0.0)

    def test_cross_roster_coworker_avoid_and_prefer_filters(self) -> None:
        primary = _make_roster(
            ["Alex", "Blair", "Casey"],
            date(2027, 4, 1),
            30,
            overrides={
                (date(2027, 4, 5), "Alex"): "1-9",
                (date(2027, 4, 12), "Blair"): "1-9",
                (date(2027, 4, 13), "Casey"): "1-9",
            },
        )
        partner = _make_roster(
            ["P1", "P2"],
            date(2027, 4, 1),
            30,
            overrides={
                (date(2027, 4, 12), "P1"): "1-9",
                (date(2027, 4, 13), "P2"): "1-9",
            },
        )
        res_avoid = ds.find_swaps(
            primary,
            "Alex",
            date(2027, 4, 5),
            today=date(2027, 4, 1),
            include_favor=False,
            partner_roster=partner,
            avoid_coworkers=["P1"],
        )
        self.assertEqual([o.partners[0] for o in res_avoid["options"]], ["Casey"])

        res_pref = ds.find_swaps(
            primary,
            "Alex",
            date(2027, 4, 5),
            today=date(2027, 4, 1),
            include_favor=False,
            partner_roster=partner,
            prefer_coworkers=["P2"],
        )
        self.assertEqual(res_pref["options"][0].partners, ["Casey"])
        self.assertTrue(any("P2" in n for n in res_pref["options"][0].coworker_notes))


class TestNewCliCommands(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        old_stdout = sys.stdout
        buf = io.StringIO()
        try:
            sys.stdout = buf
            rc = ds.main(argv)
        finally:
            sys.stdout = old_stdout
        return rc, json.loads(buf.getvalue())

    def test_import_partner_coworkers_plan_al_and_shift_hours_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xlsx_a = Path(td) / "roster_a.xlsx"
            xlsx_b = Path(td) / "roster_b.xlsx"
            data_dir = Path(td) / "data"
            _build_minimal_xlsx(xlsx_a)
            _build_profile_b_xlsx(xlsx_b)

            rc_i, imp_a = self._run_cli(["--data-dir", str(data_dir), "import", str(xlsx_a)])
            self.assertEqual(rc_i, 0)
            self.assertEqual(imp_a["profile"], "profile_a")

            rc_ip, imp_p = self._run_cli(["--data-dir", str(data_dir), "import-partner", str(xlsx_b)])
            self.assertEqual(rc_ip, 0)
            self.assertEqual(imp_p["profile"], "profile_b")

            rc_st, st = self._run_cli(["--data-dir", str(data_dir), "status"])
            self.assertEqual(rc_st, 0)
            self.assertTrue(st["partner_roster_ready"])
            self.assertEqual(st["roster_profile"], "profile_a")

            rc_cw, cw = self._run_cli(["--data-dir", str(data_dir), "coworkers", "--date", "2027-01-02", "--shift", "Night", "--json"])
            self.assertEqual(rc_cw, 0)
            self.assertTrue(cw["partner_roster_loaded"])
            self.assertIn("Blair", {m["staff"] for m in cw["shifts"].get("Night", [])})

            rc_al, al_data = self._run_cli([
                "--data-dir", str(data_dir), "plan-al", "--staff", "ML", "--start", "2027-01-01", "--end", "2027-01-04", "--json"
            ])
            self.assertEqual(rc_al, 0)
            self.assertEqual(al_data["total_days"], 4)

            rc_sh, sh_data = self._run_cli([
                "--data-dir", str(data_dir), "shift-hours", "--staff", "ML", "--today", "2027-01-01", "--json"
            ])
            self.assertEqual(rc_sh, 0)
            self.assertTrue(sh_data["bonus_applicable"])

            rc_clr, clr_data = self._run_cli(["--data-dir", str(data_dir), "import-partner", "--clear"])
            self.assertEqual(rc_clr, 0)
            self.assertEqual(clr_data["status"], "cleared_partner_roster")


class TestCodeReviewRegressions(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        old_stdout = sys.stdout
        buf = io.StringIO()
        try:
            sys.stdout = buf
            rc = ds.main(argv)
        finally:
            sys.stdout = old_stdout
        return rc, json.loads(buf.getvalue())

    def test_parse_leg_spec_and_cli_verify_lock_with_9_636pm(self) -> None:
        self.assertEqual(ds._parse_leg_spec("2027-01-04:9-5:9-6:36pm"), (date(2027, 1, 4), "9-5", "9-6:36pm"))
        self.assertEqual(ds._parse_leg_spec("2027-01-05:9-6:36pm:9-5"), (date(2027, 1, 5), "9-6:36pm", "9-5"))
        self.assertEqual(ds._parse_leg_spec("2027-01-05:9-6:36:9-5"), (date(2027, 1, 5), "9-6:36pm", "9-5"))
        self.assertEqual(ds._parse_leg_spec("2027-01-05:9-6:36pm:9-6:36pm"), (date(2027, 1, 5), "9-6:36pm", "9-6:36pm"))
        with self.assertRaises(ValueError):
            ds._parse_leg_spec("invalid_leg")

        with tempfile.TemporaryDirectory() as td:
            xlsx_b = Path(td) / "roster_b.xlsx"
            data_dir = Path(td) / "data"
            _build_profile_b_xlsx(xlsx_b)
            rc_i, _ = self._run_cli(["--data-dir", str(data_dir), "import", str(xlsx_b)])
            self.assertEqual(rc_i, 0)

            rc_v, v_data = self._run_cli([
                "--data-dir", str(data_dir),
                "verify",
                "--orig", "Alex",
                "--partner", "Devon",
                "--leg", "2027-01-04:9-5:9-6:36pm",
                "--leg", "2027-01-05:9-6:36pm:9-5",
                "--today", "2027-01-01",
                "--json",
            ])
            self.assertEqual(rc_v, 0)
            self.assertTrue(v_data["verified"])

            rc_l, l_data = self._run_cli([
                "--data-dir", str(data_dir),
                "lock",
                "--orig", "Alex",
                "--partner", "Devon",
                "--leg", "2027-01-04:9-5:9-6:36",
                "--leg", "2027-01-05:9-6:36:9-5",
                "--today", "2027-01-01",
                "--json",
            ])
            self.assertEqual(rc_l, 0)
            self.assertTrue(l_data["locked"])

    def test_plan_al_excludes_ala_covered_sat_9_1_and_detects_booked_leave(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair"],
            date(2027, 4, 1),
            30,
            overrides={
                (date(2027, 4, 3), "Alex"): "9-1",
                (date(2027, 4, 10), "Alex"): "ALA",
            },
        )
        p1 = ds.plan_al_period(roster, "Alex", date(2027, 4, 3), date(2027, 4, 9))
        self.assertEqual(p1["periods"][0]["status"], "ala_covers_9_1")
        self.assertEqual(p1["swaps_needed"], [])

        p2 = ds.plan_al_period(roster, "Alex", date(2027, 4, 10), date(2027, 4, 16))
        self.assertEqual(p2["periods"][0]["status"], "sat_already_leave_or_sr")
        self.assertEqual(p2["swaps_needed"], [])

    def test_shift_hours_non_padded_month_and_unavailable_does_not_corrupt_totals(self) -> None:
        roster = _make_roster(
            ["Alex", "Blair"],
            date(2027, 4, 1),
            30,
            overrides={
                (date(2027, 4, 4), "Alex"): "9-5",
                (date(2027, 4, 11), "Alex"): "9-5",
                (date(2027, 4, 18), "Alex"): "9-5",
                (date(2027, 4, 25), "Alex"): "9-1",
                (date(2027, 4, 3), "Blair"): "9-5",
            },
        )
        top = ds.suggest_shift_hour_topup(
            roster,
            "Alex",
            year_month="2027-4",
            today=date(2027, 4, 1),
            unavailable="2027-04-04,2027-04-11",
        )
        self.assertEqual(top["target_month"], "2027-04")
        apr_row = next(m for m in top["months"] if m["month"] == "2027-04")
        self.assertEqual(apr_row["shift_duty_hours"], 28.0)
        self.assertEqual(top["topup_options"], [])

        res = ds.find_swaps(
            roster,
            "Alex",
            date(2027, 4, 4),
            today=date(2027, 4, 1),
            unavailable="2027-04-11,2027-04-18",
        )
        blair_opts = [o for o in res["options"] if o.partners == ["Blair"]]
        self.assertTrue(blair_opts)
        self.assertTrue(
            any("Alex" in w and "28h -> 20h" in w for w in blair_opts[0].shift_hour_warnings)
        )


class TestPackagingSync(unittest.TestCase):
    def test_gemini_gem_pack_matches_skill_sources(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        self.assertEqual(
            (repo / "skills/duty-swap/scripts/duty_swap.py").read_text(encoding="utf-8"),
            (repo / "gemini-gem/duty_swap.py").read_text(encoding="utf-8"),
            "gemini-gem/duty_swap.py drifted from skills/duty-swap/scripts/duty_swap.py",
        )
        self.assertEqual(
            (repo / "skills/duty-swap/references/swap-rules.md").read_text(encoding="utf-8"),
            (repo / "gemini-gem/SWAP_RULES.md").read_text(encoding="utf-8"),
            "gemini-gem/SWAP_RULES.md drifted from skills/duty-swap/references/swap-rules.md",
        )


if __name__ == "__main__":
    unittest.main()
