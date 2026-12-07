# Portfolio analysis module

The second step of a client case: look at what the client already holds before proposing any change. The module shows what the portfolio costs, where it is really invested, how much the funds repeat each other, whether it fits the profile from the suitability test, and what an adviser should look at first.

Code: `core/asesor_core/portfolio/`. Configuration: `config/portfolio_v1.yaml` (portfolio rules, alert thresholds and fee assumptions) and `config/product_fit_v1.yaml` (the product fit rules each fund goes through). Example data: `data/examples/funds.yaml` (12 fictitious funds) and the portfolios of the three example clients in `data/examples/clients.yaml`. Every rule is listed with its source in the [regulatory matrix](regulatory_matrix.md).

## The business problem

A new client rarely arrives with a blank sheet. They usually hold several funds bought over the years from different advisers, and the portfolio has the usual problems:

- **Hidden costs.** Ongoing charges of 1.5–2 % a year look small, but over 20 or 30 years they take a large share of the final value.
- **False diversification.** Three or four funds with different names can hold the same large companies, or even track the same index.
- **Concentration.** One fund, one region or one sector can weigh far more than the client realises.
- **A portfolio that no longer fits.** The funds were chosen for another moment in the client's life, or were never suitable at all.

The module makes each of these points visible and measurable, with the same traceability as the suitability module: every check and every alert cites the id of the rule behind it.

## What the module does

1. **Fund data behind an interface** (`data.py`). `FundDataProvider` is a protocol with `get_fund` and `list_funds`. `LocalFundDataProvider` reads the hand-maintained example dataset; a real source (a data vendor's API, a firm's product database) can be plugged in later without touching the rest of the module. A `Fund` is a `Product` (from the suitability module) with portfolio data added: ongoing charges (TER), net asset value and its date, domicile, CNMV registration and number of unit holders, breakdown by region and sector, top 10 holdings and the index it tracks, if any. Every ISIN is fictitious but valid (`ZZ` prefix, correct check digit).
2. **Portfolio held as tax lots** (`model.py`). A position is a fund and its purchases (date, units, price per unit). The portfolio stores **units, not weights**: the value of each position is units × net asset value, and the weights are derived from the values, so they always add up to 100 %. The lots are kept because the tax module needs them (FIFO on redemption; acquisition dates and cost carried over on a fund transfer).
3. **Metrics** (`metrics.py`): value and weights, weighted TER, exposure by region and sector, and the overlap between each pair of funds.
4. **Cost of ongoing charges** (`fees.py`): the value of the portfolio after 10, 20 and 30 years with its current charges, compared with the same portfolio at a reference TER.
5. **Fit with the client** (`fit.py`): each fund goes through the product fit rules, and the portfolio is then judged as a whole (see below).
6. **Alerts** (`alerts.py`): thresholds on costs, concentration and overlap, read from the YAML.
7. **One analysis for every adapter** (`analysis.py`). `analyse_portfolio` runs every metric once and returns a `PortfolioAnalysis`, which the app page, the PDF report and (later) the API all present. `presentation.py` turns results into translated text, so the page and the PDF always say the same thing; `report.py` builds the PDF with the shared template in `common/pdf.py`.

All amounts are `Decimal` and are rounded only when shown. Percentages are on a 0–100 scale.

## Price histories

Returns, volatility, alpha, beta, tracking error and correlation need the past of each fund. The funds are fictitious, so their past is **synthetic**: `scripts/generate_nav_history.py` builds 10 years of month-end values from a small factor model (equity by region, technology and value styles, euro, global and short-term bonds, a cash rate) with fixed means, volatilities and correlations, two market episodes (the fall of early 2020, and the fall of both equities and bonds in 2022) and a fixed seed. The output is versioned in `data/examples/nav_history.csv` and `data/examples/benchmark_history.csv`, and a test checks that the script still writes exactly those files.

