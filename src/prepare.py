"""Rebuild the nine model inputs from dated tables and filing extracts."""

import csv
from collections import defaultdict
from datetime import date

from parse_reports import SOURCE, added, totals, urls

D = date.fromisoformat
od = SOURCE.parent / "build" / "inputs"
od.mkdir(parents=True, exist_ok=True)


def read(stem):
    with (SOURCE / (stem + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def two_years_back(day):
    try:
        return day.replace(year=day.year - 2)
    except ValueError:
        return day.replace(year=day.year - 2, day=28)


def signal(m):
    """Require the entire rating range to support the timing rule."""
    lo, hi, named = map(D, (m["credit_start"], m["credit_end"], m["mention"]))
    assert lo <= hi
    if named > hi:
        return "after", named.isoformat()
    if two_years_back(hi) <= named <= lo:
        return "prior", hi.isoformat()
    return ("too early" if named < two_years_back(lo) else "uncertain"), ""


def screen():
    events, first = [], {}
    for m in read("public_mentions"):
        route, day = signal(m)
        r = dict(
            issuer_id=m["issuer_id"],
            issuer=m["issuer"],
            record_id=m["record_id"],
            mention=m["mention"],
            credit_start=m["credit_start"],
            credit_end=m["credit_end"],
            route=route,
            eligible=day,
        )
        events.append(r)
        key = m["issuer_id"]
        if day and (key not in first or day < first[key]["eligible"]):
            first[key] = r
    for r in events:
        r["first_qualifying"] = int(first.get(r["issuer_id"]) is r)
    return events, first


def issue_key(row):
    # Seagate has two distinct 5.75% issues with the same maturity.
    borrower = row["borrower"].lower()
    series = (
        ("HDD" if "hdd" in borrower else "Data Storage") if row["issuer_id"] == "seagate" else ""
    )
    return row["issuer_id"], row["maturity"], series


def group(rows, *keys):
    d = defaultdict(list)
    for r in rows:
        d[tuple(r[k] for k in keys)].append(r)
    return d


old = read("bonds")
rows = read("additions")
peers = {
    (x["source"], x["maturity"], x["cpn_pct"], x["par"], x["value_usd"]) for x in read("us_peers")
}
assert len(rows) == 13
keys = {(r["source"], issue_key(r)) for r in old}
for r in rows:
    k = r["source"], issue_key(r)
    assert k not in keys
    keys.add(k)
    assert tuple(r[x] for x in ("source", "maturity", "cpn_pct", "par", "value_usd")) in peers
    if r["issuer_id"] in {"macys", "ses", "whirlpool"}:
        old.append({field: r[field] for field in old[0]})
old.sort(key=lambda x: (x["fund"], x["as_of"], x["issuer_id"], x["maturity"], x["borrower"]))
steps = read("perrigo_2030")
nav = {r["source"]: float(r["net_assets_usd"]) for r in read("nav")}
debt = read("ifln_debt")
peers = group(read("us_peers") + debt, "source")
raw = old
schedules = {x["source"]: x["date"] for x in read("schedules")}
existing = {(x["source"], x["isin"]): x for x in raw if x["fund"] == "IFLN"}
for r in debt:
    key = r["source"], r["isin"]
    if key in existing:
        x = existing[key]
        assert all(abs(float(x[k]) - float(r[k])) < 1e-6 for k in ("par", "value_usd", "cpn_pct"))
        assert x["maturity"] == r["maturity"]
    if r["isin"] == "US78413KAB89":
        raw.append(
            dict(
                fund="IFLN",
                issuer_id="ses",
                borrower=r["issuer"],
                currency="USD",
                as_of=schedules[r["source"]],
                **r,
            )
        )
assert set(existing) <= {(r["source"], r["isin"]) for r in debt}
approved = screen()[1]
books = group(raw, "fund", "as_of")


def dump(stem, rows, cols=None):
    rows = list(rows)
    with open(od / (stem + ".csv"), "w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, cols or list(rows[0]), extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


orig = {}
pool = []
hold = []
coverage = []
reg = {r["ref"]: r["url"] for r in read("sources")}
for (f, t), rs in sorted(books.items()):
    if f not in ("ANGL", "FALN", "IFLN") or t < "2023-07-31":
        continue
    s = rs[0]["source"]
    m = {issue_key(r) for r in rs}
    assert len(m) == len(rs)
    orig[f, t] = rs
    hold.extend(rs)
    cohort = peers[s,]
    assert cohort
    pool.extend(
        dict(
            source=s,
            seq=n + 1,
            maturity=x["maturity"],
            cpn_pct=x["cpn_pct"],
            par=x["par"],
            value_usd=x["value_usd"],
            type=x.get("type", "Fixed"),
        )
        for n, x in enumerate(cohort)
    )
    coverage.append(
        dict(
            fund=f,
            as_of=t,
            source=s,
            nav_usd=nav[s],
            origin="original",
            peer_rows=len(cohort),
            linked_rows=len(rs),
            bond_total_usd="",
            reconciliation="",
            url=reg[s],
        )
    )
for k, rs in added.items():
    f, t, s = rs[0]["fund"], rs[0]["as_of"], k.upper()
    assert all(x["currency"] == "USD" and x["value_usd"] > 0 and x["par"] > 0 for x in rs)
    near = [
        x
        for (ff, d), others in orig.items()
        if f == ff and abs(((D(t).year - D(d).year) * 12 + D(t).month - D(d).month)) == 3
        for x in others
    ]
    for x in rs:
        similar = [
            z
            for z in near
            if z["maturity"] == x["maturity"]
            and abs(float(x["cpn_pct"]) - float(z["cpn_pct"])) <= 0.011
        ]
        if not x["issuer_id"] and similar:
            raise ValueError((k, x["borrower"], x["maturity"], similar[0]["borrower"]))

    matched = [x for x in rs if x["issuer_id"]]
    assert len({issue_key(x) for x in matched}) == len(matched)
    hold.extend(matched)
    pool.extend(
        dict(
            source=s,
            seq=n + 1,
            maturity=x["maturity"],
            cpn_pct=x["cpn_pct"],
            par=x["par"],
            value_usd=x["value_usd"],
            type=x["type"],
        )
        for n, x in enumerate(rs)
    )
    bond = round(sum(x["value_usd"] for x in rs), 2)
    if k != "f2604":
        assert bond == totals[k][0]
    assert all(r["type"] == "Fixed" for r in matched)
    coverage.append(
        dict(
            fund=f,
            as_of=t,
            source=s,
            nav_usd=totals[k][1],
            origin="additional",
            peer_rows=len(rs),
            linked_rows=len(matched),
            bond_total_usd=bond,
            reconciliation="Each line vs percentage of NAV. Two cash funds removed."
            if k == "f2604"
            else "Matches reported debt total in USD.",
            url=urls[k],
        )
    )
dump("schedules", sorted(coverage, key=lambda x: (x["fund"], x["as_of"])))
dump(
    "positions",
    sorted(hold, key=lambda r: (r["fund"], r["as_of"], issue_key(r))),
    "fund as_of source issuer_id borrower isin maturity cpn_pct par value_usd currency".split(),
)
dump("peers", sorted(pool, key=lambda z: (z["source"], z["seq"])))
ids = set(z["issuer_id"] for z in hold)
assert ids <= set(approved)
dump(
    "events",
    [
        dict(r, eligible=approved[r["issuer_id"]]["eligible"])
        for r in read("public_mentions")
        if r["issuer_id"] in ids and approved[r["issuer_id"]]["record_id"] == r["record_id"]
    ],
    "issuer_id issuer record_id programme rating credit_start credit_end mention eligible mention_sources rating_sources".split(),
)
dump(
    "accounts",
    [r for r in read("accounts") if r["issuer_id"] in ids],
    "issuer_id period_end usable_after clock currency ebitda interest net_debt report_url index_url".split(),
)
dump("coupon_history", steps)
dump(
    "exit_marks",
    read("exit_marks")
    + [r for r in read("marks") if r["issuer_id"] == "seagate"]
    + read("additional_marks"),
)
dump(
    "benchmark",
    [
        dict(r, url=reg[r["sources"]])
        for r in read("fund_returns")
        if r["fund"] in ["ANGL", "FALN", "IFLN"] and r["start"] >= "2023-07-31"
    ],
)

dump("account_sources", [r for r in read("accounts_sources") if r["issuer_id"] in ids])
assert len(coverage) == 25 and len(pool) == 3491 and len(hold) == 756 and len(ids) == 18
print(
    f"Prepared {len(coverage)} schedules, {len(pool):,} peer observations, {len(hold)} linked positions and {len(ids)} issuers."
)
