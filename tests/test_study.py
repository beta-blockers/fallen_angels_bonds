"""Independent checks on the generated CSV ledgers. Run with reproduce.py."""

import base64
import csv
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def records(name):
    with (BUILD / (name + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def article(name):
    return records("Fallen_Angels_" + name)


class Study(unittest.TestCase):
    def test_coverage(self):
        positions = records("bonds")
        self.assertEqual(len(positions), 460)
        self.assertEqual(
            [(x["fund"], x["issuer"], x["end"]) for x in positions if x["return_pct"] == ""],
            [("ANGL", "perrigo", "2024-10-31")],
        )
        self.assertEqual(len(article("Schedules")), 21)
        self.assertEqual(len(records("inputs/schedules")), 25)

    def test_periods(self):
        for fund, n in (("ANGL", 12), ("FALN", 4), ("IFLN", 2)):
            with self.subTest(fund=fund):
                periods = [x for x in article("Reviews") if x["fund"] == fund]
                self.assertEqual(len(periods), n)
                dates = [x["as_of"] for x in article("Schedules") if x["fund"] == fund]
                self.assertEqual(dates[:-1], [x["start"] for x in periods])
                self.assertEqual(dates[1:], [x["end"] for x in periods])
                summary = {x["rule"]: x for x in article("Returns") if x["fund"] == fund}
                for rule, field in (
                    ("Etf", "original_etf_pct"),
                    ("Yield", "relative_yield_pct"),
                    ("Recent21", "rule_21mo_pct"),
                    ("WaitForClear", "wait_for_clear_pct"),
                ):
                    ret = 100 * (math.prod(1 + float(x[field]) / 100 for x in periods) - 1)
                    self.assertAlmostEqual(ret, float(summary[rule]["return_pct"]), 7)
                for p in periods:
                    delta = (float(p["rule_21mo_pct"]) - float(p["original_etf_pct"])) * 100
                    self.assertAlmostEqual(
                        delta, float(p["coupon_vs_etf_bp"]) + float(p["price_vs_etf_bp"]), 6
                    )
                row = summary["Recent21"]
                a = next(x for x in article("Attribution") if x["fund"] == fund)
                self.assertAlmostEqual(
                    float(row["vs_etf_bp"]),
                    float(a["coupon_accrual_bp"]) + float(a["price_change_bp"]),
                    6,
                )
                self.assertAlmostEqual(
                    float(row["vs_yield_bp"]),
                    math.fsum(
                        float(x["linked_gain_vs_yield_bp"])
                        for x in article("Exclusions")
                        if x["fund"] == fund
                    ),
                    6,
                )
                self.assertAlmostEqual(
                    float(a["advantage_over_wait_for_clear_bp"]),
                    float(a["hudson_reentry_bp"]) + float(a["perrigo_reentry_bp"]),
                    6,
                )

    def test_timing(self):
        for x in records("decisions"):
            self.assertLessEqual(x["eligible"], x["start"])
            self.assertLess(x["usable_after"], x["start"])
            self.assertEqual(x["excluded"] == "1", x["recent"] == "1" and x["warning"] == "1")
        wh = [x for x in records("decisions") if x["issuer"] == "whirlpool" and x["fund"] == "ANGL"]
        self.assertEqual((wh[0]["start"], wh[0]["expiry"]), ("2026-01-31", "2027-02-01"))
        h = [x for x in records("decisions") if x["issuer"] == "hudson" and x["fund"] == "ANGL"]
        self.assertEqual(next(x["start"] for x in h if x["excluded"] == "0"), "2025-04-30")
        self.assertEqual(next(x["start"] for x in h if x["warning"] == "0"), "2026-04-30")
        self.assertEqual(round(float(records("hudson_sensitivity")[0]["difference_bp"]), 1), 13.4)

    def test_reentry(self):
        first = next(x for x in article("Reviews") if x["fund"] == "FALN")
        self.assertEqual(first["rule_21mo_excluded"], "")
        self.assertEqual(first["wait_for_clear_excluded"], "hudson")
        numbers = {r["field"]: r["value"] for r in records("figure_values")}
        self.assertEqual(
            [numbers["return_Recent21_" + f] for f in ("ANGL", "FALN", "IFLN")],
            ["26.67%", "6.74%", "1.70%"],
        )
        self.assertEqual(numbers["w_next"], "April 30, 2027")
        self.assertEqual(numbers["hudson_share"], "75%")

    @unittest.skipUnless((ROOT / "site/article.html.in").exists(), "Data-only package")
    def test_downloads_and_links(self):
        html = (BUILD / "index.html").read_text(encoding="utf-8")
        downloads = re.findall(r'download="([^"]+)" href="data:text/csv;[^,]+,([^"]+)"', html)
        self.assertEqual(len(downloads), 6)
        self.assertEqual(len(set(n for n, _ in downloads)), 6)
        for name, data in downloads:
            self.assertEqual(base64.b64decode(data, validate=True), (BUILD / name).read_bytes())
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(set(re.findall(r'href="#([^"]+)"', html)) <= set(ids))
        self.assertNotRegex(html, r"@@[a-zA-Z0-9_]+@@")
        allowed = "https://github.com/beta-blockers/fallen_angels_bonds"
        targets = re.findall(r'href="(https://github\.com/[^"]*)"', html)
        self.assertGreaterEqual(len(targets), 4)
        for target in targets:
            self.assertTrue(target == allowed or target.startswith((allowed + "/", allowed + "#")))
            if "/blob/main/" in target:
                self.assertTrue((ROOT / target.split("/blob/main/")[1]).is_file())