- Each fund has a `benchmark`. An index fund follows the index it tracks minus its ongoing charges, with a small tracking error; an actively managed fund has a beta to its benchmark, a gross alpha before charges and a larger tracking error. Benchmarks carry the names of real indices, but their values are illustrative, like the funds' holdings.
- The model removes the sample mean of each factor in every 5-year block, so that 5- and 10-year returns are not the product of a lucky draw. The seed is the first one that passes explicit plausibility checks (each fund's volatility in the band of its SRI, no extreme calendar year, both episodes visible, funds tracking the same index moving together, bonds and equities loosely correlated), which are in the script and run as a test.
- One fund (the global bond index fund) was launched in January 2022: periods it does not cover have no figure, rather than a zero.
- When loading, the provider checks that every history ends at the fund's `nav` and `nav_date` and that its benchmark covers the same months.

A **portfolio's history** is a simulation with its current weights, rebalanced every month, and its **composite benchmark** combines the funds' benchmarks with the same weights. Both start when the youngest fund starts. This is not the return the client has had, which would need the dates and amounts of their purchases (a money-weighted return).

## Exposure and overlap

**Exposure** is computed "look-through": the weight of each fund multiplied by its declared breakdown, summed over the funds. Sectors follow GICS, plus "government debt" and "cash"; corporate bonds count in the sector of their issuer.

**Overlap** between two funds is the sum, over the holdings that appear in the top 10 of both, of the smaller of the two weights. It is a **lower bound**: only the top 10 holdings of each fund are known, so the true overlap can only be higher. The interface and the report say so. Two funds that track the same index (`tracked_index`) are flagged separately, because their overlap is close to total even if the top 10 shows less.

## Fit with the client's profile

Each fund is a product, so it goes through the same rules as the suitability module (`assess_fit`): the manufacturer's target market (TM-*), the firm's policy (POL-*) and the client's sustainability preferences (SUS-*).

The portfolio is then judged with a **portfolio approach**. ESMA's guidelines on product governance allow a firm, when it gives advice with a portfolio approach, to keep a product outside its target market for diversification and hedging purposes, as long as the portfolio as a whole is suitable for the client (ESMA35-43-3448, para. 62). This never applies to the client type or to the client's knowledge and experience (para. 64). The module applies this with three checks:

| Rule | Check |
|---|---|
| PF-DIV | Every fund outside its target market is outside only for reasons that diversification can justify: ability to bear losses, risk tolerance, objective, horizon or the firm's maximum SRI. Never client type, knowledge or complex products (the YAML loader rejects a configuration that tries). |
| PF-DIV-MAX | Those funds together do not exceed a maximum share of the portfolio (20 % in the demo, a firm's policy parameter). |
| PF-RISK | The portfolio's indicative risk does not exceed the firm's maximum SRI for the client's profile. |

The outcome is one of: **suitable**, **suitable with diversification** (some funds are outside their target market, but within the limits), **suitable only if the client adapts their sustainability preferences**, **not suitable**, or **pending** (the suitability assessment has unresolved inconsistencies).

In the app, the fit uses the profile from the suitability test of the active client, without exporting anything. If the test is not complete, the adviser can choose a profile by hand to see the risk check (PF-RISK) only; the full fit needs the test.

### Indicative risk

The SRI of a fund is a risk class from 1 to 7 assigned from its market and credit risk (PRIIPs, Delegated Regulation (EU) 2017/653). It is not additive, so the weighted average of the funds' SRIs is **not** the SRI of the portfolio. The module uses it only as a rough indicator and says so wherever it is shown. A better measure would need return series for each fund to compute the volatility of the portfolio. (`# TODO-VERIFY`: the exact method in Annex II of the Delegated Regulation.)

## Cost of ongoing charges

Each year, value × (1 + gross return) × (1 − TER), from the current value of the portfolio. The cost of the charges at each horizon is the value with the reference TER minus the value with the current TER; it is negative if the portfolio is already cheaper than the reference. The gross return (4 % a year) and the reference TER (0.20 %, a typical global index fund) are configurable in the YAML.

This is an illustration with fixed assumptions, without taxes, contributions or withdrawals. It is not a forecast, and the page and the report say so.

## Alerts

| Alert | Triggers when |
|---|---|
| ALR-TER | The weighted TER of the portfolio is above 1.50 % a year |
| ALR-CONC | One fund makes up 50 % or more of the portfolio |
| ALR-REG | One region makes up 60 % or more |
| ALR-SEC | One sector makes up 40 % or more (government debt and cash are not counted) |
| ALR-IDX | Two funds track the same index |
| ALR-OVL | Two funds overlap by at least 15 %, or share at least 6 of their top 10 holdings |

For each pair of funds there is at most one alert: ALR-IDX replaces ALR-OVL. The thresholds are a firm's policy parameters, not regulatory limits.

## The page and the report

The **Portfolio** page loads the active client's portfolio. The adviser can edit it in a table (fund, purchase date, units and price per unit), add or remove purchases, and apply the changes; the analysis is computed again. With an example client, the original portfolio can be restored. The portfolio is saved in the case file (JSON) together with the answers, and is checked against the fund data when the case is imported.

The page shows the summary (value, TER, indicative risk, number of funds), the positions, the exposure by region and sector, the overlap as a heatmap and a table, the cost of charges as a chart and a table, the fit with the profile, and the alerts. The **PDF report** contains the same, plus the lots and some notes on the method, in the language chosen in the app.

The page describes the current portfolio. It never recommends a product: the target portfolio of the migration plan (module 3) is always an illustrative example.

## Limitations

- Price histories are synthetic (see above), so performance and risk figures illustrate the method, not any real fund.
- The fund data is a small, hand-maintained, fictitious dataset. Holdings are real companies and bonds with illustrative weights, not the composition of any real index or fund.
- Overlap uses only the top 10 holdings (a lower bound).
- The indicative risk is not the SRI of the portfolio (see above).
- The fee projection uses fixed assumptions and ignores taxes, transaction costs and performance differences between funds.
- The client is assumed to be retail.
