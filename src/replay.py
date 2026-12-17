"""Bond matching, credit warnings, relative-yield weights and whole-fund returns.
All returns are in percent, positions in percent of fund NAV, and yield gaps in bp.
"""

import calendar
import csv
import math
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build"
OUT.mkdir(exist_ok=True)
D = date.fromisoformat


def read(stem):
    folder = ROOT / "inputs" if stem in {"reference_18m", "original_windows"} else OUT / "inputs"
    with (folder / (stem + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(stem, rows):
    with (OUT / (stem + ".csv")).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: round(x, 10) if isinstance(x, float) else x for k, x in r.items()})


def group(rows, *names):
    z = defaultdict(list)
    for row in rows:
        z[tuple(row[n] for n in names)].append(row)
    return z


def shift(t, n, eom=False):
    t = D(t)
    y, m = divmod(12 * t.year + t.month - 1 + n, 12)
    last = calendar.monthrange(y, m + 1)[1]
    return date(y, m + 1, last if eom else min(t.day, last)).isoformat()


def months(t, u):
    return (D(u).year - D(t).year) * 12 + D(u).month - D(t).month


def growth(rs):
    return 100 * (math.prod(1 + r / 100 for r in rs) - 1)


def price(x):
    return 100 * float(x["value_usd"]) / float(x["par"])


def key(x):
    i = x["issuer_id"]
    label = ("HDD" if "hdd" in x["borrower"].lower() else "Data Storage") if i == "seagate" else ""
    return i, x["maturity"], label


def same(x, y):
    if not y or key(x) != key(y) or x["currency"] != y["currency"]:
        return False
    if x["isin"] and y["isin"] and x["isin"] != y["isin"]:
        return False
    return stepped(x) or abs(float(x["cpn_pct"]) - float(y["cpn_pct"])) <= 0.011


def stepped(x):
    return x.get("issuer_id") == "perrigo" and x["maturity"] == "2030-06-15"


def rate(x, t):
    if stepped(x):
        return next(float(q["coupon_pct"]) for q in reversed(steps) if q["accrual_start"] <= t)
    return float(x["cpn_pct"])


def interest(x, t, u):
    current = rate(x, t)
    prev = paid = 0
    if stepped(x):
        for q in steps:
            change = q["accrual_start"]
            if t < change < u:
                point = months(t, change) - 0.5
                paid += current * (point - prev) / 12
                current = float(q["coupon_pct"])
                prev = point
    return paid + current * (months(t, u) - prev) / 12


events = {r["issuer_id"]: r for r in read("events")}
accounts = group(read("accounts"), "issuer_id")
steps = read("coupon_history")
schedules = {(r["fund"], r["as_of"]): r for r in read("schedules")}
peers = group(read("peers"), "source")
positions = group(read("positions"), "fund", "as_of")
bench = {(r["fund"], r["start"]): r for r in read("benchmark")}
fallback = {(r["fund"], r["end"], r["issuer_id"], r["maturity"]): r for r in read("exit_marks")}
for (f, t), rs in positions.items():
    s = schedules[f, t]
    assert len(rs) == int(s["linked_rows"]) and len(set(map(key, rs))) == len(rs)
    assert all(x["currency"] == "USD" and x["source"] == s["source"] for x in rs)
    pool = peers[s["source"],]
    assert len(pool) == int(s["peer_rows"])
    if s["bond_total_usd"]:
        assert abs(sum(float(q["value_usd"]) for q in pool) - float(s["bond_total_usd"])) < 0.005
    assert all(x["issuer_id"] in events for x in rs)


def reference(f, t, u):
    nums = []
    while t < u:
        x = bench[f, t]
        nums.append(float(x["return_pct"]))
        assert t < x["end"] <= u
        t = x["end"]
    assert t == u
    return growth(nums)


@lru_cache(maxsize=None)
def signal(i, t, delay=0):
    rows = sorted(
        [q for q in accounts[i,] if D(q["usable_after"]) + timedelta(days=delay) < D(t)],
        key=lambda q: q["period_end"],
    )
    info = dict(
        fiscal_end="",
        usable_after="",
        prior_end="",
        coverage_change=None,
        leverage_change=None,
        warning=None,
    )
    if len(rows) < 2 or (D(t) - D(rows[-1]["period_end"])).days > 550:
        return info
    a, z = rows[-2:]
    if not 330 <= (D(z["period_end"]) - D(a["period_end"])).days <= 400:
        return info
    assert a["currency"] == z["currency"]
    e, p = float(z["ebitda"]), float(a["ebitda"])
    cov = e / float(z["interest"]) - p / float(a["interest"])
    lev = float(z["net_debt"]) / e - float(a["net_debt"]) / p if min(e, p) > 0 else None
    bad = e <= 0 or (cov < 0 and lev is not None and lev > 0)
    return dict(
        fiscal_end=z["period_end"],
        usable_after=z["usable_after"],
        prior_end=a["period_end"],
        coverage_change=cov,
        leverage_change=lev,
        warning=int(bad),
    )


