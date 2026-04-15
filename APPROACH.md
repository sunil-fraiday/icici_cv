# CV Grid Processing — Approach & Design

This document describes the design decisions, data flow, and key components of the CV Grid processor (`process_cv_grid.py`).

---

## Overview

The CV Grid Excel file contains insurance commission rates for Commercial Vehicles (CV). Each row represents an RTO cluster/region and each column represents a vehicle segment. Cell values encode commission rates, sometimes with complex sub-rules (different rates by make, age, fuel type, etc.).

The processor converts this grid into a flat list of uploader rows — one row per (RTO code × policy type × criteria combination).

---

## Pipeline

```
CV Grid Excel
    |
    v
parse_column_config()      -- Extract column metadata (segment, fuel type, policy type, etc.)
    |
    v
parse_grid_cells()         -- For each cell, look up complex_cell_value_mapping.json
    |                         OR fall back to simple percentage parsing
    v
ParsedRule objects         -- Structured rule per cell value
    |
    v
map_rto_codes()            -- Expand cluster -> individual RTO codes (via rto_mapper.py)
    |
    v
expand_makes()             -- Expand make names to CFW make list (via cfw_make_mapper.py)
    |
    v
create_uploader_row()      -- Map ParsedRule fields to output column names
    |
    v
generate_tp_rules()        -- For Comprehensive rules, derive matching Third Party rules
    |
    v
Output files:
  *_enriched.xlsx           -- All rows with enrichment columns (_Column, _Row, etc.)
  *_Uploader_Pay-In.xlsx    -- Clean uploader format (Ready rows only)
  *_Needs_Review.xlsx       -- Rows flagged for human review
  *_Aggregated.xlsx         -- Rows collapsed by criteria (many RTO codes per row)
```

---

## Key Data Structure: ParsedRule

`ParsedRule` is a Python dataclass representing one insurance rule derived from a grid cell:

```python
@dataclass
class ParsedRule:
    commission_pct: float
    policy_type: str       # Comprehensive / Third Party / N/A
    case_type: str         # New / Used,Renewal,Renewal Breakin / N/A
    years: str             # Age range e.g. "1-10", "5.01-99"
    make: str              # Vehicle make or N/A
    model: str             # Vehicle model or N/A
    fuel_type: str         # Petrol / CNG / etc. or N/A
    # ... other standard fields
```

### Dynamic attributes (`_`-prefixed)

Beyond the standard dataclass fields, rules from `complex_cell_value_mapping.json` can set additional constraints via **dynamic `setattr`**:

| Attribute | Set by mapping field | Purpose |
|---|---|---|
| `_fuel_type` | `fuel_type` | Override column-default fuel type |
| `_vehicle_sub_type` | `vehicle_sub_type` | Restrict to specific sub-type (e.g. Auto Rickshaw) |
| `_vehicle_cc` | `vehicle_cc` | Restrict by CC/HP range |
| `_gross_weight` | `gross_weight` | Restrict by GVW range |
| `_specific_rto_codes` | `specific_rto_codes` | Pin rule to specific RTO codes within cluster |
| `_city_inclusion` | `city_inclusion` | Include/exclude specific city districts |
| `_select_district` | `select_district` | Flag for select-district rows |

These are set **outside** the dataclass constructor via `setattr(rule, '_field', value)` after loading from the mapping JSON.

---

## Third Party Rule Derivation

For every `Comprehensive` rule generated, a matching `Third Party` rule is created with the same commission rate and criteria. This happens in `generate_tp_rules()`.

### `_copy_dynamic_attrs` helper

When constructing a TP `ParsedRule` from a Comp rule, a new `ParsedRule(...)` object is created. The standard dataclass fields are copied explicitly in the constructor call. But the dynamic `_`-prefixed attributes (set via `setattr`) are **not** automatically copied.

The `_copy_dynamic_attrs` helper was added to fix this:

```python
def _copy_dynamic_attrs(source: ParsedRule, target: ParsedRule) -> None:
    for attr in (
        '_fuel_type', '_vehicle_sub_type', '_vehicle_cc', '_gross_weight',
        '_specific_rto_codes', '_city_inclusion', '_select_district',
    ):
        val = getattr(source, attr, None)
        if val is not None:
            setattr(target, attr, val)
```

This is called immediately after every `ParsedRule(...)` TP constructor call — there are **10 sites** in total (5 rule types × list-path and single-path code branches).

