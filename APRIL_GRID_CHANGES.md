# CV Grid April 26 (Old Format) -- Required Changes

This document lists all changes needed to adapt the Feb 26 processing pipeline to handle `CV Grid_April 26_Old Format.xlsx`.

---

## What Has NOT Changed (Verified)

| Aspect | Feb | April | Status |
|--------|-----|-------|--------|
| CV_Comp segments (columns) | 35 | 35, identical names and order | NO CHANGE |
| CV_AOTP segments (columns) | 13 | 13, identical names and order | NO CHANGE |
| CV_Comp locations (rows) | 64 | 64, identical names and order | NO CHANGE |
| CV_AOTP locations (rows) | 64 | 64, identical names and order | NO CHANGE |
| CV Notes | 17 rules | 17 rules, identical text | NO CHANGE |
| CC columns | 14 | 14, identical | NO CHANGE |
| CC row count | 167 | 167 | NO CHANGE |
| Column mapping (`cv_column_mapping.py`) | 35 segment definitions | Same 35 segments | NO CHANGE |
| RTO Master file | `RTO Code master_Updated_01.08.26.xlsx` | Same | NO CHANGE |

---

## Change 1: Update Input File References + Date Range

**File**: `scripts/process_cv_grid.py`
**Lines**: ~1243, ~1260-1261
**Priority**: HIGH | **Effort**: Small

```python
# Before
input_file = base_dir / "input" / "CV Grid_Feb 26.xlsx"
start_date = date(2026, 2, 1)
end_date = date(2026, 2, 28)

# After
input_file = base_dir / "input" / "CV Grid_April 26_Old Format.xlsx"
start_date = date(2026, 4, 1)
end_date = date(2026, 4, 30)
```

---

## Change 2: Update Sheet Name References

**Priority**: HIGH | **Effort**: Small

### 2a. CC sheet name

**File**: `scripts/council_call_mapper.py` (line ~236)

```python
# Before
df = pd.read_excel(self.cv_grid_file, sheet_name='CC Call')

# After
df = pd.read_excel(self.cv_grid_file, sheet_name='CC')
```

### 2b. Notes sheet name (if referenced)

The notes sheet changed from `CV NOTES` to `CV_Notes`. Verify if any code reads this sheet by name.

---

## Change 3: Update Header Label Handling

**Priority**: HIGH | **Effort**: Small

The CV_Comp header row A1 changed:
- Feb: `Segment/RTO Cluster`
- April: `RTO Cluster`

The CV_AOTP header row A1 changed:
- Feb: `Segment/ RTO cluster ` (with trailing space)
- April: `RTO Cluster`

If the code matches column A by exact header text rather than position, update accordingly.

---

## Change 4: Simplify CC Status Handling

**File**: `scripts/council_call_mapper.py`
**Priority**: MEDIUM | **Effort**: Small

All CC rules in April have status `Active` (previously `Continued`/`Continue`).

**Decision**: Treat ALL CC rules as active unconditionally. Remove date-based expiration checking and status scoring logic. Every rule in the CC sheet should be applied regardless of its status field.

Changes:
1. Remove the `_is_expired()` date-checking logic
2. Remove the status-based scoring (`Continued` = +1, `TILL` = -1)
3. All CC rules get equal treatment

---

## Change 5: Handle 88 New Complex Cell Patterns

**Priority**: HIGH | **Effort**: Large (biggest task)

### Summary

- 122 unique complex (non-simple) cell values in April CV_Comp
- 34 already covered by existing `complex_cell_value_mapping.json`
- **88 new patterns** need handling

### New Pattern Categories

#### Category A: Likely parseable by existing `cell_value_parser.py` (~50-60 patterns)

| Pattern Type | Count | Examples |
|---|---|---|
| Age-banded | ~8 | `1-3 yrs:0%,OTHERS:25%`, `>=4 yrs:45%,OTHERS:0%`, `10+ yrs: 0%,OTHERS:42%` |
| Make-specific | ~6 | `BAJAJ:0%,OTHERS:50%`, `MARUTI\|4-5 yrs:0%,OTHERS:20%` |
| COMP/NEW/OLD case splits | ~15 | `COMP\|OLD:30%,OTHERS:0%`, `OLD:45%`, `NEW:25%,OLD:0%` |
| CC,Others:X% (mixed CC) | ~14 | `CC,Others:20%`, `CC,Others:45%`, `CC,Others:60%` |
| Omni/Magic/Eeco model exclusions | ~12 | `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:25%,NEW:0%` |
| COMP:X%,AOTP:Y% policy split | ~9 | `COMP:50%,AOTP:5%`, `COMP:25%,AOTP:0%` |