def recent(i, t, age_months=21):
    e = events[i]
    return e["credit_end"] <= t < shift(e["credit_start"], age_months)


@lru_cache(maxsize=None)
def bond_stats(t, maturity, coupon, clean):
    # Proxy bullet YTM with semiannual payments and accrued interest, as in the original study.
    years = (D(maturity) - D(t)).days / 365.25
    if years <= 0 or clean <= 0 or coupon < 0:
        return None
    n = math.ceil(2 * years)
    stub = 2 * years - n + 1
    dirty = clean + coupon * (1 - stub) / 2

    def pv(y):
        g = 1 + y / 2
        annuity = (1 - g ** (-n)) / (g - 1) if abs(g - 1) > 1.0e-11 else n
        return (100 * g ** (-n) + coupon * annuity / 2) * g ** (1 - stub)

    lo, hi = -0.5, 5.0
    if not pv(lo) >= dirty >= pv(hi):
        return None
    for _ in range(54):
        mid = (lo + hi) / 2
        if pv(mid) > dirty:
            lo = mid
        else:
            hi = mid
    y = (lo + hi) / 2
    return y * 100, (pv(y - 1e-5) - pv(y + 1e-5)) / (2e-5 * dirty)


def terms(x, t):
    return bond_stats(t, x["maturity"], rate(x, t), price(x))


@lru_cache(maxsize=None)
def opening(f, t, omit=None):
    s = schedules[f, t]
    pool = []
    for p in peers[s["source"],]:
        if p["type"] == "Fixed" and terms(p, t):
            y, d = terms(p, t)
            pool.append((p["maturity"], float(p["cpn_pct"]), y, d, int(p["seq"])))
    chosen = [
        x
        for x in positions[f, t]
        if x["issuer_id"] != omit and events[x["issuer_id"]]["eligible"] <= t
    ]
    gaps = {}
    details = {}
    for (i,), xs in group(chosen, "issuer_id").items():
        own = [(z["maturity"], float(z["cpn_pct"])) for z in xs]
        valid = []
        for x in xs:
            y, d = terms(x, t)
            nearest = sorted(
                (abs(d - d2), seq, y2)
                for mat, c, y2, d2, seq in pool
                if abs(d - d2) <= 1 and not any(m == mat and abs(c - r) <= 0.011 for m, r in own)
            )[:5]
            gap = 100 * (y - median(v for _, _, v in nearest)) if len(nearest) >= 3 else None
            if gap is not None:
                valid.append(gap)
            details[key(x)] = dict(
                ytm_pct=y,
                modified_duration=d,
                bond_gap_bp=gap,
                peer_rows=" ".join(str(n) for _, n, _ in nearest),
            )
        gaps[i] = mean(valid) if valid else None
    ordered = sorted(g for g in gaps.values() if g is not None)

    def score(g):
        if g is None or len(ordered) < 2:
            return 1.0
        rank = ordered.index(g) + (ordered.count(g) - 1) / 2
        return (1 + rank / (len(ordered) - 1)) / 1.5

    xs = []
    for x in chosen:
        i = x["issuer_id"]
        xs.append(
            dict(
                x,
                **details[key(x)],
                issuer_gap_bp=gaps[i],
                mult=score(gaps[i]),
                base=100 * float(x["value_usd"]) / float(s["nav_usd"]),
            )
        )
    return xs


