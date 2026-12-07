# Portfolio analysis module

The second step of a client case: look at what the client already holds before proposing any change. The module shows what the portfolio costs and whether each fund earns its charges, where it is really invested, how much the funds repeat each other, whether it fits the profile from the suitability test, and what an adviser should look at first.

Code: `core/asesor_core/portfolio/`. Configuration: `config/portfolio_v1.yaml` (portfolio rules, alert thresholds, cost assumptions and reference charges by category) and `config/product_fit_v1.yaml` (the product fit rules each fund goes through). Example data: `data/examples/funds.yaml` (13 fictitious funds) and the portfolios of the three example clients in `data/examples/clients.yaml`. Every rule is listed with its source in the [regulatory matrix](regulatory_matrix.md).

## The business problem

A new client rarely arrives with a blank sheet. They usually hold several funds bought over the years from different advisers, and the portfolio has the usual problems:

- **Hidden costs.** Ongoing charges of 1.5–2 % a year look small, but over 20 or 30 years they take a large share of the final value.
- **False diversification.** Three or four funds with different names can hold the same large companies, or even track the same index.
- **Concentration.** One fund, one region or one sector can weigh far more than the client realises.
- **A portfolio that no longer fits.** The funds were chosen for another moment in the client's life, or were never suitable at all.

The module makes each of these points visible and measurable, with the same traceability as the suitability module: every check and every alert cites the id of the rule behind it.

## What the module does

1. **Fund data behind an interface** (`data.py`). `FundDataProvider` is a protocol with `get_fund` and `list_funds`. `LocalFundDataProvider` reads the hand-maintained example dataset; a real source (a data vendor's API, a firm's product database) can be plugged in later without touching the rest of the module. A `Fund` is a `Product` (from the suitability module) with portfolio data added: its category (money market, short-term bonds, bonds, mixed, equity, sector equity or alternatives), ongoing charges (TER), net asset value and its date, domicile, CNMV registration and number of unit holders, breakdown by region and sector, top 10 holdings and the index it tracks, if any. Every ISIN is fictitious but valid (`ZZ` prefix, correct check digit).
2. **Portfolio held as tax lots** (`model.py`). A position is a fund and its purchases (date, units, price per unit). The portfolio stores **units, not weights**: the value of each position is units × net asset value, and the weights are derived from the values, so they always add up to 100 %. The lots are kept because the tax module needs them (FIFO on redemption; acquisition dates and cost carried over on a fund transfer).
3. **Metrics** (`metrics.py`): value and weights, weighted TER, exposure by region and sector, the overlap between each pair of funds and the holdings repeated across funds.
4. **Performance, risk and correlation** (`performance.py`): returns by period, volatility, alpha, beta, tracking error, Sharpe ratio and drawdown for each fund and for the portfolio, and the correlation between the funds (see below).
5. **Costs** (`fees.py`): the cumulative effect of the ongoing charges after 10, 20 and 30 years, against the same portfolio at the typical charges of its funds' categories, and whether each fund has earned its charges against its own benchmark.
6. **Fit with the client** (`fit.py`): each fund goes through the product fit rules, and the portfolio is then judged as a whole (see below).
7. **Alerts** (`alerts.py`): thresholds on unjustified costs, concentration, repeated holdings and correlation, read from the YAML.
8. **One analysis for every adapter** (`analysis.py`). `analyse_portfolio` runs every metric once and returns a `PortfolioAnalysis`, which the app page, the PDF report and (later) the API all present. `presentation.py` turns results into translated text, so the page and the PDF always say the same thing; `report.py` builds the PDF with the shared template in `common/pdf.py`.

All amounts are `Decimal` and are rounded only when shown. Percentages are on a 0–100 scale, except in the performance statistics, which are floats computed from the histories, with returns as fractions (0.05 is 5 %).

## Price histories

Returns, volatility, alpha, beta, tracking error and correlation need the past of each fund. The funds are fictitious, so their past is **synthetic**: `scripts/generate_nav_history.py` builds 10 years of month-end values from a small factor model (equity by region, technology and value styles, euro, global and short-term bonds, a cash rate) with fixed means, volatilities and correlations, two market episodes (the crash and recovery of 2020, and the fall of both equities and bonds in 2022) and a fixed seed. The output is versioned in `data/examples/nav_history.csv` and `data/examples/benchmark_history.csv`, and a test checks that the script still writes exactly those files.

