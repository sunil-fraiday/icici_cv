# CV March Select District Processing - Comprehensive Summary

## Overview
The `cv_march` folder contains a sophisticated hardcoded approach for processing CV (Commercial Vehicle) insurance grid data. The "select district" system maps geographic regions and RTO (Regional Transport Office) clusters to individual RTO codes.

---

## Architecture

### Directory Structure
```
cv_march/
├── scripts/                          # Processing scripts
│   ├── process_cv_grid.py           # Main orchestrator
│   ├── select_district_mapper.py    # Select District → RTO mapper
│   ├── rto_mapper.py                 # RTO Cluster → RTO codes
│   ├── cfw_make_mapper.py            # Make name mapping
│   ├── council_call_mapper.py        # Council Call rules
│   ├── cell_value_parser.py          # Grid cell parsing
│   └── compare_*.py                  # Output comparison tools
├── config/
│   ├── cv_column_mapping.py          # Column definitions
│   ├── cv_notes_rules.py             # Global rules
│   ├── complex_cell_value_mapping.json # Complex cell lookup
│   └── cfw_make_mapping.json         # Make mappings
├── input/                            # Input files
│   ├── CV Grid_Feb 26.xlsx           # Current grid file
│   ├── RTO Code master_Updated_01.08.26.xlsx
│   ├── RTO Cluster Mapping_ALL Product.xlsx (NEW - replaces Select District sheet)
│   ├── select district expanded.xlsx  # District fallback
│   └── nov_(GCV-Online)_Uploader_Pay-In.xlsx
├── output/                           # Generated files
└── *.md                              # Documentation files
```

---

## Core Components

### 1. SelectDistrictMapper (select_district_mapper.py)

**Purpose**: Maps conceptual "select district" conditions to individual districts and RTO codes.

**Key Dataclass**:
```python
@dataclass
class SelectDistrictCondition:
    cv_column: str              # e.g. "LCV 7.5-12T"
    rto_cluster: str            # e.g. "TAMIL NADU"
    make: Optional[str]         # e.g. "TATA", "M&M"
    age_range: Optional[str]    # e.g. "4-10"
    case_type: Optional[str]    # "New", "Old"
    districts: List[str]        # List of district names
```

**Key Capabilities**:

1. **Load Select District Sheet**: Reads from CV Grid file (or RTO Cluster Mapping file for Feb 26)
2. **Parse Column Headers**: Extracts conditions using regex patterns:
   - Pattern 1: Simple state code: `"Tractor New(TN)"`
   - Pattern 2: State with make/age: `"LCV 7.5-12T(Karnataka (TATA age 4-10))"`
   - Pattern 3: Abbreviation with make: `"LCV 7.5-12T(KA (Eicher All Ages))"`
   - Pattern 4: Dash-separated: `"SCV <2450 GVW (KA-TATA All Ages)"`
   - Pattern 5: Year-based: `"LCV 7.5-12T((Gujarat) 6-10 Yrs)"`
   - Pattern 6: State name at end: `"MISC-DGVW<=7.5TON(CE)(Karnataka)"`

3. **District Name Corrections**: Maps non-standard spellings to RTO master spellings:
   ```python
   DISTRICT_NAME_CORRECTIONS = {
       "AMBALACITY": "AMBALA",
       "BELAGAVI": "BELGAUM",
       "MYSURU": "MYSORE",
       # ... 30+ corrections across states
   }
   ```

4. **CC Location Aliases**: Maps conceptual location names to RTO codes:
   ```python
   CC_LOCATION_ALIASES = {
       "FOR MUMBAI SURROUNDING": ["MH01", "MH02", "MH03", ...],
       "PUNE ALL RTO": ["MH12", "MH14"],
       # ... for Mumbai, Pune, Nagpur
   }
   ```

5. **Legacy RTO Code Allowlist**: Handles historical codes:
   ```python
   LEGACY_RTO_CODES = {
       "UTTARAKHAND": {"UP04", "UP05", "UP06", "UP07", "UP09", "UP10"},
   }
   ```

6. **Sub-cluster Normalization**: Maps old/new formats:
   ```python
   SUB_CLUSTER_NORMALIZATION = {
       "UP-EAST1": "UP1-EAST",
       "UPWEST1": "UP1-WEST",
       "UP1-EAST": "UP1-EAST",  # Already correct
   }
   ```

**Main Methods**:

- `find_matching_condition()`: Scores and returns best-match condition for CV column, cluster, make, years
- `get_districts_for_condition()`: Returns districts from matched condition
- `get_rto_codes_for_districts()`: Converts district names → RTO codes with state filtering
- `get_districts_from_expanded()`: Queries "select district expanded.xlsx" for sub-cluster rows

**Data Flow**:
```
CV Grid column header
    ↓ (parse_column_header)
SelectDistrictCondition with districts list
    ↓ (find_matching_condition with cv_column, rto_cluster, make, years)
Best matching condition
    ↓ (get_rto_codes_for_districts)
Individual RTO codes (filtered by state prefix)
```

---

### 2. RTOMapper (rto_mapper.py)

**Purpose**: Maps RTO cluster names (e.g., "TAMIL NADU", "BANGALORE") to individual RTO codes.

**Key Structures**:
```python
RTO_CLUSTER_MANUAL_MAPPING = {
    "ANDHRAPRADESH": "ANDHRA PRADESH",
    "ARUNACHALPRADESH": "ARUNACHAL PRADESH",
    "WESTBENGAL": "WEST BENGAL",
    # ... normalize state names
}

CITY_STATE_MAPPING = {
    "ANDHRA PRADESH": ["VISAKHAPATNAM", "VIJAYWADA"],
    "MAHARASHTRA": ["MUMBAI", "NAGPUR", "NASHIK", "PUNE"],
    # ... creates mutually exclusive RTO sets
}
```

**Mutually Exclusive RTO Sets**:
- When requesting "MAHARASHTRA" RTOs, city RTOs (MH01-MH05, etc. for MUMBAI) are automatically excluded
- This prevents rows from duplicate processing across overlapping clusters
- State gets all remaining RTOs; city gets its specific subset

**Main Methods**:
- `get_rto_codes(cluster_name)`: Returns RTO codes with exclusions applied
- `normalize_cluster_name()`: Maps variant spellings to standard form
- `get_exclusion_info()`: Returns what RTOs are excluded for a cluster

**State-to-RTO Prefix Mapping**:
```python
STATE_TO_RTO_PREFIX = {
    "TAMIL NADU": "TN",
    "KARNATAKA": "KA",
    "UTTARAKHAND": ["UK", "UA"],
    "MAHARASHTRA": "MH",
    # ... all states mapped
}
```

---

### 3. Cell Value Parser (cell_value_parser.py)

**Purpose**: Parses complex commission rate cell values into structured rules.

**Key DataClass**:
```python
@dataclass
class ParsedRule:
    commission_pct: float
    policy_type: str           # Comprehensive / Third Party
    case_type: str             # New / Old
    years: str                 # "1-10", "5.01-99"
    make: str                  # "TATA MOTORS LTD"
    model: str                 # "Super Carry"
    rto_sub_cluster: str       # "HR1", "UP1-EAST"
    owner_type: str            # Corp / Individual
    zd_nzd: str               # Yes/No
```

**Two-Stage Parsing**:
1. **Stage 1**: Lookup in `complex_cell_value_mapping.json` (pre-built rules for ambiguous cells)
2. **Stage 2**: Dynamic parsing for simple patterns (fallback)

**Pattern Types Handled**:
- Simple: `"20%"`, `"No Biz"`, `"Decline"`
- Council Call: `"CC"` → needs_review
- Policy split: `"AOTP:25%,Comp:20%"`
- Age condition: `">=6 yrs:35%,Others:15%"`
- Make condition: `"M&M:20%,TATA:25%"`
- Complex: `"New|TATA:10%,Old|M&M:20%"`
- Sub-cluster refs: `"UP1-EAST|TATA:35%"`

---

### 4. Main Processor (process_cv_grid.py)

**Purpose**: Orchestrates entire CV grid processing pipeline.

**Pipeline Steps**:
```
1. Load CV Grid file (CV_Comp sheet)
2. Parse column configurations (vehicle type, sub-type, fuel type, GVW, etc.)
3. For each grid cell:
   a. Parse cell value → list of ParsedRule objects
   b. Look up RTO cluster → individual RTO codes
   c. Expand make names via CFW mapping
   d. Create output rows
   e. Generate Third Party rules from Comprehensive rules
4. Process AOTP Grid separately
5. Process Council Calls
6. Apply global rules (make exclusions, special conditions)
7. Output to Excel files (Enriched, Uploader, Needs_Review, Aggregated)
```

**Output File Formats**:

| File | Purpose |
|------|---------|
| `*_Enriched.xlsx` | All rows + enrichment columns (_Column, _Row, _Source) for debugging |
| `*_Uploader_Pay-In.xlsx` | Clean, ready-to-upload format (validated rows only) |
| `*_Needs_Review.xlsx` | Rows flagged needs_review=True (manual review required) |
| `*_Aggregated.xlsx` | Rows collapsed (many RTO codes per row) |

**Key Column Mapping** (cv_column_mapping.py):
```python
"LCV 7.5-12T": {
    "vehicle_type": "Goods Carrying Vehicle",
    "vehicle_sub_type": "Dumper,Pick Up/Delivery Van,Tipper,...",
    "gross_weight": "7501-12000",
    "fuel_type": None,
    "case_type": "New,Used,Renewal,Renewal Breakin",
}
```

---

## How Select Districts Were Previously Handled

### Nov 2025 Approach (Hardcoded in CV Grid)

1. **Source**: "Select District" sheet within CV Grid_Nov 25.xlsx
2. **Structure**: 
   - Each column = one condition (e.g., "Tractor New(TN)", "LCV 7.5-12T(Karnataka (TATA age 4-10))")
   - Column values = list of district names below the header
3. **Processing**:
   - Header regex parsing → SelectDistrictCondition object
   - Lookup during grid cell processing when needed
   - Map districts → RTO codes via RTO master
4. **Limitations**:
   - Hardcoded district lists in grid file (maintenance burden)
   - Limited to districts explicitly listed in sheet
   - District name variations needed manual mapping

### Feb 2026 Changes

1. **Select District sheet removed** from CV Grid file
2. **New source**: Separate file `RTO Cluster Mapping_ALL Product.xlsx`
3. **Enhanced**:
   - Centralized district management
   - Support for sub-clusters (UP-EAST, WB1, etc.)
   - More scalable approach
4. **Fallback**: Still uses `select district expanded.xlsx` for sub-cluster lookups

---

## Data Flow Example: "SCV <2450 GVW" in KARNATAKA with TATA

### Step 1: Grid Cell Processing
```
Grid cell: SCV <2450 GVW (KARNATAKA) = "35%"
Column header parsed → CV_COLUMN_MAPPING lookup
```

### Step 2: Check for Select District
```
Parser checks if condition matches Select District sheet:
- cv_column = "SCV <2450 GVW"
- rto_cluster = "KARNATAKA"
- make = "TATA MOTORS LTD"
- years = "All Ages"

SelectDistrictMapper.find_matching_condition() 
  → searches conditions for similar CV column + cluster + make
  → finds "SCV <2450 GVW (KA (TATA age 4-10))"
  → Returns districts: ["BANGALORE", "BELGAUM", "MYSORE", ...]
```

### Step 3: Map Districts to RTO Codes
```
get_rto_codes_for_districts(["BANGALORE", "BELGAUM", ...], "KARNATAKA")
  ↓
Apply district name corrections:
  - "MYSURU" → "MYSORE"
  - "BELAGAVI" → "BELGAUM"
  ↓
Look up in RTO master district_to_rto mapping:
  - "BANGALORE" → ["KA01", "KA02", "KA54"]
  - "BELGAUM" → ["KA23"]
  - "MYSORE" → ["KA29", "KA30"]
  ↓
Filter by KARNATAKA prefix (STATE_TO_RTO_PREFIX["KARNATAKA"] = "KA"):
  - All KA codes pass prefix check
  ↓
Final: ["KA01", "KA02", "KA23", "KA29", "KA30", "KA54", ...]
```

### Step 4: Create Output Rows
```
For each RTO code, create uploader row:
- RTO Code: KA01
- Segment: Small Commercial Vehicle (SCV) <2450 GVW
- Commission %: 35%
- Make: TATA MOTORS LTD
- Vehicle Type: Goods Carrying Vehicle
- Vehicle Sub Type: Dumper,Pick Up/Delivery Van,...
- Gross Weight: 0-2450
- Case Type: New
- Status: Ready
```

---

## Key Data Structures & Patterns

### 1. State-to-Prefix Mapping
Maps states to their RTO code prefixes for filtering:
```python
STATE_TO_RTO_PREFIX = {
    "TAMIL NADU": "TN",
    "KARNATAKA": "KA",
    "UTTARAKHAND": ["UK", "UA"],  # Multiple prefixes
    "HARYANA": "HR",
    # ... 30+ states
}
```

