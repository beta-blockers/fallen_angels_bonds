"""Rebuild the research note and check it against the published snapshot."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"


def check(copy, original):
    if copy.read_bytes() != original.read_bytes():
        raise ValueError(f"{copy.relative_to(ROOT)} differs from {original.relative_to(ROOT)}")


def run(*args):
    subprocess.run([sys.executable, "-B", *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-only",
        action="store_true",
        help="check the numerical results without validating the website",
    )
    options = parser.parse_args()
    if not __debug__ or sys.version_info < (3, 9):
        parser.error("Use Python 3.9 or newer with assertions enabled.")
    run("src/prepare.py")
    for name in (
        "account_sources",
        "accounts",
        "benchmark",
        "coupon_history",
        "events",
        "exit_marks",
        "peers",
        "positions",
        "schedules",
    ):
        check(BUILD / "inputs" / f"{name}.csv", ROOT / "inputs" / f"{name}.csv")
    run("src/window_sweep.py")
    run("src/study.py")
    run("src/report.py")
    run("-m", "unittest", "discover", "-s", "tests")
    for name in ("Attribution", "Exclusions", "Returns", "Reviews", "Schedules", "Windows"):
        file = f"Fallen_Angels_{name}.csv"
        check(BUILD / file, ROOT / "results" / file)
    print("Verified all nine model inputs and all six article CSVs byte for byte.")
    if not options.data_only:
        check(BUILD / "index.html", ROOT / "docs" / "index.html")
        print("Verified the standalone article byte for byte. Open build/index.html.")


if __name__ == "__main__":
    main()
