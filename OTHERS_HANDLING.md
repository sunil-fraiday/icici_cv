# Handling "Others" in CV Grid Cell Values

## The Problem

Many CV Grid cells contain conditional commission rates with an "Others" catch-all fragment. For example:

```
TATA|1-3 yrs:20%,OTHERS:0%
```

This means: TATA vehicles aged 1-3 years get 20% commission, and **everything else** gets 0%.

The word "Others" is deceptively simple. It implies "the complement of all explicitly stated conditions across all dimensions". When a cell has multiple dimensions (make, years, case_type, policy_type, sub-cluster), the complement can be complex and must be decomposed into multiple explicit rules.

---

## Why It Matters

The output of the pipeline is an uploader file where every row is a concrete rule: a specific combination of make, years, case_type, policy_type, and RTO codes with a commission percentage. There is no "Others" column in the output. The uploader system matches vehicles to rules by exact field values, not by exclusion logic.

If "Others" is not decomposed correctly:
- **Overlap**: A vehicle could match both an explicit rule (e.g. TATA 1-3 yrs: 20%) and a blanket catch-all (e.g. all makes: 0%), creating conflicting commission rates.
- **Gaps**: Some vehicle combinations may not match any rule at all, leaving them without a commission rate.
- **Wrong rates**: The catch-all rule may apply to vehicles that should have been excluded from it.

---

## The Dimensions

A cell value can span any combination of these dimensions:

| Dimension | Examples in cell | Output field |
|-----------|-----------------|--------------|
| **make** | `TATA`, `M&M`, `AL`, `EICHER`, `BAJAJ`, `MARUTI`, `Omni\|Magic\|Eeco` | Make |
| **years** (vehicle age) | `1-3 yrs`, `>=4 yrs`, `10+ yrs` | Vehicle Age |
| **case_type** | `NEW`, `OLD` | Case Type (`New` / `Used,Renewal,Renewal Breakin`) |
| **policy_type** | `COMP`, `AOTP` | Policy Type (`Comprehensive` / `Third Party`) |
| **rto_sub_cluster** | `GJ1`, `GJ2`, `JK1`, `ASSAM1`, `KA1` | Sub-cluster (determines RTO codes) |
| **model** | `Omni`, `Magic`, `Eeco`, `BOLERO`, `SUPRO` | Model |

"Others" means: the complement of the stated values **within each dimension**, combined across all dimensions present in the cell.

---

## Decomposition Rules

### Rule 1: Single-dimension Others (make only)

When only make varies, Others = all makes except those listed.

```
Cell:   BAJAJ:0%,OTHERS:50%
Output:
  Rule 1: make=BAJAJ, commission=0%
  Rule 2: make=!=BAJAJ,BHARAT BENZ, commission=50%   (Others)
```

The `!=` prefix means "not equal to" and is supported by the uploader.

### Rule 2: Single-dimension Others (years only)

When only years varies, Others = the complement age range.

```
Cell:   >=4 yrs:45%,OTHERS:0%
Segment: SCV >= 2450 GVW Old (case_type = Old only)
Output:
  Rule 1: years=4.01-99, commission=45%
  Rule 2: years=0-4, commission=0%       (Others = ages below 4)
```

The complement range depends on the segment's case_type:
- **Old-only segments** (e.g. `SCV >= 2450 GVW Old`): vehicles have age >= 1 year
- **New+Old segments** (e.g. `LCV 3.5-7.5T`): New vehicles have age = 0 years
- The age range `0-4` covers New (age 0) and Old ages 1-4

### Rule 3: Multi-dimension Others (case_type + years)

When the explicit rule spans two dimensions, Others must cover every uncovered combination.

```
Cell:   OLD|1-3 yrs:0%,OTHERS:25%
Segment: GCV 3W Electric (case_type = New,Used,Renewal,Renewal Breakin)
```

The explicit rule covers: `case_type=Old AND years=1-3`. Others must cover:
1. `case_type=Old AND years=4+` (same case_type, other ages)
2. `case_type=New AND all ages` (other case_type, all ages)

```
Output:
  Rule 1: case_type=Old, years=1-3, commission=0%
  Rule 2: case_type=Old, years=3.01-99, commission=25%     (Others: Old + remaining ages)
  Rule 3: case_type=New, commission=25%                     (Others: New + all ages)
```

### Rule 4: Multi-dimension Others (make + years)

```
Cell:   TATA|1-3 yrs:20%,OTHERS:0%
Segment: MHCV >40T Truck (case_type = New,Used,Renewal,Renewal Breakin)
```

