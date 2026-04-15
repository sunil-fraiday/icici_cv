# Select District Handling — Reference Guide

This document explains end-to-end how "Select District" cell values in the CV Grid are resolved to
specific RTO codes.  It covers all four resolution paths, every constant that drives them, and the
known limitations.

---

## Table of Contents

1. [What is "Select District"?](#1-what-is-select-district)
2. [When is Select District triggered?](#2-when-is-select-district-triggered)
3. [Resolution Paths Overview](#3-resolution-paths-overview)
4. [Path 1 — Mapping Specific RTOs (`_specific_rto_codes`)](#4-path-1--mapping-specific-rtos)
5. [Path 2 — City Inclusion (`_city_inclusion`)](#5-path-2--city-inclusion)
6. [Path 3 — Select District Flag (`_select_district`)](#6-path-3--select-district-flag)
7. [Path 4 — Legacy `is_select_district` (parser-driven)](#7-path-4--legacy-is_select_district)
8. [Select District Sheet Lookup (`find_matching_condition`)](#8-select-district-sheet-lookup)
9. [Expanded Sheet Lookup (`get_districts_from_expanded`)](#9-expanded-sheet-lookup)
10. [District → RTO Code Pipeline (`get_rto_codes_for_districts`)](#10-district--rto-code-pipeline)
11. [City Sub-Cluster Resolution (`CITY_SUB_CLUSTER_RTO_MAP`)](#11-city-sub-cluster-resolution)
12. [NCR DL / Non-DL Splitting](#12-ncr-dl--non-dl-splitting)
13. [Constants Reference](#13-constants-reference)
14. [Known Limitations](#14-known-limitations)

---

## 1. What is "Select District"?

CV Grid cells normally hold a simple commission percentage (e.g., `30%`) or a rule with make/age
qualifiers (e.g., `TATA:35%,OTHERS:28%`).  For some states the insurer wants **different rates for
different districts within the same state cluster**.  The cell value then says `Select District`
(sometimes with a sub-cluster tag like `GJ1:45%,GJ2|TATA|AL:45%,OTHERS:0%`), and a separate lookup
table tells us which districts fall under that tag.

---

## 2. When is Select District triggered?

There are **two independent triggers** checked for every parsed rule:

### Trigger A — Mapping flag (from `complex_cell_value_mapping.json`)
The JSON mapping for the cell can set any of three attributes on the `ParsedRule` object:

| Attribute | Meaning |
|---|---|
| `_specific_rto_codes` | Hard-coded list of RTO codes (e.g. `["KA01","KA02"]`) |
| `_city_inclusion` | Named city or `"Others"` (e.g. `"Nadia"`, `"Pune"`) |
| `_select_district` | Boolean `True` — trigger Select District sheet lookup |

These are checked first (lines 1602–1719 in `process_cv_grid.py`), in priority order:
`_specific_rto_codes` → `_city_inclusion` → `_select_district`.

### Trigger B — Cell text / parser flag (legacy path)
After the mapping paths are all exhausted, the code checks:

```python
is_select_district = 'select district' in rule_raw_lower or rule.rto_sub_cluster is not None
```

This fires when:
- The raw cell value literally contains the text `"select district"`, OR
- The cell parser set `rule.rto_sub_cluster` (e.g., to `"GJ1"`, `"WB2"`, `"HR1"`, `"NON-DL"`).

---

## 3. Resolution Paths Overview

```
Cell value parsed
      │
      ├─ Path 1: _specific_rto_codes set?  ──►  Use those exact RTO codes (filtered to cluster)
      │
      ├─ Path 2: _city_inclusion set?
      │          │
      │          ├─ value == "Others"  ──►  Cluster RTOs minus all named-city codes
      │          ├─ city in CITY_SUB_CLUSTER_RTO_MAP  ──►  Hardcoded RTO list
      │          └─ not in map  ──►  SelectDistrictMapper.get_rto_codes_for_districts()
      │
      ├─ Path 3: _select_district == True?
      │          │
      │          ├─ Try SelectDistrictSheet lookup (get_districts_for_condition)
      │          │     found?  ──►  get_rto_codes_for_districts()
      │          └─ not found + rto_sub_cluster?  ──►  Expanded sheet lookup
      │                                                  get_districts_from_expanded()
      │
      └─ Path 4 (legacy): "select district" text OR rto_sub_cluster set?
                 │
                 ├─ Try SelectDistrictSheet lookup
                 │     found?  ──►  get_rto_codes_for_districts() (cluster-filtered)
                 └─ not found + rto_sub_cluster?  ──►  Expanded sheet lookup
```

---

## 4. Path 1 — Mapping Specific RTOs

**File**: `process_cv_grid.py` lines 1602–1614

The `complex_cell_value_mapping.json` entry for the cell sets `_specific_rto_codes` to a list of
explicit RTO codes.  These codes are intersected with the cluster's known codes; if any match they
are used directly.  If none match (unusual) the hard-coded list is still used as-is.

**When used**: Cells where a handful of specific RTO codes have an exceptional rate that can't be
derived from district names (e.g., specific MH/KA metro codes).

---

## 5. Path 2 — City Inclusion

**File**: `process_cv_grid.py` lines 1617–1666

The mapping sets `_city_inclusion` to a comma-separated city string or the special value `"Others"`.

### Named city
1. Split on commas to get individual city names.
2. For each city look up `CITY_SUB_CLUSTER_RTO_MAP[(cluster, city.lower())]`.
3. If found: use those codes (intersection with cluster RTOs).
4. If not found in `CITY_SUB_CLUSTER_RTO_MAP`: fall back to
   `SelectDistrictMapper.get_rto_codes_for_districts()` for each name.

### "Others"
1. Collect all RTO codes claimed by sibling rules that have a non-`Others` `_city_inclusion`.
2. `rto_codes = cluster_rto_codes − claimed_codes`.

---

## 6. Path 3 — Select District Flag

**File**: `process_cv_grid.py` lines 1669–1719

Only runs when `_select_district=True` AND neither `_specific_rto_codes` nor `_city_inclusion` is set.

```
SelectDistrictMapper.get_districts_for_condition(
    cv_column, rto_cluster, make, years, case_type
)
  ├─ found → get_rto_codes_for_districts(districts, rto_cluster)
  └─ not found AND rule.rto_sub_cluster set
         → SelectDistrictMapper.get_districts_from_expanded(
               cv_column, rto_cluster, sub_cluster, make=None
           )
               ├─ found → get_rto_codes_for_districts()
               └─ not found → needs_review = True
```

**Important**: `make=None` is always passed to `get_districts_from_expanded()`.  The `Make Model HP`
column in the expanded sheet is ignored (see [Known Limitations](#14-known-limitations)).

---

## 7. Path 4 — Legacy `is_select_district`

**File**: `process_cv_grid.py` lines 1771–1820

This is the original path before mapping files were introduced.  It runs **only** when none of the
three mapping attributes were set.

```python
is_select_district = 'select district' in rule_raw_lower or rule.rto_sub_cluster is not None
```

Sequence:
1. **Select District sheet** — `get_districts_for_condition(cv_column, rto_cluster, make, years, case_type)`.
2. If not found AND `rule.rto_sub_cluster` is set → **Expanded sheet** — `get_districts_from_expanded(make=None)`.
3. If found: `get_rto_codes_for_districts(districts, rto_cluster)`.
   Result is **additionally filtered** against `cluster_rto_codes` (the set of all RTO codes
   belonging to this cluster) to prevent sub-city leakage (e.g., Cuttack district codes must not
   appear in ODISHA rows).
4. If not found: mark `needs_review`.

---

## 8. Select District Sheet Lookup

**File**: `scripts/select_district_mapper.py` — class `SelectDistrictMapper`

### Data source
The **Select District** sheet inside the CV Grid Excel file itself.  Each column header encodes
conditions in patterns like:

| Column header | What it means |
|---|---|
| `Tractor New(TN)` | Tractor segment, New vehicles, Tamil Nadu |
| `LCV 7.5-12T(Karnataka (TATA age 4-10))` | LCV 7.5–12T, Karnataka, TATA make, age 4–10 |
| `SCV <2450 GVW OLD(UK1)` | SCV <2450 GVW, Old vehicles, Uttarakhand sub-cluster 1 |
| `MISC-DGVW<=7.5TON(CE)(Karnataka)` | Construction Equipment, Karnataka |

Each column's cells list the district names that belong to that condition.

### Loading (`_load_select_district_sheet`)
Parses every column header via `_parse_column_header()` into a `SelectDistrictCondition` dataclass:

```python
@dataclass
class SelectDistrictCondition:
    cv_column: str          # e.g., "LCV 7.5-12T"
    rto_cluster: str        # e.g., "KARNATAKA"
    make: Optional[str]     # e.g., "TATA MOTORS LTD" (None = any)
    age_range: Optional[str]  # e.g., "4-10"
    case_type: Optional[str]  # "New" or "Used,Renewal,Renewal Breakin"
    districts: List[str]    # district names from sheet cells
```

### Matching (`find_matching_condition`)
Scores every loaded condition against the query using a simple point system:

| Match | Points |
|---|---|
| CV column name (partial, space-stripped) | +10 |
| RTO cluster exact | +5 / partial +3 |
| Make match | +3 |
| Age range overlap | +2 |
| Case type overlap | +1 |

Minimum score to return a match: **15** (column + cluster must both match).

Exclusion-pattern makes (prefixed `!=`) match conditions with `make=None` (the "Others" branch).

---

## 9. Expanded Sheet Lookup

**File**: `scripts/select_district_mapper.py` — `get_districts_from_expanded()`

### Data source
`input/select district expanded.xlsx` (sheet: `Export`).  Columns:

| Column | Description |
|---|---|
| `Segment` | Segment code matching `CV_COLUMN_TO_SEGMENT` values |
| `RTO Cluster` | State/cluster name (space-normalized) |
| `RTO Sub Cluster` | Sub-cluster code like `WB1`, `GJ2`, `UP1-EAST` |
| `District` | District name |
| `Make Model HP` | **Ignored** — never used in production |

### Filtering steps
1. Strip `New`/`Old`/`Electric` suffix from CV column name.
2. Map CV column to segment string via `CV_COLUMN_TO_SEGMENT`.
3. Filter rows: `RTO Cluster == rto_cluster` (spaces removed).
4. Filter rows: `RTO Sub Cluster == sub_cluster` (normalized via `SUB_CLUSTER_NORMALIZATION`).
5. Filter rows: `Segment contains segment_string` (regex=False to handle parentheses safely).
6. (**Dead code**) if `make` param is given, filter by `Make Model HP` — but all callers pass `make=None`.
7. Return unique `District` values.

### Sub-cluster normalization (`SUB_CLUSTER_NORMALIZATION`)
Maps CV Grid-style names to expanded sheet format:

```
UP-EAST1  →  UP1-EAST
UP-EAST2  →  UP2-EAST
UP-WEST1  →  UP1-WEST
UP-WEST2  →  UP2-WEST
WB1, WB2, HR1, HR2, KA1, KA2, UK1, AP1, AP2  →  (identity)
```

---

## 10. District → RTO Code Pipeline

**File**: `scripts/select_district_mapper.py` — `get_rto_codes_for_districts()`

For each district name the following steps are tried in order:

```
1. CC_LOCATION_ALIASES   ── conceptual names like "For Mumbai Surrounding"
         ↓ not found
2. DISTRICT_NAME_CORRECTIONS   ── rename sheet-spelling to RTO master spelling
   (e.g. DEVBHUMIDWARKA → DWARKA, BELAGAVI → BELGAUM, MYSURU → MYSORE)
         ↓ apply corrections, strip trailing "only"
3. Exact match in district_to_rto (built from RTO_CITY column of RTO master)
         ↓ not found
4. Space-stripped exact match (district_nospace == key_nospace)
         ↓ not found
5. PO GRID MAPPING lookup (grid_to_rto index)
   — catches RTOs whose city name ≠ grid name (e.g. KA54 city="BANGALORE RURAL", grid="BANGALORE")
         ↓ not found
6. Space-split fallback
   — if district string contains spaces and all individual tokens each resolve to ≥1 RTO code,
     combine them (handles CC rules with space-separated city lists like "Udaipur Jodhpur")
         ↓ not found
   unmatched[] — warning logged
```

### State-prefix filtering
After collecting all candidate RTO codes, filter to only codes whose prefix matches the state:

```python
prefixes = STATE_TO_RTO_PREFIX.get(resolved_state)   # e.g. "GJ", ["UK","UA"], ["TS","AP"]
# + LEGACY_RTO_CODES allowlist (e.g. UP04-UP10 for UTTARAKHAND)
rto_codes = [c for c in rto_codes if any(c.startswith(p) for p in prefixes) or c in legacy_allowed]
```

Sub-cluster names (e.g. `"UP-EAST"`) are first resolved to their parent state via
`SUB_CLUSTER_TO_STATE` before the prefix lookup.

---

## 11. City Sub-Cluster Resolution

**File**: `process_cv_grid.py` — `CITY_SUB_CLUSTER_RTO_MAP` + `resolve_city_sub_cluster_rtos()`

For cells like `Nadia:0%,Midnapur:0%,Others:40%` (West Bengal) or `Darrang:0%,Others:40%` (Assam),
the city part of the condition is looked up in a hardcoded dict:

```python
CITY_SUB_CLUSTER_RTO_MAP = {
    ("WESTBENGAL", "nadia"):       ["WB51", "WB52"],
    ("WESTBENGAL", "midnapur"):    ["WB33", "WB34", "WB36"],
    ("WESTBENGAL", "birbhum"):     ["WB53", "WB54"],
    ("WESTBENGAL", "jalpaiguri"):  ["WB71", "WB72"],
    ("WESTBENGAL", "purulia"):     ["WB55", "WB56", "WB81"],
    ("ASSAM", "darrang"):          ["AS13"],
    ("ASSAM", "hojai"):            ["AS31"],
    ("ASSAM", "sonitpur"):         ["AS12", "AS32"],
    ("ASSAM", "nalbari"):          ["AS14"],
    ("ASSAM", "cachar"):           ["AS11"],
    ("ASSAM", "majuli"):           [],   # not in RTO master → needs_review
    ("NCR", "non-dl"):  ["HR26","HR38","HR51","HR55","HR72","HR87","HR98","UP14","UP16"],
}
```

Key is `(CLUSTER_UPPERCASE_NOSPACE, city_lowercase)`.

`Others` rule: set of cluster RTOs minus the union of all named-city codes in the same cell.

---

## 12. NCR DL / Non-DL Splitting

**File**: `process_cv_grid.py` lines 1748–1769

When `rule.rto_sub_cluster` is `"NON-DL"` or `"DL"`:

- **Non-DL**: look up `("NCR", "non-dl")` in `CITY_SUB_CLUSTER_RTO_MAP` → intersection with cluster.
- **DL**: inverse — all cluster RTOs *not* in the Non-DL set.

After a match `rule.rto_sub_cluster` is cleared so the legacy `is_select_district` path below does
not fire again.

---

## 13. Constants Reference

### `select_district_mapper.py`

| Constant | Purpose |
|---|---|
| `RTO_CLUSTER_ABBREV` | Maps 2-letter state codes to full names (`TN` → `TAMIL NADU`) |
| `DISTRICT_NAME_CORRECTIONS` | Renames Select District sheet spellings to RTO master spellings |
| `LEGACY_RTO_CODES` | Explicit UP-prefix codes that belong to Uttarakhand (`UP04`–`UP10`) |
| `CC_LOCATION_ALIASES` | Conceptual cluster names to RTO code lists (Mumbai, Pune, Nagpur) |
| `SUB_CLUSTER_TO_STATE` | Sub-cluster name → parent state (needed for prefix filtering) |
| `STATE_TO_RTO_PREFIX` | State name → RTO prefix(es) for filtering |
| `SUB_CLUSTER_RTO_CODES` | Hardcoded RTO lists for sub-clusters not in the expanded sheet (UP-EAST1) |
| `CV_COLUMN_TO_SEGMENT` | CV Grid column label → expanded-sheet segment code |
| `MAKE_NAME_EXPANDED` | Make name → canonical form used in expanded sheet (dead code path) |
| `SUB_CLUSTER_NORMALIZATION` | CV Grid sub-cluster format → expanded sheet format |

### `process_cv_grid.py`

| Constant | Purpose |
|---|---|
| `CITY_SUB_CLUSTER_RTO_MAP` | Hardcoded city → RTO codes for WB/Assam/NCR |
| `RTO_CLUSTER_NORMALIZATION` | Fixes spelling variants in cluster names from CV Grid |
| `CC_MANUFACTURER_TO_MAKE` | Maps CC sheet manufacturer strings to short make names |

---

## 14. Known Limitations

### GJ1 / GJ2 overlap (Gujarat sub-clusters)
Three Gujarat districts (BANASKANTHA=GJ08, AMRELI=GJ14, NAVSARI=GJ21) appear in **both** GJ1 and
GJ2 in the expanded sheet because the expanded sheet assigns sub-clusters at the make level.  With
`make=None` (always passed), these districts are returned for both sub-clusters, so both the GJ1 and
GJ2 rules generate rows for the same RTO codes.

**Decision**: Not fixed for now.  When the insurer provides a make-neutral district list this will
be resolved via majority-vote or explicit exclusion in the mapping.

### 7 uncovered Gujarat RTOs
GJ02, GJ18, GJ19, GJ26, GJ34, GJ38, GJ39 do not appear in the expanded sheet for GCV segments.
The `OTHERS:0%` rule in `complex_cell_value_mapping.json` is mapped to `rto_sub_cluster="GJ2"`, so
these seven RTOs get no commission rule at all.

### `Make Model HP` column is dead code
`get_districts_from_expanded()` has a `make` parameter and a corresponding filter (lines 427–429 in
`select_district_mapper.py`), but **all callers** pass `make=None`.  The column is loaded and
normalised but never used to filter rows.  This was a deliberate decision — the expanded sheet's
make-level sub-cluster assignment causes overlaps when `make=None`; adding make filtering would
produce different (potentially incorrect) results for "Others" make rules.

### Expanded sheet GJ1 and GJ2 source files are identical
Both `GJ1` and `GJ2` entries in the expanded sheet were derived from the same 8,658-row source file.
Any GJ-level district filtering relies entirely on the `RTO Sub Cluster` column values in that file.

### `SUB_CLUSTER_RTO_CODES["UP-WEST1"]` is empty
The UP-West1 sub-cluster placeholder has an empty list pending verification from the ICICI manual
file.  Rules referencing UP-WEST1 will fall through to the expanded sheet lookup.

---

## 15. Data Flow Diagram (Summary)

```
CV Grid cell  →  cell_value_parser.py  →  ParsedRule
                                              │
                              complex_cell_value_mapping.json
                              sets _specific_rto_codes / _city_inclusion / _select_district
                                              │
                               process_cv_grid.py dispatch
                              ┌───────────────┴───────────────┐
                       Mapping path                     Legacy path
                   (one of 3 mapping attrs)       ("select district" text
                                                   or rto_sub_cluster set)
                              │                              │
                  ┌───────────┴─────────────┐               │
          _specific_rtos  _city_inclusion  _select_district  │
                  │              │              │            │
           exact codes    CITY_SUB_CLUSTER   SelectDistrict  │
                          _RTO_MAP            Sheet lookup ──┤
                          OR                  │              │
                          SelectDistrict     found?  ─YES─►  │
                          Sheet/Expanded      NO↓            │
                          lookup            Expanded sheet   │
                                            lookup           │
                                              │              │
                                    get_rto_codes_for_districts()
                                              │
                              State-prefix filter + LEGACY_RTO_CODES
                                              │
                                         Final RTO codes
```
