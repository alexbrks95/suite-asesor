# REST API

The same engine as the app, behind a REST API: MiFID II suitability, portfolio analysis and the Spanish taxation of funds, so it can be built into a robo-adviser, a CRM or another front end. The API is a thin adapter (`api/`): each route validates the request, calls `asesor_core` and returns the result. There is no business logic in it.

> ⚠️ **Demonstration tool. It does not constitute financial or tax advice.** Every response carries this notice in its `disclaimer` field. All client and fund data is fictitious.

## Running it

```powershell
Copy-Item .env.example .env
uv sync
uv run uvicorn api.main:app --reload
```

The interactive documentation is at http://localhost:8000/docs (Swagger UI) and http://localhost:8000/redoc. Every request has examples built from the three fictitious clients, ready to run with *Try it out*. The OpenAPI document is at `/openapi.json`.

The audit endpoints need the secret key in `AUDIT_HMAC_KEY`, read from `.env` locally or from the platform's secrets in a deployment. Without it they answer `503`.

## Endpoints

All under `/v1`. Every endpoint accepts `lang=es|en` (Spanish by default) for the texts of the response.

| Method and path | What it does |
|---|---|
| `GET /v1/health` | The API is up, and its version |
| `GET /v1/suitability/questionnaire` | The questionnaire in force, with its version |
| `POST /v1/suitability/profile` | Answers → risk profile and contradictions |
| `POST /v1/suitability/fit` | Answers + an ISIN (or a product sent in full) → fit, with the rule behind every failed check |
| `POST /v1/suitability/assessments` | Records the assessment in the audit log; returns the hash of the entry |
| `GET /v1/audit/verification` | Verifies the audit log: modified, missing, reordered or deleted entries |
| `POST /v1/portfolio/analysis` | Portfolio as tax lots or weights (+ optional answers) → metrics, fee cost, alerts and fit |
| `POST /v1/tax/savings-tax` | Savings income tax of a base, on top of the other savings income |
| `POST /v1/tax/transfer-simulation` | Switch against redemption and reinvestment over N years |
| `POST /v1/tax/migration-plan` | Current portfolio → illustrative target: moves, tax cost, tax avoided and alerts |
| `GET /v1/funds/{isin}/transferability` | Whether an example fund can be switched without tax (art. 94), and why not |
| `POST /v1/reports/suitability` | PDF of the suitability assessment |
| `POST /v1/reports/portfolio` | PDF of the portfolio analysis |
| `POST /v1/reports/transfer-simulation` | PDF of the simulation |
| `POST /v1/reports/migration-plan` | PDF of the migration plan |

The reports are one path per kind of report (`/v1/reports/{kind}`), because each one needs a different request body; this way each body is documented and validated on its own.

### Design of the responses

- **The engine's result, unchanged.** Each response holds the `asesor_core` model itself (`assessment`, `fit`, `analysis`, `plan`, `result`…), with rule ids and parameters. A test checks that the API returns exactly what calling `asesor_core` directly returns.
- **The same result in words**, in the language of `lang`: reasons for each failed check, alerts, the conclusion of the simulation. Each message cites the id of its rule, which is in the [regulatory matrix](regulatory_matrix.md).
- **`disclaimer`** and **`versions`**: the legal notice, and the version of each configuration file used (questionnaire, product fit rules, portfolio rules, tax parameters). The version identifies which rules produced the result.
- **The client's profile is always computed from the answers.** No endpoint accepts a profile as input, so nobody can send a profile that the questionnaire would not give.
- **Pseudonyms only.** A client is identified by a UUID (`client_id`); never send real names or identifiers.

### Amounts

Amounts in euros are **decimal strings** with every digit the engine computed (`"tax": "406.030"`), never JSON numbers, so no precision is lost on the way ([ADR 0004](adr/0004-api-amounts-as-strings.md)). Parse them with a decimal type. Requests accept a string or a number, but strings are recommended. The main figures come also formatted for the language requested (`"tax_text": "406,03 €"`).

## Errors

Errors are *problem details* (RFC 9457), with the media type `application/problem+json`:

```json
{
  "type": "urn:suite-asesor:problem:questionnaire-version",
  "title": "Versión del cuestionario no vigente",
  "status": 409,
  "detail": "Las respuestas son de la versión 0 del cuestionario; la vigente es la 1. …",
  "instance": "/v1/suitability/profile",
  "disclaimer": "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal."
}
```