Without this, TP rows ignored mapping-level overrides for fuel_type, vehicle_sub_type, specific_rto_codes, etc., and fell back to column config defaults.

---

## complex_cell_value_mapping.json

Pre-built lookup: `exact cell text -> list of rule objects`.

### Why pre-built?
Complex cells like `TN10:55%,TN11:55%,TN12:55%,TN14:55%,TN20:55%,TN22:55%` cannot be parsed programmatically — they encode RTO-specific rates that need human interpretation and mapping to our standard RTO codes.

### Structure

```json
"Old|1 - 10 Yrs|Petrol;CNG:65%": [
  {
    "commission_pct": 65,
    "case_type": "Used,Renewal,Renewal Breakin",
    "years": "1-10",
    "comment": "Petrol;CNG in key is column context, not a fuel_type override"
  }
]
```

### Key rules for entries

1. **Key = exact cell text** — must match character-for-character (including semicolons, spaces, capitalisation)
2. **Fuel type in key ≠ fuel type restriction** — if the cell key contains `Petrol;CNG`, that's the column header context. Do NOT add `"fuel_type": "Petrol,CNG"` to the rule unless the rule genuinely restricts fuel type.
3. **`specific_rto_codes`** — use to pin a rule to exact RTO codes when the grid cell explicitly names them (e.g. `TN10:55%,...`). Always use valid RTO codes from the 1,470 master list.
4. **`comment`** — always add a comment explaining non-obvious decisions.

### Supported fields

`commission_pct`, `policy_type`, `case_type`, `years`, `make`, `model`, `fuel_type`, `specific_rto_codes`, `rto_sub_cluster`, `owner_type`, `zd_nzd`, `seating_capacity`, `vehicle_cc`, `gross_weight`, `vehicle_sub_type`, `city_inclusion`, `needs_review`, `comment`

---

## Column Config (cv_column_mapping.py)

`cv/config/cv_column_mapping.py` defines the static defaults applied to every row generated from a given column. Each entry maps a CV Grid column name to a dict of output fields:

```python
"PCV 3W Others (Diesel)": {
    "vehicle_type": "Passenger Carrying Vehicle",
    "vehicle_sub_type": "Auto",
    "gross_weight": None,
    "fuel_type": "Diesel",
    "case_type": "New,Used,Renewal,Renewal Breakin",
    "seating_capacity": None,   # None = N/A in output
}
```

### Key fields

| Field | Notes |
|---|---|
| `vehicle_type` | GCV / PCV / Misc |
| `vehicle_sub_type` | e.g. Auto, Bus, Truck — from `VEHICLE_SUB_TYPES` constants |
| `gross_weight` | GVW range string (e.g. `"0-2450"`) or `None` |
| `fuel_type` | Comma-separated fuel types or `None` |
| `case_type` | New / Old / combined |
| `seating_capacity` | Seat range string (e.g. `"0-17"`) or `None` |
| `model` | Optional global model restriction for the segment (e.g. `"!=Maruti->Eeco,Omni"`). Applied via fallback in `create_uploader_row()` only when `parsed_rule.model` is `None`. |

### Common pitfall: seating_capacity

Only set `seating_capacity` when the manual file **genuinely restricts** rows by seat count (e.g. School Bus `0-17`, Staff Bus `19-999`, PCV Taxi `0-7`). For PCV 3W and GCV 3W segments the manual has `N/A` — setting a value here causes every generated row to fail criteria matching even when rates are correct.

> **Fix applied 2026-03-15**: `PCV 3W Others (Diesel)` and `PCV 3W Electric` had `seating_capacity: "1-6"` incorrectly set. Removed (set to `None`). This raised PCV 3W Others (Diesel) forward match rate from 0% → 92%.

### Column config `model` field (global model restriction)

When a segment has a model restriction that applies to **every row** (not derived from the grid cell itself), set it as `"model"` in the column config. `create_uploader_row()` falls back to `column_config.get('model')` if `parsed_rule.model` is `None`.

**Example (PCVTAXI_ELECTRIC, PCVTAXI<=1000CC, PCVTAXI>1000CC — added 2026-03-16)**:

