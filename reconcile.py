"""Independent check on the official export, using raw text and calendar dates."""

import argparse
import csv
from pathlib import Path
import sqlite3
from build import RESEARCH


def rows(folder, name):
    with (folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def direct(folder):
    births = {r["Id"]: r["BIRTHDATE"] for r in rows(folder, "patients")}
    dx = {r["PATIENT"] for r in rows(folder, "conditions") if r["CODE"] == "44054006"}
    first = {}
    for r in rows(folder, "medications"):
        if "metformin" in r["DESCRIPTION"].lower():
            pid = r["PATIENT"]
            first[pid] = min(first.get(pid, "9999-12-31"), r["START"][:10])
    cohort = set()
    for r in rows(folder, "observations"):
        if r["CODE"] != "4548-4" or r["UNITS"] != "%":
            continue
        pid = r["PATIENT"]
        if pid in dx and pid in first and float(r["VALUE"]) > 5.7:
            day, birth = first[pid], births[pid]
            adult_day = str(int(birth[:4]) + 18).zfill(4) + birth[4:]
            if adult_day <= day < r["DATE"][:10]:
                cohort.add(pid)
    return len(cohort)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path(".private"))
    args = parser.parse_args()
    db = sqlite3.connect(
        (args.out / "research.db").resolve().as_uri() + "?mode=ro", uri=True
    )
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise SystemExit("Orphan record detected")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise SystemExit("Store integrity check failed")
    n = db.execute(RESEARCH).fetchone()[0]
    if n != direct(args.data):
        raise SystemExit("Disagreement. Review source format and cleaning decisions.")
    print("PASS | Raw CSV and database counts agree:", n if n >= 10 else "suppressed")
