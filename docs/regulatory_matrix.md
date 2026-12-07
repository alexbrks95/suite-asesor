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

Sustainability preferences (taxonomy-aligned minimum, SFDR sustainable investment minimum, and which principal adverse impacts to consider, split into the two groups of mandatory indicators of Delegated Regulation (EU) 2022/1288, Annex I, Table 1: climate and environment; social and employee matters, human rights, anti-corruption and anti-bribery) are collected as defined in Delegated Regulation (EU) 2017/565, art. 2(7), and art. 54(2)(a) and 54(5), as amended by Delegated Regulation (EU) 2021/1253, following ESMA35-43-3172, para. 26. They are matched against products from session 1.2.

## Reference sources

- Directive 2014/65/EU (MiFID II), art. 25.
- Commission Delegated Regulation (EU) 2017/565, arts. 2(7), 54 and 55, as amended by Commission Delegated Regulation (EU) 2021/1253.
- ESMA Guidelines on certain aspects of the MiFID II suitability requirements, ESMA35-43-3172 (official translations published in April 2023).
- ESMA Guidelines on MiFID II product governance requirements.
- Regulation (EU) 2019/2088 (SFDR) and Commission Delegated Regulation (EU) 2022/1288 (SFDR RTS), Annex I.
- Ley 35/2006 del Impuesto sobre la Renta de las Personas Físicas (LIRPF, Spanish personal income tax act).
- Regulation (EU) 2016/679 (GDPR).

_TODO-VERIFY: document number and current version of the ESMA product governance guidelines (session 1.2)._