The ICICI Master has `model = "!=Maruti->Eeco,Omni"` on all rows for all three PCV Taxi segments. Adding it to each column config applies it to every generated row including:
- Simple cells like `50%` → single rule with `parsed_rule.model = None` → falls back to `"!=Maruti->Eeco,Omni"`
- Make-specific cells like `M&M:0%,Others:48%` → two rules, both with `parsed_rule.model = None` → both fall back to `"!=Maruti->Eeco,Omni"`
- TP rules derived from Comp rules → both go through `create_uploader_row()`, both get the fallback

The fallback only triggers if `parsed_rule.model` is `None`. If a mapping entry or cell parser explicitly sets a model, the column config default is NOT used.

### Common pitfall: vehicle_sub_type naming vs manual

`VEHICLE_SUB_TYPES` values are used verbatim in uploader output and must match what the upload system expects. However, the manual file may use different names for the same sub-type (e.g. `"Bus"` in generated vs `"School Bus"` in the manual).

**Do not change `VEHICLE_SUB_TYPES` values solely to match the manual** if it would break the upload format. Instead, add an entry to `VEHICLE_SUB_TYPE_EQUIVALENCES` in `compare_rto_v3.py` to absorb the naming difference in the comparator only.

> **Example (2026-03-15)**: `VEHICLE_SUB_TYPES["SCHOOL_BUS"] = "Bus"` but manual uses `"School Bus"`. Added `frozenset(["Bus", "School Bus"])` to `VEHICLE_SUB_TYPE_EQUIVALENCES`. School Bus <18 forward match rate: 0% → 100%.

> **Example (2026-03-16) — Staff Bus**: `VEHICLE_SUB_TYPES["STAFF_BUS"]` was changed from `"Bus"` → `"Contract Bus Staff"` because `"Bus"` already belonged to the School Bus frozenset, causing ALL Staff Bus rows to normalize to `"Bus|School Bus"` and never match manual's `"Staff Bus"`. Since the upload system expects `"Contract Bus Staff"`, this was a safe change. Then `frozenset(["Contract Bus Staff", "Staff Bus"])` was added to equivalences. Staff Bus >18 forward match rate: 0% → 81.7%.

> **Example (2026-03-16) — PCV(2W)**: `VEHICLE_SUB_TYPES["PCV_2W"] = "Bike"` but manual uses `"Two Wheeler"`. Added `frozenset(["Bike", "Two Wheeler"])` to `VEHICLE_SUB_TYPE_EQUIVALENCES`. PCV(2W) forward match rate: 0% → 99.6%.

> **Key constraint**: A value must appear in at most one frozenset. Sharing `"Bus"` across two frozensets would cause the first set to always win during normalization.

---

## Select District Mapper — Legacy RTO Codes

`select_district_mapper.py` resolves sub-cluster district lists to individual RTO codes. After looking up which districts belong to a sub-cluster, it filters the returned codes to only those matching the state's expected RTO prefix(es) (`STATE_TO_RTO_PREFIX`).

### Problem: legacy UP-prefix codes for Uttarakhand

Uttarakhand was carved out of Uttar Pradesh in 2000. Several Uttarakhand districts still carry **UP-prefixed RTO codes** in the RTO master alongside their standard UK*/UA* codes:

| RTO Code | District |
|---|---|
| UP04 | UDHAM SINGH NAGAR |
| UP05 | CHAMOLI |
| UP06 | PAURI GARHWAL |
| UP07 | DEHRADUN |
| UP09 | UTTARKASHI |
| UP10 | HARIDWAR |

`STATE_TO_RTO_PREFIX["UTTARAKHAND"] = ["UK", "UA"]` — the `UP*` codes don't match either prefix and were being silently dropped after district lookup.

### Fix: `LEGACY_RTO_CODES` allowlist

Rather than adding `"UP"` as a blanket prefix for UTTARAKHAND (which could accidentally include actual Uttar Pradesh codes if district names ever collide), an explicit allowlist was added:

```python
LEGACY_RTO_CODES: Dict[str, set] = {
    "UTTARAKHAND": {"UP04", "UP05", "UP06", "UP07", "UP09", "UP10"},
}
```

`get_rto_codes_for_districts()` now also allows a code through if it's in `LEGACY_RTO_CODES[state]`, regardless of prefix. Only these exact 6 codes are whitelisted — no broader UP namespace pollution.

**Effect (2026-03-16)**: SCV <2450 GVW New reverse "Not in Generated" went from 20 → 0. UP04–UP10 are now correctly included in UTTARAKHAND UK1 sub-cluster output.

