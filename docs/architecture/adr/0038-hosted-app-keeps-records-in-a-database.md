# ADR-0038: The hosted app keeps its records in a database

- **Status:** Accepted (2026-12-31, #403)
- **Date:** 2026-12-31

## Context

Klarflux was built for one candidate, with Google Sheets as user interface and store (ADR-0002) and Google Docs as inboxes for what the candidate decides in the chat. The spec *Hosted app, version 1* (`docs/specs/hosted-app.md`, approved 2026-12-30) makes Klarflux a hosted service for several invited users. A sheet per user would need every user's Google account, a consent screen that Google has to verify, and rights that are hard to explain. The platform fruehlux decided to offer PostgreSQL with backup as a service for its applications (fruehlux ADR-0042).

The storage interface (P6) already separates the run from the store: the run works on the interface, and the sheet is one implementation of it.

## Decision

The hosted app keeps every user's records in the platform's PostgreSQL database. A record is one row with its user, its kind and its content as JSON; every query names the user. The run and the pages work on the existing storage interface, loaded and saved per user as a whole. Records that only the app needs, such as a pasted posting text or an employer check, live next to them in the same form.

The sheet stays the interface of the single-user operation until the owner has accepted the hosted app against its spec. After that the sheet is no longer written. Its data is taken over once, and the counts are compared.

## Alternatives considered

- **A sheet per user** — keeps today's interface, but needs access to every user's Google account and a verified consent screen, and leaves decisions in the chat.
- **Tables per kind of record** — queries inside the database become possible, but every change to a model needs a schema migration, and the rules of the storage interface would exist twice. It can follow when a list grows too large to load as a whole.
- **A file database inside the app** — simplest, but no platform service, one running instance only, and its own backup.

## Consequences

- No Google account is needed to use Klarflux. The contract of the sheet (`docs/architecture/sheet-contract.md`) ends with the single-user operation.
- Personal data of several users is stored by Klarflux for the first time. ADR-0016 covers private use only: a data protection assessment, the deletion of a user's records and the legal texts are due before the first invitation, and the AI Act classification is checked again.
- Loading and saving whole lists is simple and fast enough for a few thousand rows per user. Two writers for one user are told apart by a version number; the second one loads again.
- Backup and restore are the platform's part and are rehearsed there (fruehlux ADR-0042). Until that rehearsal has run, the sheet remains the owner's record.
- The threat model gains the database and the boundary between users; it is updated before the app goes live.
