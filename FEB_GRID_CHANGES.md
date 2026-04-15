# CV Grid Feb 26 — Required Changes

This document lists all changes needed to adapt the Nov 25 processing pipeline to handle the Feb 26 grid file (`CV Grid_Feb 26.xlsx`) with the new RTO master (`RTO Code master_Updated_01.08.26.xlsx`).

---

## Change 1: Update Input File References in process_cv_grid.py

**File**: `scripts/process_cv_grid.py`
**Lines**: 1082-1086
**Priority**: HIGH (nothing runs without this)

Current hardcoded values:
```python
input_file = base_dir / "input" / "CV Grid_Nov 25.xlsx"
rto_master_file = base_dir / "input" / "Copy of RTO Code master Vertical & GEO and Cluster mapping.xlsx"
template_file = base_dir / "input" / "Nov_(GCV-Online)_Uploader_Pay-In.xlsx"
```

Change to:
```
input_file = "CV Grid_Feb 26.xlsx"
rto_master_file = "RTO Code master_Updated_01.08.26.xlsx"
template_file = TBD (need a Feb template or reuse Nov)
```

Also update the **date range** (lines 1100-1101) from Nov 2025 to Feb 2026.

---

## Change 2: Update Sheet Name References in process_cv_grid.py

**File**: `scripts/process_cv_grid.py`
**Priority**: HIGH

The Feb file renamed all sheets:

| Old Sheet Name (Nov) | New Sheet Name (Feb) | Line in process_cv_grid.py |
|----------------------|---------------------|---------------------------|
| `'CV Grid'` | `'CV_Comp'` | Line 1131 |
| `'AOTP Grid'` | `'CV_AOTP'` | Line 816 |

Both `pd.read_excel(..., sheet_name=...)` calls need updating.

---

## Change 3: Update Sheet Name in council_call_mapper.py

**File**: `scripts/council_call_mapper.py`
**Line**: 227
**Priority**: HIGH

Current: `pd.read_excel(self.cv_grid_file, sheet_name='Council Calls')`
Change to: `sheet_name='CC Call'`

Also verify column names match. The Feb CC Call sheet has these columns:
- `Zone`, `State`, `Tonnage`, `Age`, `Transaction`, `Manufacturer`, `Model`, `RTO Location`, `Comp/ TP `, `COA%`, `Council Call Status`, `Fuel Type`, `Council call ID`, `Remark`

The Nov columns were the same — **no column name changes needed** in council_call_mapper.py beyond the sheet name.

---

## Change 4: Update Select District Mapper for New Source

**File**: `scripts/select_district_mapper.py`
**Line**: 413
**Priority**: HIGH

The `Select District` sheet has been **removed** from the grid file and moved to a separate file: `RTO Cluster Mapping_ALL Product.xlsx`.

Current: Reads `Select District` sheet from the CV Grid file.
Change: Point to the new standalone file `RTO Cluster Mapping_ALL Product.xlsx` instead.

Need to:
1. Verify the sheet name and column structure in `RTO Cluster Mapping_ALL Product.xlsx`
2. Update the `SelectDistrictMapper.__init__()` to accept the new file path
3. Update instantiation in `process_cv_grid.py` (line 1119) to pass the new file
4. Also update the expanded file reference (`select district expanded.xlsx`, line 320) if applicable

---

## Change 5: Update RTO Mapper for New Master File

**File**: `scripts/rto_mapper.py`
**Priority**: HIGH

### 5a. Column Name Change
**Line**: 107
Current: Groups by `'GRID MAPPING'` column
Change to: `'PO GRID MAPPING'` (new column name in Feb master)

The new file has no `'GRID MAPPING working'` column — overrides are baked in.

### 5b. Remove RTO_CLUSTER_OVERRIDES
**Lines**: 61-74
The 12 overrides (MH06->MUMBAI, PB65->CHANDIGARH, TG09-14/TS07-08->HYDERABAD, UP29->LUCKNOW, UP35->KANPUR) are now **baked into** the new master's `PO GRID MAPPING` column. The override logic can be removed or kept as a no-op safety net.

### 5c. Handle "Gj17" Lowercase Typo
The new master has `Gj17` (lowercase j) instead of `GJ17`. The mapper should normalize RTO codes to uppercase.

### 5d. Handle New Cluster Names
The new master introduces these new cluster names:
- `KOLKATA` (9 RTOs carved from WEST BENGAL)
- `DEHRADUN` (3 RTOs carved from UTTARAKHAND)
- `MYSORE` (2 RTOs carved from KARNATAKA)
- `NASHIK` (2 RTOs carved from MAHARASHTRA)
- `RANCHI` (2 RTOs carved from JHARKHAND)
- `GUWAHATI` (1 RTO carved from ASSAM)
- `PATNA` (1 RTO carved from BIHAR)
- `ALLAHABAD` (1 RTO carved from UP-EAST)
- `VARANASI` (1 RTO carved from UP-EAST)

