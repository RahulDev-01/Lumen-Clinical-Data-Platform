# Run report | Official four-file extract

The saved study returned **66 distinct patients**. The raw calendar-date calculation agreed. Of 3,539 people, 382 had the diagnosis and 215 had metformin. All 215 were adults at first use and had the diagnosis. The lab-only search above 5.7% found 1,400 people before imposing drug, age, diagnosis or timing filters.

| File | Read | Stored | Excluded |
|---|---:|---:|---:|
| Patients | 3,539 | 3,539 | 0 |
| Conditions | 35,874 | 35,874 | 0 |
| Medications | 371,210 | 369,063 | 2,147 |
| Observations | 1,480,409 | 1,462,039 | 18,370 |
| Total | 1,891,032 | 1,870,515 | 20,517 |

## Rule hits

- All 3,539 patients received keyed identifiers and date offsets. Every retained event matched a patient. No rows were rejected for invalid dates or missing patient IDs.
- 22,007 condition stops and 11,819 medication stops were blank. Another 70 reversed medication stops were cleared. The corresponding valid starts remained eligible.
- 371,210 medication starts, 359,321 valid medication stops and 1,480,409 observation timestamps were reduced to calendar days before shifting. All 371,210 prescriptions mapped to ingredient names.
- 30 enzyme unit aliases were standardized, 10 g/dL measurements were multiplied by ten and 106,159 qualitative results were masked. These are rule hits before duplicate removal.
- 2,147 duplicate medication rows and 1,581 duplicate observations were removed at normalized day granularity. 14,640 incompatible unit rows and 2,149 unexpected text-code rows were excluded. Each exclusion has one reason.
- Ten isolated checks passed. The API also refused duplicate parameters, a patient identifier, a malformed drug name and a nonfinite threshold.

These figures describe this extract only. The build generates its own fresh counts. No patient rows or input identifiers are included here.
