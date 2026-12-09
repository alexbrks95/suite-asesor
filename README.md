# Suite del Asesor

**English** · [Español](README.es.md)

[![CI](https://github.com/alexbrks95/suite-asesor/actions/workflows/ci.yml/badge.svg)](https://github.com/alexbrks95/suite-asesor/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A tool for financial advisers in Spain that follows one client case from start to finish: the **MiFID II suitability assessment**, the **analysis of their current portfolio** and a **migration plan** to a target portfolio with its **tax cost** under Spanish income tax (fund switches and savings income). It is built as software for a regulated firm: every rule it applies has an id and the article or guideline behind it, every regulatory and tax parameter lives in a versioned YAML file with its source, recorded assessments go into a tamper-evident audit log, and the same tested engine serves both a bilingual Streamlit app (Spanish and English) and a REST API.

> ⚠️ **Demonstration tool. It does not constitute financial or tax advice.** All client, fund and market data is fictitious. A target portfolio is always an illustrative example, never a recommendation of specific products.

**Live demo: <https://suite-asesor.streamlit.app>** (it may take a minute to wake up if nobody has opened it for a while).

![Walkthrough of a client case: suitability test, audit log, portfolio analysis, fund switch simulator, migration plan and reports](docs/images/walkthrough.gif)

### What it demonstrates

- **MiFID II applied.** A suitability test whose profile never exceeds what the client can bear, product fit against each product's target market and the client's sustainability preferences, and a tamper-evident record of every assessment. Each rule cites its article or ESMA guideline.
- **Spanish fund taxation.** Fund switches without tax (Ley 35/2006, art. 94) against selling, FIFO gains and losses, the progressive savings income scale and the loss rules on units bought back, in a migration plan with its tax cost.
- **Engineering for a regulated firm.** Business logic in one tested package (850+ tests, 99% coverage), parameters in versioned files with their source, `Decimal` for money, a keyed audit chain, and a bilingual app and REST API on the same engine.

## The full case

The Home page walks through the active client's case in four steps, each with its state, a summary of its result and a link to its page. Everything is computed on the spot from the client's answers and portfolio:

1. **Suitability**: risk profile from the questionnaire, inconsistencies in the answers, and whether the assessment is recorded in the audit log.
2. **Portfolio analysis**: value, indicative risk class, ongoing charges, alerts, and whether the portfolio fits the profile.
3. **Migration plan**: from the current portfolio to a target (written by the adviser, or an illustrative example built from the funds that fit the client): what is switched, what is sold, the tax it costs and the tax the switches avoid.
4. **Reports**: one PDF per step, in the chosen language.

Three fictitious clients ship with the app: a conservative investor close to retirement with an expensive, overlapping portfolio; a moderate investor with index funds and an ETF; and a client with a high tolerance for risk but little ability to bear losses, whose answers contradict each other, so the assessment stays pending clarification.

[<img src="docs/images/home.jpg" width="480" alt="Home: walkthrough of the full case">](docs/images/home.jpg)

## Modules

| Module | The problem it solves | Page | Screenshot |
|---|---|---|---|
| **Suitability** ([docs](docs/suitability.md)) | MiFID II requires the adviser to know the client before recommending anything. The test gives a profile that never exceeds what the client can bear (the lowest of tolerance, ability to bear losses and horizon), detects contradictory answers, and checks each product against its target market, the firm's policy and the client's sustainability preferences. | Suitability test | [<img src="docs/images/suitability.jpg" width="240" alt="Suitability test result">](docs/images/suitability.jpg) |
| **Audit** ([ADR 0003](docs/adr/0003-audit-retention-vs-erasure.md)) | Records of each assessment must be kept and must not be altered. Each recorded assessment is chained to the previous one with a keyed HMAC, and the verification reports any modified, deleted, reordered or duplicated entry. | Audit | [<img src="docs/images/audit.jpg" width="240" alt="Audit log and its verification">](docs/images/audit.jpg) |
| **Portfolio analysis** ([docs](docs/portfolio.md)) | Does the client's current portfolio match their profile, and is it worth what it costs? Performance and risk over several periods against a composite benchmark, exposure and holdings repeated across funds, indicative risk class, the long-term effect of charges, whether each fund earns them, and alerts. | Portfolio analysis | [<img src="docs/images/portfolio.jpg" width="240" alt="Portfolio analysis">](docs/images/portfolio.jpg) |
| **Fund switch simulator** ([docs](docs/tax.md)) | In Spain, switching between qualifying funds defers the tax on the gain (Ley 35/2006, art. 94). The simulator compares switching with redeeming and reinvesting over the years, before and after the final redemption, with the progressive savings income scale. | Fund transfer simulator | [<img src="docs/images/transfer_simulator.jpg" width="240" alt="Fund switch simulator">](docs/images/transfer_simulator.jpg) |
| **Migration plan** ([docs](docs/tax.md#migration-plan)) | Moving a real portfolio to a target one fund by fund: which moves can be switches (no tax, cost and dates kept) and which must be sales (FIFO gain or loss and its tax), with the loss rules on units bought back and the ETF exclusion. | Migration plan | [<img src="docs/images/migration_plan.jpg" width="240" alt="Migration plan with its tax cost">](docs/images/migration_plan.jpg) |

## Architecture

All business logic lives in one Python package, `asesor_core`. The Streamlit app and the REST API are thin adapters: they validate input, call pure functions of the package and present the result. The package returns message keys and parameters, never finished sentences; the adapters translate them into the chosen language from the catalogues in `core/asesor_core/common/locales/`.

```mermaid
flowchart LR
    adviser([Adviser]) --> app
    client([Other systems]) --> api

    subgraph adapters [Adapters]
        app["Streamlit app<br/>app/ (multipage, ES/EN)"]
        api["REST API · FastAPI<br/>api/ (/v1, OpenAPI)"]
    end

    subgraph core ["asesor_core (business logic)"]
        suitability["suitability<br/>profile · inconsistencies · product fit · audit"]
        portfolio["portfolio<br/>performance · risk · costs · alerts · fit"]
        tax["tax<br/>savings tax · FIFO · switches · migration plan"]
        common["common<br/>i18n · ISIN · PDF · versioned YAML loading"]
        walkthrough["walkthrough<br/>the full case"]
    end

    app --> core
    api --> core
    core --> config[("config/<br/>versioned rules and tax parameters")]
    core --> data[("data/examples/<br/>fictitious clients and funds")]
    core --> log[("audit log<br/>JSONL + anchor")]
```

- **Decimal for money.** Amounts in euros are `decimal.Decimal` from input to output and are rounded only when presented; floats and NumPy are used only for simulations and charts. The API serialises amounts as decimal strings ([ADR 0004](docs/adr/0004-api-amounts-as-strings.md)).
- **Fund data behind an interface.** Funds and their price histories come from a `FundDataProvider`; the demo uses a hand-made dataset with synthetic histories, and a real source can be plugged in without touching the logic.
- **PDF reports** with fpdf2 (pure Python), from one template with the disclaimer and an embedded font for €, ñ and accents.

## REST API

The same engine is exposed as a versioned REST API under `/v1`: questionnaire, risk profile, product fit, recording an assessment, verifying the audit log, portfolio analysis, savings income tax, switch simulation and migration plan, plus the PDF reports. Errors follow *problem details* (RFC 9457), every response carries the disclaimer in the requested language (`lang=es|en`), and a contract test fails on any unintended change to `openapi.json`. See [docs/api.md](docs/api.md).

![Interactive API documentation at /docs](docs/images/api_docs.jpg)

## Security and compliance

- **Fictitious data only.** No real client data anywhere. The fund ISINs are valid (format and check digit) but use the prefix `AA`, which is neither a country code nor one of the ISIN prefixes in use or reserved (ISO 6166:2021 and ANNA's list), so they can never match a real product.
- **Pseudonymisation with HMAC.** Clients are identified by a random pseudonym. The audit log stores the result of the assessment, not the answers: they are replaced by an HMAC-SHA256 with a secret key, because a plain hash of answers from a closed questionnaire could be reversed by trying every combination ([ADR 0003](docs/adr/0003-audit-retention-vs-erasure.md)).
- **Audit chain with an anchor.** Each entry is an HMAC of its canonical JSON chained to the previous one, and a separate anchor holds the number and hash of the last entry, so deleting the last lines is also detected. The key (`AUDIT_HMAC_KEY`) is read from `.env` or the deployment's secrets, never from the repository.
- **Versioned parameters with their source.** Regulatory rules and tax parameters are in YAML files under [config/](config), each with its version, validity dates, source and date of last review; tax parameters are organised by tax year. Nothing regulatory is hard-coded.
- **Regulatory matrix.** Every rule has an id (`PRF-01`, `TM-KNW`, `TAX-TRF`, ...) and a source; the reasons shown to the user cite that id, and [docs/regulatory_matrix.md](docs/regulatory_matrix.md) maps each one to its article or guideline (MiFID II, Delegated Regulation (EU) 2017/565, ESMA guidelines, Ley 35/2006). A test checks that every rule in the YAML files has a source and appears in the matrix.
- **What is not verified is marked.** Points of the regulation that could not be checked against the official text are marked `TODO-VERIFY` in the code and in the matrix instead of being guessed.

## Engineering

- Python 3.12, managed with [uv](https://docs.astral.sh/uv/); Streamlit, FastAPI, Pydantic v2, Plotly and fpdf2.
- Tests with pytest (unit tests of the logic and of the API through FastAPI's `TestClient`), with property-based tests in Hypothesis for invariants such as "the profile never exceeds the ability to bear losses" or "FIFO keeps every unit".
- Continuous integration on every push: ruff (lint and format), pyright and the test suite, which fails below 85% coverage of `asesor_core`.

## Design decisions

- [ADR 0001: integrated flow and business logic in a package](docs/adr/0001-integrated-flow-and-logic-in-package.md)
- [ADR 0002: English codebase, bilingual user interface](docs/adr/0002-bilingual-ui.md)
- [ADR 0003: audit log, keeping the evidence and not the answers](docs/adr/0003-audit-retention-vs-erasure.md)
- [ADR 0004: API amounts in euros as decimal strings](docs/adr/0004-api-amounts-as-strings.md)

## Running it

Requires [uv](https://docs.astral.sh/uv/). The audit log needs a secret key in `AUDIT_HMAC_KEY`: for local use, copy the example file, which holds a demo key; in a deployment, set the variable in the platform's secrets instead.

```powershell
Copy-Item .env.example .env
uv sync
uv run streamlit run app/main.py
```

The app opens at http://localhost:8501. The API and the checks:

```powershell
uv run uvicorn api.main:app --reload   # API docs at http://localhost:8000/docs
uv run pytest --cov=asesor_core
uv run ruff check .
uv run pyright
```

### Deployment

The public demo runs on [Streamlit Community Cloud](https://streamlit.io/cloud), which installs the dependencies from `uv.lock`. Its settings:

- Repository `alexbrks95/suite-asesor`, branch `main`, main file `app/main.py`, Python 3.12.
- Secrets: `AUDIT_HMAC_KEY = "..."`, a random key of at least 32 bytes that exists only in the platform's secrets (not the demo key of `.env.example`). Root-level secrets reach the app as environment variables, which is where it reads the key.
- The audit log is written to the app's local disk: it is shared by every visitor of the demo and is lost whenever the app restarts. A real deployment would keep it in durable, access-controlled storage.

Community Cloud hosts Streamlit apps only, so the public demo does not include the REST API.

## How it was built

I built it with [Claude Code](https://claude.com/claude-code), session by session, following a written plan. Each session ended at a checkpoint where I ran the tests, tried the change by hand and reviewed it before committing. The plan and its progress are in [PLAN.md](PLAN.md) and [PROGRESS.md](PROGRESS.md) (in Spanish).

## Author

**Alejandro Pazos**: software engineer (.NET, SecDevOps) with a background in cybersecurity, certified in MiFID II investment advice (UC3M, 2026), working at the meeting point of fintech and finance.

[LinkedIn](https://www.linkedin.com/in/alejandro-p-0910211b7)

## License

[MIT](LICENSE). The PDF reports embed the Lato font, under the SIL Open Font License 1.1 ([core/asesor_core/common/fonts/OFL.txt](core/asesor_core/common/fonts/OFL.txt)).
