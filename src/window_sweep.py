"""Offline comparison of 12 through 24 months since downgrade. Python 3.9+."""

from math import prod

from replay import (
    BASE_START,
    FIRST,
    LAST,
    difference,
    original_checks,
    read,
    reference,
    replay,
    total,
    write,
)

ages = range(12, 25)
rules = ("AgeAndWarning", "AgeOnly", "WaitForClear")
previous_names = {
    "AgeAndWarning": "Recent18",
    "AgeOnly": "AgeOnly18",
    "WaitForClear": "WaitForClear",
}


def check_original():
    """Match historical windows at the actual original frequency of each fund."""
    original_checks()
    checks = []
    for fund in FIRST:
        start = FIRST[fund]
        try:
            FIRST[fund] = BASE_START[fund]
            k = 3 if fund == "IFLN" else 6
            for reference_row in read("original_windows"):
                age = int(reference_row["months"])
                rule = "AgeAndWarning" if int(reference_row["credit_required"]) else "AgeOnly"
                val = total(replay(fund, k, rule, age_months=age))
                ref = float(reference_row[fund + "_return_pct"])
                assert abs(val - ref) < 1.0e-7, (fund, rule, age, val, ref)
                checks.append(
                    dict(
                        fund=fund,
                        rule=rule,
                        review_months=k,
                        age_months=age,
                        start=FIRST[fund],
                        end=LAST[fund],
                        original_pct=ref,
                        replay_pct=val,
                    )
                )
        finally:
            FIRST[fund] = start
    assert len(checks) == 78
    write("original_checks", checks)


def changes(reference, test):
    """Chronological substitution. The compounded decomposition is exact and order-dependent."""
    out = []
    for j, (x, y) in enumerate(zip(reference, test)):
        assert x["start"] == y["start"] and x["end"] == y["end"]
        if x["excluded"] == y["excluded"]:
            assert abs(x["model_pct"] - y["model_pct"]) < 1.0e-10
            continue

        def factor(z):
            return 1 + z["model_pct"] / 100

        bp = 100 * (y["model_pct"] - x["model_pct"])
        linked = bp * prod(map(factor, test[:j])) * prod(map(factor, reference[j + 1 :]))
        out.append(
            dict(
                fund=y["fund"],
                rule=y["rule"],
                review_months=y["review_months"],
                age_months=y["age_months"],
                start=y["start"],
                end=y["end"],
                excluded_at_18m=x["excluded"],
                excluded_at_test_age=y["excluded"],
                period_delta_bp=bp,
                linked_delta_bp=linked,
            )
        )
    assert abs(sum(x["linked_delta_bp"] for x in out) - difference(reference, test)) < 1.0e-7
    return out


def run():
    check_original()
    rows, decisions, intervals, robustness = [], [], [], []
    controls = {
        (r["fund"], r["rule"]): r for r in read("reference_18m") if r["start"] == FIRST[r["fund"]]
    }
    for rule in rules:
        for f, start in FIRST.items():
            ref6, ref3 = [replay(f, k, rule, age_months=18) for k in (6, 3)]
            baseline = replay(f, 6, "AgeAndWarning", age_months=18)
            for w in ages:
                six, q = [replay(f, k, rule, age_months=w) for k in (6, 3)]
                for ref, t in ((ref6, six), (ref3, q)):
                    intervals.extend(t)
                    decisions.extend(changes(ref, t))
                row = dict(
                    fund=f,
                    rule=rule,
                    age_months=w,
                    start=start,
                    end=LAST[f],
                    etf_pct=reference(f, start, LAST[f]),
                    semiannual_pct=total(six),
                    quarterly_pct=total(q),
                    quarterly_minus_semiannual_bp=difference(six, q),
                    semiannual_net25_pct=total(six, 25),
                    quarterly_net25_pct=total(q, 25),
                    net25_quarterly_minus_semiannual_bp=difference(six, q, 25),
                    semiannual_vs_same_rule_18m_bp=difference(ref6, six),
                    quarterly_vs_same_rule_18m_bp=difference(ref3, q),
                    quarterly_vs_semiannual_warning_18m_bp=difference(baseline, q),
                    net25_quarterly_vs_semiannual_warning_18m_bp=difference(baseline, q, 25),
                    net50_quarterly_vs_semiannual_warning_18m_bp=difference(baseline, q, 50),
                    changed_quarterly_reviews_vs_18m=sum(
                        x["excluded"] != y["excluded"] for x, y in zip(q, ref3)
                    ),
                )
                if w == 18:
                    ctl = controls[f, previous_names[rule]]
                    for key in [
                        "semiannual_pct",
                        "quarterly_pct",
                        "semiannual_net25_pct",
                        "quarterly_net25_pct",
                    ]:
                        assert abs(float(ctl[key]) - row[key]) < 1.0e-7, (f, rule, key)
                rows.append(row)
                for mode in ("own", "common", "delay30"):
                    a, b = [replay(f, k, rule, mode, age_months=w) for k in (6, 3)]
                    orig = replay(f, 6, "AgeAndWarning", mode, age_months=18)
                    robustness.append(
                        dict(
                            fund=f,
                            rule=rule,
                            age_months=w,
                            mode=mode,
                            start=start,
                            end=LAST[f],
                            semiannual_pct=total(a),
                            quarterly_pct=total(b),
                            quarterly_minus_semiannual_bp=difference(a, b),
                            quarterly_vs_semiannual_warning_18m_bp=difference(orig, b),
                            net25_quarterly_vs_semiannual_warning_18m_bp=difference(orig, b, 25),
                        )
                    )
    assert len(rows) == 117 and len(intervals) == 1053
    write("Fallen_Angels_Age_Windows", rows)
    write("decisions_vs_18m", decisions)
    write("review_intervals", intervals)
    write("sensitivity", robustness)
    print(
        "Passed 78 original age-window checks, 12 original controls and 36 matched 18-month checks."
    )
    print(
        f"{len(rows)} comparisons covering {len(intervals)} review intervals across the simulations."
    )


if __name__ == "__main__":
    run()
