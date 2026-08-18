# Phase 4 dashboards, reporting, and accessibility

All records, people, costs, and subscriptions in this reporting feature are fictional.

## Reporting flow

1. The Management reporting page reads filter choices from the local SQLite database.
2. `reporting_service.py` applies the filters once and calculates metrics, details,
   evidence, exceptions, overdue work, and audit history.
3. The page displays those results with written labels and chart text summaries.
4. `excel_reporting.py` uses the same result object to create the downloadable workbook.

This shared dataset prevents the dashboard and workbook from silently using different
populations or dates.

## Excel evidence pack

The workbook contains:

1. Executive Summary
2. Case Details
3. Open Exceptions
4. Overdue Tasks
5. Control Evidence
6. Audit History
7. Metric Definitions

Each detail sheet has a title and filter context, frozen headers, an Excel table,
filters, readable widths, typed values, and written status fields. Color supports
scanning but never replaces the status text.

## Historical timing treatment

Newly completed tasks and newly closed cases receive reliable UTC timestamps. Existing
closed demonstration cases without a provable closure timestamp remain blank and are
excluded from average completion time. The dashboard and workbook show the coverage so
the average cannot be mistaken for a complete historical population.

## Accessibility checks

- Controls use clear visible labels and plain-language error/help text.
- Buttons meet a 44-pixel minimum target height.
- Keyboard focus has a strong visible outline.
- Responsive metric containers can wrap at narrow widths.
- Every chart has a nearby text summary.
- Risk, status, approval, SLA, and overdue states are written as text.
- Tables may scroll inside their own region at narrow widths without creating page-level
  horizontal overflow.
