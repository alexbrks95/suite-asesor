# Regulatory matrix

Mapping between every rule the tool applies and its regulatory source. Each rule is defined in a YAML file under `config/` with an `id` and a `source`. The reasons shown to the user cite that `id`, so any result can be traced back to the article or guideline that justifies it.

A test checks that every rule in the YAML files has a source and appears in this table.

> **Status**: "Verified" means the citation was checked against the official text (date in the table). Rows marked **TODO-VERIFY** are pending that check. "Internal policy (demo)" marks design choices of this tool that the regulation does not literally require; the source column then gives the provisions they are based on.

### Suitability (`config/suitability_v1.yaml`)

| Rule id | Description | Source | Module | Status |
|---|---|---|---|---|
| SCO-KNW | Knowledge and experience level (1–3) from education, three knowledge questions with one right answer and past transactions | Delegated Regulation (EU) 2017/565, art. 55(1)(a)–(c); ESMA35-43-3172, general guideline 4, paras. 46 and 47 | suitability | Verified 2026-12-07 |
| SCO-CAP | Ability to bear losses (1–5) from income, emergency savings, weight of the investment, debt and impact of a loss | Directive 2014/65/EU, art. 25(2); Delegated Regulation (EU) 2017/565, art. 54(2)(b) and 54(4); ESMA35-43-3172, general guideline 4, para. 46 | suitability | Verified 2026-12-07 |
| SCO-TOL | Risk tolerance (1–5) from reaction to falls, maximum acceptable loss and a choice between portfolios with concrete outcomes | Directive 2014/65/EU, art. 25(2); Delegated Regulation (EU) 2017/565, art. 54(2)(a) and 54(5); ESMA35-43-3172, general guideline 4, paras. 46 and 48 | suitability | Verified 2026-12-07 |
| SCO-HOR | Time horizon (1–5) | Delegated Regulation (EU) 2017/565, art. 54(5) | suitability | Verified 2026-12-07 |
| PRF-01 | Final profile = lowest of risk tolerance, ability to bear losses and time horizon | Internal policy (demo) based on Directive 2014/65/EU, art. 25(2) and Delegated Regulation (EU) 2017/565, art. 54(5) | suitability | Verified 2026-12-07 |
| KNW-01 | Complex products only with advanced knowledge and a right answer to the leverage question | Internal policy (demo) based on Delegated Regulation (EU) 2017/565, arts. 54(2)(c) and 55(1); ESMA35-43-3172, general guideline 3, para. 36 | suitability | Verified 2026-12-07 |
| INC-01 | Often trades derivatives but gets the leverage question wrong | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-02 | No transactions in shares or funds but often trades derivatives | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-03 | Saving for retirement with a horizon under one year | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-04 | Wants to preserve capital but accepts losing more than 10% a year | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-05 | No emergency savings but a 25% loss would not affect their standard of living | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-06 | Seeks high short-term returns but would sell everything after a 20% fall | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |
| INC-07 | No investments in 3 years but accepts losing more than 20% a year (ESMA's own example of little experience with an aggressive attitude to risk) | Delegated Regulation (EU) 2017/565, art. 54(7)(d); ESMA35-43-3172, general guideline 4, paras. 49 and 51 | suitability | Verified 2026-12-07 |

### Product fit (`config/product_fit_v1.yaml`)

Checks run in stages. With unresolved inconsistencies the outcome is *pending clarification*; a failed target market or firm policy check makes the product *not suitable*; if only sustainability checks fail, it is *suitable only if the client adapts their sustainability preferences* (ESMA35-43-3172, paras. 81–82). Sustainability checks apply only to clients with preferences (para. 85). Target market thresholds use this tool's scales (internal policy), and each product is assessed on its own, without the diversification exception of ESMA35-43-3448, para. 62.

| Rule id | Description | Source | Module | Status |
|---|---|---|---|---|
| FIT-PEND | No product can be assessed while inconsistencies are unresolved | Internal policy (demo) based on Delegated Regulation (EU) 2017/565, art. 54(7)(d) and 54(8); ESMA35-43-3172, general guideline 4, para. 51 | suitability | Verified 2026-12-07 |
| TM-TYPE | Target market includes the client type | Directive 2014/65/EU, art. 24(2); ESMA35-43-3448, para. 19(a) | suitability | Verified 2026-12-07 |
| TM-KNW | Client's knowledge level reaches the target market's | Directive 2014/65/EU, art. 24(2); ESMA35-43-3448, para. 19(b) | suitability | Verified 2026-12-07 |
| TM-CAP | Client's ability to bear losses reaches the target market's | Directive 2014/65/EU, art. 24(2); ESMA35-43-3448, para. 19(c) | suitability | Verified 2026-12-07 |
| TM-TOL | Client's risk tolerance reaches the target market's | Directive 2014/65/EU, art. 24(2); ESMA35-43-3448, para. 19(d) | suitability | Verified 2026-12-07 |
| TM-OBJ | The product's return profile serves the client's objective (mapping table `objective_return_profiles`) | Directive 2014/65/EU, art. 24(2); ESMA35-43-3448, para. 19(e); Internal policy (demo) for the mapping table | suitability | Source verified 2026-12-07; mapping is a design choice |
| TM-HOR | Client's horizon covers the recommended holding period | Directive 2014/65/EU, art. 24(2); Delegated Regulation (EU) 2017/565, art. 54(5); ESMA35-43-3448, para. 19(e) | suitability | Verified 2026-12-07 |
| POL-SRI | Product SRI not above the firm's maximum for the profile (table in the YAML) | Internal policy (demo) based on Directive 2014/65/EU, art. 25(2) and ESMA35-43-3448, para. 19(d) | suitability | Verified 2026-12-07 |
| POL-CPX | Complex products only for clients who meet KNW-01 | Delegated Regulation (EU) 2017/565, art. 54(2)(c); ESMA35-43-3172, general guideline 7, para. 72 | suitability | Verified 2026-12-07 |
| SUS-TAX | Product reaches the client's minimum taxonomy-aligned proportion | Delegated Regulation (EU) 2017/565, arts. 2(7)(a) and 54(2)(a); ESMA35-43-3172, paras. 81–82; internal policy: every preference set is required | suitability | Verified 2026-12-07 |
| SUS-SFDR | Product reaches the client's minimum SFDR sustainable proportion | Delegated Regulation (EU) 2017/565, arts. 2(7)(b) and 54(2)(a); ESMA35-43-3172, paras. 81–82; internal policy: every preference set is required | suitability | Verified 2026-12-07 |
| SUS-PAI-ENV | Product considers climate and environment PAI if the client asks | Delegated Regulation (EU) 2017/565, arts. 2(7)(c) and 54(2)(a); Delegated Regulation (EU) 2022/1288, Annex I, Table 1; ESMA35-43-3172, paras. 81–82 | suitability | Verified 2026-12-07 |
| SUS-PAI-SOC | Product considers social, employee, human rights and anti-corruption PAI if the client asks | Delegated Regulation (EU) 2017/565, arts. 2(7)(c) and 54(2)(a); Delegated Regulation (EU) 2022/1288, Annex I, Table 1; ESMA35-43-3172, paras. 81–82 | suitability | Verified 2026-12-07 |

### Portfolio (`config/portfolio_v1.yaml`)

Each fund first goes through the product fit rules above; these rules judge the portfolio as a whole. Alerts (ALR-*) are this tool's own warnings, not regulatory requirements; their thresholds are in the YAML.

| Rule id | Description | Source | Module | Status |
|---|---|---|---|---|
| PF-DIV | Funds outside their positive target market are outside only on capacity, tolerance, objectives, horizon or the firm's SRI limit, which a portfolio approach can justify; never on client type, knowledge or complex products | ESMA35-43-3448, paras. 62 and 64 | portfolio | Verified 2026-12-07 |
| PF-DIV-MAX | Funds outside their target market stay within a maximum share of the portfolio (20 %) | Internal policy (demo) based on ESMA35-43-3448, para. 62, and its Final report (2023), Annex VI, good practice 10 | portfolio | Verified 2026-12-07 |
| PF-RISK | Indicative risk class of the portfolio not above the firm's maximum SRI for the profile. The class is the PRIIPs market risk class of the portfolio as a Category 2 product: Cornish-Fisher VaR of the log returns of its monthly prices over the past 5 years, turned into a VaR-equivalent volatility over the funds' average recommended holding period (weighted, at least 1 year), and its band. Without 5 years of history, the funds' highest SRI | Internal policy (demo) based on Directive 2014/65/EU, art. 25(2) and ESMA35-43-3448, para. 62. Method from Delegated Regulation (EU) 2017/653, Annex II, Part 1, points 2 and 9-13, as amended by Delegated Regulation (EU) 2021/2268 (verified 2026-12-08). Not applied: the extra class for monthly prices (point 15), because the synthetic monthly series stand in for daily prices; credit risk (Part 2); the rule for flexible funds (point 14) | portfolio | Verified 2026-12-08 |
| ALR-IDX | Two funds track the same index | Internal policy (demo) | portfolio | — |
| ALR-CORR | Two funds' monthly returns correlate above a threshold over 3 years (ALR-IDX takes precedence for the pair) | Internal policy (demo) | portfolio | — |
| ALR-HLD | One holding, added up across the funds whose top 10 include it, above a share of the portfolio | Internal policy (demo) | portfolio | — |
| ALR-REG | One region above a share of the portfolio | Internal policy (demo) | portfolio | — |
| ALR-SEC | One sector above a share of the portfolio (government debt and cash excluded) | Internal policy (demo) | portfolio | — |
| ALR-CONC | One fund above a share of the portfolio | Internal policy (demo) | portfolio | — |
| ALR-TER | A fund's ongoing charges above the reference for its category, not made up for by its net alpha against its benchmark (5 years, or 3) | Internal policy (demo) based on Directive 2014/65/EU, art. 24(4) and Commission Delegated Regulation (EU) 2017/565, art. 50 | portfolio | Reference charges for equity, sector equity, bonds and mixed funds from ESMA's 2025 cost report, statistical annex (ESMA50-1949966494-4048, table AMR-CP-S.161, 2024 data). Money market, short-term bonds and alternatives: internal policy (demo) with no public source, as ESMA does not cover them |

### Tax (`config/tax_es.yaml`)

Tax parameters are organised by tax year; a tax year is added only after checking the BOE.

| Rule id | Description | Source | Module | Status |
|---|---|---|---|---|
| TAX-SAV | Progressive savings income scale: 19 % up to 6,000 €, 21 % up to 50,000 €, 23 % up to 200,000 €, 27 % up to 300,000 € and 30 % above (state half art. 66.1, regional half art. 76). Tax years 2025 and 2026. The tax on a gain is incremental over the taxpayer's other savings income of the year. Not modelled: deductions. Taxpayers resident abroad under arts. 8.2 and 10.1 pay the scale of art. 66.2, with the same total rates (all state), so the result is the same; non-residents pay the non-resident income tax (IRNR), out of scope | Ley 35/2006, arts. 46, 49, 66.1 and 76, as amended by Ley 7/2024, final provision 7 (BOE-A-2024-26694) | tax | Verified 2026-12-08 (BOE consolidated text of 25/11/2026) |
| TAX-INT | Each part of the savings base (income from capital; capital gains and losses) is netted on its own. A negative balance of one offsets the positive balance of the other up to 25 % of it; the rest is carried forward 4 years, offset first against its own part and then against the other within the same 25 % cap, which earlier and current losses share. Pending balances are used oldest first and at the maximum amount each year | Ley 35/2006, art. 49; AEAT, Manual práctico de Renta 2025, "Integración y compensación de rentas en la base imponible del ahorro" | tax | Verified 2026-12-08. Design assumption: balances of different years are used oldest first. Neither the law nor the AEAT manuals state the order; it is the one that loses least, consistent with art. 49.2 (no carrying past 4 years by stacking) and with the AEAT manual's worked example |
| TAX-MIN | Personal and family minimum (state amounts: taxpayer, age, descendants, ascendants, disability). It goes first to the general taxable base and the rest to the savings base; the tax on that part, at the savings scale, is subtracted. Not modelled: regional amounts (art. 56.3), dependants who died during the year, adoption or fostering regardless of age | Ley 35/2006, arts. 56-61, 66.1.2.º and 76.2.º | tax | Verified 2026-12-08, including that the age amounts apply from the year the person turns 65 / 75 (AEAT, Manual práctico de Renta 2025: "edad igual o superior a 65 años"; age on 31 December, art. 61.3.ª) |
| TAX-FIFO | When fund units are redeemed, the units bought first are the ones sold (FIFO); a partly sold lot keeps its date and price per unit | Ley 35/2006, art. 94.1.a) | tax | Verified 2026-12-08 |
| TAX-TRF | A switch between funds defers the gain or loss, and the new units keep the acquisition value and date, if both funds qualify: funds with contractual form, with any number of unitholders; investment companies (SICAV, ICAV, plc) with more than 500 shareholders, counted per sub-fund if foreign; a foreign one only if it is a UCITS domiciled in another EU country and registered with the CNMV. Checked by the caller: the money never reaches the client, holdings of at most 5 % of an investment company, tax havens, the transitional rule for foreign ETFs bought before 2022 (transitional provision 36) | Ley 35/2006, art. 94.1.a) and 94.2.a); AEAT, Manual práctico de Renta 2025, "Régimen especial de diferimiento de la tributación" | tax | Verified 2026-12-08 |
| TAX-TRF-ETF | Exchange-traded funds, Spanish or foreign, cannot be switched from or to | Ley 35/2006, art. 94.1.a), last paragraph, and 94.2.a).3.º | tax | Verified 2026-12-08 |
| TAX-TRF-ETF-DT | Foreign ETFs bought before 1 January 2022 and not listed on a Spanish exchange may be switched into a fund that is not an ETF. It only lifts the ETF exclusion of art. 94.2.a).3.º: the fund must still meet every other requirement (EU UCITS registered with the CNMV, more than 500 shareholders per sub-fund if it is an investment company). The migration plan applies it to the lots bought before the cutoff; each fund records whether it is listed in Spain (`listed_in_spain`) | Ley 35/2006, transitional provision 36, and art. 94.2.a) | tax | Verified 2026-12-08 (BOE consolidated text) |
| TAX-BUYBACK | A loss is not computed while units of the same fund bought within two months before or after the sale remain; it is computed when they are sold. The migration plan defers the part of the loss matching the units bought in the two previous months that remain after the sale (AEAT procedure) and warns when a fund sold at a loss is in the target portfolio | Ley 35/2006, art. 33.5.f) and g); AEAT, help for Modelo 100 (2025), "Integración diferida" | tax | Verified 2026-12-08 |

