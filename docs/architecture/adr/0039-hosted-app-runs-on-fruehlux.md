# ADR-0039: The hosted app runs on fruehlux

- **Status:** Accepted (2026-12-31, #403)
- **Date:** 2026-12-31

## Context

Klarflux runs as GitHub Actions workflows (ADR-0005), three times a day (ADR-0037), started by the export of the owner's job alerts (ADR-0026). That fits one candidate whose secrets are the repository's secrets. The hosted app (spec *Hosted app, version 1*) needs pages that answer at any time, a sign-in, and runs for several users whose data must not pass through the logs or artefacts of a public repository.

fruehlux is the owner's platform for his applications. Its contract (`docs/platform-contract.md` in fruehlux) gives an application a domain with HTTPS, delivery by GitOps, monitoring and, as decided on 2026-12-30, sign-in with Google (fruehlux ADR-0041) and PostgreSQL (fruehlux ADR-0042).

## Decision

The hosted app runs on fruehlux as one container image, built and tested in this repository and delivered by GitOps like the owner's other applications.

- The image serves the pages. The platform's sign-in stands in front of it and passes the verified address; the app decides who is invited.
- The runs are jobs of the same image on a schedule in the cluster: one run per user, one after the other, each with that user's records only. A failed run is recorded for its user and reported by the platform's monitoring.
- Secrets (model keys, database access) are secrets of the platform, never of the image or the repository.
- GitHub Actions stays the place for checks, the evaluation and the build of the image. The scheduled runs of the single-user operation continue there until the owner has accepted the hosted app; then they are switched off.

## Alternatives considered

- **Keep the runs on GitHub Actions and host only the pages** — two places for one application, database access from outside the cluster, and other users' data in workflows of a public repository.
- **A scheduler inside the web process** — no second kind of workload, but a restart of the pages interrupts a run, and a long run slows the pages.
- **A rented application platform** — less operation, but running costs, a second platform next to fruehlux and data outside it.

## Consequences

- The owner operates a service that others rely on. The platform's principles apply: it reports its own failures, it is restored rather than kept alive at any price, and what is not rehearsed counts as planned.
- Running costs change little: the app runs on the existing server. Its memory use is measured before going live, because the server is small.
- The application gets a container image, a health address and a version address (platform contract), and its own entry in the platform's monitoring.
- The owner's job alerts reach the app through his existing export, which then delivers to the app instead of the sheet (spec, behaviour 6).
- Model costs become costs per user; the budget cap (ADR-0007) is applied per user before the first invitation.
