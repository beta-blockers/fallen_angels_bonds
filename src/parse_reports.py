"""Parse eight additional fund schedules from archived table extracts."""

import calendar
import json
import re
from collections import defaultdict
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "source"
totals = {
    "a2310": (2309387848, 2349651527),
    "a2404": (2868563867, 2926344524),
    "a2410": (2991014349, 3048697553),
    "a2504": (2742145706, 2801978351),
    "a2510": (3013204404, 3085830578),
    "a2604": (3006745458, 3065790808),
    "f2510": (1731302234, 1778263512),
    "f2604": (None, 1822218926.98),
}
urls = json.load((SOURCE / "urls.json").open(encoding="utf-8"))
maps = {
    "alcoa": "Alcoa",
    "bombardier": "Bombardier",
    "cleveland-cliffs": "Cleveland.Cliffs|Cliffs Natural",
    "hudson": "Hudson Pacific",
    "macys": "Macy",
    "methanex": "Methanex",
    "perrigo": "Perrigo",
    "safeway": "Safeway",
    "seagate": "Seagate",
    "sealed": "Sealed Air",
    "ses": r"\bSES (?:SA|S\.A\.|AMERICOM)",
    "telecom": "Telecom Italia",
    "tenet": "Tenet Health",
    "transalta": "TransAlta",
    "vornado": "Vornado",
    "western": "Western Digital",
    "whirlpool": "Whirlpool",
    "zf": r"\bZF (?:North|Finance)",
}


def nameid(s):
    return next((i for i, m in maps.items() if re.search(m, s, re.I)), "")


added = defaultdict(list)


def add(k, idx, name, coupon, maturity, par, value, isin="", typ="Fixed"):
    year = 2000 + int(k[1:3])
    month = int(k[3:])
    day = f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]}"
    nm = re.sub(" +", " ", name.strip(" ,|*#"))
    added[k].append(
        dict(
            fund="ANGL" if k[0] == "a" else "FALN",
            as_of=day,
            issuer_id=nameid(nm),
            borrower=nm,
            currency="USD",
            cpn_pct=coupon,
            maturity=maturity,
            par=par,
            value_usd=value,
            isin=isin,
            source=k.upper(),
            currency_ref=k.upper(),
            type=typ,
            record=idx,
        )
    )


def parse():
    prev = name = pending = ""
    for raw in (SOURCE / "holdings.txt").open(encoding="utf-8"):
        k, idx, s = re.fullmatch(r"(\w+) L(\d+):(.*)", raw.strip()).groups()
        if k != prev:
            prev = k
            pending = name = ""
        s = re.sub("<[^>]*>", "", s.replace("</td>", "|")).strip(" *|").replace("**", "")
        if not s:
            continue
        if k == "f2510" and idx == "6922":
            name = "Whirlpool Corp."
        if pending:
            s = pending + "| " + s
            pending = ""
        parts = s.replace("$", "").split("|")
        amt = [
            int(t.strip().replace(",", "")) for t in parts[1:] if re.fullmatch(r"[\d,]+", t.strip())
        ]
        hit = re.search(r"(\d+(?:\.\d+)?)%.*?(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", s)
        if hit:
            if len(amt) < 2:
                pending = s
                continue
            c, m, d, y = hit.groups()
            p = s[: hit.start()].strip(" ,|*")
            if p and re.search(r"[A-Za-z]{2}", p):
                name = p
            mat = f"{2000 + int(y) % 100}-{int(m):02d}-{int(d):02d}"
            typ = "Reset" if re.search("treasury|SOFR|LIBOR|Swap|[+]\\s*\\d", s, re.I) else "Fixed"
            add(k, idx, name, c, mat, amt[-2] * 1000, amt[-1], typ=typ)
        elif re.search(r"\d%.*, *$", s):
            pending = s
        elif k == "f2510" and idx == "6939":
            add(k, idx, "Wilton RE Ltd.", 6.0, "", 13250000, 13126603, typ="Perpetual")
        elif len(amt) > 1:
            if "Money Market" not in s and not s.startswith("Shares"):
                raise ValueError((k, idx, s))
        elif (
            not amt
            and "%" not in s
            and re.search("[a-zA-Z]{2}", s)
            and not re.search(
                "Schedule|See Notes|continued|subtotal|security|total|column|value|par$|Corporat[eE] Bonds|^[#]|^\\(000",
                s,
                re.I,
            )
        ):
            name = s
    for idx, n, isin, p, v, m, c, ccy, cusip, w in json.load(
        (SOURCE / "f2604.json").open(encoding="utf-8")
    ):
        assert abs(float(v) / totals["f2604"][1] * 100 - float(w)) < 1.0e-8
        if "BlackRock Cash Funds" in n:
            continue
        assert ccy == "United States Dollar"
        add(
            "f2604",
            idx,
            n,
            c,
            m,
            int(float(p)),
            float(v),
            isin,
            "Reset"
            if "Vodafone" in n
            or "Aptiv" in n
            or "PacifiCorp" in n
            or "Rogers" in n
            or "Wilton RE" in n
            else "Fixed",
        )


parse()