Losses on units bought back (Ley 35/2006, art. 33.5.f and g): a loss is not computed while homogeneous units (of the same fund) bought within two months before or after the sale remain, for securities admitted to trading; the AEAT includes here funds that publish a daily net asset value (help for Modelo 100, 2025, "Integración diferida"), and the window is one year for other securities. It never applies in the switch simulator (`asesor_core/tax/simulator.py`), where the money always goes to a different fund; the migration plan (`asesor_core/tax/migration.py`, rule TAX-BUYBACK) applies it. Verified 2026-12-08.

### Record keeping (`asesor_core/suitability/audit.py`)

Not a configurable rule but a design requirement; see ADR 0003.

| Requirement | Source | How it is met |
|---|---|---|
| Keep a record of each suitability assessment | Directive 2014/65/EU, art. 16(6); Delegated Regulation (EU) 2017/565, art. 72(2) and Annex I | Append-only JSONL log, one entry per assessment |
| Records must not be manipulated or altered, and changes must be ascertainable | Delegated Regulation (EU) 2017/565, art. 72(1)(b) and (c) | Keyed HMAC-SHA256 chain plus anchor; `verify_chain` |
| Keep the records for five years from their generation, up to seven at the CNMV's request | Ley 6/2023, art. 177(3); Real Decreto 813/2023, art. 90(8) (verified 2026-12-07) | Each entry carries its `timestamp`; deletion after the period is left to production (ADR 0003) |
| Keep only the personal data needed | Regulation (EU) 2016/679, arts. 5(1)(c) and 17(3)(b) | Answers stored only as an HMAC; the result is kept |