Explicit: `make=TATA AND years=1-3`. Others must cover:
1. `make=TATA AND years=NOT(1-3)` (TATA, other ages)
2. `make=NOT(TATA) AND all ages` (other makes)

```
Output:
  Rule 1: make=TATA, years=1-3, commission=20%
  Rule 2: make=TATA, years=0-0.99+3.01-99, commission=0%  (TATA + other ages)
  Rule 3: make=!=TATA,BHARAT BENZ, commission=0%          (non-TATA makes)
```

### Rule 5: Multi-dimension Others (model + case_type)

Omni/Magic/Eeco are Maruti Suzuki models used in PCV Taxi segments.

```
Cell:   Omni|Magic|Eeco:0%,OLD|OTHERS:25%,NEW:0%
Segment: PCVTAXI<=1000CC (case_type = New,Used,Renewal,Renewal Breakin)
```

Three fragments with dimensions: model, case_type. Decomposition:

```
Output:
  Rule 1: make=MARUTI SUZUKI, model=OMNI,WagonR MAGIC,EECO, commission=0%     (all case types)
  Rule 2: case_type=Old, make=!=MARUTI SUZUKI,BHARAT BENZ, commission=25%     (OLD + non-Maruti)
  Rule 3: case_type=Old, make=MARUTI SUZUKI, model=!=OMNI,..., commission=25%  (OLD + Maruti non-Omni) [needs_review]
  Rule 4: case_type=New, commission=0%                                          (NEW)
```

Rule 3 is flagged for review because model-level exclusion (`!=OMNI,WagonR MAGIC,EECO` within Maruti) may not be supported by the uploader.

### Rule 6: Three-dimension Others (policy + case_type + make)

```
Cell:   COMP|OLD|TATA:0%,COMP|OLD|OTHERS:30%,NEW:0%
Segment: LCV 3.5-7.5T (case_type = New,Used,Renewal,Renewal Breakin)
```

```
Output:
  Rule 1: policy=Comprehensive, case_type=Old, make=TATA, commission=0%
  Rule 2: policy=Comprehensive, case_type=Old, make=!=TATA,BHARAT BENZ, commission=30%  (Others)
  Rule 3: case_type=New, commission=0%
```

Note: AOTP (Third Party) rate for this segment comes separately from the CV_AOTP sheet.

### Rule 7: Sub-cluster + dimension Others

```
Cell:   JK1|<=10 yrs:28%,OTHERS:0%
Location: JAMMU AND KASHMIR
```

J&K has two sub-clusters: JK1 and JK2. Others must cover:
1. `JK1 + years >10` (same sub-cluster, other ages)
2. `JK2 + all ages` (other sub-cluster)

```
Output:
  Rule 1: sub_cluster=JK1, years=0-10, commission=28%
  Rule 2: sub_cluster=JK1, years=10.01-99, commission=0%   (JK1 + >10 yrs)
  Rule 3: sub_cluster=JK2, commission=0%                    (JK2)
```

---

## Global Context: Bharat Benz Decline Rule

CV Notes Rule #3 states: **"BHARAT BENZ is declined across the system"**.

This means every output rule that does not already have a specific make inclusion must exclude BHARAT BENZ. In practice:

- Rules with a positive make (`make=TATA MOTORS LTD`) are unaffected (BHARAT BENZ is inherently excluded)
- Rules with an exclusion make (`make=!=TATA,BHARAT BENZ`) already include BHARAT BENZ in the exclusion
- Rules with no make filter need `make=!=BHARAT BENZ` added

The mapping entries add BHARAT BENZ to every exclusion string automatically.

**Implementation**: `cell_value_parser.py:create_exclusion_make()` (line 216) appends `BHARAT BENZ` to every exclusion list by default.

---

## Implementation Architecture

### Two-Stage Parsing

The cell value parser (`scripts/cell_value_parser.py`) uses a two-stage approach:

```
Stage 1: Exact lookup in config/complex_cell_value_mapping.json
  |
  |-- Found? -> Return pre-built rules (ParsedRule objects)
  |
  v
Stage 2: Dynamic parsing (regex-based)
  |
  |-- Parse conditions, extract percentages, build rules
  |-- Others handling: make exclusion only (!=MAKE1,MAKE2,BHARAT BENZ)
```

**Stage 1** (mapping lookup) handles Others decomposition correctly because each cell value is manually resolved into the full set of complement rules.

