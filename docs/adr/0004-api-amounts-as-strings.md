# ADR 0004 — API: amounts in euros as decimal strings

- **Status**: accepted
- **Date**: 2026-12-08
- **Affected modules**: API (`api/`), every result model of `asesor_core` that the API returns

## Context

The engine computes every amount in euros with `decimal.Decimal` and rounds only when a figure is shown (see `CLAUDE.md`). The REST API has to hand those amounts to other systems (a robo-adviser, a CRM, a front end) without changing them.

JSON has a single number type, and most clients parse it as an IEEE 754 double. A double cannot represent most decimal fractions exactly: `0.1 + 0.2` is `0.30000000000000004`, and an amount with more than about 15 significant digits loses its last ones. The engine's unrounded intermediate results (for example a tax of `44.034118652685096917699396` €) have more digits than that. A client that sums or compares such numbers as doubles can get results that differ by a cent from what the engine computed, which is not acceptable for a tax figure or a portfolio value.

## Decision

1. **Every `Decimal` in a response is serialised as a JSON string** with all its digits: `"tax": "406.030"`. This is the default of Pydantic v2 in JSON mode, and the OpenAPI schema says `"type": "string"`, so the contract states it. A test checks it (`tests/test_api_contract.py`).
2. **Amounts are not rounded by the API.** The API returns the engine's exact values; rounding is a presentation choice. Next to the most important figures, responses carry a text already formatted for the language requested (`"tax_text": "406,03 €"`), rounded half up to the cent as in the app.
3. **Requests accept a string or a number** for a `Decimal` field. Strings are recommended and used in every documented example: a number written in JSON may already have been rounded by the client before it is sent.
4. **Percentages and weights** that the engine keeps as `Decimal` (weights, ongoing charges, tax rates) follow the same rule. Statistics computed with floats in the engine (volatility, correlations, returns) stay JSON numbers: they are estimates, not amounts.

## Alternatives considered

- **JSON numbers**: the most natural for a client, but precision then depends on each client's parser, and the contract cannot guarantee anything.
- **Integer cents**: exact and common in payment APIs, but the engine works with fractions of a cent until it presents a result (unit prices, units, unrounded tax). Rounding to cents in the API would mean rounding in an intermediate step.
- **Rounding in the API to two decimals**: simpler to read, but the consumer could no longer reproduce the engine's totals, and the rounding rule would live in two places.

## Consequences

- Clients must parse amounts with a decimal type (`decimal.Decimal` in Python, `BigDecimal` in Java, a decimal library in JavaScript) and must not convert them to floats before computing.
- The responses are a little longer and less readable by hand; the formatted texts make up for it where a person reads them.
- Changing this later would be an incompatible change of the contract and would need a new version of the API (`/v2`).
