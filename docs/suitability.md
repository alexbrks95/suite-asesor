# Suitability module

The first step of a client case: find out who the client is as an investor and which products can fit them, with every conclusion traceable to a rule and every assessment recorded in a log that cannot be altered unnoticed.

Code: `core/asesor_core/suitability/`. Configuration: `config/suitability_v1.yaml` and `config/product_fit_v1.yaml`. Example data: `data/examples/clients.yaml` and `data/examples/products.yaml`. Every rule is listed with its source in the [regulatory matrix](regulatory_matrix.md).

## The business problem

Under MiFID II, a firm that gives investment advice or manages a portfolio must first obtain the information it needs about the client. The firm may only recommend what is suitable for that client (Directive 2014/65/EU, art. 25(2); Delegated Regulation (EU) 2017/565, art. 54).

In practice this goes wrong in predictable ways:

- **The questionnaire becomes a formality.** The client self-assesses ("I understand equities") or the answers contradict each other, and nobody notices.
- **The profile is a single score.** Adding up points lets a high risk tolerance hide a low ability to bear losses or a short horizon.
- **The reasons are lost.** A product is rejected or accepted, but nobody can later show which rule decided it, or on which version of the rules.
- **The record can be edited.** If the assessment is a row in a spreadsheet or a database, nothing proves that it has not been changed afterwards.

The module addresses each of these points. Each one becomes an explicit rule or a technical control.

## Suitability versus appropriateness

MiFID II has two different tests. They are easy to mix up.

| | Suitability (*idoneidad*) | Appropriateness (*conveniencia*) |
|---|---|---|
| When | Investment advice and portfolio management | Other services, e.g. the client buys a complex product on their own initiative, without advice |
| Legal basis | Directive 2014/65/EU, art. 25(2); Delegated Regulation 2017/565, arts. 54–55 | Directive 2014/65/EU, art. 25(3); Delegated Regulation 2017/565, arts. 55–56 |
| What is assessed | Knowledge and experience, **financial situation** (including the ability to bear losses) and **investment objectives** (including risk tolerance, horizon and sustainability preferences) | Only **knowledge and experience** of the product or service |
| Outcome | The firm may only recommend or buy suitable products | The firm warns the client if the product is not appropriate; the client may still go ahead |

Execution-only services for non-complex products at the client's initiative need neither test (art. 25(4)).

**This module implements suitability only.** An appropriateness test would reuse the knowledge and experience block of the same questionnaire and rule KNW-01, without the other dimensions. It is left out to keep the scope focused.

## What the module does

1. **Questionnaire** (`questionnaire.py`, `config/suitability_v1.yaml`). Four blocks cover knowledge and experience, financial situation, objectives and horizon, and sustainability preferences. The questions and their texts in Spanish and English live in the versioned YAML, and so do their scoring. Sustainability detail questions are conditional: they apply only if the client says they have preferences. Knowledge is measured with three multiple-choice questions, each with one right answer and an "I don't know" option, not with self-assessment (ESMA35-43-3172, paras. 46–48).
2. **Profile and inconsistencies** (`profile.py`).
   - Each dimension (risk tolerance, ability to bear losses, horizon) is turned into a level from 1 to 5.
   - The final risk profile is the **minimum** of the three levels (rule PRF-01). The dimensions that cap the profile are kept, so they can be explained.
   - Knowledge does not cap the profile. It only opens or closes access to complex products (KNW-01).
   - Inconsistency rules (INC-*) detect contradictory answers. With any inconsistency, the assessment is **pending clarification**. The profile is still computed, but no product conclusion is reached.
3. **Product fit** (`products.py`, `fit.py`, `config/product_fit_v1.yaml`). Each fictitious product has a target market, as defined by the manufacturer, and its PRIIPs risk indicator (SRI). The checks run in order:
   1. Consistency of the information (FIT-PEND).
   2. Target market, in the five categories of ESMA35-43-3448, para. 19 (TM-*).
   3. The firm's own policy: maximum SRI per profile, and complex products (POL-*).
   4. Sustainability preferences, only after the rest, as ESMA35-43-3172, paras. 81–82 require (SUS-*).

   The outcome is one of: *suitable*, *suitable only if the client adapts their sustainability preferences*, *not suitable*, or *pending clarification*. Every check, passed or failed, is returned with its rule id and the values compared.
