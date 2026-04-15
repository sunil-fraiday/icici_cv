# CV Grid Comparison Logic & Session Context

This document explains how we compare the **generated output** (from `process_cv_grid.py`) against the **manual ICICI Master file** to validate correctness. It also tracks the current state of comparisons and known issues.

## Pipeline Overview

```
CV Grid Excel -> parse cells -> map RTOs -> map makes/models -> generate rows -> output files
```

Key scripts:
- `cv/scripts/process_cv_grid.py` — Main grid processor
- `cv/scripts/rto_mapper.py` — RTO cluster to individual RTO code mapping (with overrides)
- `cv/scripts/cfw_make_mapper.py` — Maps CV Grid makes to CFW make names (loads from JSON)
- `cv/config/cfw_make_mapping.json` — Curated make name mapping (source of truth for make expansions)
- `cv/scripts/compare_rto_v3.py` — Bidirectional RTO-level comparison (recommended)
- `cv/scripts/valid_rto_codes.py` — 1,470 valid RTO codes for final validation

## Comparison Scripts

We have multiple comparison scripts. The recommended one is **V3** (bidirectional).

| Script | Version | Direction | Granularity | Recommended |
|---|---|---|---|---|
| `compare_rto_v3.py` | V3 | Bidirectional | Individual RTO code | Yes |
| `compare_rto_v2.py` | V2 | Forward only | Individual RTO code | No (superseded by V3) |
| `compare_manual_vs_generated.py` | V1 | Forward only | Cluster level | No (legacy) |

## V3 Comparison Logic (compare_rto_v3.py)

### Inputs
- **Generated file**: The `*_enriched.xlsx` output from `process_cv_grid.py`
- **Manual file**: `ICICI Master_Nov_25.xlsb` (manually created reference file)
- **Auto-selection**: If `--generated` is not specified, the script auto-picks the latest `CV_Grid_*_enriched.xlsx` from `cv/output/` using glob, sorted by filename. No more hardcoded filenames.

### How it works

#### 1. Segment filtering
- Generated file: rows are filtered by `_Column` field (e.g., "GCV 3W New")
- Manual file: rows are filtered by `Remarks 1` field (same segment name)

#### 2. Lookup construction
Two lookups are built:
- **Manual lookup**: `RTO code -> list of manual rows` (from Zone ID column)
- **Generated lookup**: `RTO code -> list of generated rows` (from RTO Code* column, which is comma-separated and gets expanded)

#### 3. Forward comparison (Generated -> Manual)
For each generated row, for each RTO code in that row:
- Find the best matching manual row for that RTO code
- Compare criteria columns + OD/TP rates
- Classify as: MATCH, RATE_MISMATCH, CRITERIA_DIFF_RATE_MATCH, or NOT_IN_MANUAL

**What this catches**: Generated rows that have wrong rates OR generated rows for RTOs that don't exist in manual.

#### 4. Reverse comparison (Manual -> Generated)
For each manual row, for each RTO code:
- Find the best matching generated row for that RTO code
- Compare the same criteria columns + OD/TP rates
- Classify as: MATCH, RATE_MISMATCH, CRITERIA_DIFF_RATE_MATCH, NOT_IN_GENERATED, or MATCH_ZERO_RATE

**What this catches**: Manual rows that have no corresponding generated output (missing coverage).

#### 5. Zero-rate matching
If a manual row has 0% OD and 0% TP, and no generated row exists for that RTO, it's classified as `MATCH_ZERO_RATE` (not a gap — no business = no row needed).

### Criteria fields compared

All criteria columns are compared except those in the skip list:

**Compared**: vehicle_type, vehicle_sub_type, policy_type, fuel_type, make, model, vehicle_cc, seating_capacity, gross_weight, years, ncb, zd_nzd, cpa_premium, od_tenure, tp_tenure, od_discount, owner_type, vehicle_sub_usage_type, imt_34, kaali_peeli, flat_beds, idv, case_type

**Skipped**: booking_mode, fourth_year_renewal

### Normalization rules

Before comparison, values are normalized to avoid false mismatches:

