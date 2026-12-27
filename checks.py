"""Mutation tests on isolated, temporary rows modeled on the challenge schema."""

import contextlib
import csv
import io
import sqlite3
from tempfile import TemporaryDirectory
from build import Path, run, RESEARCH, FIELDS
from server import count


def fixture(folder):
    rows = {name: [] for name in FIELDS}
    for i in range(14):
        k = f"fixture-{i}"
        rows["patients"].append([k, "2000-03-01" if i == 10 else "2000-02-28"])
        rows["conditions"].append([k, "2020-01-01", "44054006" if i != 13 else "123"])
        for day in ["2021-01-01", "2018-02-28"]:
            rows["medications"].append([k, day, "860975", "Metformin"])
        day = "2018-02-28T23:55:00-09:00" if i == 11 else "2018-03-01T00:01:00+12:00"
        rows["observations"].append(
            [k, day, "4548-4", "5.7" if i == 12 else "6.1", "%"]
        )
    rows["observations"].extend(
        [
            rows["observations"][0],
            ["fixture-0", "2019-02-29", "4548-4", "7", "%"],
            ["fixture-0", "2019-03-01", "4548-4", "7", "mg/dL"],
            ["unknown", "2019-03-01", "4548-4", "7", "%"],
            ["fixture-0", "2019-03-01", "4548-4", "", "%"],
            ["fixture-0", "2019-03-01", "10834-0", "2", "g/dL"],
        ]
    )
    for name, items in rows.items():
        with (folder / (name + ".csv")).open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(FIELDS[name].split())
            writer.writerows(items)


def verify():
    checks = []

    def check(label, outcome, ok):
        if not ok:
            raise AssertionError(label)
        checks.append([label, outcome])

    with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        root = Path(tmp)
        fixture(root)
        snapshots = []
        for shifted in (False, True):
            run(root, root / "store", shifted)
            with contextlib.closing(
                sqlite3.connect(root / "store" / "research.db")
            ) as db:
                snapshots.append(
                    (
                        db.execute(RESEARCH).fetchone()[0],
                        db.execute(
                            "SELECT pid,birth FROM patients ORDER BY pid"
                        ).fetchall(),
                    )
                )
                reasons = dict(db.execute("SELECT record,reason FROM excluded"))
                small = count(db, {"diagnosis": "123"})
                scaled = db.execute(
                    "SELECT value,unit FROM observations WHERE code='10834-0'"
                ).fetchone()
                try:
                    count(db, {"drug": "metformin", "pid": "fixture-0"})
                    blocked = False
                except ValueError:
                    blocked = True
                for i, (label, reason) in enumerate(
                    [
                        ("Repeated observation", "duplicate"),
                        ("29 Feb 2019", "invalid_date"),
                        ("HbA1c in mg/dL", "unit_mismatch"),
                        ("Unlinked record", "unknown_patient"),
                        ("Empty result", "missing_value_or_unit"),
                    ],
                    16,
                ):
                    if reasons.get(i) != reason:
                        raise AssertionError(reason)
                    if shifted:
                        check(label, "Excluded · " + reason.replace("_", " "), True)
        check("2 g/dL → g/L", "Converted to 20 g/L", scaled == (20, "g/L"))
        check("Rare diagnosis", "Count suppressed", small == {"suppressed": True})
        check("Patient ID filter", "Request refused", blocked)
        (a, x), (b, y) = snapshots
        check("Age, timing and threshold", "Boundary cases passed", a == b == 10)
        check(
            "Rebuild with date shifting",
            "Same cohort and stable keys",
            all(i == j and u != v for (i, u), (j, v) in zip(x, y)),
        )
    return checks


if __name__ == "__main__":
    for label, result in verify():
        print("PASS", label, "|", result)