### 2. Sub-Cluster to State Mapping
Resolves sub-cluster names to parent states:
```python
SUB_CLUSTER_TO_STATE = {
    "UP-EAST": "UTTAR PRADESH",
    "UP-WEST": "UTTAR PRADESH",
    "HR1": "HARYANA",
    "UK1": "UTTARAKHAND",
    "BANGALORE": "KARNATAKA",  # City cluster maps to state
    # ... sub-clusters
}
```

### 3. District Name Corrections
Maps variant/outdated spellings to master spellings:
```python
DISTRICT_NAME_CORRECTIONS = {
    # Haryana variants
    "AMBALACITY": "AMBALA",
    "BHADURGARH": "BAHADURGARH",
    "YAMUNANAGAR": "JAGADHARI",
    # Karnataka variants  
    "BELAGAVI": "BELGAUM",
    "MYSURU": "MYSORE",
    "CHAMARAJANAGAR": "CHAMRAJNAGAR",
    # ... 30+ districts
}
```

### 4. RTO Master Mapping
Two-level lookup:
- **district_to_rto**: "BANGALORE" → ["KA01", "KA02", "KA54"]
- **grid_to_rto**: "PO GRID MAPPING" column → RTO codes (for cities with different grid names)

---

## Key Configuration Files

### complex_cell_value_mapping.json
Pre-built lookup for ambiguous cell values:
```json
{
  "Old|1 - 10 Yrs|Petrol;CNG:65%": [
    {
      "commission_pct": 65,
      "case_type": "Used,Renewal,Renewal Breakin",
      "years": "1-10",
      "comment": "Petrol;CNG in key is column context..."
    }
  ]
}
```

### cv_column_mapping.py
Segment definitions with defaults:
```python
"SCV <2450 GVW New": {
    "vehicle_type": "Goods Carrying Vehicle",
    "vehicle_sub_type": "Dumper,Pick Up/Delivery Van,...",
    "gross_weight": "0-2450",
    "fuel_type": None,
    "case_type": "New",
}
```

### cfw_make_mapping.json
Makes to CFW variants:
```json
{
  "TATA": ["TATA MOTORS LTD", "TATA"],
  "M&M": ["MAHINDRA AND MAHINDRA", "MAHINDRA"],
  "EICHER": ["EICHER MOTORS", "EICHER"]
}
```

---

## Key Processing Rules

### Global Make Exclusions (cv_notes_rules.py)
Certain makes excluded from specific vehicles:
```python
GLOBAL_MAKE_EXCLUSIONS = {
    "PCV_TAXI": ["MARUTI", "MARUTI SUZUKI"],  # Exclude Maruti for Taxi
}
```

### Maruti SCV Rule
Special commission adjustment for specific conditions:
```python
MARUTI_SCV_RULE = {
    "applies_to": ["SCV <2450 GVW New", "SCV <2450 GVW Old"],
    "make": "MARUTI SUZUKI",
    "commission_adjustment": -5  # 5% lower
}
```

### AOTP Grid Processing
Third Party rates from separate AOTP Grid sheet:
```python
AOTP_GRID_RULE = {
    "segments": ["LCV 3.5-7.5T", "LCV 7.5-12T", ...],  # 13 segments
    "applies_to": "AOTP policies",
}
```

---

## Output Structure

### Example Uploader Row
```
{
  "RTO Code": "KA01",
  "Segment": "Small Commercial Vehicle (SCV) <2450 GVW",
  "Commission %": 35,
  "Make": "TATA MOTORS LTD",
  "Model": "N/A",
  "Vehicle Type": "Goods Carrying Vehicle",
  "Vehicle Sub Type": "Dumper,Pick Up/Delivery Van,Tipper,...",
  "Gross Weight": "0-2450",
  "Fuel Type": "N/A",
  "Case Type": "New",
  "Policy Type": "Comprehensive",
  "Owner Type": "N/A",
  "Status": "Ready",
  "_Column": "SCV <2450 GVW New",
  "_Row": 45,  # Row in CV Grid
  "_Source": "CV Grid"
}
```

---

## Feb 2026 Upgrades

### Change 1: RTO Master Column Rename
- Old: 'GRID MAPPING'
- New: 'PO GRID MAPPING'
- All 12 RTO code overrides now baked into new master

### Change 2: Cluster Naming
New clusters split from parent states:
- KOLKATA (carved from WEST BENGAL)
- DEHRADUN (carved from UTTARAKHAND)
- MYSORE, NASHIK, RANCHI, GUWAHATI, PATNA, ALLAHABAD, VARANASI

