# ADR 0001 — Integrated flow and business logic in a package

- **Status**: accepted
- **Date**: 2026-12-07
- **Affected modules**: all

## Context

The project was first conceived as three independent Streamlit apps (suitability, fund transfer simulator and portfolio analyser), integrated through a JSON file exported by the first one. The logic would have lived inside each app, and the shared core would have been extracted when starting the second one.

That is not how an adviser works: the client's profile, their current portfolio and the tax impact of any change are part of the same conversation. Moreover, spreading the logic across app folders complicates testing (import paths) and forces a refactoring session that adds no value.

## Decision

1. **All business logic lives in the `asesor_core` package** from day one, split by domain: `common`, `suitability`, `portfolio` and `tax`. It consists of pure functions and Pydantic models, testable without any UI.
2. **A single multipage Streamlit app** (`app/`) walks through a complete client case: suitability → analysis of the current portfolio → migration plan with its tax cost. The client, their profile and their portfolio move between pages through the session state.
3. **A FastAPI REST API** (`api/`) exposes the same engine. The app and the API are thin adapters: they validate input, call `asesor_core` and present the result.

## Alternatives considered

- **Three separate apps integrated through JSON** (original plan): seemingly more modular, but it tells the story of three loose exercises rather than one product, needs three deployments, and integration depends on the user exporting and importing files.
- **Extracting the core when starting the second app**: follows the principle of not anticipating abstractions, but here the boundary between logic and UI is clear from the start, and the refactoring would cost a session without adding functionality.
- **A React frontend over the API**: would give a more polished interface, but costs about 8–10 extra sessions and adds no regulatory rigour. It remains a possible evolution, since the API already allows it.

## Consequences

- Tests import directly from `asesor_core`, without path manipulation.
- Changing the interface (another app, a custom frontend, a CRM) does not require touching the logic.
- JSON export and import remain as an extra feature, not as glue between apps.
- Logic must not creep into `app/` or `api/`: this is an explicit rule in `CLAUDE.md`.