#### Category B: Need manual mapping entries (~25-30 patterns)

| Pattern | Why manual |
|---|---|
| `JK1\|<=10 yrs:28%,OTHERS:0%` | Sub-cluster + age combo |
| `KA1\|HP 41-49:0%,KA1\|OTHERS:38%,KA2:0%` | Sub-cluster + HP range |
| `GJ1\|<=10 yrs:30%,GJ1\|10+ yrs:0%,GJ2:0%` | Sub-cluster + age |
| `TN1:40%,TN2:0%` | Sub-cluster rate split |
| `RJ1\|>= 10 yrs:40%` | Sub-cluster + age |
| `NEW\|ASSAM1:45%,OLD\|ASSAM1:49%OTHERS:0%` | Typo (missing comma) |
| `TATA\|AL\|OLD\|6-10 yrs: 0%,TATA\|AL\|OLD\|1-5 yrs\|10+ yrs: 15%,OTHERS:0%` | Complex make+age+case |
| `AL\|1-3yrs\|10+ YRS:0%,TATA\|1-5yrs:0%,EICHER\|4-10yrs:0%,OTHERS:25%` | Multi-make age combos |
| `COMP\|OLD\|MARUTI\|City Meter Taxi:22%, OTHERS:0%` | Model + city taxi |
| `Drilling Rig\|Cranes\|Mobile Plant:0%,COMP\|OTHERS:40%,AOTP:0%` | Equipment + policy split |

### Approach

1. Run the parser on all 88 new patterns
2. Identify which ones fail or produce wrong rules
3. Add `complex_cell_value_mapping.json` entries only for failures
4. For patterns that the parser can handle programmatically, add any missing parser logic

---

## Change 6: CC Data Changes (minor)

**Priority**: LOW | **Effort**: Small

Beyond the universal status change (`Continued`/`Continue` -> `Active`), only 13 rows have actual data changes:

| Row | Change | Impact |
|-----|--------|--------|
| 7 | COA% 42% -> 45%, ID corrected to 2025_WB_203 | WB tanker TP rate changed |
| 144 | Delhi: removed "DELHI SURROUNDING" from location | Fewer RTOs matched |
| 148-158 | Bihar PCV Taxi: location `Except Muzaffarpur, Saran...` -> `All` | Simpler, all RTOs now |

These are data-level changes that the pipeline will pick up automatically once the new file is loaded. No code changes needed.

---

## Change 7: CV_AOTP -- Minimal Change

**Priority**: LOW | **Effort**: Tiny

Only 1 cell changed in AOTP:
- HIMACHALPRADESH | LCV 7.5-12T: `33%` -> `OLD:30%`

