"""Derive the numbers for Figures 1–4 and render the standalone research note."""

import base64
import csv
import re
from datetime import date

import replay as r

FUNDS = ("ANGL", "FALN", "IFLN")
RULES = ("Etf", "Yield", "Recent21", "WaitForClear")
EXPORTS = ("Returns", "Windows", "Exclusions", "Attribution", "Schedules", "Reviews")


def rows(stem):
    with (r.OUT / (stem + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def label(iso, day=True):
    d = date.fromisoformat(iso)
    return d.strftime("%B ") + (f"{d.day}, " if day else "") + str(d.year)


def figures():
    """Numbers for the article. Narrative tests protect its qualitative statements."""
    values = {}
    accts = sorted(
        (x for x in r.accounts["whirlpool",] if x["period_end"] >= "2023-01-01"),
        key=lambda x: x["period_end"],
    )
    assert [x["period_end"][:4] for x in accts] == ["2023", "2024", "2025"]
    for i, x in enumerate(accts):
        debt, earn, interest = [float(x[k]) for k in ("net_debt", "ebitda", "interest")]
        for name, amount in [("debt", debt), ("earn", earn), ("interest", interest)]:
            values[f"{name}_{i}"] = f"{amount:,.0f}"
        values[f"leverage_{i}"] = f"{debt / earn:.2f}×"
        values[f"coverage_{i}"] = f"{earn / interest:.2f}×"
    start, end = accts[:2]
    decline = {k: 1 - float(end[k]) / float(start[k]) for k in ("net_debt", "ebitda")}
    assert 0 < decline["net_debt"] < decline["ebitda"]
    values["debt_fall"] = f"{decline['net_debt']:.1%}"
    values["ebitda_fall"] = f"{decline['ebitda']:.1%}"
    values["debt_needed"] = f"{float(start['net_debt']) * decline['ebitda'] / 1000:.2f}"
    values["debt_paid"] = f"{float(start['net_debt']) - float(end['net_debt']):.0f}"

    decisions = rows("decisions")
    w = r.events["whirlpool"]
    downgrade = w["credit_start"]
    expiry = r.shift(downgrade, 21)
    first = {}
    for f in FUNDS:
        first[f] = next(q for q in decisions if q["issuer"] == "whirlpool" and q["fund"] == f)
        assert first[f]["excluded"] == "1" and first[f]["warning"] == "1"
        assert first[f]["fiscal_end"] == accts[2 if f == "IFLN" else 1]["period_end"]
    assert first["ANGL"]["start"] == first["FALN"]["start"]
    t = first["ANGL"]["start"]
    held = r.FIRST["FALN"]
    assert downgrade < held < w["mention"] <= t
    for f in ("ANGL", "FALN"):
        assert any(x["issuer_id"] == "whirlpool" for x in r.positions[f, held])
        assert not any(x["issuer_id"] == "whirlpool" for x in r.opening(f, held))
    next_date = t
    while next_date < expiry:
        next_date = r.shift(next_date, 3, True)
    for i, iso in enumerate([downgrade, held, w["mention"], t, expiry]):
        values[f"w_date_{i}"] = iso
        values[f"w_label_{i}"] = label(iso)
    values["w_next"] = label(next_date)
    values["w_filing"] = label(accts[2]["usable_after"])

    path = [q for q in decisions if q["fund"] == "ANGL" and q["issuer"] == "hudson"]
    restored = next(i for i, q in enumerate(path) if q["excluded"] == "0")
    assert restored == 5
    for i, q in enumerate(path[: restored + 1]):
        assert q["warning"] == "1" and q["excluded"] == q["recent"]
        values[f"h_month_{i}"] = q["start"][:7]
        values[f"h_label_{i}"] = label(q["start"], False)
        values[f"h_age_{i}"] = str(r.months(q["downgrade_min"], q["start"]))
    clear = next(x for x in path if x["warning"] == "0")
    values["h_clear"] = label(clear["start"], False)
    h = rows("hudson_reentry")[0]
    assert path[restored]["start"] == h["review"]
    values["h_gap"] = f"{float(h['yield_gap_bp']):.0f}"
    values["h_return"] = f"{float(h['issuer_pct']):.2f}%"
    values["h_other"] = f"{float(h['basket_pct']):.2f}%"
    sensitivity = {q["fund"]: float(q["difference_bp"]) for q in rows("hudson_sensitivity")}
    values["hold_hudson"] = f"{sensitivity['ANGL']:.1f}"
    assert sensitivity["FALN"] == 0

    totals = {(x["fund"], x["rule"]): x for x in rows("Fallen_Angels_Returns")}
    attr = {
        x["fund"]: {k: float(v) for k, v in x.items() if k != "fund"}
        for x in rows("Fallen_Angels_Attribution")
    }

    def bp(x):
        return f"{x:+.1f}".replace("-", "−")

    for f in FUNDS:
        for rule in RULES:
            row = totals[f, rule]
            values[f"return_{rule}_{f}"] = f"{float(row['return_pct']):.2f}%"
            for mode, reference in (("yield", "Yield"), ("etf", "Etf")):
                n = float(row[f"vs_{mode}_bp"])
                if rule != reference:
                    values[f"{mode}_{rule}_{f}"] = bp(n)
                else:
                    assert n == 0
        a = attr[f]
        assert a["total_vs_etf_bp"] > 0 and a["vs_relative_yield_bp"] > 0
        for source in ("price_change_bp", "coupon_accrual_bp", "total_vs_etf_bp"):
            values[f"{source}_{f}"] = bp(a[source])
        values[f"unranked_{f}"] = f"{a['no_yield_ranking_vs_etf_bp']:.1f}"
        if f != "IFLN":
            assert a["advantage_over_wait_for_clear_bp"] > 0
            values[f"advantage_{f}"] = f"{a['advantage_over_wait_for_clear_bp']:.1f}"
    a = attr["ANGL"]
    values["wp_share"] = f"{(a['whirlpool_bp'] + a['perrigo_bp']) / a['vs_relative_yield_bp']:.0%}"
    values["hudson_share"] = f"{a['hudson_reentry_bp'] / a['advantage_over_wait_for_clear_bp']:.0%}"
    assert attr["FALN"]["whirlpool_bp"] == attr["FALN"]["vs_relative_yield_bp"]
    assert attr["FALN"]["hudson_reentry_bp"] == attr["FALN"]["advantage_over_wait_for_clear_bp"]
    assert attr["IFLN"]["advantage_over_wait_for_clear_bp"] == 0
    bonds = rows("bonds")
    values["observations"] = str(len(bonds))
    values["priced"] = str(sum(b["method"] != "unpriced" for b in bonds))
    return values


def render(template):
    values = figures()
    for name in EXPORTS:
        payload = (r.OUT / f"Fallen_Angels_{name}.csv").read_bytes()
        values[f"file_{name}"] = base64.b64encode(payload).decode("ascii")
    pattern = r"@@([a-zA-Z0-9_]+)@@"
    tags = set(re.findall(pattern, template))
    assert tags == set(values), tags.symmetric_difference(values)
    return re.sub(pattern, lambda hit: values[hit[1]], template)


if __name__ == "__main__":
    data = figures()
    r.write("figure_values", [{"field": k, "value": v} for k, v in data.items()])
    template = r.ROOT / "site" / "article.html.in"
    if template.is_file():
        (r.OUT / "index.html").write_bytes(
            render(template.read_text(encoding="utf-8")).encode("utf-8")
        )