These are already present as location rows in the Feb grid, so the mapper just needs to resolve them correctly.

### 5e. Handle Cluster Name Formatting
`BHUBANESHWAR&CUTTAK` (no spaces, in rto_mapper.py line 47) vs `BHUBANESHWAR & CUTTAK` (with spaces, in new master). The grid file uses `BHUBANESHWAR&CUTTAK` (no spaces) as the row label. Normalization logic should handle both forms.

### 5f. Hardcoded File Path in Test
**Line**: 390 — Update test function file path reference.

---

## Change 6: Simplify AOTP Processing Rules

**File**: `config/cv_notes_rules.py` + `scripts/process_cv_grid.py`
**Priority**: HIGH (changes AOTP row generation logic)

The Nov note #6 said: *"CV AOTP grid is only applicable for >5 years, TATA & AL"*
The Feb note #7 says: *"For Payout applicable for AOTP policies, please refer to sheet CV AOTP Grid"* — **the >5 years and TATA & AL restriction is removed**.

### New Logic (simpler)
- For the 13 segments listed in the `CV_AOTP` sheet: **Third Party rates come from CV_AOTP**
- For all other segments: **Third Party rates come from CV_Comp** (derived from Comp as before)
- No make or year restrictions on AOTP — it applies to all makes and all years
- The AOTP sheet is purely a Third Party rate source for those specific segments

### Changes needed in `cv_notes_rules.py`:
1. Remove `years` and `makes` restrictions from `AOTP_GRID_RULE`
2. Update `sheet_name` from `"AOTP Grid"` to `"CV_AOTP"`
3. Simplify or remove `get_aotp_makes()` and `get_aotp_years()` functions

### Changes needed in `process_cv_grid.py`:
- **Line 833**: Remove `aotp_makes = get_aotp_makes()` (no longer restricted)
- **Line 834**: Remove `aotp_years = get_aotp_years()` (no longer restricted)
- **Line 835**: `aotp_policy_type` stays `"Third Party"`
- AOTP processing loop (lines 849+): Simplify — generate TP rows for all makes/years using CV_AOTP rates, no filtering

---

## Change 7: Add New Broking Channel Note

**File**: `config/cv_notes_rules.py`
**Priority**: LOW (no processing impact)

Add to `NOT_APPLICABLE_RULES`:
```python
{
    "rule_id": 5,
    "description": "For Broking channel, if segment level call is in RTO mapped to EMG location then EMG state head approval is mandatory...",
    "reason": "Business approval process - cannot be automated",
}
```

---

## Change 8: Rebuild complex_cell_value_mapping.json

**File**: `config/complex_cell_value_mapping.json`
**Priority**: HIGH (needed for complex cell parsing)

The old mapping had 220 unique complex values — **only 3 carry over** to Feb (`Old:25%`, `Old:30%`, `Old:35%`).

- **88 new complex values** need mapping entries
- **217 old values** can be removed (they no longer appear in the grid)

### New Pattern Types to Handle

| Pattern | Count | Example | Notes |
|---------|-------|---------|-------|
| `CC,Others:X%` | 34 | `CC,Others:20%` | CC for some, flat rate for others. New pattern. |
| `MAKE_SPECIFIC` | 30 | `BAJAJ:0%,OTHERS:50%` | Similar to Nov but different values |
| `NEW_OLD_SPLIT` | 24 | `OLD:45%`, `NEW|BAJAJ\|PIAGGIO\|M&M:0%,NEW\|OTHERS:55%,OLD:55%` | Some new sub-patterns |
| `COMP\|...` prefix | 20 | `COMP\|EICHER\|0 yrs:0%,COMP\|EICHER\|4-10 yrs:0%,COMP\|OTHERS:35%` | Explicit Comp-only rules |
| `AOTP:X%,COMP:Y%` | 6 | `AOTP:35%,COMP:45%` | Explicit AOTP/Comp split |
| Sub-cluster refs | ~10 | `GJ1:45%,GJ2\|TATA\|AL:45%`, `UP1-WEST\|TATA:35%` | State sub-cluster references |
| `OLD\|COMP:X%,OLD\|AOTP:Y%` | 4 | For PCVTAXI segments | Policy type split within Old |

### Approach
Can either:
- a) Parse more patterns programmatically in `cell_value_parser.py` (preferred for simple patterns like `CC,Others:X%`)
- b) Add manual entries to `complex_cell_value_mapping.json` (for truly ambiguous values)
- c) Combination of both

