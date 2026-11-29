# 0047 – Numbers by fiscal year

- Status: accepted
- Date: 2026-11-29

## Context
Number sequences reset with the calendar year: `{YYYY}` and `{YY}` were the year of the
number's date, and a sequence with *Reset every year* started again when that year differed
from the year of its last number. A user whose fiscal year begins on 1 October numbers
`202627-002` (#101): the year the fiscal year began, the year after it in two digits, and
a counter that starts again with every fiscal year.

## Decision
- **The start month belongs to the company** (`company.fiscal_year_start_month`, 1–12,
  default January, migration 0030), not to a sequence: a company has one fiscal year, and
  every sequence with a yearly reset follows it. It is set at the top of *Settings → Number
  sequences* through its own endpoint (`PUT /api/number-sequences/fiscal-year`), because a
  change moves the sequences, too (below); the company form keeps it as it is.
- **The year of a number is its fiscal year**, named by the calendar year in which it began:
  with start month *m* a date belongs to `date.year` when `date.month >= m`, otherwise to
  `date.year - 1`. `{YYYY}` and `{YY}` expand to that year, `{YYYY+1}` and `{YY+1}` to the
  year after it; `{MM}` and `{DD}` stay those of the calendar. With January everything is
  as before: the fiscal year is the calendar year (property tests).
- **The yearly reset follows the fiscal year**: `last_year` of a sequence is the fiscal year
  of its last number, and the counter starts again when the next number's fiscal year
  differs from it. Each of `{YYYY}`, `{YY}`, `{YYYY+1}` and `{YY+1}` satisfies "a yearly
  reset needs a year in the pattern".
- **Changing the start month never resets a counter by itself and never repeats a number.**
  The change locks the company row and the sequence of every kind (creating missing rows,
  so that a first allocation meanwhile waits for the new month); allocations read the month
  only after locking their sequence, so they see either the old month with the old years
  or the new month with the carried-over years. A sequence whose last number lies in the
  fiscal year in progress (its `last_year` is the fiscal year of today under the old month)
  keeps counting: its `last_year` becomes the fiscal year of today under the new month. A
  sequence whose last number lies in an earlier year keeps its `last_year`; its next number
  resets exactly when its fiscal year differs from it. Issued numbers never change.
  Example: moving the start from January to October on 29 November 2026 keeps counting in
  2026/27 and resets on 1 October 2027.
- **Labels of a transition year may overlap**: moved in September 2026 from January to
  October, the rest of September belongs to 2025/26, then 2026/27 begins, both named by
  years the calendar numbering used already. The sequence keeps its counter where it can,
  and the numbers in use are passed over as for imported invoices (ADR 0019), so no number
  is given twice (customers and articles pass over numbers in use, too); the counter may
  jump over the block of numbers in use. The docs advise to change the month at the start
  of a fiscal year.
- **The issue dialog tells a new year**: issuing an invoice, finalising a quote and
  cancelling an invoice ask `GET /api/number-sequences/{kind}/next?on=` for the number the
  document would get on its date (today when it has none), with numbers in use passed
  over (only document kinds, and like issuing no date before the last issued document of
  the type: an earlier fiscal year would only walk through the numbers it used), whether it
  is the first of its fiscal year (the sequence has an earlier number of
  another fiscal year) and the year's label (`2027`, or `2027/28` when the year does not
  begin in January). The dialog then says e.g. "Erste Rechnung im Geschäftsjahr 2027/28.
  Sie erhält die Nummer 202728-001." as information, without another question.
- **A downgrade below 0030 stops** while the fiscal year does not begin in January: an older
  version would read the stored fiscal years as calendar years.

## Consequences
- The settings, the issue dialog and the import's "continue numbering" use the same month,
  read in the same transaction as the sequence.
- A sequence that never gave a number shows no hint; one that was only reconfigured counts
  as having given one in the year of the change, as its reset does.
- `GET /api/number-sequences/{kind}/next` reads only; the number may still be taken by
  another document before the dialog is confirmed, as before.