---

## RTO Mapping

`rto_mapper.py` maps cluster names (e.g. "MUMBAI") to individual RTO codes (e.g. MH01, MH02, ...).

### Overrides applied

12 RTOs are moved to different clusters than the RTO master default, based on "GRID MAPPING working" column:

| RTO | Default Cluster | Override Cluster | Reason |
|---|---|---|---|
| MH06 | MAHARASHTRA | MUMBAI | Raigarh(MH) treated as Mumbai |
| PB65 | PUNJAB | CHANDIGARH | Mohali |
| TS07 | TELANGANA | HYDERABAD | K.V.Rangareddy |
| TS08 | TELANGANA | HYDERABAD | Medchal |
| TG09–TG14 | TELANGANA | HYDERABAD | Hyderabad district RTOs |
| UP29 | INVALID | LUCKNOW | Lucknow |
| UP35 | UP-EAST | KANPUR | Unnao |

---

## Make Mapping

`cfw_make_mapper.py` loads `cv/config/cfw_make_mapping.json` — a curated JSON that maps CV Grid make names (e.g. "TATA", "M&M") to the full list of CFW make name variants.

### Key curations
- **BAJAJ**: excluded BAJAJ/FORCE MOTORS, BAJAJ IMPLEMENTS PVT LTD
- **FORCE**: excluded GT FORCE, MANFORCE, MAN FORCE, BAJAJ/FORCE MOTORS
- **MAN**: excluded 80+ false matches (AMMANN, DHIMAN, etc.)
- **ACE**: excluded RACE, TERRA PACE, etc.

Grid make names like "M&M" → `MAHINDRA AND MAHINDRA` (and all CFW variants). The negation prefix `!=` in make values (e.g. `!=TATA MOTORS LTD,BHARAT BENZ`) means "all makes except these".

---

## Output Files

| File | Content | Use |
|---|---|---|
| `*_enriched.xlsx` | All generated rows + enrichment columns (`_Column`, `_Row`, `_Source`, etc.) | Comparison, debugging |
| `*_Uploader_Pay-In.xlsx` | Ready rows only, clean uploader format | Upload to system |
| `*_Needs_Review.xlsx` | Rows with `needs_review=True` or unmapped RTOs | Human review |
| `*_Aggregated.xlsx` | Rows collapsed — many RTO codes per row where criteria match | Compact view |

---

## Running the Processor

```bash
# Generate output for ALL segments (default)
python3 cv/scripts/process_cv_grid.py

# Generate output for specific segments only (added 2026-03-16)
python3 cv/scripts/process_cv_grid.py --segments "PCV 3W Petrol/CNG New,PCV 3W Electric,School Bus <18"

# Run comparison for a segment
python3 cv/scripts/compare_rto_v3.py --segment "PCV 3W Petrol/CNG Old"

# Run comparison for all segments
python3 cv/scripts/compare_rto_v3.py --all
```

Output goes to `cv/output/`. Comparison reports go to `cv/output/comparison_reports/`.

---

## Segment Filter (`--segments` option)

**Added: 2026-03-16**

`process_cv_grid.py` accepts an optional `--segments` CLI argument to limit processing to a specific subset of CV Grid columns. The default behaviour (no `--segments`) is unchanged — all 35 segments are processed.

### How it works

- `--segments` takes a comma-separated list of **exact column names** as they appear in the CV Grid sheet.
- The filter is applied at two points:
  1. **CV Grid columns** (`category_columns`): only the listed columns are iterated.
  2. **AOTP Grid columns** (`aotp_columns` inside `process_aotp_grid`): same filter applied so AOTP rows are only generated for matching segments.
- If a name in `--segments` doesn't match any column in the CV Grid, a warning is printed and it is silently skipped.

### Example — PCV/Bus/Taxi segments

```bash
python3 cv/scripts/process_cv_grid.py \
  --segments "PCV 3W Petrol/CNG New,PCV 3W Petrol/CNG Old,PCV 3W Others (Diesel),PCV 3W Electric,School Bus <18,School Bus 18-36,School Bus >36,Staff Bus >18,PCVTAXI_ELECTRIC,PCVTAXI<=1000CC,PCVTAXI>1000CC,PCV(2W)"
```

This processes 12 of 35 columns, generating ~1,600 rows vs ~7,000+ for the full grid — significantly faster for targeted reruns.
