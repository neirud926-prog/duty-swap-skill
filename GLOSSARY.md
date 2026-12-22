# Duty Swap Skill

Domain vocabulary for staff duty swapping based on the monthly Leave & Relief Shift Calendar.

## Language

**Roster Calendar**:
The live annual workbook (`.xlsx`) recording each **Staff Member**'s leave slots, active shifts, and historical **Strikethrough** edits across twelve monthly tabs.
_Avoid_: Schedule sheet, Plan C workbook, master grid

**Staff Member**:
A team member listed on the **Roster Calendar** `Balance` tab who can hold shifts, leave, or **Rest Day** slots.
_Avoid_: Employee, user, worker

**Shift Duty**:
A non-default rostered assignment on a given date (`9-6`, `1-9`, `10-6`, `Night`, `Sleeping`, weekend `9-5`, weekend `9-1`, or merged `9-9`).
_Avoid_: Special shift, extra duty, slot

**Regular Day (`9-5`)**:
A **Staff Member**'s default 8-hour weekday assignment when no **Shift Duty** or leave entry is listed on a non-**Public Holiday** weekday. Taking annual leave requires holding a **Regular Day (`9-5`)** on that date.
_Avoid_: Normal shift, D shift, office hours

**Public Holiday (`PH`)**:
A statutory or general holiday marked with a vertical holiday layout on the **Roster Calendar**, where any shift worked counts 0 **Working Hours** and earns one **Alternative Holiday (`AH`)**. A **Public Holiday (`PH`)** does not count as a weekly **Rest Day**.
_Avoid_: SH, bank holiday, red day

**Sat-PH Sunday**:
A Sunday immediately following a Saturday **Public Holiday (`PH`)**, where no staff member holds a regular Saturday `Day Off`; working this Sunday counts 0 **Working Hours** and earns a **Substituted Rest Day (`SR`)**, so it cannot balance a regular 8-hour or 4-hour weekend shift.
_Avoid_: Normal Sunday, holiday Sunday

**Alternative Holiday (`AH`)**:
A paid day off earned by working a **Shift Duty** on a **Public Holiday (`PH`)** and claimed on another date.
_Avoid_: Comp leave, PH credit, lieu day

**Substituted Rest Day (`SR`)**:
A replacement **Rest Day** granted within 30 days forward when a **Staff Member** works a weekend **Night Block** (`Sat Night` + `Sun Sleeping`) or a **Sat-PH Sunday**. A week holding an **SR** requires two true **Rest Day** entries unless a spare `Day Off` exists within 30 days forward of the originating shift.
_Avoid_: Comp off, extra DO

**Rest Day**:
A true weekly non-working day (non-**Public Holiday (`PH`)** `Off` or **Substituted Rest Day (`SR`)**) required at least once per Mon–Sun week; annual leave (`AL`, `ALA`), `AH`, `S/L`, and `PH` do not count as a weekly **Rest Day**.
_Avoid_: Free day, empty slot, leave day

**Night Block**:
An indivisible two-day pair consisting of `Night` (21:00–24:00, 3 h) on Day 1 and `Sleeping` (00:00–09:00, 9 h) on Day 2, always swapped together as one unit.
_Avoid_: Overnight shift, N/S split

**Merged Shift (`9-9`)**:
A valid 12-hour weekend combination formed when a **Staff Member** on `9-1` (09:00–13:00, 4 h) also covers `1-9` (13:00–21:00, 8 h) on the same Saturday or Sunday.
_Avoid_: Double shift, full-day weekend

**Strikethrough**:
Excel cell or rich-text strikeout formatting that marks superseded historical shift assignments; only unstruck text (and any overflow row beneath a fully struck cell) represents the active **Staff Member**.
_Avoid_: Old entry, crossed name

**Working Hours**:
The credited duration of a shift on a non-**Public Holiday (`PH`)** date (`9-5`: 8 h, `10-6`: 8 h, `1-9`: 8 h, `9-6`: 9 h, `9-1`: 4 h, `9-9`: 12 h, `Night`: 3 h, `Sleeping`: 9 h, off or **Public Holiday (`PH`)**: 0 h).
_Avoid_: Payroll hours, net hours

**Working Hours Balance**:
The sum of **Working Hours** swapped by the requesting **Staff Member** versus the partner **Staff Member** on a **Swap Form**; both sides must match identically except for a zero-hour **Public Holiday (`PH`)** giveaway.
_Avoid_: Hour tolerance, shift parity

**Consecutive Work Streak**:
The count of uninterrupted working days (including `Sleeping` and half-day `9-1`) between two **Rest Day** entries, capped at 6 days except for a `Sun–Sat` 7-day block flanked by rest days or a `Sat Night` + `Sun Sleeping` **Night Block** compensated by a **Substituted Rest Day (`SR`)**.
_Avoid_: 7-day rule, fatigue streak

**Swap Form**:
The team's "Shift duty swapping" paper or table record listing each date, original and replacement **Staff Member** with shift and **Working Hours**, **Working Hours Balance**, and the two mandatory sign-off checks.
_Avoid_: Swap ticket, change request
