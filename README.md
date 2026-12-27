# Lumen | Mini Clinical Data Platform

A local Python + SQLite study tool for Dumroo Problem 3. Only use synthetic data. No pip packages or network calls needed. The dataset, database and key are intentionally excluded.

## Run

Use Python 3.11 or newer. Download and extract the four-file ZIP linked on page 1 of the challenge. From this directory run the single build command below. Replace the quoted folder with the directory containing the four CSVs, even if it is nested. On Windows, substitute py for python if needed.

    python build.py --data "../coherent-clinical-data-csv"

It prints the operator report and study answer, creates .private/key on first use and atomically replaces .private/research.db after success. Keep that folder private. Stop the server before rebuilding on Windows. Use --out to select a dedicated private directory on any build, server or reconciliation command. Keep at least 1 GB of disk and RAM free. Do not run concurrent builds against one directory.

    python server.py

Open http://127.0.0.1:8000 and use Study, Query builder or Validation. Stop with Ctrl+C. For command-line checks run

    python checks.py
    python reconcile.py --data "../coherent-clinical-data-csv"

The first creates and deletes temporary mutations using the challenge schema. The second is a separate reference calculation for the original, well-formed export. It uses the drug description, original date strings and sets, bypassing the lookup dictionary, SQL joins and date shifting. This addresses a risk in the brief: two runs of the same flawed query could agree after shifting. It also checks database integrity. The reference reader assumes valid required fields in the official files and is not the production importer.

## Study and API

The study groups metformin prescriptions by pseudonym and takes the earliest start. The minimum adult flag equals adulthood at the first start because adulthood is monotone. We compute age before shifting. For Feb 29 births we use March 1 in non-leap years. Diagnosis can occur at any time. EXISTS avoids multiplication from repeat tests. Strictly later calendar day and strictly above 5.7% are both required.

GET examples relative to the local URL

    /api/count?study=metformin
    /api/count?diagnosis=44054006
    /api/count?drug=metformin
    /api/count?lab=4548-4&op=gt&value=5.7

Each standalone filter counts distinct people across all dates. Use gt, ge, lt, le or eq and the canonical unit in units.json. Drug search matches one whole ingredient, including within combination products. Only single-filter requests or the saved study are permitted. Success returns a count and, for labs, a unit. Counts 0–9 return only {"suppressed":true}. Unexpected parameters, duplicated keys and invalid numeric inputs return HTTP 400. GET /api/checks runs only isolated tests.

## Operator ledger and scope

Input is UTF-8 CSV. Each file has a header, whitespace is trimmed, and the first valid patient wins. Header errors and malformed CSV syntax abort the build. Bad widths, missing required fields, impossible dates, unknown patients, pre-birth events and invalid numbers are rejected. Missing death or stop dates stay NULL. A reversed stop is cleared and logged to preserve the start. Ignore unused fields such as costs. Calendar dates use the written ISO day without UTC conversion.

Retain one of each identical normalized tuple per table (including stop, ingredient set or result where applicable). This collapses same-day, equal measurements or different doses of the same ingredient with equal intervals. The store supports patient counts, not dispense frequency, dose analysis or intra-day ordering. See build.py SCHEMA for columns. Local excluded records contain only source table, logical CSV record number (header = 1) and reason. The repairs ledger tracks reversed stops. Metadata stores aggregate rule hits, which can overlap before deduplication. Record numbers permit source lookup by the operator and must stay private.

drugs.json maps the supplied RxNorm codes to generic ingredients. Code takes priority over descriptions. Unmapped codes with explicit metformin or Glucophage text fall back to metformin, other unknown drugs require dictionary review. units.json fixes one target per supplied numeric test. Scale 10834-0 from g/dL to g/L by 10 and accept [iU]/L as U/L for the three enzyme codes. Reject other mismatches, including unindexed mL/min for 33914-3 because body surface area cannot be assumed. Qualitative results with standard LOINC-shaped codes become keyed category tokens, stored as blobs with unit category and never used for numeric queries. Reject unexpected text codes. These dictionaries are specific to this export and have not undergone clinical validation.

## Privacy boundary

Each patient receives a stable 128-bit truncated HMAC-SHA256 pseudonym. Domain-separated digests generate category tokens and a nonzero patient-specific offset of up to 365 days in either direction. The same offset applies to all retained dates. Use --no-shift only for local comparisons. Unneeded identifiers and free text are discarded. A changed key changes pseudonyms. The key is local for convenience. Separate key custody and encrypted storage would be needed for deployment. These records remain pseudonymous.

The read-only API binds to loopback. Do not expose this development server publicly. A user could subtract nearby threshold counts or compare overlapping releases. For shared use, require authentication, restrict requests to approved threshold bins, keep a cross-user history of cohort memberships per snapshot, and block small set differences and complements, including intersections induced by prior releases. Review releases across snapshots and enforce a shared differential privacy budget for exploratory analyses. This prototype implements only single-query suppression, with no formal guarantee against combined queries.

## Source and attribution

MITRE, Coherent Data Set, https://registry.opendata.aws/synthea-coherent-data/ under CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Dictionaries adapt terminology and units from the four-file challenge extract. No patient records are distributed. See the accompanying proposal for the AI log.
