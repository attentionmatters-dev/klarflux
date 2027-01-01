# Spec: Hosted app, version 1 (find and decide)

- **Purpose:** Spec for the first version of Klarflux as a hosted web application for several users.
- **Status:** Approved (2026-12-30, PR #380); behaviour 15 added and the fixed reasons of behaviour 9 dropped again on 2027-01-01 (#432)
- **Date:** 2026-12-30
- **Stage:** Finding postings, delivered through a web application instead of sheet and chat

## Goal

A signed-in person works through the postings Klarflux found for them in one list in the browser, on a phone or a computer, and decides per posting, without a spreadsheet and without a chat. The owner is the first user and works with it daily; further people join by invitation only.

## Baseline (2026-12-30)

- Klarflux serves one person. Data lives in a Google Sheet and Drive documents, runs happen on GitHub Actions, and decisions, the employer check and reasons go through a chat session ([spike 0008](../research/spikes/0008-hosted-multi-user-version.md), finding 2).
- Nobody else can use it.

## Behaviour

1. **Reach and sign-in.** The app is reached over the internet under its own domain. A person signs in with Google. Only invited accounts get in; everyone else sees a short notice. Each person sees only their own data.
2. **Start from the CV.** The person uploads a CV as PDF. The system splits it into stations and experiences and shows the result; the person corrects and confirms it. Only confirmed entries are used (ADR-0003, ADR-0008).
3. **Search profile.** From the confirmed entries the system proposes a search profile (roles, level, exclusions) and the person sets their limits in a form (drive time, travel, pay, work model). Proposals apply only after confirmation.
4. **Search terms for job alerts.** The system shows which terms to enter as job alerts on LinkedIn, derived from the search profile. Setting up the alerts stays with the person.
5. **Sources.** The person switches public sources (remote boards, employers' public job boards) on and off and can add an employer's public job board by address. A failed source is shown as failed, never as "no results".
6. **Job alerts by e-mail.** In version 1 only the owner's alerts enter the app, through his existing export. Invited users work with public sources and the search terms of behaviour 4. Reading other people's mailboxes is decided before the first invitation.
7. **Runs.** The run of each person happens on the server, three times a day, with the same core and the same rules as today ([Finding postings](finding-postings.md), behaviour 2 to 8). A page shows the last runs and whether every step delivered.
8. **One list.** All open postings are in one list, the best fit first; new ones are marked. A posting with text shows title, employer, place, source, the reason why it fits and open points. A posting without text shows its title, employer, place and link only and is never judged by the AI. A posting at an employer with a running application is marked and greyed.
9. **Three decisions.** Per posting: *dismiss* (reason optional, as free text), *ask a question* (the question is noted, the posting moves to the applications) or *apply* (the posting moves to the applications). For a posting without text, *apply* asks the person to paste the posting text first. Every decision can be undone.
10. **Employer check.** On request, once per employer, the system searches the web for the employer's public review figures, reads search results only, and shows rating, number of reviews, recurring themes, profile links and a classification (*unremarkable*, *critical voices present*, *predominantly critical*, *unknown*). The result is reused for 90 days. It informs and never filters (ADR-0028, P9).
11. **Applications.** A page lists kept postings with their state. The person records what happened (question sent, answer received, applied, interview, offer, rejected, withdrawn).
12. **Sorted out.** A page lists the postings sorted out with their reason. The person can mark one as wrongly sorted out; the cause is then traced in rules or profile ([Finding postings](finding-postings.md), behaviour 9).
13. **Application documents stay where they are.** CV and cover letter are still drafted in the chat ([Application documents](application-documents.md)). The app hands over what that needs for a kept posting: posting text and confirmed entries.
14. **Display.** Phone in portrait first; computer and landscape work as well.
15. **Kept for learning.** Every decision of the person is kept and never overwritten: the choice, the reason, a changed decision and a posting brought back from *sorted out*. With it the system keeps what it said about the posting at that moment (fit, reason, rank) and the versions of prompt and rules behind it. Version 1 only keeps this record; it does not learn from it yet.

## Platform and application

The split follows the platform contract of fruehlux. Two points go beyond today's contract and need a decision there before the build starts.

| Topic | Platform (fruehlux) | Application (Klarflux) |
| --- | --- | --- |
| Domain, TLS, routing, delivery, logs, alerts | as in the contract | names domain, port and outbound destinations |
| Sign-in | **new:** one sign-in service for all applications (Google first) | decides who is invited and what a signed-in person may see |
| Database and backup | **new:** a database service with backup and a rehearsed restore | owns its data model; keeps each person's data separate |
| Scheduled runs | runs the application's jobs | defines and limits them |
| AI calls and their cost | – | calls the AI provider, with a cap per person and per month |

## Metrics

Measured over two weeks of the owner's daily use after the build:

| Metric | Target | Baseline |
| --- | --- | --- |
| Days on which the owner needed sheet or chat for finding and deciding | 0 | every day |
| Metrics of [Finding postings](finding-postings.md) | not worse than before the switch | current values |
| Postings of the same runs shown in the app and missing compared with the sheet | 0 | new |
| Silent step failures detected the same day | all | all |
| AI cost per person | within the cap | within cap |
| Owner's time for the daily list | not longer than today | to be measured before the switch |

## Acceptance criteria

- **Given** a Google account that is not invited, **when** it signs in, **then** it sees the notice and no data.
- **Given** two signed-in people, **when** each opens any page or address of the other, **then** neither sees data of the other.
- **Given** an uploaded CV, **when** the split is shown, **then** nothing is used for search profile or judgement before the person confirmed it.
- **Given** a posting without text, **when** the list is shown, **then** it shows title, employer, place and link only, and no AI judgement affects it.
- **Given** a posting without text, **when** the person chooses *apply*, **then** the posting text is asked for before the posting moves to the applications.
- **Given** an employer checked within the last 90 days, **when** the person asks for the check again, **then** the stored result is shown with its date.
- **Given** a kept posting, **when** another posting of the same employer is listed, **then** it is marked as having a running application.
- **Given** a run in which a step delivered nothing it should have delivered, **when** the run ends, **then** the runs page shows it and the session reports it the same day.
- **Given** the owner's data in the sheet, **when** the app goes live for him, **then** his postings, verdicts, applications, rules and sources are in the app and the counts match.
- **Given** a posting the person decided on and later decided on differently, **when** the record is read, **then** it shows both decisions in order, each with its reason and with what the system said about the posting at that moment.
- **Given** two weeks of daily use, **when** the metrics are measured, **then** they meet the targets, or the deviation and its cause are reported to the owner.

## Out of scope

- Drafting CV and cover letter in the app (second part; the owner wants the texts written by an OpenAI model, which needs its own decision).
- Guided build-up of the experience inventory in standard form.
- Learning from the kept decisions (behaviour 15 keeps the record only) and "could also fit" suggestions.
- Sorting and filtering the list.
- Open registration, payment, and reading other users' mailboxes.

## Assumptions and open points

- **Before the build:** the two fruehlux decisions above; ADRs here for the database instead of the sheet (ADR-0002) and the server instead of GitHub Actions as runtime for the app (ADR-0005); a new data protection assessment (ADR-0016 covers personal use only) and the AI Act classification, confirmed by the owner.
- **Before the first invitation:** privacy notice, deletion and export (both cover the record of behaviour 15, which is a profile of the person), agreements with host and AI provider, who pays the AI cost of invited users, and how their job alerts arrive.
- **Assumed:** the sheet path keeps running until the owner accepts the app and is retired afterwards; the recall probe, the sorted-out sample and the title shadow test continue unchanged on the operator's side; the core stays one code base, no fork (spike 0008).
- **Rules of this repository:** this spec adds a way to deliver the stage; the freeze and the idea intake of `CLAUDE.md` apply until the owner approves it.

## Related

P1, P4, P8, P9; ADR-0002, ADR-0003, ADR-0005, ADR-0008, ADR-0011, ADR-0016, ADR-0017, ADR-0028, ADR-0037; spike 0008; #45, #150, #151.
