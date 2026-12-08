# Tax module

The third step of a client case: once the current portfolio is understood, work out what changing it would cost in tax, and how much of that cost a fund switch (*traspaso*) avoids. The module covers the Spanish personal income tax (IRPF) on savings income for a resident individual: the savings scale, the offsetting of gains and losses, the personal minimum, FIFO on redemptions, the switch regime of art. 94 and the rule on losses when the same fund is bought back.

Code: `core/asesor_core/tax/`. Configuration: `config/tax_es.yaml`, with the parameters **by tax year** (2025 and 2026) and every rule with its id and source. Every rule is listed in the [regulatory matrix](regulatory_matrix.md). All amounts are `Decimal` and are rounded only when shown.

## The business problem

Spanish investment funds have a tax advantage that clients often do not use, or use wrongly: moving money from one fund to another by a switch is not taxed, and the new fund keeps the acquisition cost and dates. The tax is paid only on the final redemption. But:

- **Not every fund qualifies.** ETFs never do; foreign funds only if they are EU UCITS registered with the CNMV; investment companies only with more than 500 shareholders. Selling a fund that does not qualify is taxed that year.
- **The saving depends on the client.** With progressive brackets, the tax on a gain depends on the client's other savings income, on losses from earlier years and on how the gains are spread over time.
- **Selling at a loss is not always a loss.** If units of the same fund were bought in the previous two months, or are bought in the next two, the loss does not count yet.

The module answers two questions an adviser is asked: *how much does switching really save?* (the simulator) and *what does it cost to move this portfolio to that one?* (the migration plan).

## What the module does

1. **Savings tax** (`savings_tax.py`, rule TAX-SAV). The savings scale of each tax year (19 % to 30 %, state and regional halves) and `savings_tax(base, tax_year, other_savings_income)`, the **incremental** tax: the tax with the new income minus the tax without it. That is the right measure for one decision when the client has other savings income.
2. **Savings base** (`savings_base.py`, TAX-INT). Art. 49: income from capital and capital gains are netted separately; a negative balance offsets up to 25 % of the other part, and the rest is carried forward four years.
3. **Personal minimum** (`personal_minimum.py`, TAX-MIN). The state amounts of arts. 56–61. The part of the minimum that goes to the savings base takes the lowest brackets.
4. **FIFO** (`fifo.py`, TAX-FIFO). A redemption takes the oldest units first; a partly sold lot keeps its date and price.
5. **Switch requirements** (`transfers.py`, TAX-TRF, TAX-TRF-ETF). `is_transferable(fund)` returns whether a fund qualifies and every reason it does not, as translatable keys with the rule id.
6. **Simulator** (`simulator.py`): switch against redemption and reinvestment (below).
7. **Migration plan** (`migration.py`, TAX-TRF-ETF-DT, TAX-BUYBACK): from the current portfolio to a target (below).
8. **Presentation and reports** (`presentation.py`, `report.py`): the translated rows and texts shared by the pages and the PDF reports. They take no decisions.

## Switch versus redemption

`simulate_transfer_vs_redemption` runs two scenarios with the same money, the same funds and the same fund changes:

- **A, switch.** No tax at each change; tax only on the final redemption.
- **B, redeem and reinvest.** Each change is a redemption: the gain is taxed that year, on top of the other savings income, and the net amount is reinvested.

Both are shown **before and after the final redemption**: deferring tax is worth what it is because the money is eventually redeemed. The page shows three figures: the **saving from switching** (A minus B after the final redemption), the **deferred tax** (what B pays on the changes before the last year) and the **final wealth**.

The model: a constant gross return minus the ongoing charges of each fund; contributions at the start of each year; fund changes spread evenly at the end of the year; the parameters of the chosen tax year for every year.

What it shows, and what it does not:

- More changes and a higher return widen the gap: B loses the growth of every tax paid early. With 10,000 €, 7 % and 0.5 % charges over 15 years, the saving goes from 0 € with no changes to 434 € with one, 584 € with two and 759 € with four.
- **Switching does not always win.** With progressive brackets, paying a little tax at each change can cost less than one large gain at the end, taxed partly at 23 % or more: with 150,000 € at 3 % over 5 years and four changes, redeeming leaves 139 € more. The page says so when it happens.
- The other savings income does not move the gap in one direction only: it pushes B's gains into higher brackets, but A's final gain too.

## Migration plan

`plan_migration(current, target_weights, provider, tax_year, other_savings_income, pending)` moves the current portfolio (tax lots) to target weights:

1. Each fund **keeps** the part it already holds of the target.
2. The rest is **switched** where both funds qualify, matching funds in the order of the current portfolio and of the target. Units of a foreign ETF bought before 2022 may be switched into a fund that is not an ETF (transitional provision 36), if the ETF meets every other requirement of art. 94 and is not listed on a Spanish exchange.
3. Everything else is **sold**, oldest units first, and the money **buys** what the target still lacks.

The plan reports the moves, the tax of the plan, the tax if every move were a sale and the **tax avoided**, and the losses left to carry forward. The hypothetical sales follow the same buy-back rule as the real ones, so the tax avoided is negative only when the switches defer losses that a sale would offset this year. The moves are dated on one day of the tax year (gains are computed in the year of the transfer, Ley 35/2006, art. 14.1.c), after every purchase of the current lots; the app takes the tax year from the latest net asset value date. The tax is a separate cost: it is not taken from the purchases. A target within half a cent of a fund's value is that value: the weights computed from the current portfolio carry rounding residues, and they must not turn into moves.

Alerts, each with its rule: a fund sold because it cannot be switched (TAX-TRF, TAX-TRF-ETF), a fund sold to buy one that cannot be switched to, the ETF transitional regime (TAX-TRF-ETF-DT), a purchase of a fund that cannot be switched later, and the buy-back rule (TAX-BUYBACK): a loss is deferred while units of the same fund bought in the two months before the sale remain, following the AEAT procedure, and a fund sold at a loss that is also in the target raises a warning.

### The target portfolio

The target is always an **illustrative example**, never a recommendation. The adviser writes the weights by hand, starts from the current portfolio, or fills the table with `illustrative_target`: equal weights across the funds that are **suitable** for the client according to their suitability test and **can be switched to**. Funds that would be suitable only if the client adapts their sustainability preferences are left out unless the adviser asks for them. While the test has contradictions to clarify, no fund is suitable and there is no example.

## The pages and the reports

- **Transfer simulator**: parameters in the sidebar, the two curves with the value after the final redemption, the three figures and a sentence that says which scenario wins, the final comparison, the year-by-year table, *when can a fund be switched?* with the rules and the switchability of every example fund, and the PDF report.
- **Migration plan**: the client's current portfolio, the target editor (by hand, current portfolio or illustrative example), the tax cost, the moves, the alerts and the PDF report.

Both reports are built on the shared template (`common/pdf.py`) in the language chosen in the app, with the disclaimer and the version of the tax parameters on every page.

## Limitations

- A resident individual only; no regional amounts of the personal minimum, no deductions, no non-resident income tax.
- The checks the caller must do are not modelled: the money never reaches the client in a switch, holdings of at most 5 % of an investment company, tax havens.
- The simulator uses a constant return and the parameters of one tax year for every year.
- The migration plan values the funds at their latest net asset value; real orders are filled later. It knows only the purchases before the sale: for purchases after it, it only warns.
- Losses of different years are used oldest first. This is a design assumption, not a rule in the text: neither the law nor the AEAT manuals state the order. It is the order that loses least, and it agrees with art. 49.2 and the AEAT manual's worked example.
