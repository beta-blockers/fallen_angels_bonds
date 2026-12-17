# Rule-based selection between fallen angels

**[Read the interactive study on GitHub Pages](https://beta-blockers.github.io/fallen_angels_bonds/)** · [Reproduce the findings](#reproduce-the-findings) · [Browse the results](results/)

This study tests a quarterly rule for ANGL, FALN and IFLN. It reweights bonds of borrowers named in government programs by relative yield. A borrower drops out if its downgrade is less than 21 months old and its accounts show a credit warning. It can return at the first review when either condition clears.

## Reproduce the findings

Use Python 3.9 or newer with the standard library. No API keys, external datasets or package installation are needed. Download [the source archive](https://github.com/beta-blockers/fallen_angels_bonds/archive/refs/heads/main.zip) and run the last command from the extracted folder, or use Git.

```sh
git clone https://github.com/beta-blockers/fallen_angels_bonds.git
cd fallen_angels_bonds
python3 reproduce.py
```

The command rebuilds the input tables from [archived extracts](source/), runs the portfolio simulations and verifies the six CSV downloads and standalone HTML byte for byte. Open the newly generated `build/index.html` in a browser. The published copy lives in [docs/index.html](docs/index.html). For a numerical check alone, use `python3 reproduce.py --data-only`. It writes to `build/` and leaves the published files unchanged. Run with assertions enabled. A mismatch stops the run.

### Expected cumulative returns

| Fund | Sample | Quarters | Original ETF | Relative yield | 21-month rule | Wait for warning to clear | Rule vs. ETF |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ANGL | Jul 2023 – Jul 2026 | 12 | 24.67% | 24.83% | **26.67%** | 26.06% | +200.8 bp |
| FALN | Jul 2025 – Jul 2026 | 4 | 6.17% | 6.19% | **6.74%** | 6.71% | +56.8 bp |
| IFLN | Feb 2026 – Aug 2026 | 2 | 0.94% | 0.90% | **1.70%** | 1.70% | +76.2 bp |

Compare strategies within a fund. Each result covers its own sample and includes estimated interest income before incremental trading costs. Differences use unrounded returns. One basis point (bp) equals 0.01 percentage point.

## Check a finding

| Article | Inspect | How to check |
| --- | --- | --- |
| Figure 1 · Whirlpool's accounts | [Annual accounts](inputs/accounts.csv) and [sources](inputs/account_sources.csv) | Filter for `whirlpool`. Divide net debt by EBITDA for leverage and EBITDA by interest for coverage. |
| Figure 2 · Whirlpool's timeline | [Eligibility dates](inputs/events.csv) and [issuer decisions](results/decisions.csv) | Compare the downgrade, the first qualifying policy mention and the next quarterly review. The 2027 date is prospective. |
| Figure 3 · Hudson Pacific's return | [Quarterly exclusions](results/Fallen_Angels_Reviews.csv), [re-entry](results/hudson_reentry.csv) and [sensitivity](results/hudson_sensitivity.csv) | Find ANGL in April 2025. The warning persisted when the issuer returned. The sensitivity keeps Hudson at its original ETF weight and reranks the remaining issuers. |
| Figure 4 · Fund performance | [Returns](results/Fallen_Angels_Returns.csv) and [age test](results/Fallen_Angels_Windows.csv) | Compound the quarterly returns for each fund and rule. Subtract the reference return and multiply the percentage-point difference by 100 to get bp. |
| Contribution to returns | [Exclusions](results/Fallen_Angels_Exclusions.csv), [attribution](results/Fallen_Angels_Attribution.csv) and [individual bonds](results/bonds.csv) | Sum linked issuer gains against relative yield. Add price and coupon contributions against the original ETF. These two calculations have different benchmarks. |

## Data and method

The [source guide](source/README.md) describes the extraction, dates and coverage. The [fund report list](results/Fallen_Angels_Schedules.csv) contains the 21 snapshots in the return windows. [All schedules](inputs/schedules.csv) also includes four earlier FALN snapshots used to initialize the warning-clearance rule.

1. [Prepare inputs](src/prepare.py) parses the archived reports, combines the holdings and selects the first qualifying [policy mention](source/public_mentions.csv). A public body must name the borrower within two years before its downgrade or afterward. For a date range, the full range must qualify.
2. [Replay the portfolios](src/replay.py) compares each bond with three to five similar-duration peers. The model scales the issuer's weight by a factor from two-thirds to four-thirds based on its yield rank. It keeps the group's total weight fixed. Annual figures become usable only after their recorded availability date.
3. [Check the cutoff](src/window_sweep.py) recalculates the age-window tests. The 21-month cutoff was selected in sample. Adjacent cutoffs can produce the same portfolio. The full sensitivity grid is in `build/Fallen_Angels_Age_Windows.csv`.
4. [Attribute performance](src/study.py) adds the change in priced bond contributions to the ETF's total return. It links each quarterly difference using strategy growth before that quarter and benchmark growth afterward. The resulting contributions sum to the cumulative difference.
5. [Calculate the figures](src/report.py) derives [table values](results/figure_values.csv) from the recomputed results and fills the [article template](site/article.html.in). The template includes the article text, fonts, graphics, styles and interactive table. [Tests](tests/test_study.py) check the review dates, coverage, issuer decisions, compounding and attribution.

**Limits.** The analysis is retrospective. Some fund reports appeared after the dates of their holdings. Of 460 eligible bond observations, 459 have a verified closing price or payment. The model retains the ETF contribution for one Perrigo bond in the quarter ending October 2024. ANGL and FALN use rounded market-price returns. IFLN uses NAV returns. The short histories and small number of affected issuers limit what can be inferred about future returns.

## Related research

The [earlier interactive report on beta-correcting ETFs](https://beta-blockers.github.io/beta-correcting-invest-public/) asks how thematic funds can reward improvements in corporate decisions. This study applies that question to the debt of borrowers named in government programs.

## Credits

The page follows the [Beta Trap research design](https://beta-blockers.github.io/beta-correcting-invest-public/). The embedded design and font license notices are preserved in the HTML.
