# Sources and coverage

These are frozen, machine-readable extracts. The replay works offline. Source URLs identify the original fund reports, annual financial statements, rating actions and public decisions. The source documents can change online.

## Fund schedules

- [Dated schedules](schedules.csv), [linked holdings](bonds.csv), [peer holdings](us_peers.csv), [net assets](nav.csv) and [IFLN debt](ifln_debt.csv) cover 17 snapshots. [Report links](sources.csv) uses the schedule identifier as the key. The [13 corrections](additions.csv) reconcile to the individual peer positions and include a source and reason for each addition. IFLN's SES positions are matched by ISIN.
- [Seven additional tables](holdings.txt) and the [April 2026 FALN extract](f2604.json) add eight snapshots. [URLs](urls.json) maps each schedule to its report. The [parser](../src/parse_reports.py) uses the report totals, removes cash funds, checks the April holding weights and distinguishes reset and fixed coupons. The extracts retain the published table lines used by the parser.
- [Prepared positions](../inputs/positions.csv) include 756 observations before screening. The [peer pool](../inputs/peers.csv) has 3,491 rows before filtering by coupon type and duration. For each fund, match the source identifier to [its full schedule entry](../inputs/schedules.csv). Positions are in USD. Prices are dollars per 100 of face value.
- [Monthly ETF returns](fund_returns.csv) compound into quarterly returns. Sources are keyed by `sources` in the return table and `ref` in [the URL register](sources.csv). The return windows use 21 schedules. The four earlier FALN reports only initialize the outstanding exclusions in the warning-clearance comparison.

## Eligibility and accounting

[Public mentions](public_mentions.csv) records downgrade dates, policy events and source URLs. [Events](../inputs/events.csv) contains the first qualifying event for each of the 18 issuers in the holdings. A qualifying mention can cover a subsidiary or a proposal. It does not establish receipt of funds.

[Accounts](accounts.csv) and [account sources](accounts_sources.csv) supply annual observations. EBITDA, interest and net debt use millions of the indicated currency. The two fiscal year ends must be 330–400 days apart. The latest must be no more than 550 days old. A dated filing or the recorded availability lag must precede the review. With no comparable pair, the model cannot open a new exclusion on accounting evidence. Reinstatement under the clearance-only test requires an observed clear signal.

## Valuation

[Coupon history](perrigo_2030.csv) records the stepped coupon. [Exit prices](exit_marks.csv), [supplemental evidence](marks.csv) and [two further marks](additional_marks.csv) document closing valuations where the original holding disappeared. A price from another fund must match the issue and date. A confirmed cash redemption uses the payment date. The unconfirmed Perrigo amount stays out of the active calculation.

[Inputs](../inputs/) contains the nine regenerated model tables and two archived controls, `original_windows.csv` and `reference_18m.csv`. The latter two test historical calculations. They do not determine trades or supply the article's reported returns. All six CSV attachments are regenerated from the model inputs.
