"""Reproduce the quarterly 21-month article and the six downloadable CSVs.

Fund weights are percentages. Multiplying a weight by a return in percent
gives a contribution in basis points. Compound before taking differences.
"""

import csv
from collections import defaultdict
from datetime import date
from math import fsum, prod

import replay as r
from replay import write as dump

D = date.fromisoformat
out = r.OUT


def gr(a):
    return prod(1 + x / 100 for x in a)


def compound(a):
    return 100 * (gr(a) - 1)


def linked_diffs(path, ref):
    """Switch one period at a time, using path before the switch and ref after."""
    return [
        100 * (p - v) * gr(path[:j]) * gr(ref[j + 1 :]) for j, (p, v) in enumerate(zip(path, ref))
    ]


def dot(a, b):
    return fsum(x * y for x, y in zip(a, b))


def close(a, b):
    assert abs(a - b) < 1.0e-7, (a, b)


def simulate(f):
    """Calculate every portfolio for one fund over its continuous quarterly window."""
    paths = {
        name: r.replay(f, 3, name, age_months=21)
        for name in ("AgeAndWarning", "Yield", "WaitForClear", "AgeOnly")
    }
    # Retain a row for every opening position and for each issuer decision.
    primary = r.replay(f, 3, "AgeAndWarning", trace=decisions, bonds=bonds, age_months=21)
    assert primary == paths["AgeAndWarning"]
    out = defaultdict(list)
    for j, meta in enumerate(paths["AgeAndWarning"]):
        t, u = meta["start"], meta["end"]
        assert r.months(t, u) == 3
        xs = r.opening(f, t)
        prices = r.marks(f, t, u)
        matched = [z["r"] is not None for z in prices]
        returns = [(z["r"] or 0) * 100 for z in prices]
        accrued = [100 * (z["coupon_per_100"] or 0) / z["price_start"] for z in prices]
        ids = sorted({x["issuer_id"] for x in xs})
        warn = {i for i in ids if r.signal(i, t)["warning"]}
        active = {i for i in ids if r.recent(i, t, 21)}
        blocked = warn & active
        restrict = set(paths["WaitForClear"][j]["excluded"].split())
        assert blocked == set(meta["excluded"].split())
        assert restrict >= blocked
        base = [x["base"] if ok else 0 for x, ok in zip(xs, matched)]
        raw = meta["etf_pct"]
        w = {"Etf": base}
        cuts = {
            "Yield": set(),
            "Recent21": blocked,
            "WaitForClear": restrict,
            "All": warn,
            "AgeOnly21": active,
            "OlderFlags21": {i for i in warn if t >= r.shift(r.events[i]["credit_end"], 21)},
            "NoYield": blocked,
        }
        for k, z in cuts.items():
            use = xs if k != "NoYield" else [dict(x, mult=1.0) for x in xs]
            w[k] = r.rebalance(use, z, matched)
        ret = {
            k: raw + dot([p - b for p, b in zip(weight, base)], returns) / 100
            for k, weight in w.items()
        }
        # Cross-check against the independent path calculator in replay.py.
        for name, key in [
            ("AgeAndWarning", "Recent21"),
            ("Yield", "Yield"),
            ("WaitForClear", "WaitForClear"),
            ("AgeOnly", "AgeOnly21"),
        ]:
            close(paths[name][j]["model_pct"], ret[key])
        # Hold Hudson at its ETF weight in both strategies and rerank the other issuers.
        reduced = r.opening(f, t, omit="hudson")
        keep = [j for j, x in enumerate(xs) if x["issuer_id"] != "hudson"]
        assert [r.key(x) for x in reduced] == [r.key(xs[j]) for j in keep]
        for name, cut in [("skip_hudson", blocked), ("skip_hudson_clear", restrict)]:
            weights = r.rebalance(reduced, cut, [matched[j] for j in keep])
            ret[name] = raw + fsum((q - base[j]) * returns[j] for j, q in zip(keep, weights)) / 100
        for k, c in ret.items():
            out[k].append(c)
        out["Coupon"].append(dot([q - b for q, b in zip(w["Recent21"], base)], accrued))
        out["Prices"].append(
            dot(
                [q - b for q, b in zip(w["Recent21"], base)],
                [a - b for a, b in zip(returns, accrued)],
            )
        )
        rev.append(
            dict(
                fund=f,
                start=t,
                end=u,
                original_etf_pct=raw,
                relative_yield_pct=ret["Yield"],
                rule_21mo_pct=ret["Recent21"],
                wait_for_clear_pct=ret["WaitForClear"],
                no_yield_ranking_pct=ret["NoYield"],
                rule_21mo_excluded=" ".join(sorted(blocked)),
                wait_for_clear_excluded=" ".join(sorted(restrict)),
                coupon_vs_etf_bp=out["Coupon"][-1],
                price_vs_etf_bp=out["Prices"][-1],
            )
        )
        # Divide the gain across excluded issuers using the replacement basket.
        for i in sorted(blocked):
            e = r.events[i]
            days = (D(t) - D(e["credit_start"])).days
            js = [k for k, x in enumerate(xs) if x["issuer_id"] == i]
            diff = [p - q for p, q in zip(w["Recent21"], w["Yield"])]
            holder = [k for k, a in enumerate(diff) if a > 1e-10]
            basket = sum(diff[k] * returns[k] for k in holder) / sum(diff[k] for k in holder)
            cut = sum(w["Yield"][k] for k in js)
            issuer = sum(w["Yield"][k] * returns[k] for k in js) / cut
            exc.append(
                dict(
                    fund=f,
                    issuer=names[i],
                    review=t,
                    downgrade=e["credit_start"],
                    days_since_downgrade=days,
                    at_least_35_weeks=int(days >= 245),
                    fiscal_period_end=r.signal(i, t)["fiscal_end"],
                    removed_weight_pct=cut,
                    linked_gain_vs_yield_bp=cut * (basket - issuer),
                    issuer_return_pct=issuer,
                    replacement_return_pct=basket,
                )
            )
        if f == "ANGL" and t == "2025-04-30":
            m = [a - b for a, b in zip(w["Recent21"], w["WaitForClear"])]
            assert restrict == {"hudson"} and not blocked
            for positive, label in ((True, "own"), (False, "other")):
                js = [n for n, d in enumerate(m) if (d > 1e-9 if positive else d < -1e-9)]
                if positive:
                    assert {xs[n]["issuer_id"] for n in js} == {"hudson"}
                hud[label] = sum(m[n] * returns[n] for n in js) / sum(m[n] for n in js)
            hud["gap"] = next(x["issuer_gap_bp"] for x in xs if x["issuer_id"] == "hudson")
    aet = out["Etf"]
    ay = out["Yield"]
    ab = out["Recent21"]
    aw = out["WaitForClear"]
    contrib = defaultdict(float)
    dates = [x["start"] for x in paths["Yield"]]
    for row in exc:
        if row["fund"] != f:
            continue
        j = dates.index(row["review"])
        row["linked_gain_vs_yield_bp"] *= gr(ab[:j]) * gr(ay[j + 1 :])
        contrib[row["issuer"]] += row["linked_gain_vs_yield_bp"]
    for t, amt in zip(dates, linked_diffs(ab, ay)):
        close(
            sum(
                row["linked_gain_vs_yield_bp"]
                for row in exc
                if row["fund"] == f and row["review"] == t
            ),
            amt,
        )
    vs_y = 100 * (compound(ab) - compound(ay))
    close(sum(contrib.values()), vs_y)
    vs_etf = 100 * (compound(ab) - compound(aet))
    atr = {
        k: sum(v * gr(ab[:j]) * gr(aet[j + 1 :]) for j, v in enumerate(out[k]))
        for k in ["Coupon", "Prices"]
    }
    close(atr["Coupon"] + atr["Prices"], vs_etf)
    wait = 100 * (compound(ab) - compound(aw))
    extra = linked_diffs(ab, aw)
    ctr = defaultdict(float)
    for j, bp in enumerate(extra):
        changed = set(paths["WaitForClear"][j]["excluded"].split()) - set(
            paths["AgeAndWarning"][j]["excluded"].split()
        )
        if changed:
            assert len(changed) == 1
            ctr[changed.pop()] += bp
    close(sum(ctr.values()), wait)
    skipped = 100 * (compound(out["skip_hudson"]) - compound(out["skip_hudson_clear"]))
    sensitivity.append(
        dict(
            fund=f,
            age_and_warning_pct=compound(out["skip_hudson"]),
            wait_for_clear_pct=compound(out["skip_hudson_clear"]),
            difference_bp=skipped,
        )
    )
    nr = 100 * (compound(out["NoYield"]) - compound(aet))

    for k, lab in labels.items():
        z = compound(out[k])
        sums.append(
            dict(
                fund=f,
                start=r.FIRST[f],
                end=r.LAST[f],
                periods=len(aet),
                rule=k,
                description=lab,
                return_pct=z,
                vs_yield_bp=100 * (z - compound(ay)),
                vs_etf_bp=100 * (z - compound(aet)),
            )
        )
    attribution.append(
        dict(
            fund=f,
            price_change_bp=atr["Prices"],
            coupon_accrual_bp=atr["Coupon"],
            total_vs_etf_bp=vs_etf,
            no_yield_ranking_vs_etf_bp=nr,
            vs_relative_yield_bp=vs_y,
            whirlpool_bp=contrib.get("Whirlpool", 0.0),
            perrigo_bp=contrib.get("Perrigo", 0.0),
            advantage_over_wait_for_clear_bp=wait,
            hudson_reentry_bp=ctr.get("hudson", 0.0),
            perrigo_reentry_bp=ctr.get("perrigo", 0.0),
        )
    )
    print(
        f"{f}: {compound(ab):.4f}% cumulative | {vs_etf:+.1f} bp vs ETF | {vs_y:+.1f} bp vs relative yield"
    )