4. **Audit log** (`audit.py`). An explicit action records the assessment in an append-only JSONL log. Each entry holds the timestamp, the questionnaire version, the client's pseudonym, the resulting profile and status, an HMAC of the answers, and an HMAC that chains it to the previous entry. A separate anchor file keeps the last entry's sequence number and hash. `verify_chain` reports any entry that has been modified, deleted, reordered, duplicated or truncated.
5. **Report** (`report.py`, `presentation.py`, `common/pdf.py`). A PDF in the chosen language contains:
   - the profile explained by dimension;
   - the inconsistencies;
   - each product's outcome and the rules it fails;
   - the client's answers;
   - the questionnaire and rule versions;
   - the signature of the audit entry, when the assessment has been recorded.

   The app page and the PDF share the same presentation helpers, so they always say the same thing.

The Streamlit page (`app/views/suitability.py`) and, later, the API are thin adapters over these functions.

## Design decisions

- **Profile = minimum, not a sum.** A client with a high risk tolerance but a horizon under one year, or no ability to bear losses, must not reach a high profile. Taking the minimum makes the weakest dimension decide, and the report says which one it was. Three dimensions are used, not two: the horizon matters as much as the ability to bear losses.
- **Rules in YAML, each with an id and a source.**
  - Each YAML carries `version`, `validity`, `source` and `last_reviewed`.
  - Every rule carries an `id`, a `source` (article or guideline) and its user-facing texts in Spanish and English.
  - The code returns rule ids and parameters, never sentences. The text is translated when it is shown.
  - A test checks that every rule has a source and appears in the regulatory matrix.
  - Rules that are this tool's own choice rather than a literal legal requirement are marked "Internal policy (demo)".
- **Target market first, then the firm's policy.** Fit is not only "SRI ≤ maximum": the product's target market is compared category by category with the client. This is how MiFID II product governance works, and it lets the reason name the exact category that failed. The firm's own limits form a separate layer, so they can be tuned without touching the target market.
- **Objectives through return profiles.** The questionnaire's objective question mixes the return the client seeks (preserve capital, income, growth, speculation) with life goals (retirement, a home purchase). Products declare what they are designed for as return profiles, modelled on the European MiFID Template, and a versioned table in `product_fit_v1.yaml` maps each answer onto them. Life goals say what the money is for, not which return is sought, so they map broadly: the horizon, risk tolerance and ability to bear losses already narrow the products. The table is an internal policy choice and the reason for TM-OBJ names both sides ("the client seeks capital preservation; the product is designed for capital growth"). Splitting the question in two would be a questionnaire v2.
- **Sustainability as a second step.** A product that only fails the client's sustainability preferences is not simply rejected. ESMA allows the client to adapt their preferences, and the outcome says so.
- **Inconsistencies block conclusions, not the profile.** The adviser sees the profile and the contradictions together, but no product is marked suitable until the answers are clarified.
- **HMAC chain plus anchor** (see [ADR 0003](adr/0003-audit-retention-vs-erasure.md)).
  - A plain SHA-256 chain can be recomputed by anyone with write access to the file. An HMAC with a secret key (`AUDIT_HMAC_KEY`) cannot.
  - A plain hash of the answers would not pseudonymise them either: the set of possible answers is small enough to try them all.
  - The anchor detects the one tampering a chain alone cannot: deleting the last entries.
  - Entries are hashed as canonical JSON, exactly as written, so later changes to the models do not invalidate old entries.
- **The log stores a signature of the answers, not the answers.** This reconciles MiFID II record keeping with GDPR erasure. Given the case file or the report, the firm can prove that those were the assessed answers.
- **The report is computed, never stored.** It is rebuilt from the answers and the current versions. The audit signature printed on it links it to the log.
- **Embedded font.** The PDF embeds Lato (SIL Open Font License 1.1, `core/asesor_core/common/fonts/OFL.txt`). As a result, €, ñ and accented letters render the same on every machine, and fpdf2 needs no native dependencies.

## Limitations

- The report is an assessment record, not the statement on suitability that a firm must give a retail client with each piece of advice (Delegated Regulation (EU) 2017/565, art. 54(12)). That statement explains why a *specific recommendation* meets the client's objectives and circumstances. This tool makes no recommendation, so it does not produce one; the report says so on its first page.
- The products, clients and thresholds are fictitious. The results are an illustrative example and recommend no real product.
- Each product is assessed on its own. Holding a product outside its positive target market for diversification, with a portfolio approach (ESMA35-43-3448, para. 62), is applied by the portfolio analysis (`asesor_core/portfolio/fit.py`, rules PF-*).
- The target market fields follow this tool's scales, not the European MiFID Template (EMT) field by field. How they correspond, and which scales a connector would have to convert, is in the [regulatory matrix](regulatory_matrix.md#target-market-and-the-european-mifid-template-emt).