- Each fund has a `benchmark`. An index fund follows the index it tracks minus its ongoing charges, with a small tracking error; an actively managed fund has a beta to its benchmark, a gross alpha before charges and a larger tracking error. Benchmarks carry the names of real indices, but their values are illustrative, like the funds' holdings.
- The model removes the sample mean of the random part of each factor in every 5-year block, so that 5- and 10-year returns come from the stated means and the episodes, not from a lucky draw. The episodes are added afterwards, so the years they happen in really fall. The seed is the first one that passes explicit plausibility checks (each fund's volatility in the band of its SRI; no extreme calendar year of an index, nor 12 months of a fund; equities falling in early 2020 and ending the year up; every equity and bond index falling in 2022; funds tracking the same index moving together; bonds and equities loosely correlated), which are in the script and run as a test.
- One fund (the global bond index fund) was launched in January 2022: periods it does not cover have no figure, rather than a zero.
- When loading, the provider checks that every history ends at the fund's `nav` and `nav_date` and that its benchmark covers the same months.

A **portfolio's history** is a simulation with its current weights, rebalanced every month, and its **composite benchmark** combines the funds' benchmarks with the same weights. Both start when the youngest fund starts. This is not the return the client has had, which would need the dates and amounts of their purchases (a money-weighted return).

## Performance, risk and correlation

For each fund (against its benchmark), for the portfolio (against its composite benchmark) and for the benchmarks themselves, `performance.py` computes from the monthly histories:

| Figure | Periods | How |
|---|---|---|
| Return | Year to date, 1, 3, 5 and 10 years, and each full calendar year | Cumulative; annualised from one year: (1 + cumulative)^(12 / months) − 1 |
| Volatility | 1, 3 and 5 years | Sample standard deviation of the monthly returns × √12 |
| Maximum drawdown | 1, 3 and 5 years | Largest fall from a previous high within the period |
| Sharpe ratio | 1, 3 and 5 years | Mean monthly excess return over the cash rate × 12, over the annualised volatility of the excess returns |
| Beta and alpha (Jensen) | 1, 3 and 5 years | Regression of the excess returns on the benchmark's: beta is the slope, alpha the intercept × 12 |
| Tracking error | 1, 3 and 5 years | Standard deviation of the monthly active returns (fund − benchmark) × √12 |
| Information ratio | 1, 3 and 5 years | Mean monthly active return × 12, over the tracking error |

The default period is 3 years (`analysis.default_months` in the YAML), as in most fund factsheets. **A period the history does not cover has no figure** ("N/D"), never a zero: the global bond index fund, launched in January 2022, has no 5- or 10-year figures.

**Correlation is the main measure of diversification.** Two funds with different names and holdings can still move together; what matters for the client is whether one fund rises when another falls. The module computes the correlation of the monthly returns of every pair of funds over the last 3 years, and the **diversification ratio**: the weighted average volatility of the funds over the volatility of the portfolio. It is 1 when the funds move together and grows as they offset each other (√2 for two equally weighted, uncorrelated funds with the same volatility).

## Exposure, overlap and repeated holdings

**Exposure** is computed "look-through": the weight of each fund multiplied by its declared breakdown, summed over the funds. Sectors follow GICS, plus "government debt" and "cash"; corporate bonds count in the sector of their issuer.

**Overlap** between two funds is the sum, over the holdings that appear in the top 10 of both, of the smaller of the two weights. It is a **lower bound**: only the top 10 holdings of each fund are known, so the true overlap can only be higher. The interface and the report say so. Two funds that track the same index (`tracked_index`) are flagged separately, because their overlap is close to total even if the top 10 shows less.

**Repeated holdings** point to specific securities held through several funds: for each security in the top 10 of two funds or more, its weight in the whole portfolio, added up across those funds (again a lower bound). Overlap and repeated holdings say *which* securities are held twice; correlation says whether the funds really diversify each other.

## Fit with the client's profile

Each fund is a product, so it goes through the same rules as the suitability module (`assess_fit`): the manufacturer's target market (TM-*), the firm's policy (POL-*) and the client's sustainability preferences (SUS-*).

The portfolio is then judged with a **portfolio approach**. ESMA's guidelines on product governance allow a firm, when it gives advice with a portfolio approach, to keep a product outside its target market for diversification and hedging purposes, as long as the portfolio as a whole is suitable for the client (ESMA35-43-3448, para. 62). This never applies to the client type or to the client's knowledge and experience (para. 64). The module applies this with three checks:

| Rule | Check |
|---|---|
| PF-DIV | Every fund outside its target market is outside only for reasons that diversification can justify: ability to bear losses, risk tolerance, objective, horizon or the firm's maximum SRI. Never client type, knowledge or complex products (the YAML loader rejects a configuration that tries). |
| PF-DIV-MAX | Those funds together do not exceed a maximum share of the portfolio (20 % in the demo, a firm's policy parameter). |
| PF-RISK | The portfolio's indicative risk class does not exceed the firm's maximum SRI for the client's profile. |

The outcome is one of: **suitable**, **suitable with diversification** (some funds are outside their target market, but within the limits), **suitable only if the client adapts their sustainability preferences**, **not suitable**, or **pending** (the suitability assessment has unresolved inconsistencies).

In the app, the fit uses the profile from the suitability test of the active client, without exporting anything. If the test is not complete, the adviser can choose a profile by hand to see the risk check (PF-RISK) only; the full fit needs the test.

### Indicative risk

The SRI of a fund is a risk class from 1 to 7 that combines a market risk class, set by bands of VaR-equivalent volatility, with a credit risk class (PRIIPs, Delegated Regulation (EU) 2017/653, Annex II). It is not additive, so the funds' SRIs cannot be averaged. Instead, the module takes the **portfolio's own volatility**: the annualised volatility of the monthly returns of the portfolio's history (current weights, rebalanced monthly), and the class is the band that holds it (`risk_class` in the YAML):

| Class | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| Volatility | < 0.5 % | 0.5–5 % | 5–12 % | 12–20 % | 20–30 % | 30–80 % | ≥ 80 % |

The volatility covers 5 years when the portfolio has them, otherwise every month available if there are at least 3 years (the page says how many months were used). With less history, the class falls back to the highest SRI among the funds, and the page says so. PF-RISK compares this class with the firm's maximum SRI for the profile.

This is an approximation, and it is presented as such: PRIIPs derives the VaR-equivalent volatility from a Cornish-Fisher VaR over the recommended holding period, not from plain historical volatility, and adds credit risk, which is left out here (`# TODO-VERIFY`). The bands themselves were checked against Annex II, Part 1.

## Costs

Comparing the portfolio's charges with those of an index portfolio would assume that the alternative is always to index. That is not neutral: some actively managed funds, in bonds for example, have earned more than their charges. The module asks two separate questions instead.

### Cumulative effect of costs

From the current value of the portfolio and at the same gross return, the module projects:

- the portfolio **with its current charges**;
- the same portfolio **with typical charges**: each fund at the reference TER of its category (table below). This is the comparison shown, because it is realistic and neutral: same kinds of funds at typical prices, with no assumption that the client should index. The **difference** is what the current charges cost over typical ones, and it is negative when the portfolio is cheaper than typical;
- the **charges paid**: what the current charges take, including the return that money would have earned (the value with no charges at all minus the value with the current ones). A portfolio is never free, so the value without charges is only used to measure this; it is not shown as an alternative.

Each year a value grows by (gross return − TER), so with a constant return the yearly **reduction in yield** is exactly the TER. The gross return (4 % a year) and the horizons (10, 20 and 30 years) are in the YAML. With the example cases, case 1 (1.67 % against a typical 1.43 %) pays about 22,100 € more than typical over 30 years; cases 2 and 3 are cheaper than typical.

This follows the idea of the illustration of the cumulative effect of costs on return in MiFID II (Delegated Regulation (EU) 2017/565, art. 50; what exactly that article requires of the illustration is marked `# TODO-VERIFY`). Only ongoing charges are counted: the dataset has no subscription or redemption fees, transaction costs or advice fees. It is an illustration with fixed assumptions, without taxes, contributions or withdrawals; it is not a forecast, and the page and the report say so.

### Whether each fund earns its charges

Each fund is compared with **its own benchmark**, not with an index fund of another kind:

| Figure | How |
|---|---|
| Reference TER | The reference ongoing charges of the fund's category, from `cost_reference` in the YAML (internal policy for the demo, `# TODO-VERIFY` against real category medians) |
| Net alpha | Jensen's alpha against the benchmark over 5 years, or 3 if the fund is younger. It is already net of charges: positive means the results have more than covered them over the period |
| Excess return | Annualised return of the fund minus that of its benchmark, over 3 and 5 years |
| Information ratio | Over the same window as the alpha |
| Verdict | *Covered* (net alpha ≥ 0), *not covered* (net alpha < 0) or *no data* (less than 3 years of history: no judgement) |

For a fund compared with the cash rate itself (the money market fund, against €STR), beta cannot be estimated, so its net alpha is its annualised mean return over the benchmark.

| Category | Reference TER |
|---|---|
| Money market | 0.30 % |
| Short-term bonds | 0.50 % |
| Bonds | 0.90 % |
| Mixed | 1.40 % |
| Equity | 1.50 % |
| Sector equity | 1.80 % |
| Alternatives | 1.80 % |

In the demo data, the actively managed flexible bond fund (in case 2) charges more than the bond reference and has covered it; the European value fund has also covered its charges; the three funds of case 1 and the technology fund of case 3 charge more than their category and have not. Index funds trail their index by about their charges, as expected, but are below their reference. These are past, synthetic results: they say nothing certain about the future.

## Alerts

| Alert | Triggers when |
|---|---|
| ALR-TER | A fund's TER is above the reference for its category **and** its net alpha against its benchmark is negative over 5 years (3 if it is younger; never with less than 3 years) |
| ALR-CONC | One fund makes up 50 % or more of the portfolio |
| ALR-REG | One region makes up 60 % or more |
| ALR-SEC | One sector makes up 40 % or more (government debt and cash are not counted) |
| ALR-IDX | Two funds track the same index |
| ALR-CORR | The monthly returns of two funds have a correlation of 0.90 or more over 3 years |
| ALR-HLD | One holding, added up across the funds whose top 10 include it, makes up 5 % or more of the portfolio |

For each pair of funds there is at most one alert: ALR-IDX replaces ALR-CORR, since two funds that track the same index are always highly correlated. The thresholds are a firm's policy parameters, not regulatory limits.

## The page and the report

The **Portfolio** page loads the active client's portfolio. The adviser can edit it in a table (fund, purchase date, units and price per unit), add or remove purchases, and apply the changes; the analysis is computed again. With an example client, the original portfolio can be restored. The portfolio is saved in the case file (JSON) together with the answers, and is checked against the fund data when the case is imported.

The page shows the summary (value, TER, indicative risk, number of funds), the positions, the exposure by region and sector, the overlap as a heatmap and a table, the cumulative effect of costs as a chart and a table, the fit with the profile, and the alerts. The **PDF report** contains the same, plus the lots and some notes on the method, in the language chosen in the app.

The page describes the current portfolio. It never recommends a product: the target portfolio of the migration plan (module 3) is always an illustrative example.

## Limitations

- Price histories are synthetic (see above), so performance and risk figures illustrate the method, not any real fund.
- The fund data is a small, hand-maintained, fictitious dataset. Holdings are real companies and bonds with illustrative weights, not the composition of any real index or fund.
- Overlap uses only the top 10 holdings (a lower bound).
- The indicative risk class is an approximation from historical volatility, without credit risk; it is not the SRI of the portfolio (see above).
- The cost projection uses fixed assumptions and counts only ongoing charges; it ignores taxes, entry and exit fees and transaction costs.
- Whether a fund earns its charges is judged on its past (synthetic) results against its benchmark; reference charges by category are a demo policy.
- The client is assumed to be retail.