`title` and `detail` are in the language of `lang`. When fields of the request are wrong, `errors` lists them (`loc`, `msg`, `type`).

| `type` (after `urn:suite-asesor:problem:`) | Status | When |
|---|---|---|
| `validation` | 422 | The request does not match its schema, or its values do not fit together (for example, a migration plan whose date of the moves is not in its tax year) |
| `invalid-isin` | 422 | An ISIN with a wrong format or check digit (or, in a product sent in full, without the fictitious prefix) |
| `unknown-fund` | 422 (404 in the path) | No data for that fund |
| `unknown-product` | 422 | No example product or fund with that ISIN |
| `invalid-weights` | 422 | Weights that are not positive or do not add up to 100 % |
| `invalid-answers` | 422 | An answer is missing, a question or option does not exist |
| `unknown-tax-year` | 422 | No tax parameters for that tax year |
| `questionnaire-version` | 409 | The answers are for a questionnaire version that is no longer in force |
| `audit-conflict` | 409 | The audit log and its anchor disagree: nothing is recorded until it is verified |
| `audit-unavailable` | 503 | The server has no audit key |
| `not-found`, `method-not-allowed` | 404, 405 | Unknown path or method |
| `http-error` | Its own | Any other HTTP error, with its status |

## Examples from PowerShell

`Invoke-RestMethod` parses the JSON response. Windows PowerShell 5.1 reads responses without a declared charset as ISO-8859-1, so accented letters may look wrong in the console; the API sends UTF-8, and `/docs` shows them correctly.

The profile of the conservative example client:

```powershell
$spec = Invoke-RestMethod http://localhost:8000/openapi.json
$answers = $spec.paths.'/v1/suitability/profile'.post.requestBody.content.'application/json'.examples.case_1.value
$body = $answers | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/v1/suitability/profile?lang=en" -ContentType "application/json" -Body $body
```

The savings income tax of a 10,000 € gain on top of 3,000 € of other savings income:

```powershell
$body = @{ base = "10000"; tax_year = 2026; other_savings_income = "3000" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/v1/tax/savings-tax -ContentType "application/json" -Body $body
```

Whether the example ETF can be switched:

```powershell
Invoke-RestMethod "http://localhost:8000/v1/funds/AAFND0000068/transferability?lang=en"
```

A PDF report, saved to a file:

```powershell
$body = @{ initial_capital = "10000"; gross_return_pct = "7"; ter_pcts = @("0.5", "0.5", "0.5"); years = 15; switches = 2; tax_year = 2026 } | ConvertTo-Json
Invoke-WebRequest -Method Post -Uri "http://localhost:8000/v1/reports/transfer-simulation?lang=en" -ContentType "application/json" -Body $body -OutFile transfer-simulation.pdf
```

With `curl`, the same request is `curl -X POST "http://localhost:8000/v1/tax/savings-tax" -H "Content-Type: application/json" -d '{"base": "10000", "tax_year": 2026, "other_savings_income": "3000"}'`.

## Versioning

- The version is in the path (`/v1`). Within a version, changes are **backward compatible only**: new endpoints, new optional request fields, new response fields. Clients must ignore response fields they do not know.
- An incompatible change (removing or renaming a field, changing a type, making an optional field required, changing the meaning of a value) needs a new version (`/v2`), served next to the old one for a transition period.
- The configuration files have their own versions, reported in `versions`. A new questionnaire version is not a new API version, but answers for an old one are refused with `questionnaire-version`: fetch the questionnaire again.
- **The contract is tested.** `tests/openapi.json` is a snapshot of the OpenAPI document, and `tests/test_api_contract.py` fails if the API changes it. After an intended change, update the snapshot and review its diff, which is the change of the contract:

```powershell
uv run python scripts/update_openapi.py
```

The snapshot includes the request examples, which are built from the fictitious clients and funds, so a change to the example data also shows up there.

## Limitations

- No authentication or rate limiting: it is a local demonstration. A deployment would put it behind an API gateway with OAuth 2.0 client credentials and per-client quotas, and would record who called each endpoint.
- The fund data is the fictitious example dataset (`FundDataProvider`); the funds endpoints only know those funds.
- The audit log is a local file with one writer at a time ([ADR 0003](adr/0003-audit-retention-vs-erasure.md)).