| Field | Normalization |
|---|---|
| **Make** | BHARAT BENZ variants stripped (global decline rule). CFW-expanded make lists collapsed to canonical brand (e.g., "TATA MOTORS LTD" -> "TATA") |
| **Case Type** | "New,Used,Renewal,Renewal Breakin" (all types combined) treated as N/A |
| **RTO Code** | Hyphens removed, single digits zero-padded (DL-1 -> DL01) |
| **Vehicle Sub Type** | Equivalence sets — values in the same set are treated as identical. Controlled by `VEHICLE_SUB_TYPE_EQUIVALENCES` in `RTOComparatorV3`. |
| **Booking Mode** | Skipped (manual doesn't populate) |
| **Fourth Year Renewal** | Skipped (manual doesn't populate) |

### vehicle_sub_type equivalences

`VEHICLE_SUB_TYPE_EQUIVALENCES` is a class-level list of `frozenset`s. Both sides of a comparison are resolved to the same canonical string (sorted members joined by `|`), so they compare equal without touching generated output or column config.

**Add a new entry** when generated and manual use structurally different names for the same sub-type and fixing the column config would alter uploader output in undesirable ways.

Current entries:
```python
frozenset(["Bus", "School Bus"])                        # SCHOOL_BUS: generated="Bus"; manual="School Bus"
frozenset(["Contract Bus Staff", "Staff Bus"])          # STAFF_BUS: generated="Contract Bus Staff"; manual="Staff Bus"
frozenset(["Car", "E- Taxi", "Taxi"])                   # PCV_TAXI: generated="Car"; manual="E- Taxi" (PCVTAXI_ELECTRIC) or "Taxi" (PCVTAXI<=1000CC, PCVTAXI>1000CC)
frozenset(["Bike", "Two Wheeler"])                      # PCV(2W): generated="Bike"; manual="Two Wheeler"
```

> **Key constraint**: A value must appear in at most one `frozenset`. If `"Bus"` appeared in both the School Bus and Staff Bus sets it would always resolve to the first set, breaking Staff Bus matching. The Staff Bus set uses `"Contract Bus Staff"` (the generated value after the 2026-03-16 constant change) which is distinct from `"Bus"`. See Fixes Applied section.

### Match classification

| Status | Meaning |
|---|---|
| `MATCH` | All criteria match + rates match |
| `MATCH_ZERO_RATE` | Manual has 0%/0%, no generated row — treated as match |
| `RATE_MISMATCH` | Best matching row found but OD or TP rates differ |
| `CRITERIA_DIFF_RATE_MATCH` | Some criteria differ but rates are the same |
| `NOT_IN_MANUAL` | (Forward) RTO code not found in manual for this segment |
| `NOT_IN_GENERATED` | (Reverse) RTO code not found in generated for this segment |

### Output report sections

1. **Summary** — Forward and reverse match rates
2. **Forward: Rate Mismatches** — RTOs where generated rate != manual rate (with policy type)
3. **Forward: Criteria Differences** — RTOs where rates match but criteria differ
4. **Forward: Not in Manual** — RTOs in generated but missing from manual
5. **Reverse: Rate Mismatches** — RTOs where manual rate != generated rate (with policy type)
6. **Reverse: Criteria Differences** — RTOs where rates match but criteria differ
7. **Reverse: Not in Generated** — RTOs in manual but missing from generated output

### Usage

```bash
# Single segment
python3 cv/scripts/compare_rto_v3.py --segment "GCV 3W New"

# All segments
python3 cv/scripts/compare_rto_v3.py --all

# Custom file paths
python3 cv/scripts/compare_rto_v3.py --segment "GCV 3W New" \
    --generated "cv/output/CV_Grid_20260315_122413_enriched.xlsx" \
    --manual "cv/input/ICICI Master_Nov_25.xlsb" \
    --output "cv/output/comparison_reports"
```

### Output location
Reports are saved to: `cv/output/comparison_reports/`
Filename format: `rto_compare_v3_{segment}_{timestamp}_{status}.txt`

## RTO Cluster Overrides

12 RTO code corrections applied in `rto_mapper.py` (from "GRID MAPPING working" column in the RTO master Excel):

| RTO Code | Was | Now | Reason |
|---|---|---|---|
| MH06 | MAHARASHTRA | MUMBAI | Raigarh(MH) |
| PB65 | PUNJAB | CHANDIGARH | Mohali |
| TS07 | TELANGANA | HYDERABAD | K.V.Rangareddy |
| TS08 | TELANGANA | HYDERABAD | Medchal |
| TG09-TG14 | TELANGANA | HYDERABAD | Hyderabad RTOs |
| UP29 | INVALID | LUCKNOW | Lucknow |
| UP35 | UP-EAST | KANPUR | Unnao |

## CFW Make Mapping

Make names are now loaded from a curated JSON file (`cv/config/cfw_make_mapping.json`) instead of dynamically searching the CFW CSV at runtime. This gives us control over which variants are included. Key curation:
- BAJAJ: Removed BAJAJ/FORCE MOTORS, BAJAJ IMPLEMENTS PVT LTD
- FORCE: Removed GT FORCE, MANFORCE, MAN FORCE, BAJAJ/FORCE MOTORS
- MAN: Removed 80+ false matches (AMMANN, DHIMAN, etc.)
- ACE: Removed RACE, TERRA PACE, etc.
- All makes are uppercased and deduplicated

## Current Comparison Status (as of 2026-03-19)

Generated file: `CV_Grid_20260319_071200_enriched.xlsx` (auto-selected latest)

| Segment | Fwd Rate Miss | Fwd Criteria Diff | Rev Rate Miss | Rev Criteria Diff | Fwd Match % | Status | Notes |
|---|---|---|---|---|---|---|---|
| GCV 3W Old | 0 | 12 | — | — | — | ALL_MATCH | Criteria diffs are make structural (BAJAJ/PIAGGIO split vs combined) |
| GCV 3W New | 18 | 27 | — | — | — | ISSUES_36 | KA19 (0% vs 50%), WB08-22 (20% vs 17%) |
| GCV 3W Electric | 18 | 20 | — | — | — | ISSUES_36 | KA RTOs TP (45% vs 55%), KA19 (20% vs 30%) |
| PCV 3W New | — | — | — | — | — | Not run yet | |
| PCV 3W Petrol/CNG Old | 49 | 186 | 101 | 404 | — | ISSUES_226 | See breakdown below |
| PCV 3W Others (Diesel) | 16 | 224 | 16 | 384 | 92% | ISSUES_32 | See breakdown below |
| PCV 3W Electric | 152 | 2842 | 675 | 5910 | — | ISSUES_827 | Dominant: vehicle_sub_type gen=`Auto,ERICKSHAW,ECART` vs man=`E-Rickshaw`. Rate gaps: AS (0% vs 48%), DL (60% vs 30%), HR (30% vs 55%), UA/UK/UP (50% vs 60%), KA19 (20% vs 5%) |
| SCV <2450 GVW New | 70 | 398 | 72 | 1104 | 83.8% / 81.5% rev | ISSUES_142 | See breakdown below |
| SCV <2450 GVW Old | — | — | — | — | — | Not run yet | |
| SCV >= 2450 GVW New | — | — | — | — | — | Not run yet | |
| SCV >= 2450 GVW Old | — | — | — | — | — | Not run yet | |
| LCV 3.5-7.5T | 920 | 3574 | 691 | 1374 | 20.4% / 38.4% rev | ISSUES_1611 | See breakdown below |
| LCV 7.5-12T | — | — | — | — | — | Not run yet | |
| MHCV 12-20T Tanker | — | — | — | — | — | Not run yet | |
| MHCV 12-20T Tipper | — | — | — | — | — | Not run yet | |
| MHCV 12-20T Truck | — | — | — | — | — | Not run yet | |
| MHCV 20-40T Tanker | — | — | — | — | — | Not run yet | |
| MHCV 20-40T Tipper | — | — | — | — | — | Not run yet | |
| MHCV 20-40T Truck | — | — | — | — | — | Not run yet | |
| MHCV 20-40T Trailer | — | — | — | — | — | Not run yet | |
| MHCV >40T Tanker | — | — | — | — | — | Not run yet | |
| MHCV >40T Tipper/ Dumper | — | — | — | — | — | Not run yet | |
| MHCV >40T Trailer | — | — | — | — | — | Not run yet | |
| MHCV >40T Truck | — | — | — | — | — | Not run yet | |
| School Bus <18 | 0 | 0 | 0 | 0 | 100% | ALL_MATCH | After vehicle_sub_type equivalence (`Bus`=`School Bus`) added to comparator. Rates 100% correct. |
| School Bus 18-36 | 2 | 68 | 36 | 0 | — | ISSUES_38 | KA19 rate mismatch (50% vs 60%). MH non-Mumbai RTOs: policy_type gen=Comp vs man=TP at 23%/65%; reverse shows Comp 65% missing (gen matches at 23%). See breakdown below. |
| School Bus >36 | 2 | ~80 | — | — | 99.8% | ISSUES_5 | See breakdown below |
| Staff Bus >18 | — | ~80 | — | — | 81.7% | ISSUES_32 | See breakdown below |
| PCVTAXI_ELECTRIC | 80 | 283 | 80 | 243 | 87.6% | ISSUES_160 | See breakdown below |
| PCVTAXI<=1000CC | 91 | 249 | 161 | 353 | 88.2% | ISSUES_252 | See breakdown below |
| PCVTAXI>1000CC | 455 | 987 | 1031 | 995 | 57.5% | ISSUES_1486 | See breakdown below |
| PCV(2W) | 0 | 12 | 0 | 12 | 99.6% | ALL_MATCH | GA RTOs od_discount criteria diff only; rates 100% correct |

### PCV 3W Petrol/CNG Old — Issue Breakdown (226 total)

| Category | Count | Description |
|---|---|---|
| WB15–WB98 policy_type | ~84 | gen=`Third Party` vs man=`Comprehensive` (rate correct at 31%) |
| MH01–MH48 rate | 24 | gen=65% vs man=72%, years gen=`1-10` vs man=`1-3.99` |
| WB08–WB22 rate | 16 | gen=31% vs man=37% |
| HR/UP BAJAJ make | ~40 | gen=`N/A` vs man=`BAJAJ` — make-specific rows not being generated |
| `od_discount` not populated | ~50 | gen=`N/A` vs man=`0-65/70/75/80` (AP/GJ/KA/RJ/TN/TG/TS RTOs) |
| TN20 rate | 2 | gen=55% vs man=9% |
| `SCOOTERS` vs `SCOOTER` | 6 | make normalisation: gen=`SCOOTERS` vs man=`SCOOTER` |
| `Auto` vs `Auto Rickshaw` | 4 | vehicle_sub_type normalisation (UP32, UP41) |

### School Bus >36 — Issue Breakdown (ISSUES_5)

Forward match rate: **99.8%**.

| Category | Count | Description |
|---|---|---|
| KA19 rate mismatch | 1 | gen=50% vs man=60% (recurring cross-segment KA19 issue) |
| MH14 policy_type | 1 | gen=`Comprehensive` at 68% vs man=`Third Party` at 68% |
| MH15/MH51 seating_capacity | 2 | gen=`37-999` vs man=`37-99` — minor upper bound difference |

### Staff Bus >18 — Issue Breakdown (81.7% forward)

After fix: `VEHICLE_SUB_TYPES["STAFF_BUS"]` changed from `"Bus"` → `"Contract Bus Staff"`.

| Category | Count | Description |
|---|---|---|
| WB non-Kolkata rate | ~16 | gen=25% vs man=50% for WB08/11–14/19–20/22 |
| MH01–MH06 seating_capacity | ~24 | gen=`37-999` vs man=`19-999` — grid cell encodes `Only CC>36` restriction |
| MH07–MH50 case_type | ~34 | gen includes `New`, man=`Used,Renewal,Renewal Breakin` only |
| KA od_discount | ~30 | gen=`N/A` vs man=`0-70` — cross-segment od_discount gap |
| AP years/owner_type | ~10 | gen=`N/A` vs man=`5.01-99` / owner_type diffs |

### School Bus 18-36 — Issue Breakdown (38 total)

| Category | Count | Description |
|---|---|---|
| KA19 rate mismatch | 2 fwd + 2 rev | gen=50% vs man=60% (Comp + TP). Recurring KA19 issue across segments. |
| MH non-Mumbai policy_type | 34 fwd criteria | gen=`Comprehensive` at 23% and 65%, man=`Third Party` — rates match but policy type wrong for 34 MH RTOs (MH07–MH50) |
| MH non-Mumbai Comp 65% missing | 34 rev rate miss | Manual has Comp 65% (case_type=N/A). Generated best Comp match is 23% (case_type=New) — rate mismatch 65% vs 23%. Grid cell likely defines 23% and 65% as TP-only for MAHARASHTRA non-Mumbai cluster; processor is incorrectly generating Comp rows. |

### PCVTAXI_ELECTRIC — Issue Breakdown (87.6% fwd / 89.3% rev)

After fixes: `Car`=`E- Taxi` comparator equivalence + `model="!=Maruti->Eeco,Omni"` column config + `model` column-config fallback in `process_cv_grid.py`.

**Rate mismatches (80 total = 40 RTOs × 2 policy types)**

| Category | RTOs | Description |
|---|---|---|
| UP-WEST M&M rows | UP11–UP93 (40 RTOs) | gen=0% (M&M specific row from `M&M:0%,Others:48%`) vs man=48% — manual has no M&M-specific 0% row; manual only has the 48% Others row |
| WB non-Kolkata rate | WB08/11–14/19–20/22 (8 RTOs) | gen=10% (WESTBENGAL cluster rate) vs man=15% — grid=`10%` but manual expects 15% |

**Criteria diffs (283 total, rate correct)**

| Category | RTOs | Description |
|---|---|---|
| od_discount missing | AP09–AP28, RJ01–RJ51 | gen=`N/A` vs man=`0-75` (AP) / `0-70` (RJ) — cross-segment od_discount gap |
| case_type (No Biz clusters) | AS01–AS34 (Assam), GA01–GA12 (Goa) | gen=`N/A` vs man=`New` — grid=`No Biz`/`50%` but manual has specific case_type |
| make+years (Decline clusters) | DL01–DL53, HR26/38/51/55/72/87/98 (NCR/Haryana) | gen=`N/A` vs man=`MARUTI`; years gen=`N/A` vs man=`5.01-99` — grid=`Decline` but manual has Maruti/TATA specific rows |

### PCVTAXI<=1000CC — Issue Breakdown (88.2% fwd / 83.8% rev)

After fixes: `Car`=`Taxi` comparator equivalence (extended frozenset) + `model="!=Maruti->Eeco,Omni"` column config + `zd_nzd` Yes/No fix. Match rate progression: 0% → 88.0% (after model fix) → 88.2% (after zd_nzd fix).

| Category | Fwd | Description |
|---|---|---|
| DL/HR/UP make-specific rows | 91 rate miss | gen=30% vs man=35% (Comp/MARUTI) or 40% (TP/MARUTI+TATA) — manual has higher-rate make-specific rows that generated doesn't produce |
| WB RTOs rate mismatch | 17 rate miss | gen=35% vs man=54% Comprehensive — rate gap in grid vs manual |
| TR RTOs rate mismatch | 8 rate miss | gen=45% vs man=25%/35% with `od_discount: N/A vs 0-70` on Comprehensive |
| od_discount criteria diffs | 249 criteria | BR/JH/OD/OR RTOs: gen=`N/A` vs man=`0-70` on Comprehensive — cross-segment od_discount gap |
| MH case_type diffs | 20 criteria | gen=`Used,Renewal,Renewal Breakin` vs man=`N/A` for MH RTOs at 65% |

### PCVTAXI>1000CC — Issue Breakdown (57.5% fwd / 51.6% rev)

After fix: `model="!=Maruti->Eeco,Omni"` column config (same as PCVTAXI<=1000CC). Segment has additional issues specific to the >1000CC grid data.

| Category | Fwd | Description |
|---|---|---|
| AS RTOs make-specific rows | ~66 rate miss | gen=0% vs man=25%/30% — manual only has make-specific rows for AS (KIA/MAHINDRA/MARUTI/TATA/TOYOTA); generated has no make-specific rows so produces no match |
| DL/HR/UP fuel type split | ~120+ rate miss | gen splits by fuel type (CNG=20%, Petrol=20%) vs manual has all fuel types combined at 35%/40% — structural mismatch in how fuel types are grouped |
| BR TP rate mismatch | ~12 rate miss | gen=30% vs man=45% Third Party |
| BR Comp od_discount rate miss | ~50 rate miss | gen=30% vs man=35% Comprehensive — `od_discount: N/A vs 0-70` causes rate mismatch |
| od_discount criteria diffs | 987 criteria | Same cross-segment BR/JH/OD/OR/TR pattern |

### SCV <2450 GVW New — Issue Breakdown (83.8% fwd / 81.5% rev)

After fixes:
- `GROSS_WEIGHT_RANGE_EQUIVALENCES` added to comparator — treats `"0-2450"`, `"0-2000"`, `"2001-2450"` as identical. Cleared dominant criteria diff (forward 0% → 83.8%).
- `LEGACY_RTO_CODES` added to `select_district_mapper.py` — explicitly allows UP04/05/06/07/09/10 through the `STATE_TO_RTO_PREFIX` prefix filter for UTTARAKHAND. Reverse "Not in Generated" went from 20 → 0.

**Forward rate mismatches (70 total = 35 RTOs × 2 policy types)**

| Category | RTOs | Description |
|---|---|---|
| Manipur RTOs (MN) | MN01–MN09 (9 RTOs) | gen=0% vs man=25%. Cause: generated has `MARUTI SUZUKI->SUPER CARRY` model-specific row at 0%; manual has no such model-specific row (only a general 25% rate row) |
| AS25 | AS25 (1 RTO) | gen=0% vs man=30%. Same root cause — `MARUTI SUZUKI->SUPER CARRY` row at 0% vs manual's general 30% |
| Odisha RTOs | OD02, OD05, OD33, OR02, OR05 (5 RTOs) | gen=TATA at 0% vs man=`!=TATA` at 35% — TATA-specific row generated at 0% but manual only has "all except TATA" at 35% |
| Uttarakhand Dehradun | UA07, UK07, UP07 (3 RTOs) | gen=TATA at 40% vs man=N/A at 35% — Dehradun RTOs included in UK1 sub-cluster (TATA 40%) but manual has DEHRADUN cluster rate 35% (no TATA restriction). UP07 newly included after LEGACY_RTO_CODES fix. |
| WB non-Kolkata | WB08, WB11–14, WB19, WB20, WB22 (8 RTOs) | gen=MAHINDRA at 40% vs man=`!=TATA` at 25% — make mismatch + wrong rate |

**Forward criteria diffs (398 total, rate correct)**

| Category | Count | Description |
|---|---|---|
| make: gen=`MAHINDRA` vs man=`MAHINDRA,TATA` | ~200 | AP and other clusters — manual combines MAHINDRA+TATA in one row; generated produces separate per-make rows |
| make: gen=`N/A` vs man=`MAHINDRA` | ~20 | AN (Andaman) RTOs |
| `od_discount` not populated | ~50 | AP Comp rows: gen=`N/A` vs man=`0-75` — cross-segment known issue |

**Reverse not in generated: 0 (FIXED)**

Previously 20 rows missing: UP04, UP05, UP06, UP09, UP10 (Uttarakhand legacy UP-prefix codes not passing the `STATE_TO_RTO_PREFIX` filter). Fixed by adding `LEGACY_RTO_CODES` allowlist to `select_district_mapper.py`.

### LCV 3.5-7.5T — Issue Breakdown (20.4% fwd / 38.4% rev)

Generated rows: 265 | Manual RTOs: 1470

| Category | Fwd | Rev | Description |
|---|---|---|---|
| TATA/ASHOK,TATA make-specific rows vs manual N/A | ~460 rate miss | ~0 | Generator produces TATA-only rows and ASHOK+TATA age-banded rows (years=0-5) across almost all RTOs; manual has a single N/A-make row at a different rate. Generated rows match 0% (or a different rate) vs manual's N/A-make rate. Dominant root cause of forward rate mismatches. |
| AS RTOs (Assam) policy_type + rate mismatch | ~46 rate miss | ~46 rev rate miss | gen=`Third Party` at 30%, man=`Comprehensive` at 25%. Policy type AND rate both wrong for ~23 Assam RTOs. The ASSAM cluster cell in the LCV 3.5-7.5T column likely encodes Comp-only at 25%, but generated is producing TP rows at 30% (cluster's general rate). |
| BR/JH RTOs rate mismatch | ~32 rate miss | ~32 rev rate miss | gen=0% (TATA-specific row at 0%) vs man=5% (TP at 5%). Manual has no TATA-specific row; only a N/A-make row at 5%. Generated TATA rows at 0% can't match. |
| GJ RTOs rate mismatch | ~80 rate miss | ~0 | gen=35% (or 40%) vs man=30% (or 45%) depending on cluster; gen=0% for GJ01/18/27/38 (Decline clusters) vs man=30%. TATA-specific rows at 0% don't match manual's general rate rows. |
| AP/select cluster policy_type mismatch (zero-rate rows) | ~20 rate miss | ~0 | gen=`Third Party` (TP produced from Comp via TP-derivation) at regional rate vs manual=`Third Party` at 0%. Generated TATA row at non-zero rate selected as best match vs manual 0%-TP. |
| make + years criteria diffs (rate correct at 0%) | ~2800 criteria | ~0 | Generated TATA/ASHOK,TATA rows at 0% find manual's 0%-TP row as rate match but differ on make (gen=`TATA` or `ASHOK,TATA` vs man=`N/A`) and years (gen=`0-5`/`5.01-99` vs man=`N/A`). Structural: generator over-splits what manual stores as a single no-business row. |
| od_discount not populated | ~500 criteria | ~500 rev criteria | gen=`N/A` vs man=`0-75`/`0-80` for AP/GJ/KA Comprehensive rows — cross-segment known issue (pattern #4). Rates correct. |
| case_type criteria diff | ~200 criteria | ~200 rev criteria | AP sub-clusters: gen=`N/A` vs man=`New` on Comprehensive rows at 25%. Cross-segment pattern. |
| Reverse policy_type mismatch (generated=Comp, manual=TP at 0%) | 0 | ~460 rev rate miss | Manual has `Third Party` at 0% for clusters where generated produces only `Comprehensive` rows. Generated Comp rows at a positive rate can't match manual's TP at 0%. |

**Root cause summary**: Two dominant problems:
1. **Make-specific row over-generation** — Generator splits clusters into TATA-only and ASHOK+TATA age-banded rows; manual uses a single N/A-make row. Fix: review LCV 3.5-7.5T grid cells — if TATA:X% / Others:Y% style, the TATA-specific mapping entries may be wrong or the cell should map to N/A-make.
2. **Policy type mismatch** — Generator derives TP from Comp for all clusters; several clusters (AS Assam, etc.) are Comp-only in the manual. Fix: check `complex_cell_value_mapping.json` entries for those cluster cells — likely need `"policy_type": "Comprehensive"` to prevent TP derivation.

### PCV(2W) — Issue Breakdown (99.6% fwd / 99.6% rev)

After fix: `Bike`=`Two Wheeler` comparator equivalence (frozenset). Match rate: 0% → 99.6%.

| Category | Count | Description |
|---|---|---|
| GA RTOs od_discount | 12 criteria | GA01–GA12: gen=`N/A` vs man=`0-70` on Comprehensive at 50% — same cross-segment od_discount pattern. Rates correct. |

### PCV 3W Others (Diesel) — Issue Breakdown (32 total)

Forward match rate: **92%** (after seating_capacity fix). Reverse match rate: **87.8%**.

| Category | Count | Description |
|---|---|---|
| WB RTOs rate mismatch | 16 | WB08, WB11, WB12, WB13, WB14, WB19, WB20, WB22 — gen=`0%` vs man=`20%`, years gen=`N/A` vs man=`0-10` |
| `case_type` criteria diff | ~120 | gen=`Used,Renewal,Renewal Breakin` vs man=`New` (TG/TS RTOs) or gen=`N/A` vs man=`New` (AP/AR/BR/JH/TN RTOs) — rate correct |
| `od_discount` not populated | ~22 | gen=`N/A` vs man=`0-75` (AP/TG/TS RTOs on Comprehensive) — cross-segment known issue |
| UP/RJ BAJAJ make rows missing | ~18 | gen=`N/A` vs man=`BAJAJ` (UP15, UP25, UP35, UP70, UP77, UP78, UP80, RJ47, RJ52) |
| `Auto` vs `Auto Rickshaw` | 4 | vehicle_sub_type: gen=`Auto` vs man=`Auto Rickshaw` (UP32, UP41) |

## Known Issues / Patterns

1. **KA19 rate mismatch**: Appears across multiple segments. Generated has 0% or lower rate than manual. Needs investigation — likely a parsing issue for KA19 specifically.

2. **WB08-WB22 rate mismatch (GCV 3W New only)**: Generated=20%, Manual=17%. These are West Bengal RTOs outside Kolkata. Needs investigation.

3. **KA RTOs Third Party mismatch (GCV 3W Electric)**: Generated=45%, Manual=55%. 16 Karnataka RTOs off by 10% on TP only. Comp rates match at 45%.

4. **od_discount criteria diff**: Generated has N/A, Manual has "0-65/70/75/80". Appears for AP/GJ/KA/RJ/TN/TG/TS RTOs on Comprehensive policy. Cross-segment pattern — `od_discount` not being populated in generated output. Rate is correct.

5. **Make structural difference (GCV 3W Old)**: Generated creates separate rows for BAJAJ and PIAGGIO (each 12%), Manual has one combined row with "BAJAJ,PIAGGIO" at 12%. Rates correct, just structural.

6. **WB15-WB98 policy_type mismatch (PCV 3W Petrol/CNG Old)**: Generated emits `Third Party` rows, manual has `Comprehensive`. Rate 31% is correct. This is a policy_type classification issue for West Bengal non-Kolkata RTOs.

7. **HR/UP BAJAJ make rows missing (PCV 3W Petrol/CNG Old)**: Grid has BAJAJ-specific rows for HR and UP RTOs but processor is not generating them — the make-specific rule isn't being picked up from the grid cell. Generated falls through to the general (N/A make) rule instead.

8. **TN20 rate mismatch**: Generated=55%, Manual=9%. The grid cell `TN10:55%,...,TN20:55%` assigns 55% to TN20 but the master has 9%. This is a grid data accuracy issue.  Note: The same cell contains `TN22` which is an invalid RTO code (silently filtered out). TN22 was suspected to be a typo for TN02 (Chennai) but master shows TN02 at 0% for this segment, so reverting — left as-is.

9. **SCOOTERS vs SCOOTER make normalisation**: Generated outputs `SCOOTERS` (as in `SCOOTERS INDIA LIMITED`) but manual uses `SCOOTER`. Minor make normalisation gap.

10. **Auto vs Auto Rickshaw vehicle_sub_type**: Generated outputs `Auto`, manual expects `Auto Rickshaw`. Affects UP32 and UP41.

11. **WB RTOs rate mismatch (PCV 3W Others Diesel)**: Generated=0%, Manual=20% for WB08, WB11, WB12, WB13, WB14, WB19, WB20, WB22. Manual has `years=0-10` but generated has `N/A`. The grid likely has a `0-10 yrs = 20%` rule for these WB non-Kolkata RTOs that isn't being picked up from the grid cell.

12. **PCV 3W Electric vehicle_sub_type mismatch**: `cv_column_mapping.py` has `PCV_3W_ELECTRIC = "Auto,ERICKSHAW,ECART"` but manual uses `E-Rickshaw` (most clusters) or `Auto Rickshaw` (DL/HR/UP clusters). This is the dominant cause of all 827 issues in PCV 3W Electric. Requires either updating the column config or splitting the segment into sub-type-specific rules.

13. **PCV 3W Electric rate gaps**: Independent of issue #12, several cluster rates are wrong: AS RTOs gen=0% vs man=48%; DL RTOs gen=60% vs man=30%; HR RTOs gen=30% vs man=55%; UA/UK/UP RTOs gen=50% vs man=60%; KA19 gen=20% vs man=5%.

14. **School Bus 18-36 MH non-Mumbai policy_type**: For 34 MH RTOs (MH07–MH50), generated outputs `Comprehensive` rows at 23% and 65% but manual only has `Third Party` at those rates. Additionally, the manual has a `Comprehensive` 65% row (case_type=N/A) that the generator isn't producing (it produces Comp at 23% with case_type=New instead). Root cause: the MAHARASHTRA cluster cell for this segment likely defines 23% and 65% as Third Party only; the cell mapping entry needs review.

## Fixes Applied (session history)

| Date | File | Fix |
|---|---|---|
| 2026-03-15 | `process_cv_grid.py` | Added `_copy_dynamic_attrs` helper — copies `_fuel_type`, `_vehicle_sub_type`, `_vehicle_cc`, `_gross_weight`, `_specific_rto_codes`, `_city_inclusion`, `_select_district` from source Comp `ParsedRule` to derived TP rule. 10 TP construction sites patched. Without this, TP rows ignored mapping-level overrides and fell back to column config defaults. |
| 2026-03-15 | `complex_cell_value_mapping.json` | Removed incorrect `"fuel_type": "Petrol,CNG"` override from `Old|1 - 10 Yrs|Petrol;CNG:65%` entry. The `Petrol;CNG` in the key is column context only (column header), not a fuel_type restriction. Both Comp and TP rows now correctly use the column config default `CNG,LPG,Petrol,Petrol/CNG,Petrol/LPG`. |
| 2026-03-15 | `compare_rto_v3.py` | Updated `main()` to auto-select latest `CV_Grid_*_enriched.xlsx` from `cv/output/` when `--generated` not specified. Eliminates hardcoded filename failures after regeneration. |
| 2026-03-15 | `cv_column_mapping.py` | Removed incorrect `seating_capacity: "1-6"` from `PCV 3W Others (Diesel)` and `PCV 3W Electric` column configs. Manual file has `N/A` for seating capacity on these segments. Fix raised PCV 3W Others (Diesel) forward match rate from 0% → 92% (cleared 2,756 false criteria mismatches). |
| 2026-03-15 | `compare_rto_v3.py` | Added `VEHICLE_SUB_TYPE_EQUIVALENCES` class variable + `_normalize_vehicle_sub_type_for_comparison()` method to `RTOComparatorV3`. Treats `"Bus"` and `"School Bus"` as identical during comparison. Applied in `_compare_criteria()` alongside existing make and case_type normalization. Effect: School Bus <18 forward match rate 0% → 100% (2,946 false criteria diffs cleared). |
| 2026-03-16 | `cv_column_mapping.py` | Changed `VEHICLE_SUB_TYPES["STAFF_BUS"]` from `"Bus"` → `"Contract Bus Staff"`. The old value `"Bus"` shared the School Bus equivalence frozenset, causing all Staff Bus rows to normalize to `"Bus|School Bus"` and fail comparison against manual's `"Staff Bus"`. New value is distinct from the School Bus set. Raised Staff Bus >18 forward match from 0% → 81.7%. |
| 2026-03-16 | `compare_rto_v3.py` | Added `frozenset(["Contract Bus Staff", "Staff Bus"])` to `VEHICLE_SUB_TYPE_EQUIVALENCES` — maps generated `"Contract Bus Staff"` to manual `"Staff Bus"` in comparator only. |
| 2026-03-16 | `compare_rto_v3.py` | Added `frozenset(["Car", "E- Taxi"])` to `VEHICLE_SUB_TYPE_EQUIVALENCES` — generated PCV_TAXI uses `"Car"` (shared constant), manual uses `"E- Taxi"` for PCVTAXI_ELECTRIC. User confirmed equivalence. |
| 2026-03-16 | `process_cv_grid.py` | Added column-config fallback for `model` field: `model = parsed_rule.model or column_config.get('model')`. Previously `model` had no fallback, so column-level defaults (like a global model exclusion) were impossible. No other segment currently uses this — the fallback returns `None` everywhere else. |
| 2026-03-16 | `cv_column_mapping.py` | Added `"model": "!=Maruti->Eeco,Omni"` to `PCVTAXI_ELECTRIC` column config. This global model exclusion applies to every row in the segment (including both rules from `M&M:0%,Others:48%` cells) and matches the ICICI Master where all 3030 rows carry this model value. Raised PCVTAXI_ELECTRIC forward match from 0% → 87.6%. |
| 2026-03-16 | `compare_rto_v3.py` | Extended `frozenset(["Car", "E- Taxi"])` → `frozenset(["Car", "E- Taxi", "Taxi"])`. Manual for PCVTAXI<=1000CC and PCVTAXI>1000CC uses `"Taxi"`; adding it to the existing set clears vehicle_sub_type mismatch for both segments without touching generated output. |
| 2026-03-16 | `cv_column_mapping.py` | Added `"model": "!=Maruti->Eeco,Omni"` to both `PCVTAXI<=1000CC` and `PCVTAXI>1000CC` column configs — same exclusion as PCVTAXI_ELECTRIC. Raised PCVTAXI<=1000CC forward match from 0% → 88.0%. |
| 2026-03-16 | `cell_value_parser.py` | Changed `zd_nzd` output from internal terminology to uploader values: `"ZD"` → `"Yes"`, `"NZD"` → `"No"`. Lines 554–558. Manual file uses `Yes`/`No`; generated was emitting `ZD`/`NZD`. |
| 2026-03-16 | `complex_cell_value_mapping.json` | Updated all 5 entries with `zd_nzd` values: `"NZD"` → `"No"` and `"ZD"` → `"Yes"`. Affected entries: `NZD:25%`, `Old\|Maruti\|ZD:40%`, and 3 `Comp\|New\|ASHOKLEYLAND;TATAMOTORS\|ZD:...` entries. |
| 2026-03-16 | `compare_rto_v3.py` | Added `frozenset(["Bike", "Two Wheeler"])` to `VEHICLE_SUB_TYPE_EQUIVALENCES` — generated PCV(2W) uses `"Bike"`, manual uses `"Two Wheeler"`. Raised PCV(2W) forward match from 0% → 99.6%. |
| 2026-03-16 | `compare_rto_v3.py` | Added `GROSS_WEIGHT_RANGE_EQUIVALENCES` class variable + `_normalize_gross_weight_for_comparison()` method. Applied in `_compare_criteria()` for `gross_weight` field. First entry: `frozenset(["0-2450", "0-2000", "2001-2450"])` — generated SCV <2450 GVW emits `"0-2450"` but ICICI Master uses two sub-bands `"0-2000"` and `"2001-2450"`. Raised SCV <2450 GVW New forward match from 0% → 83.8%. |
| 2026-03-16 | `select_district_mapper.py` | Added `LEGACY_RTO_CODES` dict and applied it in `get_rto_codes_for_districts()`. Uttarakhand was carved out of UP in 2000; six districts (UP04=UDHAM SINGH NAGAR, UP05=CHAMOLI, UP06=PAURI GARHWAL, UP07=DEHRADUN, UP09=UTTARKASHI, UP10=HARIDWAR) still carry UP-prefixed RTO codes in the master. These were silently dropped by the `STATE_TO_RTO_PREFIX["UTTARAKHAND"] = ["UK", "UA"]` filter. Added an exact allowlist `{"UP04","UP05","UP06","UP07","UP09","UP10"}` instead of adding `"UP"` as a prefix (which would risk leaking actual Uttar Pradesh codes). SCV <2450 GVW New reverse "Not in Generated" 20 → 0. |

## Next Steps

- Run comparisons for remaining segments (PCV 3W New, SCV <2450 GVW Old, SCV >=2450 GVW New/Old, LCV 7.5-12T, all MHCV segments)
- LCV 3.5-7.5T: Investigate TATA/ASHOK,TATA make-specific row over-generation — review `complex_cell_value_mapping.json` entries for each cluster cell; if grid says "Decline" or a flat %, the TATA-specific rows should not be generated
- LCV 3.5-7.5T: Fix AS Assam policy_type — generated=TP at 30%, manual=Comp at 25%; review ASSAM cluster cell mapping entry and add `"policy_type": "Comprehensive"` to prevent TP derivation
- LCV 3.5-7.5T: Fix BR/JH 0% TATA rows vs manual 5% N/A rows — same root cause as make over-generation above
- LCV 3.5-7.5T: Fix GJ rate mismatches (35% vs 30%, 40% vs 45%) after make-specific rows are resolved
- SCV <2450 GVW New: Investigate Manipur (MN) + AS25 rate mismatch — `MARUTI SUZUKI->SUPER CARRY` model row at 0% generated but not in manual; likely a "Decline" cluster grid cell being incorrectly parsed
- SCV <2450 GVW New: Investigate OD/OR TATA-specific rows — gen=TATA 0% vs man=`!=TATA` 35%
- SCV <2450 GVW New: Investigate WB non-Kolkata MAHINDRA rate (gen=40% vs man=25%)
- SCV <2450 GVW New: Fix make diff gen=`MAHINDRA` vs man=`MAHINDRA,TATA` (AP and other clusters should combine both makes in one row)
- Investigate KA19 rate mismatch root cause (recurring across GCV 3W New, GCV 3W Electric, School Bus 18-36, PCV 3W Electric, School Bus >36)
- Investigate WB RTOs rate mismatch in GCV 3W New
- Investigate KA Third Party 10% gap in GCV 3W Electric
- Fix WB15-WB98 policy_type issue (Third Party vs Comprehensive) in PCV 3W Petrol/CNG Old
- Fix HR/UP BAJAJ make-specific row generation
- Investigate WB RTOs 0% vs 20% rate mismatch in PCV 3W Others (Diesel) — `years=0-10` rule not being generated
- Consider populating `od_discount` in generated output
- Fix `SCOOTERS` → `SCOOTER` make normalisation
- Fix `Auto` → `Auto Rickshaw` vehicle_sub_type normalisation
- Fix PCV 3W Electric vehicle_sub_type (issue #12) — update `PCV_3W_ELECTRIC` in column config to `E-Rickshaw`, with separate handling for DL/HR/UP clusters that expect `Auto Rickshaw`
- Fix PCV 3W Electric rate gaps (issue #13) — investigate AS/DL/HR/UA/UK/UP cluster grid cells
- Fix School Bus 18-36 MH non-Mumbai policy_type (issue #14) — review MAHARASHTRA cluster cell mapping entry in `complex_cell_value_mapping.json`
- PCVTAXI_ELECTRIC: Investigate WB non-Kolkata rate (gen=10% vs man=15%) — grid says `10%` for WESTBENGAL but manual has 15%
- PCVTAXI_ELECTRIC: UP-WEST M&M:0% rows — manual has no 0% row for M&M; assess whether the M&M 0% rule should be dropped or kept as needs_review
- PCVTAXI<=1000CC: Investigate DL/HR/UP make-specific row generation (MARUTI at 35%, MARUTI+TATA at 40%) — grid has these rows but processor doesn't generate them
- PCVTAXI<=1000CC: Investigate WB RTOs rate gap (gen=35% vs man=54% Comp)
- PCVTAXI<=1000CC: Investigate TR RTOs rate mismatch (gen=45% vs man=25%/35%)
- PCVTAXI>1000CC: Investigate AS RTOs — manual has only make-specific rows (no generic); need to add make-specific row generation for KIA/MAHINDRA/MARUTI/TATA/TOYOTA
- PCVTAXI>1000CC: Investigate DL/HR/UP fuel type split — gen produces separate CNG/Petrol rows at 20% vs manual's combined all-fuel row at 35%/40%
- PCVTAXI>1000CC: Investigate BR TP rate (gen=30% vs man=45%)