---

## Change 9: Update cell_value_parser.py for New Patterns

**File**: `scripts/cell_value_parser.py`
**Priority**: MEDIUM

New patterns that the existing parser likely cannot handle:

1. **`CC,Others:X%`** — CC for council-call makes, flat rate for others. Need new parsing branch.
2. **`CC,COMP|OTHERS|1-10 yrs:28%,COMP|OTHERS|>10 yrs:32%`** — CC combined with age-banded Comp rules
3. **`CC,OTHERS|NEW:50%`** — CC combined with case-type specific rates
4. **`OLD|COMP:X%,OLD|AOTP:Y%`** — Policy type split within case type
5. **`NEW|ASSAM1:45%,OTHERS:0`** — Sub-cluster reference in NEW context
6. **`Drilling Rig|Cranes|Mobile Plant:0%,OTHERS:X%`** — Equipment-type exclusions (replaces old `Crane:0%,Mobile Crane:0%` format)

---

## Change 10: Update cv_column_mapping.py (if segment definitions changed)

**File**: `config/cv_column_mapping.py`
**Priority**: LOW (segments are identical)

All 35 segments are identical between Nov and Feb. The column mapping definitions (vehicle_type, vehicle_sub_type, fuel_type, gross_weight, etc.) should remain the same.

**However**, review if any segment-level defaults need adjusting based on Feb data (e.g., model exclusions, seating capacity).

---

## Change 11: Handle "KOLKATA" as First-Class Cluster

**File**: `scripts/rto_mapper.py` + grid processing
**Priority**: MEDIUM

In Nov, Kolkata RTOs (WB01-WB10) were part of `WEST BENGAL` cluster. In Feb:
- Grid has `KOLKATA` as a separate location row (already present in Nov grid too)
- RTO master now maps WB01-WB10 to `KOLKATA` instead of `WEST BENGAL`

The `CITY_SUB_CLUSTER_RTO_MAP` in `process_cv_grid.py` (lines 132-220) may have hardcoded Kolkata handling that needs review.

---

## Change 12: Verify RTO Cluster Mapping_ALL Product.xlsx Structure

**File**: `input/RTO Cluster Mapping_ALL Product.xlsx`
**Priority**: MEDIUM (needed for Select District processing)

This is the new standalone file replacing the `Select District` sheet. Need to:
1. Read and document its sheet names and column structure
2. Verify it provides the same district-to-RTO mapping as the old Select District sheet
3. Update `select_district_mapper.py` to use it

---

## Summary: Execution Order

| Order | Change | Priority | Effort | Status |
|-------|--------|----------|--------|--------|
| 1 | Change 1: Input file references + date range | HIGH | Small | DONE |
| 2 | Change 2: Sheet names in process_cv_grid.py | HIGH | Small | DONE |
| 3 | Change 3: Council call sheet name + expiry date | HIGH | Small | DONE |
| 4 | Change 5: RTO mapper updates (column name, overrides, normalization) | HIGH | Medium | DONE |
| 5 | Change 11: Kolkata cluster handling | MEDIUM | Small | DONE (no code change — architecture already correct) |
| 6 | Change 6: Simplify AOTP rules (no make/year restriction) | HIGH | Medium | DONE |
| 7 | Change 8: Rebuild complex_cell_value_mapping.json | HIGH | Large | DONE (37 entries: 3 retained + 34 new) |
| 8 | Change 9: Cell value parser new patterns | MEDIUM | Large | DONE (4 fixes: sub-clusters, multi-make accumulation, dedup) |
| 9 | Change 10: Column mapping review | LOW | Small | DONE (35/35 columns match — no changes needed) |
| 10 | Change 12: Select District — verify RTO Cluster Mapping file | MEDIUM | Medium | DEFERRED |
| 11 | Change 4: Select District mapper code update | HIGH | Medium | DEFERRED |
| 12 | Change 7: Broking channel note | LOW | Tiny | PENDING (last) |

**Notes:**
- Changes 10-11 (Select District) are deferred until user confirms the approach
- Change 12 (Broking channel note) is the only remaining item
- All other changes are complete and verified with syntax/validation tests

---

## Outstanding Issues (from first output run — 2026-03-24)

### Issue A: Select District sheet missing — deferred (maps to Change 10-11)

**Symptom**: `Warning: Could not load Select District sheet: Worksheet named 'Select District' not found`

**Root cause**: The `Select District` sheet was removed from `CV Grid_Feb 26.xlsx` and moved to a standalone file `RTO Cluster Mapping_ALL Product.xlsx`. The pipeline currently falls back to `select district expanded.xlsx`.