**Stage 2** (dynamic parser) has a limitation: it only handles **make-based Others** (creates `!=MAKE` exclusion strings). It does NOT decompose years, case_type, or multi-dimension Others. The dynamic parser sets these fields to `None` (blanket catch-all), which creates overlapping rules.

This is why all 87 cells containing "Others" were added to the mapping file.

### Flow

```
parse_cell_value(cell_text)
  -> lookup_mapping(cell_text)        # Stage 1: check JSON mapping
     -> if found: convert JSON rules to ParsedRule objects and return
  -> parse_conditional_value(cell_text) # Stage 2: dynamic parsing (fallback)
     -> splits by comma
     -> identifies makes, years, case_type, policy_type per fragment
     -> for "Others" keyword: creates make exclusion string
     -> returns list of ParsedRule
```

### Key Code Locations

| File | Line | Purpose |
|------|------|---------|
| `scripts/cell_value_parser.py` | 76-136 | `lookup_mapping()` - Stage 1 JSON lookup |
| `scripts/cell_value_parser.py` | 216-235 | `create_exclusion_make()` - builds `!=MAKE1,MAKE2,BHARAT BENZ` |
| `scripts/cell_value_parser.py` | 424-666 | `parse_conditional_value()` - Stage 2 dynamic parser |
| `scripts/cell_value_parser.py` | 670-664 | `parse_cell_value()` - main entry point, calls Stage 1 then Stage 2 |
| `config/complex_cell_value_mapping.json` | entire file | Pre-built rule definitions (89 entries total) |
| `config/cv_notes_rules.py` | 16-24 | BHARAT_BENZ_RULE - global decline rule definition |

---

## The Mapping File: `config/complex_cell_value_mapping.json`

### Format

Each entry is keyed by the **exact cell text** from the grid. The value is an array of rule objects:

```json
{
  ">=4 yrs:45%,OTHERS:0%": [
    {
      "commission_pct": 45.0,
      "years": "4.01-99"
    },
    {
      "commission_pct": 0.0,
      "years": "0-4",
      "make": "!=BHARAT BENZ"
    }
  ]
}
```

### Available Rule Fields

| Field | Type | Description | Example |
|-------|------|-------------|---------|
| `commission_pct` | float | Commission percentage | `45.0` |
| `policy_type` | string | `"Comprehensive"` or `"Third Party"` | `"Comprehensive"` |
| `case_type` | string | Case type filter | `"Used,Renewal,Renewal Breakin"` |
| `years` | string | Vehicle age range | `"4.01-99"`, `"1-3"`, `"0-3.99,5.01-99"` |
| `make` | string | Make filter (positive or exclusion) | `"TATA MOTORS LTD"`, `"!=BAJAJ,BHARAT BENZ"` |
| `model` | string | Model filter | `"OMNI,WagonR MAGIC,EECO"`, `"!=BOLERO,SUPRO"` |
| `rto_sub_cluster` | string | Sub-cluster code | `"GJ1"`, `"JK1"`, `"ASSAM2"` |
| `specific_rto_codes` | array | Explicit RTO code list | `["GJ04","GJ07","GJ11"]` |
| `city_taxi_meter` | string | City Taxi Meter flag | `"Yes"` |
| `needs_review` | bool | Flag for manual review | `true` |
| `review_reason` | string | Reason for review flag | `"HP constraint cannot be expressed"` |

### Entry Categories

The mapping file has 89 total entries, organized in sections:

| Section | Count | Description |
|---------|-------|-------------|
| Legacy (Feb 26) | 41 | Original entries from Feb grid processing |
| Others resolution (April 26) | 48 | New entries for April grid Others decomposition |

### April 26 Others Entries by Pattern