### Change 3: Select District Source
- Old: Sheet within CV Grid file
- New: Separate file `RTO Cluster Mapping_ALL Product.xlsx`

### Change 4: AOTP Processing Simplification
- Old: AOTP for >5 years, TATA & AL only
- New: AOTP applies to all makes, all years (for 13 specified segments)

---

## Common Patterns & Edge Cases

### 1. District Name Variations
- User enters: "MYSURU"
- Master has: "MYSORE"
- Correction maps it automatically

### 2. Legacy RTO Codes
- Uttarakhand districts still have UP-prefixed codes in RTO master
- LEGACY_RTO_CODES allowlist permits these specific codes

### 3. Multi-Level Location Matching
```
Input: "BANGALORE"
  ↓
Check city_to_codes (exact match as city)
  → Found: ["KA01", "KA02", "KA54"]
  ↓
Also check grid_to_rto for "BANGALORE" mapping
  → Found in PO GRID MAPPING
  ↓
Return unique, deduplicated set
```

### 4. Compound Age Conditions
- Pattern: "<21 & >40"
- Means: age < 21 OR age > 40
- Parsed as: "0-20.99,40.01-99"

### 5. Make Accumulation
Cell: "New|TATA|AL:35%"
- Normalized: "New|TATA MOTORS LTD,ASHOK LEYLAND:35%"
- Both makes apply to same commission rate

---

## Troubleshooting Guide

### Issue: District Not Matched
**Solution**:
1. Check DISTRICT_NAME_CORRECTIONS mapping
2. Verify RTO master has district (check RTO_CITY column)
3. Check grid_to_rto mapping (PO GRID MAPPING column)
4. Add correction entry if spelling is variant

### Issue: Wrong RTO Codes
**Solution**:
1. Verify STATE_TO_RTO_PREFIX for that state
2. Check if state has legacy codes (LEGACY_RTO_CODES)
3. Verify CITY_STATE_MAPPING exclusions

### Issue: Select District Not Resolving
**Solution**:
1. Check if column header matches regex patterns
2. Verify rto_cluster name normalized correctly
3. Check if districts list is non-empty below header
4. Use get_districts_from_expanded() as fallback

---

## Key Files Reference

| File | Purpose | Lines |
|------|---------|-------|
| select_district_mapper.py | Main mapper class | 323-912 |
| rto_mapper.py | RTO cluster mapper | 73-359 |
| cell_value_parser.py | Commission parsing | 26-740 |
| process_cv_grid.py | Main orchestrator | 1000+ lines |
| cv_column_mapping.py | Segment definitions | 33-364 |
| cv_notes_rules.py | Global rules | Config layer |
| complex_cell_value_mapping.json | Pre-built rules | JSON |

---

## Execution Model

### Running the Processor
```bash
# Full processing (all 35 segments)
python3 cv/scripts/process_cv_grid.py

# Segment-specific (added 2026-03-16)
python3 cv/scripts/process_cv_grid.py --segments "LCV 7.5-12T,SCV <2450 GVW New"

# Comparison
python3 cv/scripts/compare_rto_v3.py --segment "LCV 7.5-12T"
```

### Output Location
```
cv_march/output/
├── CV_Grid_<date>_Enriched.xlsx
├── CV_Grid_<date>_Uploader_Pay-In.xlsx
├── CV_Grid_<date>_Needs_Review.xlsx
└── CV_Grid_<date>_Aggregated.xlsx
```

---

## Summary Statistics

### Coverage
- **35 segments** (GCV, SCV, LCV, MHCV, Tractor, PCV, School Bus, Staff Bus, Taxi, PCV 2W)
- **50+ RTO clusters** (states + cities + sub-clusters)
- **1,470+ RTO codes** in master
- **800+ districts/cities** with mappings
- **30+ district name variants** corrected

### Mapping Complexity
- **6 regex patterns** for column header parsing
- **3-level district lookup** (city → grid_mapping → prefix filtering)
- **2-stage cell parsing** (mapped lookup + dynamic fallback)
- **12 RTO cluster overrides** (now baked into Feb master)

### Output Scale
- **7,000+ uploader rows** from full grid processing
- **3,000+ enrichment rows** for debugging
- **Comparison report** with ~35 segments × ~50 clusters
- Match rates: 80-100% depending on segment

