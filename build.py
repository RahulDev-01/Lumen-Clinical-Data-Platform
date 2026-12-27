"""Build a private, day-granularity research store using Python 3.11+."""

import argparse
from collections import Counter
import csv
from datetime import date, datetime, timedelta
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
from functools import lru_cache

HERE = Path(__file__).resolve().parent
DRUGS = json.loads((HERE / "drugs.json").read_text())
UNITS = json.loads((HERE / "units.json").read_text())
FIELDS = {
    "patients": "ID BIRTHDATE",
    "conditions": "PATIENT START CODE",
    "medications": "PATIENT START CODE DESCRIPTION",
    "observations": "PATIENT DATE CODE VALUE UNITS",
}
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE patients(pid TEXT PRIMARY KEY, birth TEXT, death TEXT);
CREATE TABLE conditions(pid TEXT REFERENCES patients, day TEXT, stop TEXT, code TEXT);
CREATE TABLE medications(pid TEXT REFERENCES patients, day TEXT, stop TEXT, drug TEXT, adult INTEGER);
CREATE TABLE observations(pid TEXT REFERENCES patients, day TEXT, code TEXT, value REAL, unit TEXT);
CREATE TABLE repairs(source TEXT, record INTEGER, reason TEXT);
CREATE TABLE excluded(source TEXT, record INTEGER, reason TEXT);
"""
INDEXES = """
CREATE INDEX dx ON conditions(code,pid);
CREATE INDEX rx ON medications(drug,pid,day);
CREATE INDEX lab ON observations(code,pid,day,value);
"""
RESEARCH = """
WITH first_rx AS (
 SELECT pid, min(day) AS first_day, min(adult) AS eligible
 FROM medications WHERE drug='metformin' GROUP BY pid
)
SELECT count(*) FROM first_rx AS f
WHERE eligible=1 AND EXISTS (
 SELECT 1 FROM conditions c WHERE c.pid=f.pid AND c.code='44054006'
) AND EXISTS (
 SELECT 1 FROM observations o WHERE o.pid=f.pid AND o.code='4548-4'
 AND o.unit='%' AND o.value>5.7 AND o.day>f.first_day
)
"""


class Reject(Exception):
    pass


@lru_cache(maxsize=100000)
def parse(s):
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d.*)?", s):
            raise ValueError
        return datetime.fromisoformat(s).date()
    except ValueError:
        raise Reject("invalid_date") from None


def lab(code, raw, unit, stats):
    if not raw or not unit or unit.lower() == "null":
        raise Reject("missing_value_or_unit")
    if code not in UNITS:
        raise Reject("unmapped_lab")
    try:
        value = float(raw)
    except ValueError:
        raise Reject("invalid_number") from None
    target = UNITS[code]
    if unit != target:
        if code == "10834-0" and unit == "g/dL":
            value *= 10
            stats["scaled_g_per_dL"] += 1
        elif code in ("6768-6", "1742-6", "1920-8") and unit == "[iU]/L":
            stats["enzyme_alias"] += 1
        else:
            raise Reject("unit_mismatch")
    if not math.isfinite(value) or (code == "4548-4" and not 0 <= value <= 100):
        raise Reject("invalid_number")
    return value, target


def transform(table, row, people, key, shift, stats):
    raw = row.get("ID" if table == "patients" else "PATIENT")
    if not raw:
        raise Reject("missing_patient")
    if table == "patients":
        birth = parse(row["BIRTHDATE"])
        pid = hmac.digest(key, b"id/" + raw.encode(), "sha256")[:16].hex()
        token = hmac.digest(key, b"day/" + raw.encode(), "sha256")
        offset = timedelta(
            days=(
                (1 + int.from_bytes(token[:2], "big") % 365)
                * (1 if token[2] % 2 else -1)
                if shift
                else 0
            )
        )
        death = row.get("DEATHDATE")
        if death and parse(death) < birth:
            raise Reject("death_before_birth")
        result = (
            pid,
            (birth + offset).isoformat(),
            (parse(death) + offset).isoformat() if death else None,
        )
        if raw in people:
            raise Reject(
                "duplicate" if people[raw][-1] == result else "conflicting_patient"
            )
        people[raw] = pid, birth, offset, result
        return result
    if raw not in people:
        raise Reject("unknown_patient")
    pid, birth, offset, _ = people[raw]
    code = row["CODE"]
    if not code:
        raise Reject("missing_code")
    when = row.get("START") if table != "observations" else row["DATE"]
    start = parse(when)
    if start < birth:
        raise Reject("before_birth")
    if len(when) > 10:
        stats["timestamp_to_day"] += 1
    day = (start + offset).isoformat()
    if table == "observations":
        if row.get("TYPE", "").lower() == "text":
            if not row["VALUE"]:
                raise Reject("missing_text")
            if code in UNITS or not re.fullmatch(r"[0-9]{1,8}-[0-9]", code):
                raise Reject("unexpected_text_code")
            token = hmac.digest(
                key, ("category/" + code + "/" + row["VALUE"]).encode(), "sha256"
            )
            stats["masked_category"] += 1
            return pid, day, code, token[:16], "category"
        return pid, day, code, *lab(code, row["VALUE"], row["UNITS"], stats)
    stop = row.get("STOP")
    if stop:
        end = parse(stop)
        if end < start:
            stats["cleared_reversed_stop"] += 1
            stop = None
        else:
            if len(stop) > 10:
                stats["stop_to_day"] += 1
            stop = (end + offset).isoformat()
    else:
        stats["open_interval"] += 1
        stop = None
    if table == "conditions":
        if not re.fullmatch("[0-9]{1,18}", code):
            raise Reject("invalid_snomed")
        return pid, day, stop, code
    drug = DRUGS.get(code)
    if not drug and re.search(r"\b(metformin|glucophage)\b", row["DESCRIPTION"], re.I):
        drug = "metformin"
    if not drug:
        raise Reject("unmapped_drug")
    stats["generic_name"] += 1
    age = (
        start.year - birth.year - ((start.month, start.day) < (birth.month, birth.day))
    )
    return pid, day, stop, drug, int(age >= 18)


def ingest(db, folder, table, people, key, shift):
    stats = Counter()
    seen = set()
    with (folder / (table + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f, strict=True)
        names = [n.strip().upper() for n in next(rows)]
        if len(set(names)) != len(names) or not set(FIELDS[table].split()) <= set(
            names
        ):
            raise ValueError("Check headers in " + table)
        for i, fields in enumerate(rows, 2):
            stats["read"] += 1
            try:
                if len(fields) != len(names):
                    raise Reject("row_width")
                row = dict(zip(names, map(str.strip, fields)))
                data = transform(table, row, people, key, shift, stats)
                if (
                    table in ("conditions", "medications")
                    and row.get("STOP")
                    and data[2] is None
                ):
                    db.execute(
                        "INSERT INTO repairs VALUES (?,?,'cleared_reversed_stop')",
                        (table, i),
                    )
                if data in seen:
                    raise Reject("duplicate")
                seen.add(data)
                db.execute(
                    f"INSERT INTO {table} VALUES ({','.join('?'*len(data))})", data
                )
                stats["kept"] += 1
            except (Reject, OverflowError) as exc:
                reason = str(exc) if isinstance(exc, Reject) else "date_overflow"
                db.execute("INSERT INTO excluded VALUES (?,?,?)", (table, i, reason))
                stats["excluded_" + reason] += 1
    removed = db.execute(
        "SELECT count(*) FROM excluded WHERE source=?", (table,)
    ).fetchone()[0]
    if stats["read"] != stats["kept"] + removed:
        raise RuntimeError("Unbalanced ledger")
    return dict(stats)


def run(folder, out, shift=True):
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    secret = out / "key"
    if not secret.exists():
        with os.fdopen(
            os.open(secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(secrets.token_bytes(32))
    key = secret.read_bytes()
    if len(key) != 32:
        raise ValueError("Invalid local key")
    temp = out / ("stage-" + secrets.token_hex(8))
    db = sqlite3.connect(temp)
    people, report = {}, {}
    complete = False
    try:
        db.executescript(SCHEMA)
        for table in FIELDS:
            report[table] = ingest(db, folder, table, people, key, shift)
            print(table, report[table], flush=True)
        db.executescript(INDEXES)
        n = db.execute(RESEARCH).fetchone()[0]
        db.execute("CREATE TABLE metadata(report TEXT, shifted INTEGER)")
        db.execute("INSERT INTO metadata VALUES (?,?)", (json.dumps(report), shift))
        db.commit()
        complete = True
    finally:
        db.close()
        if not complete:
            temp.unlink(missing_ok=True)
    temp.replace(out / "research.db")
    print("Research cohort:", n if n >= 10 else "suppressed")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--data", required=True, type=Path)
    cli.add_argument("--out", default=Path(".private"), type=Path)
    cli.add_argument("--no-shift", action="store_true")
    args = cli.parse_args()
    run(args.data, args.out, not args.no_shift)