| Pattern Group | Count | Cell Pattern | Decomposition Strategy |
|---------------|-------|-------------|----------------------|
| Omni/Magic/Eeco + case split | 10 | `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:X%,NEW:0%` | Model exclusion + case_type split |
| Years-only | 9 | `>=4 yrs:45%,OTHERS:0%` | Complement age range |
| Make-only | 2 | `BAJAJ:0%,OTHERS:50%` | Make exclusion (`!=`) |
| Make + years | 4 | `TATA\|1-3 yrs:20%,OTHERS:0%` | Make exclusion + age complement per make |
| COMP/policy + make/years | 12 | `COMP\|AL:0%,COMP\|OTHERS:20%` | Policy filter + make exclusion |
| Complex multi-make + years | 2 | `AL\|1-3yrs\|10+ YRS:0%,TATA\|1-5yrs:0%,...` | Per-make age complement + global exclusion |
| Case_type + years | 2 | `New:40%,OLD\|4-5 ys:0%,OLD\|Others:35%` | Case split + age complement |
| Sub-cluster + dimension | 3 | `JK1\|<=10 yrs:28%,OTHERS:0%` | Sub-cluster + age/make complement |
| Equipment/HP/special | 4 | `Drilling Rig\|...:0%,COMP\|OTHERS:40%` | Flagged needs_review (can't enforce in schema) |

---

## Entries Flagged as needs_review

Some patterns cannot be fully expressed in the output schema:

| Pattern Type | Count | Reason |
|-------------|-------|--------|
| Maruti model exclusion | ~20 rows | `model=!=OMNI,WagonR MAGIC,EECO` within a make — uploader may not support model-level exclusion within a specific make |
| HP (Horsepower) | ~4 rows | `HP 31-40:0%,OTHERS:20%` — horsepower is not an output field |
| Equipment type | ~4 rows | `Drilling Rig\|Cranes\|Mobile Plant:0%` — vehicle sub-type filtering at this granularity is not enforceable |
| Bolero/Supro model exclusion | ~3 rows | Same model-level exclusion issue as Omni/Magic/Eeco |

These are written to the `Needs_Review.xlsx` output for manual handling.

---

## Pipeline Impact

### Before Others Resolution (dynamic parser only)

| Metric | Value |
|--------|-------|
| Rows generated | 4,970 |
| Ready | 4,844 |
| Needs review | 126 |

### After Others Resolution (with 48 new mapping entries)

| Metric | Value |
|--------|-------|
| Rows generated | 5,042 (+72) |
| Ready | 4,857 (+13) |
| Needs review | 185 (+59) |

The increase in total rows is expected: each Others cell now generates 2-4 explicit complement rules instead of 1 blanket catch-all. The increase in needs_review comes from legitimately unfulfillable constraints (model exclusions, HP restrictions).

---

## How to Add a New Others Entry

When a new grid introduces a cell value with "Others" that the dynamic parser can't handle:

1. **Identify the cell text** exactly as it appears in the grid
2. **Identify the segment** to know the case_type context (New-only, Old-only, or both)
3. **List all dimensions** present in the cell (make, years, case_type, policy_type, sub_cluster)
4. **Decompose Others** into explicit complement rules:
   - For each dimension with a specific value, create a rule for the complementary values
   - For multi-dimension cases, create rules for each uncovered combination
5. **Add BHARAT BENZ** to any exclusion make string
6. **Add the entry** to `config/complex_cell_value_mapping.json` with the exact cell text as key
7. **Flag needs_review** if any constraint can't be expressed (HP, equipment type, model-level exclusion)

### Example Walkthrough

Cell: `OLD|MARUTI|>=4 yrs:45%,OTHERS:0%`
Segment: `SCV <2450 GVW Old` (case_type = Old only)

Dimensions: make (MARUTI), years (>=4)

Step 1 - Explicit rule:
- make=MARUTI, years>=4 -> 45%

Step 2 - Others decomposition:
- Same make, other ages: make=MARUTI, years=0-4 -> 0%
- Other makes, all ages: make=!=MARUTI,BHARAT BENZ -> 0%

Step 3 - JSON entry:
```json
{
  "OLD|MARUTI|>=4 yrs:45%,OTHERS:0%": [
    {"commission_pct": 45.0, "make": "Maruti,MARUTI SUZUKI", "years": "4.01-99"},
    {"commission_pct": 0.0, "make": "Maruti,MARUTI SUZUKI", "years": "0-4"},
    {"commission_pct": 0.0, "make": "!=MARUTI SUZUKI,BHARAT BENZ"}
  ]
}
```

---

## Reference: grid_platform/prompts/cell_interpreter.txt

The canonical reference for Others decomposition logic lives in `grid_platform/prompts/cell_interpreter.txt` (518 lines). This is the prompt used by the agentic grid processing platform. Key sections:

- **MULTI-DIMENSION "OTHERS" HANDLING** (lines 373-401): Explains the combinatorial decomposition approach
- **INTERPRETATION RULES** (22 rules): Worked examples of every decomposition pattern
- **Critical concept**: When OTHERS appears and preceding rules span multiple dimensions, decompose into rules covering each uncovered combination

The manual mapping entries in `complex_cell_value_mapping.json` follow the same decomposition logic as this prompt, applied statically to each cell value.