Sustainability preferences (taxonomy-aligned minimum, SFDR sustainable investment minimum, and which principal adverse impacts to consider, split into the two groups of mandatory indicators of Delegated Regulation (EU) 2022/1288, Annex I, Table 1: climate and environment; social and employee matters, human rights, anti-corruption and anti-bribery) are collected as defined in Delegated Regulation (EU) 2017/565, art. 2(7), and art. 54(2)(a) and 54(5), as amended by Delegated Regulation (EU) 2021/1253, following ESMA35-43-3172, para. 26. They are matched against products by the SUS-* rules below.

## Reference sources

- Directive 2014/65/EU (MiFID II), art. 25.
- Commission Delegated Regulation (EU) 2017/565, arts. 2(7), 54 and 55, as amended by Commission Delegated Regulation (EU) 2021/1253.
- ESMA Guidelines on certain aspects of the MiFID II suitability requirements, ESMA35-43-3172 (official translations published in April 2023).
- ESMA Guidelines on MiFID II product governance requirements, ESMA35-43-3448 (2023 revision), and its Final report (March 2023), Annex VI (good practices).
- Regulation (EU) 2019/2088 (SFDR) and Commission Delegated Regulation (EU) 2022/1288 (SFDR RTS), Annex I.
- Ley 35/2006 del Impuesto sobre la Renta de las Personas Físicas (LIRPF, Spanish personal income tax act), consolidated text in the BOE (BOE-A-2006-20764); Ley 7/2024, de 20 de diciembre, final provision 7 (savings scale from 2025).
- Regulation (EU) 2016/679 (GDPR).
- Ley 6/2023, de 17 de marzo, de los Mercados de Valores y de los Servicios de Inversión, art. 177; Real Decreto 813/2023, de 8 de noviembre, art. 90.