labels = {
    "Etf": "Original ETF",
    "Yield": "Relative yield",
    "All": "Warning at any age",
    "Recent21": "21-month rule",
    "WaitForClear": "Rule 2 only for reinstatement",
    "AgeOnly21": "Age alone (21 mo.)",
    "OlderFlags21": "Warning at 21+ months",
}
names = {
    "whirlpool": "Whirlpool",
    "ses": "SES",
    "hudson": "Hudson Pacific",
    "perrigo": "Perrigo",
    "vornado": "Vornado",
}
sums = []
exc = []
attribution = []
rev = []
hud = {}
decisions = []
bonds = []
sensitivity = []
for f in r.FIRST:
    simulate(f)
dump("decisions", decisions)
dump("bonds", bonds)
dump("hudson_sensitivity", sensitivity)
dump(
    "hudson_reentry",
    [
        dict(
            review="2025-04-30",
            fund="ANGL",
            yield_gap_bp=hud["gap"],
            issuer_pct=hud["own"],
            basket_pct=hud["other"],
        )
    ],
)

lookup = {(q["fund"], q["rule"]): q for q in sums}
windows = []
for k in ["Recent21", "AgeOnly21"]:
    w = dict(months=21, credit_required=int(k == "Recent21"))
    for f in r.FIRST:
        for name in ["return_pct", "vs_yield_bp", "vs_etf_bp"]:
            w[f + "_" + name] = lookup[f, k][name]
    windows.append(w)
with (out / "Fallen_Angels_Age_Windows.csv").open(encoding="utf8", newline="") as data:
    for x in csv.DictReader(data):
        if x["age_months"] == "21":
            key = {
                "AgeAndWarning": "Recent21",
                "WaitForClear": "WaitForClear",
                "AgeOnly": "AgeOnly21",
            }[x["rule"]]
            close(lookup[x["fund"], key]["return_pct"], float(x["quarterly_pct"]))
dump("Fallen_Angels_Returns", sums)
dump("Fallen_Angels_Exclusions", exc)
dump("Fallen_Angels_Windows", windows)
dump("Fallen_Angels_Attribution", attribution)
dump("Fallen_Angels_Reviews", rev)
dump(
    "Fallen_Angels_Schedules",
    [
        {k: x[k] for k in ("fund", "as_of", "source", "nav_usd", "url")}
        for x in r.read("schedules")
        if x["as_of"] >= r.FIRST[x["fund"]]
    ],
)