**Fix needed**:
1. Update `SelectDistrictMapper` to read from `RTO Cluster Mapping_ALL Product.xlsx` instead of the CV Grid file
2. Verify sheet name and column structure in the new file
3. Update instantiation in `process_cv_grid.py`

**Status**: DEFERRED — tracked as Change 10-11 above

---

### Issue B: District mismatches in CC Call sheet (27 unresolved)

**Symptom**: `Warning: X districts not matched: [...]` — these district/sub-cluster labels appear in the CC Call sheet's `RTO Location` column but cannot be resolved to individual RTO codes.

**Unresolved labels**:
| Label | Context | Likely Fix |
|-------|---------|------------|
| `GJ1` | Gujarat sub-cluster | Map GJ1 → all RTOs in GJ1 sub-cluster |
| `JH-1` | Jharkhand sub-cluster | Map JH-1 → Jharkhand RTOs |
| `WB1 RTO ONLY` | West Bengal sub-cluster | Map WB1 → WB RTOs |
| `MUMBAI SURROUNDINGS` | Maharashtra region | Map to surrounding Mumbai RTOs |
| `NORTH PUNJAB` | Punjab sub-region | Map to North Punjab RTOs |
| `OD1 DISTRICTS` | Odisha sub-cluster | Map to OD1 RTOs |
| `UP-EAST` | UP sub-cluster | Map to UP-EAST RTOs |
| `LUCKNOW SURROUNDING` | UP sub-region | Map to Lucknow area RTOs |
| `DELHI`, `DELHI SURROUNDING` | NCR sub-region | Map to DL/NCR RTOs |
| `AMLAPURAM` | AP district | Add to district mapping |
| `SARAN`, `KAIMUR` | Bihar districts | Add to district mapping |
| `BARODA`, `VAPI` | Gujarat districts | Add to district mapping |
| `CHHOTAUDEPUR`, `DADRAANDNAGARHAVELI`, `MEHSANA`, `TAPI` | Gujarat | Add to district mapping |
| `PIMPRI`, `CHINCHWAD` | Maharashtra | Add to district mapping (part of Pune) |
| `DEWARIA`, `KHUSHINAGAR` | UP districts | Add to district mapping |
| `NORTH24PARAGNAS`, `MEDINIPURWEST`, `MEDINIPUREAST`, `DINAJPURUTTAR`, `MALDAH` | WB | Add to district mapping |
| `AMROHA`, `BAGHPAT` | UP districts | Add to district mapping |
| `KUCHAMAN`, `MERTA`, `MAKRANA`, `SURATHGARH`, `ANUPAGARH` | Rajasthan | Add to district mapping |
| `KUSHINAGAR`, `SANTKABEERNAGAR`, `SHRAVASTI` | UP districts | Add to district mapping |
| `JALORE`, `SRIGANGANAGAR`, `SUMERPUR` | Rajasthan districts | Add to district mapping |

**Fix needed**: Two types:
1. **Sub-cluster labels** (GJ1, JH-1, WB1, NORTH PUNJAB, OD1 DISTRICTS, UP-EAST, LUCKNOW SURROUNDING, MUMBAI SURROUNDINGS, DELHI SURROUNDING): Need sub-cluster → RTO list mapping in `select_district_mapper.py`
2. **Missing district names** (AMLAPURAM, SARAN, etc.): Need to add alternate spellings/names to the district-to-RTO lookup in `select district expanded.xlsx` or the mapper

**Impact**: Affected CC Call rows currently go to Needs Review instead of being resolved.

**Status**: TODO

---

## Reference: Key File Locations

| File | Purpose |
|------|---------|
| `input/CV Grid_Feb 26.xlsx` | New grid file (CV_Comp, CV_AOTP, CV NOTES, CC Call) |
| `input/CV Grid_Nov 25.xlsx` | Old grid file (for reference) |
| `input/RTO Code master_Updated_01.08.26.xlsx` | New RTO master (PO GRID MAPPING) |
| `input/Copy of RTO Code master...xlsx` | Old RTO master (for reference) |
| `input/RTO Cluster Mapping_ALL Product.xlsx` | New Select District source |
| `scripts/process_cv_grid.py` | Main processor |
| `scripts/rto_mapper.py` | RTO cluster-to-code mapper |
| `scripts/select_district_mapper.py` | Select District resolver |
| `scripts/council_call_mapper.py` | Council Call resolver |
| `scripts/cell_value_parser.py` | Grid cell value parser |
| `config/cv_notes_rules.py` | Global rules from CV Notes |
| `config/cv_column_mapping.py` | Segment column definitions |
| `config/complex_cell_value_mapping.json` | Complex cell value lookup |