@lru_cache(maxsize=None)
def marks(f, t, u, own_only=False):
    xs = opening(f, t)
    close = {key(r): r for r in positions[f, u]}
    results = []
    for x in xs:
        i = x["issuer_id"]
        y = close.get(key(x))
        z = fallback.get((f, u, i, x["maturity"]))
        end = inc = ret = None
        how = "unpriced"
        if same(x, y):
            end = price(y)
            inc = interest(x, t, u)
            how = "fund"
        elif z and not own_only and t < z["mark_date"] <= u:
            assert abs(float(z["cpn_pct"]) - float(x["cpn_pct"])) <= 0.011
            how = z["kind"]
            end = price(z)
            if how == "redemption":
                assert end == 100 and z["confirmation"]
                inc = float(z["cpn_pct"]) * (D(z["mark_date"]) - D(t)).days / 365
            else:
                assert z["mark_date"] == u
                if i == "seagate":
                    assert "Data Storage" in x["borrower"]
                inc = interest(x, t, u)
        if end is not None:
            ret = (end + inc - price(x)) / price(x)
        results.append(
            dict(price_start=price(x), price_end=end, coupon_per_100=inc, method=how, r=ret)
        )
    return results


def rebalance(xs, excluded, mask):
    # Capital in the policy-linked subset is preserved. The remaining ETF return is unchanged.
    base = [x["base"] if ok else 0.0 for x, ok in zip(xs, mask)]
    raw = [w * x["mult"] if x["issuer_id"] not in excluded else 0.0 for w, x in zip(base, xs)]
    if not any(raw):
        return base
    factor = math.fsum(base) / math.fsum(raw)
    out = [w * factor for w in raw]
    assert abs(sum(out) - sum(base)) < 1.0e-9
    return out


# Warm up stateful exclusions on all observable prior semiannual dates.
BASE_START = {"ANGL": "2023-07-31", "FALN": "2023-07-31", "IFLN": "2026-02-28"}
FIRST = {"ANGL": "2023-07-31", "FALN": "2025-07-31", "IFLN": "2026-02-28"}
LAST = {"ANGL": "2026-07-31", "FALN": "2026-07-31", "IFLN": "2026-08-31"}
RULES = ("Yield", "AgeAndWarning", "WaitForClear", "AgeOnly")


def selection(f, t, rule, state, delay, age_months):
    ids = {x["issuer_id"] for x in opening(f, t)}
    if rule == "Yield":
        return set()
    if rule == "AgeOnly":
        return {i for i in ids if recent(i, t, age_months)}
    bad = {i for i in ids if recent(i, t, age_months) and signal(i, t, delay)["warning"]}
    if rule == "AgeAndWarning":
        return bad
    assert rule == "WaitForClear"
    state.update(bad)
    state.difference_update({i for i in ids if signal(i, t, delay)["warning"] == 0})
    return state & ids


def both_halves(f, a):
    # Ex post sensitivity. Retain only same-fund bonds common to all three dates,
    # eligible at the first date. Never use this mask to form a target.
    m, b = shift(a, 3, True), shift(a, 6, True)
    keep = []
    for t, u in ((a, m), (m, b), (a, b)):
        keep.append(
            {key(x) for x, z in zip(opening(f, t), marks(f, t, u, True)) if z["r"] is not None}
        )
    return set.intersection(*keep)