## Target market and the European MiFID Template (EMT)

The target market of each product uses this tool's scales. A real data source would deliver it in the FinDatEx European MiFID Template (EMT, version 4), so this is how the fields correspond (checked against the EMT V4 field list on 2026-12-08). The conversion of the scales is a design choice for a future connector, not something the EMT sets.

| Target market field (`TargetMarket`) | EMT V4 fields | Correspondence |
|---|---|---|
| `client_types` | 01010-01030: retail, professional, eligible counterparty (Yes / No / Neutral) | A client type is in the target market when its field is Yes or Neutral |
| `min_knowledge_level` (1-3) | 02010-02030: basic, informed, advanced investor | 1 basic, 2 informed, 3 advanced: the lowest level marked Yes |
| `min_capacity_level` (1-5) | 03010-03050: no capital loss, limited capital loss (with the level), no capital guarantee, loss beyond the capital | Four EMT categories against five levels: the connector needs a conversion table set by the firm |
| `min_risk_tolerance_level` (1-5) | 04010: risk tolerance as the PRIIPs SRI (1-7), or other scales | The SRI goes to `sri`; the tolerance level needs a conversion table set by the firm |
| `return_profiles` | 05010-05070: preservation, growth, income, hedging, option or leveraged, other | `preservation`, `growth` and `income` are the same; `speculation` is "option or leveraged"; hedging and other are not modelled |
| `min_horizon_years` | 05080: very short, short, medium, long term, or the minimum recommended holding period in years | Years are used as they are; the EMT terms need a table of years |
