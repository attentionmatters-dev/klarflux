# Outcome KPIs

What Klarflux achieves for the candidate, measured daily and shown on the project page on attentionmatters.dev. The platform (fruehlux ADR-0034) stores and publishes the figures; this repository defines them, computes them and guarantees that no content leaves the sheet.

## Rules

- Shares and durations only, in whole percent and whole days. No employer, posting, title, link, contact or note ever leaves the sheet, also not as a label (ADR-0011, P8).
- How much the candidate decides or applies is personal. No number of decisions or applications appears in a figure, a log or a run summary, and none may be derivable from a published figure (owner, 2026-12-29). The run log in the sheet keeps the counts.
- The daily run computes the figures after it has written the sheet (`klarflux.outcome`) and writes them to a file; on `main`, a separate job without Google access pushes the file to the platform's Pushgateway (tag `tag:metrics`, fruehlux ADR-0034). Series have the prefix `outcome_klarflux_` and no labels.
- A test checks that the pushed payload holds only known series with numbers and no text from the sheet.

## KPIs

| KPI | Definition | Source in the sheet |
| --- | --- | --- |
| Funnel | Found → fits → shortlist → decision to apply → applied → first interview → offer; count per stage since start and conversion between stages | `postings`, `role_fit`, `shortlist`, `verdicts`, `application_events` |
| Time to application (TTA) | Days from a posting's first finding to the event `applied`; average and fastest | `postings`, `application_events` |
| Application record | Days from the decision `apply` to the event `applied`; fastest, longest, average | `verdicts`, `application_events` |
| Time saved | postings assessed × 5 min + applications × 5.5 h; shown with its assumptions | computed |
| Interview rate | applications that led to a first interview, as "x of y" and percent | `application_events` |
| Weekly trend | postings found and applications per week | `postings`, `application_events` |

Dates have day precision only; the sheet stores no times.

## Public selection (owner, 2026-12-29)

The project page shows two figures, both in percent. Replaces the selection of 2026-12-21; days to application and recall stay internal.

- **Successful runs:** share of the finished runs of the workflow *Retrieve postings* on `main` in the last 30 days that ended without an error, rounded down to a whole percent; runs cancelled by hand do not count (`tools/run_success.py`). Target 100 %.
- **Precision:** of the shortlist postings the candidate decided on in the last 20 shortlists, the share the candidate decided to apply to, in whole percent. A posting counts when Klarflux judged it from its text; the title triage does not count, nor does a kept posting the candidate wants to read or ask about first. The window moves on with every shortlist. The sheet keeps no old shortlists, so the decisions of one day stand for one shortlist. The number of decisions is not published. The target is set after the first value.

Internal figures: average days from a posting's first finding to its first event `applied` in the last 30 days, split into finding to decision and decision to `applied`, and finding to shown and shown to decision (estimate, #344); recall (estimate from all checked weekly samples of `sorted_out`); share of postings without a role fit from text.

Pushed series (`outcome_klarflux_` plus): `run_success_ratio`, `precision_ratio`, `days_to_application`, `days_to_decision`, `days_decision_to_application`, `days_to_shown`, `days_shown_to_decision`, `recall_ratio`, `without_text_ratio`, `sample_wrong_ratio` and `sample_week_timestamp_seconds` (latest checked sample of `sorted_out`, for the alert above 1 in 20), `run_timestamp_seconds` (for the alert on a missing run). A figure without data is left out.

## Set-up

The job *Push outcome figures* needs two repository variables: `TAILSCALE_METRICS_CLIENT_ID` (a Tailscale trust credential for GitHub Actions of this repository on `main`, tag `tag:metrics`) and `NAS_TAILNET_ADDRESS`. Without them the job skips the push with a notice.

## Assumptions (owner, 2026-12-18)

- Reading and assessing one posting without Klarflux: 5 minutes.
- Cover letter and tailored CV without Klarflux: 6 hours; with Klarflux about 30 minutes (5 to 60 minutes, not measured). Saving: 5.5 hours per application.

These are estimates, stated on the page next to the figure.
