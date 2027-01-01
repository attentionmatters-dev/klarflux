# Shared building blocks

- **Purpose:** What Klarflux shares with the other Attention Matters projects, where each building block comes from and whether it still matches its origin
- **Status:** Current
- **Date:** 2026-12-27

The shared scripts have their reference implementation and tests in [fruehlux](https://github.com/attentionmatters-dev/fruehlux/blob/main/docs/factory.md), the quality gate in [quality-gate](https://github.com/attentionmatters-dev/quality-gate). Check this list before changing a building block listed here, and update it in the same pull request.

**Status:** *same* (identical to the reference), *adapted* (same principle, project-specific content), *diverging* (deliberately different).

| Building block | Files | Reference | Status | Reason for deviation |
| --- | --- | --- | --- | --- |
| Hard rules and working agreement | `CLAUDE.md` | Klarflux | adapted | Spec-driven roles, idea intake, freeze and the rules on personal data and logs are specific to Klarflux. |
| No tool attribution, commit identity | `CLAUDE.md`, `.claude/settings.json` | Klarflux | same | – |
| Public write guard (no open weaknesses in public places) | `CLAUDE.md` (hard rule 7), `SECURITY.md`, `tools/public_write_guard.py`, `tests/test_public_write_guard.py`, `.claude/settings.json` (hook) | fruehlux | same | – |
| Quality gate: lint, types, complexity, coverage, duplicates, shell scripts, workflows, action pins, file size, dependencies, commit hygiene, pull request title | `tools/gate.sh`, `.github/workflows/ci.yml` (version), `tools/*-exceptions.txt`, `pyproject.toml` | [quality-gate](https://github.com/attentionmatters-dev/quality-gate) | same | The exceptions and further ruff rules are specific to Klarflux. |
| Security analysis (CodeQL) | `.github/workflows/codeql.yml` | [quality-gate](https://github.com/attentionmatters-dev/quality-gate) | same | – |
| Public security rating | `.github/workflows/scorecard.yml`, badge in `README.md` | [quality-gate](https://github.com/attentionmatters-dev/quality-gate) | same | OpenSSF Scorecard, weekly. |
| Removal of tool attribution | `tools/strip_attribution.py`, `tests/test_strip_attribution.py`, `.github/workflows/strip-attribution.yml` | fruehlux | adapted | Script same. The workflow has a time limit and does not skip pull requests from forks. |
| Actions pinned to commit SHAs, minimal workflow permissions | `.github/workflows/*.yml`, `tests/test_workflows.py` | fruehlux | adapted | The quality gate enforces the pins. `tests/test_workflows.py` checks permissions, time limits, checkout credentials and the `uv` version. |
| Workflow, Definition of Ready and Definition of Done | `CONTRIBUTING.md`, `.github/pull_request_template.md` | Klarflux | adapted | Asks for accepted specs, the evaluation set and deviations from acceptance criteria. |
| Single check entry point | `tools/check.sh` | fruehlux | adapted | Tests, then the shared gate. The personal data scan and the Apps Script tests are separate steps in CI. |
| Local hooks | `.pre-commit-config.yaml` | Klarflux | adapted | ruff and the personal data scan instead of `tools/check.sh`, so that a commit stays fast. |
| Secret scan | `.github/workflows/ci.yml`, job *Secret and data scan* | sites, DogBot | adapted | gitleaks plus the scan for personal data. |
| Dependency updates | `.github/dependabot.yml`, `.github/workflows/dependabot-auto-merge.yml` | Klarflux | adapted | Grouped by update type; patch and minor updates merge automatically on green checks. |
| Branch protection | GitHub settings, rulesets *protect main* and *codeql-main* | Klarflux | adapted | No file in the repository; required checks carry the Klarflux job names. |
| Quality goals | `docs/development/quality.md` | fruehlux ADR-0016 | adapted | The goals are project-specific. |
| Threat model | `docs/architecture/threat-model.md` | Attention-Matters | adapted | Content is project-specific. |
| Documentation structure | `docs/README.md`, `tools/check_doc_links.py`, `tests/test_doc_links.py` | Klarflux | adapted | Adds the check for links and the documentation map. |