This introduces a case-type filter (`OLD` only) where before it was flat. The parser should handle `Old:30%` (it's already in the existing mapping).

---

## Change 8: VAPI RTO Mapping Fix

**Priority**: HIGH | **Effort**: Small

**Problem**: VAPI is listed as a city cluster under GUJARAT in `CITY_STATE_MAPPING`, but had no RTO codes assigned. The RTO master maps DD02 (Diu), DD03 (Daman), DD09 (Daman and Diu) to GUJARAT generically. VAPI rows (~72) went to `needs_review` because the mapper could not resolve VAPI to any RTOs.

**Fix**:
1. Added `RTO_CLUSTER_OVERRIDES` in `rto_mapper.py` to move DD02, DD03, DD09 from GUJARAT to VAPI
2. Added DD09 to `valid_rto_codes.py` (was missing; DD01/DD02/DD03 were already present)
3. Updated valid codes count from 1470 to 1471

The existing `_build_city_state_exclusions()` mechanism automatically excludes VAPI's codes (DD02, DD03, DD09) from the GUJARAT state cluster.

```python
RTO_CLUSTER_OVERRIDES = {
    "DD02": "VAPI",   # Diu
    "DD03": "VAPI",   # Daman
    "DD09": "VAPI",   # Daman and Diu
}
```

**Result**: 72 VAPI rows moved from `needs_review` to `ready`. GUJARAT no longer contains DD02/DD03/DD09.

---

## Execution Order

| Step | Change | Priority | Effort | Status |
|------|--------|----------|--------|--------|
| 1 | Change 1: Input file + date range | HIGH | Small | DONE |
| 2 | Change 2: Sheet names (CC Call -> CC) | HIGH | Small | DONE |
| 3 | Change 3: Header labels | HIGH | Small | DONE (already handled by existing normalization) |
| 4 | Change 4: CC status simplification | MEDIUM | Small | DONE |
| 5 | Change 5: Complex cell patterns (iterative) | HIGH | Large | DONE (87/88 parsed by existing parser) |
| 6 | Change 6: CC data (automatic) | LOW | None | N/A (picked up from new file) |
| 7 | Change 7: AOTP (automatic) | LOW | Tiny | DONE (Old:30% already in mapping) |
| 8 | Change 8: VAPI RTO mapping | HIGH | Small | DONE |
| 9 | Change 9: WB1 sub-cluster vehicle type filtering | HIGH | Medium | DONE |
| 10 | Change 10: Years range bug fix | MEDIUM | Small | DONE |
| 11 | Change 11: PCVTAXI Omni/Magic/Eeco model patterns | HIGH | Large | DONE |
| 12 | Change 12: "All" make in CFW mapper | HIGH | Small | DONE |
| 13 | Change 13: Simplified CFW make expansions (global) | HIGH | Medium | DONE |

---

## Run Results (2026-04-01, latest after COMP TP-dup fix)

### Output Summary

| Metric | Value |
|--------|-------|
| Cells processed | 2,240 |
| Total rows generated | 5,030 |
| Ready rows | 4,846 |
| Needs review rows | 184 |
| Aggregated rows | 1,944 |
| RTO codes checked | 128,898 |
| Valid codes kept | 110,614 |
| Invalid codes excluded | 18,284 |

### Complex Cell Parsing Results

- 88 new complex cell patterns in April (not present in Feb)
- **87 of 88 parsed successfully** by the existing `cell_value_parser.py`
- 34 patterns reused from existing `complex_cell_value_mapping.json`
- 48 new mapping entries added for Others resolution
- 0 parser changes needed

### CC+X Hybrid Cells

- 39 CC+X hybrid cells (19 unique patterns)
- CC+X "Others" rules now exclude CC-specific makes to prevent overlap
- See `CC_PLUS_X_HANDLING.md` for full details

### COMP-Explicit TP Duplication Fix

- 5 cells with explicit `COMP|...` qualifier on non-AOTP segments were incorrectly getting Third Party duplicate rows
- When a cell explicitly says `COMP`, rates are for Comprehensive only — TP should not be auto-generated
- Fix: added `has_explicit_comp_rate` flag (line ~1640) to suppress TP duplication when any rule has `policy_type='Comprehensive'`
- Removed 12 spurious TP rows from output
- Affected cells: `COMP|BOLERO|SUPRO:0%,...`, `Comp|UK1|TATA|AL|M&M:35%,...`, `COMP|NEW:45%,...`, `COMP|1-3 yrs:30%,...`, `COMP|OLD|MARUTI|City Meter Taxi:22%,...`

### Needs Review Breakdown (184 rows)

| Category | Count | Cause |
|----------|-------|-------|
| No Biz (CV Grid) | ~37 | Cells marked as "No Biz" in grid |
| AOTP CC not found | ~25 | CC cells in AOTP sheet for locations without matching CC rules |
| CC not_found (CV Grid) | ~16 | CC rules for specific locations not resolved |
| Omni/Magic/Eeco model exclusion | ~44 | Model-level exclusion (!=OMNI/MAGIC/EECO within Maruti) may not be supported by uploader |
| AOTP No Biz | ~13 | AOTP cells marked as "No Biz" |
| Tractor HP qualifier | ~12 | HP (Horsepower) qualifier cannot be expressed in output schema |
| Misc D CE vehicle type | ~5 | Mobile Plant/Forklift/Drilling Rig type restrictions |
| Other patterns | ~33 | Various complex patterns with sub-cluster splits, etc. |

### Stale Mapping Entries

7 data entries + 2 comment entries in `complex_cell_value_mapping.json` are no longer used (Feb-only patterns). Left in place as they are harmless.

### Pre-Existing Issues (carried from Feb, not April-specific)

1. **COCHIN** — COCHIN cluster has no RTO codes mapped in the RTO master file.
2. **CC District mismatches** — District labels (GJ1, JH-1, WB1 RTO ONLY, MUMBAI SURROUNDINGS, NORTH PUNJAB, etc.) unresolved in CC location matching.

---

## Milestone 5 Changes

### Change 9: WB1 Sub-Cluster RTO Resolution with Vehicle Type Filtering

**Files**: `scripts/rto_mapper.py`, `scripts/process_cv_grid.py`
**Priority**: HIGH | **Effort**: Medium

**Problem**: WB1 sub-cluster was resolving to different RTO code counts depending on the vehicle type (segment), but the mapper was returning all WB1 codes regardless of vehicle type. This caused incorrect RTO assignment for segments like TANKER, TRAILERS, TRUCKS, etc.

**Fix**: Added vehicle-type-aware filtering to the sub-cluster RTO resolution. When resolving WB1 (and similar sub-clusters), the mapper now filters RTO codes based on the vehicle type of the segment being processed.

**Result**: WB1 now correctly resolves to 50 codes for TANKER, 50 for TRAILERS, 48 for TRUCKS, etc.

---

### Change 10: Years Range Bug Fix (6-10 to 6.0-99)

**Priority**: MEDIUM | **Effort**: Small

**Problem**: Age/year ranges like "6-10 Yrs" were being parsed literally as `6-10`, but the intended meaning in the grid context is "6 years and above" (i.e., `6.0-99`). The upper bound of 10 was incorrectly limiting the range.

**Fix**: Corrected the year range parsing to properly interpret grid age bands.

---

### Change 11: PCVTAXI Omni/Magic/Eeco Model Pattern Handling

**File**: `config/complex_cell_value_mapping.json`
**Priority**: HIGH | **Effort**: Large

**Problem**: The PCVTAXI segment has 10 cell patterns involving `Omni|Magic|Eeco:0%` with various commission splits. These patterns mean:
- Maruti Omni/Eeco models: 0% commission
- Tata Magic (and variants): 0% commission
- All other makes/models ("OTHERS"): specified commission %

The previous format used expanded make names (e.g., `MARUTI SUZUKI`, `TATA MOTORS LTD`) and did not include all Tata Magic model variants.

**Fix**: Updated all 10 entries in `complex_cell_value_mapping.json` with corrected format:

1. **Maruti rule**: `make="MARUTI"`, `model="MARUTI->Eeco,Omni"` at 0%
2. **Tata rule**: `make="TATA"`, `model="TATA->Magic,Magic Iris Ziva,Magic Iris,Magic Mantra,MAGIC EXPRESS,Ace Magic"` at 0%
3. **OTHERS rule**: `make="All"`, `model="!=MARUTI->Eeco,Omni,TATA->Magic,..."` at the specified commission %
4. **NEW rule** (where applicable): `case_type="New"` at 0%

For COMP/AOTP variants (2 entries), the OTHERS rule is split into two separate rules — one for Comprehensive and one for Third Party — each with its own commission %.

**10 cell patterns updated**:

| Pattern | OTHERS commission |
|---------|-------------------|
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:20%,NEW:0%` | 20% |
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:25%,NEW:0%` | 25% |
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:30%,NEW:0%` | 30% |
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:40%,NEW:0%` | 40% |
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:45%,NEW:0%` | 45% |
| `Omni\|Magic\|Eeco:0%,OLD\|OTHERS:50%,NEW:0%` | 50% |
| `Omni\|Magic\|Eeco:0%,OTHERS:45%` | 45% |
| `Omni\|Magic\|Eeco:0%,OTHERS:50%` | 50% |
| `Omni\|Magic\|Eeco:0%,OLD\|COMP\|OTHERS:35%,OLD\|AOTP\|OTHERS:54%` | COMP 35%, AOTP 54% |
| `Omni\|Magic\|Eeco:0%,OLD\|COMP\|OTHERS:35%,OLD\|AOTP\|OTHERS:50%` | COMP 35%, AOTP 50% |

**Result**: 172 output rows now correctly carry Magic/Eeco/Omni model patterns; 62 rows use `make=All` for the OTHERS condition.

---

### Change 12: "All" Make Value Handling in CFW Mapper

**File**: `scripts/cfw_make_mapper.py`
**Priority**: HIGH | **Effort**: Small

**Problem**: The PCVTAXI OTHERS rules use `make="All"` to mean "all makes". But `"ALL"` was in the CFW mapper's `skip_terms` list, causing it to be treated as a generic/unknown term and returning an empty string.

**Fix**:
1. Added special-case handling before skip_terms check: if make is `"All"` (case-insensitive), return `("All", "matched")` immediately
2. Removed `"ALL"` from the `skip_terms` list

```python
# Before skip_terms check:
if cv_make.strip().upper() == 'ALL':
    return 'All', 'matched'

skip_terms = ['OTHERS', 'OTHER', 'ANY', 'NONE']  # Removed 'ALL'
```

---

### Change 13: Simplified CFW Make Expansions (Global)

**Files**: `config/cfw_make_mapping.json`, `scripts/cell_value_parser.py`, `config/complex_cell_value_mapping.json`
**Priority**: HIGH | **Effort**: Medium

**Problem**: The CFW make mapper was expanding makes to multiple name variants (e.g., `MARUTI` -> `MARUTI,MARUTI SUZUKI,MARUTI UDYOG LTD.`; `TATA` -> `TATA,TATA MOTORS,TATA MOTORS LTD,TATA MOTORS LTD.`). This is unnecessary — the uploader only needs the single canonical name.

**Fix**: Simplified make expansions to 1:1 mappings across all three files.

#### 13a. `config/cfw_make_mapping.json` — simplified entries

| Grid Make | Before (CFW expansion) | After |
|-----------|------------------------|-------|
| `TATA` | `TATA, TATA MOTORS, TATA MOTORS LTD, TATA MOTORS LTD.` | `TATA` |
| `MARUTI` | `MARUTI, MARUTI SUZUKI, MARUTI UDYOG LTD.` | `MARUTI` |
| `M&M` / `MAHINDRA` | `MAHINDRA AND MAHINDRA` | `MAHINDRA AND MAHINDRA` (unchanged) |
| `EICHER` / `EITCHER` | `EICHER MOTORS, EICHER` | `EICHER MOTORS` |
| `BAJAJ` | `BAJAJ` | `BAJAJ` (unchanged) |
| `AL` / `ASHOK LEYLAND` / `ASHOKLEYLAND` | `ASHOK LEYLAND` | `ASHOK LEYLAND` (unchanged) |
| `PIAGGIO` | `PIAGGIO` | `PIAGGIO` (unchanged) |
| `SCOOTERS INDIA` | `SCOOTERS INDIA` | `SCOOTERS INDIA` (unchanged) |
| `BHARAT BENZ` / `BHARATBENZ` | `BHARAT BENZ` | `BHARAT BENZ` (unchanged) |

Other makes (CATERPILLAR, ESCORTS, HYUNDAI, JCB, MAN, TAFE, L&T, etc.) left unchanged with their existing multi-variant mappings as they were not discussed.

#### 13b. `scripts/cell_value_parser.py` — two functions updated

**`normalize_make()`** — Updated to use simplified names:

| Input | Before | After |
|-------|--------|-------|
| `TATA` | `TATA MOTORS LTD` | `TATA` |
| `MARUTI` | `MARUTI SUZUKI` | `MARUTI` |
| `TATAMOTORS` | `TATA MOTORS LTD` | `TATA` |
| Others | Unchanged | Unchanged |

**`expand_make_with_variations()`** — Simplified to no-op (returns input as-is). Previously added extra name variants like `Mahindra,MAHINDRA AND MAHINDRA` or `Maruti,MARUTI SUZUKI`. Kept the function signature for backward compatibility with existing call sites.

#### 13c. `config/complex_cell_value_mapping.json` — bulk replacement of old names

All make values in the ~200+ mapping entries updated:

| Old Value | New Value | Occurrences |
|-----------|-----------|-------------|
| `TATA MOTORS LTD` | `TATA` | 13 |
| `Mahindra,MAHINDRA AND MAHINDRA` | `MAHINDRA AND MAHINDRA` | 5 |
| `Maruti,MARUTI SUZUKI` | `MARUTI` | 6 |
| `EICHER MOTORS,EICHER` | `EICHER MOTORS` | 11 |
| `BAJAJ,Piaggio,PIAGGIO,Mahindra,MAHINDRA AND MAHINDRA` | `BAJAJ,PIAGGIO,MAHINDRA AND MAHINDRA` | 5 |
| Multi-make combos (e.g., `TATA MOTORS LTD,ASHOK LEYLAND`) | Simplified (e.g., `TATA,ASHOK LEYLAND`) | Various |
| Exclusion patterns (e.g., `!=TATA MOTORS LTD,BHARAT BENZ`) | Simplified (e.g., `!=TATA,BHARAT BENZ`) | Various |

**Final unique make values in output** (33 total):

```
ASHOK LEYLAND, All, BAJAJ, BAJAJ,PIAGGIO,MAHINDRA AND MAHINDRA,
EICHER MOTORS, MAHINDRA AND MAHINDRA, MARUTI, SCOOTERS INDIA, TATA,
TATA,ASHOK LEYLAND, TATA,ASHOK LEYLAND,EICHER MOTORS, ...
!=BHARAT BENZ, !=TATA,BHARAT BENZ, !=ASHOK LEYLAND,TATA,BHARAT BENZ, ...
```

No old expanded names remain (`TATA MOTORS`, `MARUTI SUZUKI`, `MARUTI UDYOG`, `BHARATBENZ`, etc. all eliminated).

---

## Run Results (2026-04-02, latest after Milestone 5 changes)

### Output Summary

| Metric | Value |
|--------|-------|
| Cells processed | 2,240 |
| Total rows generated | 5,155 |
| Ready rows | 4,996 |
| Needs review rows | 159 |
| Aggregated rows | 2,436 |
| RTO codes checked | 132,393 |
| Valid codes kept | 114,021 |
| Invalid codes excluded | 18,372 |
| Rows with some exclusions | 850 |
| Rows with ALL codes invalid | 0 |

### Improvement over previous run

| Metric | Before (post-COMP fix) | After (Milestone 5) | Delta |
|--------|------------------------|----------------------|-------|
| Ready rows | 4,846 | 4,996 | +150 |
| Needs review rows | 184 | 159 | -25 |
| Total rows | 5,030 | 5,155 | +125 |
| Aggregated rows | 1,944 | 2,436 | +492 |

The +150 ready rows and -25 needs review rows come primarily from:
- PCVTAXI Omni/Magic/Eeco patterns now generating proper ready rows instead of needs_review
- WB1 sub-cluster vehicle-type-aware RTO resolution producing more accurate output
- Simplified make names reducing mismatches

---

## Files Changed

| File | Changes |
|------|---------|
| `scripts/process_cv_grid.py` | Input file path, date range; dynamic valid RTO count; CC+X make exclusion fix (line ~1549-1623); COMP TP-dup suppression (line ~1640, ~1915, ~1965); WB1 vehicle type filtering |
| `scripts/council_call_mapper.py` | CC sheet name (CC Call -> CC), CC status scoring removed, test file path |
| `scripts/rto_mapper.py` | Added `RTO_CLUSTER_OVERRIDES` mapping DD02/DD03/DD09 to VAPI; WB1 vehicle-type-aware sub-cluster resolution |
| `scripts/valid_rto_codes.py` | Added DD09; count updated from 1470 to 1471 |
| `scripts/cell_value_parser.py` | `normalize_make()` simplified (TATA->TATA, MARUTI->MARUTI); `expand_make_with_variations()` turned to no-op |
| `scripts/cfw_make_mapper.py` | "All" make pass-through; removed ALL from skip_terms |
| `config/complex_cell_value_mapping.json` | 48 new entries for Others resolution; 10 Omni/Magic/Eeco entries corrected; bulk make name simplification (~40 replacements) |
| `config/cfw_make_mapping.json` | Simplified make expansions to 1:1 canonical names (TATA, MARUTI, EICHER MOTORS, etc.) |
| `APRIL_GRID_CHANGES.md` | This document |
| `OTHERS_HANDLING.md` | Others resolution documentation |
| `CC_HANDLING.md` | CC cell handling documentation |
| `CC_PLUS_X_HANDLING.md` | CC+X hybrid cell handling documentation |

---

## Reference: Key File Locations

| File | Purpose |
|------|---------|
| `input/CV Grid_April 26_Old Format.xlsx` | New grid file (CV_Notes, CV_Comp, CV_AOTP, CC) |
| `input/CV Grid_Feb 26.xlsx` | Previous grid file (for reference) |
| `scripts/process_cv_grid.py` | Main processor |
| `scripts/council_call_mapper.py` | Council Call resolver |
| `scripts/cell_value_parser.py` | Grid cell value parser |
| `config/complex_cell_value_mapping.json` | Complex cell value lookup |
| `config/cv_column_mapping.py` | Segment column definitions |
| `config/cv_notes_rules.py` | Global rules from CV Notes |