def replay(f, frequency, rule, mode="primary", trace=None, bonds=None, age_months=21):
    """A frozen list uses the same quarterly bond book, prices and yield ranks.
    Only exclusion decisions are held over from the last semiannual date.
    """
    assert frequency in (3, 6)
    delay = 30 if mode == "delay30" else 0
    out = []
    state = set()
    t = BASE_START[f]
    while t < FIRST[f]:
        selection(f, t, rule, state, delay, age_months)
        t = shift(t, 6, True)
    frozen = set()
    while t < LAST[f]:
        u = shift(t, frequency, True)
        mid = months(FIRST[f], t) % 6 == 3
        anchor = shift(t, -3, True) if mid else t
        xs = opening(f, t)
        if not (mode == "frozen" and mid):
            frozen = selection(f, t, rule, state, delay, age_months)
        excluded = frozen & {x["issuer_id"] for x in xs}
        target = rebalance(xs, excluded, [True] * len(xs))
        active = 0.5 * math.fsum(abs(x["base"] - q) for x, q in zip(xs, target))
        marks1 = marks(f, t, u, mode in ("own", "common"))
        keep = both_halves(f, anchor) if mode == "common" else None
        mask = [z["r"] is not None and (keep is None or key(x) in keep) for x, z in zip(xs, marks1)]
        eff = rebalance(xs, excluded, mask)
        budget = math.fsum(x["base"] for x in xs)
        priced = math.fsum(q for q in eff)
        assert abs(priced - sum(x["base"] for x, ok in zip(xs, mask) if ok)) < 1.0e-9
        base = reference(f, t, u)
        excess = math.fsum(
            (q - x["base"]) * z["r"] for x, z, q, ok in zip(xs, marks1, eff, mask) if ok
        )
        meta = dict(
            fund=f, review_months=frequency, rule=rule, age_months=age_months, start=t, end=u
        )
        out.append(
            dict(
                **meta,
                excluded=" ".join(sorted(excluded)),
                etf_pct=base,
                model_pct=base + excess,
                vs_etf_bp=100 * excess,
                active_pct=active,
                eligible_fund_pct=budget,
                priced_fund_pct=priced,
                coverage_pct=100 * priced / budget,
                eligible_bonds=len(xs),
                priced_bonds=sum(mask),
            )
        )
        if trace is not None:
            for i in sorted({x["issuer_id"] for x in xs}):
                js = [j for j, x in enumerate(xs) if x["issuer_id"] == i]
                e = events[i]
                x = xs[js[0]]
                trace.append(
                    dict(
                        **meta,
                        issuer=i,
                        eligible=e["eligible"],
                        downgrade_min=e["credit_start"],
                        downgrade_max=e["credit_end"],
                        expiry=shift(e["credit_start"], age_months),
                        **signal(i, t, delay),
                        recent=int(recent(i, t, age_months)),
                        excluded=int(i in excluded),
                        issuer_gap_bp=x["issuer_gap_bp"],
                        multiplier=x["mult"],
                        base_pct=sum(xs[j]["base"] for j in js),
                        target_pct=sum(target[j] for j in js),
                        priced_base_pct=sum(xs[j]["base"] for j in js if mask[j]),
                        priced_target_pct=sum(eff[j] for j in js),
                        contribution_vs_etf_bp=100
                        * sum((eff[j] - xs[j]["base"]) * marks1[j]["r"] for j in js if mask[j]),
                    )
                )
        if bonds is not None and rule == "AgeAndWarning":
            for x, z, q, w in zip(xs, marks1, target, eff):
                bonds.append(
                    dict(
                        **meta,
                        source=x["source"],
                        issuer=x["issuer_id"],
                        borrower=x["borrower"],
                        isin=x["isin"],
                        maturity=x["maturity"],
                        coupon_pct=x["cpn_pct"],
                        ytm_pct=x["ytm_pct"],
                        modified_duration=x["modified_duration"],
                        peer_rows=x["peer_rows"],
                        gap_bp=x["bond_gap_bp"],
                        opening_pct=x["base"],
                        target_pct=q,
                        priced_target_pct=w,
                        price_start=z["price_start"],
                        price_end=z["price_end"],
                        income_per_100=z["coupon_per_100"],
                        method=z["method"],
                        return_pct=100 * z["r"] if z["r"] is not None else None,
                    )
                )
        t = u
    assert t == LAST[f]
    return out


def total(rs, cost=0):
    return growth(z["model_pct"] - 2 * z["active_pct"] * cost / 10000 for z in rs)


def difference(a, b, cost=0):
    return 100 * (total(b, cost) - total(a, cost))


def subset(path, t, u):
    s = [r for r in path if r["start"] >= t and r["end"] <= u]
    assert s and s[0]["start"] == t and s[-1]["end"] == u
    return s


def original_checks():
    # Full original samples, including the earlier FALN dates used to initialize state.
    expected = {
        "ANGL": (24.6652846928, 24.8170050905, 26.3136714778, 25.8671636909),
        "FALN": (27.4077235017, 27.6282653853, 28.5925617569, 28.1755021834),
        "IFLN": (0.935139708, 0.9034260759, 1.6974875969, 1.6974875969),
    }
    checks = []
    for f, values in expected.items():
        first = FIRST[f]
        FIRST[f] = BASE_START[f]
        k = 3 if f == "IFLN" else 6
        vals = [reference(f, FIRST[f], LAST[f])] + [
            total(replay(f, k, rule, age_months=18)) for rule in RULES[:3]
        ]
        for name, est, published in zip(("ETF",) + RULES[:3], vals, values):
            checks.append(
                dict(
                    fund=f,
                    rule=name,
                    months=k,
                    start=FIRST[f],
                    end=LAST[f],
                    reference_pct=published,
                    replay_pct=est,
                    difference_bp=100 * (est - published),
                )
            )
            assert abs(est - published) < 1.0e-7, (f, name, est, published)
        FIRST[f] = first
    write("validation", checks)
