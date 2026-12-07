# ADR 0002 — English codebase, bilingual user interface

- **Status**: accepted
- **Date**: 2026-12-07
- **Affected modules**: all

## Context

The tool targets the Spanish market (MiFID II as transposed in Spain, Spanish fund taxation), so its users expect a Spanish interface. The repository, however, is a professional portfolio that may be read by engineers and reviewers who do not speak Spanish, and English is the default language of open-source tooling.

The first sessions used Spanish for both code and interface, which mixes two concerns: the language of the code and the language of the product.

## Decision

1. **Code, comments, docstrings, tests, exception messages and repository documentation are written in English**, including names of business concepts (`risk_profile`, `fund_transfer`). Regulatory citations keep their official Spanish names (e.g. "Ley 35/2006, art. 94").
2. **Everything the user sees is available in Spanish (default) and English**, with a language selector in the app:
   - UI text comes from two catalogues (`core/asesor_core/common/locales/es.yaml` and `en.yaml`) through `translate(key, lang, **params)`. Tests enforce that both catalogues have the same keys and the same placeholders.
   - Business logic returns message keys and parameters, never finished sentences; translation happens when presenting the result (app, API or PDF).
   - Data files use English keys and store user-facing text as `{es: ..., en: ...}` (`LocalizedText`).
   - The API accepts a `lang` parameter (Spanish by default).
3. Working documents for the author (`PLAN.md`, `CLAUDE.md`, `PROGRESS.md`) stay in Spanish.

## Alternatives considered

- **Everything in Spanish**: natural for the domain, but less readable for a wider technical audience and inconsistent with the English vocabulary of the libraries.
- **gettext / Babel**: the standard for large applications, but it adds a compilation step and `.po` tooling that is out of proportion for two languages and a few hundred strings. A YAML catalogue with a parity test is simpler and easy to review. It can be migrated later if the number of languages grows.
- **Spanish interface only**: simpler, but loses the ability to demo the tool to non-Spanish speakers.

## Consequences

- Every user-facing string must be added to both catalogues; the tests fail otherwise.
- Example data roughly doubles in size, because every visible text is stored in two languages.
- Regulatory terms need care when translated (e.g. *traspaso* → "fund transfer"); when in doubt, the Spanish legal term is kept in parentheses.
- Number and currency formatting must depend on the selected language (1.234,56 € vs €1,234.56).
