# CC+X% Hybrid Cell Handling

## What Are CC+X Cells?

CC+X cells are grid cells containing both a "CC" (Council Call) component and additional commission rules. Examples:
- `CC,Others:20%` — CC rates for specific makes + 20% for all other makes
- `CC,Others:30%` — CC rates for specific makes + 30% for other makes
- `CC,COMP|OTHERS|1-10 yrs:28%,COMP|OTHERS|>10 yrs:32%` — CC rates + age-banded Comprehensive rates
- `CC,OTHERS|NEW:50%` — CC rates + 50% for New vehicles
- `CC,Others|TATA|>=10 yrs:25%` — CC rates + 25% for TATA 10+ year old vehicles

These differ from pure "CC" cells (which have only the CC component) and from regular conditional cells (which have no CC component).

---

## Scale

| Metric | Count |
|--------|-------|
| Unique CC+X cell value patterns | 19 |
| Total CC+X cells in grid (CV_Comp + CV_AOTP) | 39 |
| Total output rows from CC+X cells | 173 |
| CC-resolved rows | 105 |
| Others/conditional rows | 68 |
| Ready rows | 169 |
| Needs review rows | 4 |

---

## The Problem (Before Fix)

The two-step processing for CC+X cells worked as follows:

1. `parse_cell_value()` splits `CC,Others:20%` into:
   - Rule A: `commission=0%, raw_condition='CC'` (placeholder)
   - Rule B: `commission=20%, make=None, raw_condition='Others:20%'`

2. The processor resolves Rule A via `resolve_cc_all_rates()`, producing make-specific CC rules (e.g., TATA at 45%, ASHOK LEYLAND at 40%).

3. Rule B (Others:20%) was kept with `make=None`, which `create_uploader_row()` converted to `!=BHARAT BENZ` (global exclusion only).

**The overlap bug**: If CC resolves to TATA at 45%, and Others is 20% for `!=BHARAT BENZ` (all makes except Bharat Benz), then TATA vehicles match BOTH rules:
- CC rule: TATA at 45%
- Others rule: !=BHARAT BENZ at 20% (TATA is not excluded)

This creates duplicate/conflicting commission rows for TATA.

**Note**: The AOTP handler (line ~1081-1088 in `process_cv_grid.py`) already had this fix — it built `cc_makes_set` and applied make exclusions to the Others rule. Only the CV_Comp handler was missing this logic.

---

## The Fix

**File**: `scripts/process_cv_grid.py` (line ~1549-1623)

Added make exclusion logic to the CV_Comp CC+X handler, mirroring the AOTP handler:

1. **Collect CC makes**: As CC rules are resolved, collect all specific makes into `cc_makes_set` (e.g., `{'TATA MOTORS LTD', 'ASHOK LEYLAND'}`)
2. **Apply exclusions**: For non-CC rules with `make=None`, build make exclusion string from `cc_makes_set` + `GLOBAL_MAKE_EXCLUSIONS`
3. **Skip specific makes**: If a non-CC rule already has a specific make (e.g., `CC,Others|TATA|>=10 yrs:25%` where Others has `make='TATA MOTORS LTD'`), don't override it

### Before vs After

| Cell | Before (Others Make) | After (Others Make) |
|------|---------------------|---------------------|
| `CC,Others:30%` (BIHAR) | `!=BHARAT BENZ` | `!=ASHOK LEYLAND,!=TATA,!=BHARAT BENZ` |
| `CC,Others:45%` (CHATTISGARH) | `!=BHARAT BENZ` | `!=MARUTI,!=TATA,!=BHARAT BENZ` |
| `CC,Others:50%` (HARYANA) | `!=BHARAT BENZ` | `!=TATA,!=BHARAT BENZ` |
| `CC,Others:20%` (RAJASTHAN) | `!=BHARAT BENZ` | `!=BAJAJ,!=BHARAT BENZ` |
| `CC,Others:35%` (GOA) | `!=BHARAT BENZ` | `!=BHARAT BENZ` (CC has All makes) |

When CC resolves with manufacturer="All" (no specific makes), the Others rule still gets only `!=BHARAT BENZ` since there's nothing additional to exclude.

---

## All 19 CC+X Patterns

| Pattern | Cells | Output Rows | CC Rules | Others Rules | Status |
|---------|-------|-------------|----------|-------------|--------|
| `CC,Others:30%` | 10 | 36 | 23 | 13 | 34 ready, 2 review |
| `CC,Others:20%` | 6 | 28 | 22 | 6 | 28 ready |
| `CC,Others:50%` | 4 | 16 | 8 | 8 | 16 ready |
| `CC,Others:35%` | 4 | 15 | 7 | 8 | 15 ready |
| `CC,Others:45%` | 3 | 10 | 6 | 4 | 10 ready |
| `CC,Others:21%` | 2 | 9 | 5 | 4 | 9 ready |
| `CC,Others:17.5%` | 1 | 7 | 5 | 2 | 7 ready |
| `CC,Others:18%` | 1 | 7 | 5 | 2 | 7 ready |
| `CC,Others:23%` | 1 | 7 | 5 | 2 | 7 ready |
| `CC,COMP\|OTHERS\|1-10 yrs:28%,COMP\|OTHERS\|>10 yrs:32%` | 1 | 6 | 4 | 2 | 6 ready |
| `CC,Others:34%` | 1 | 6 | 3 | 3 | 6 ready |
| `CC,Others|TATA\|>=10 yrs:25%` | 1 | 4 | 3 | 1 | 4 ready |
| `CC,OTHERS\|NEW:50%` | 1 | 4 | 0 | 4 | 2 ready, 2 review |
| `CC,Others:60%` | 1 | 4 | 2 | 2 | 4 ready |
| `CC,Others:47%` | 1 | 4 | 2 | 2 | 4 ready |
| `CC,Others:15%` | 1 | 3 | 2 | 1 | 3 ready |
| `CC,Others:12%` | 1 | 3 | 1 | 2 | 3 ready |
| `CC,Others:10%` | 1 | 2 | 1 | 1 | 2 ready |
| `CC,Others:39%` | 1 | 2 | 1 | 1 | 2 ready |

---

## Make Exclusion Distribution (68 Others Rules)

| Make Exclusion | Count | Meaning |
|---------------|-------|---------|
| `!=BHARATBENZ,BHARAT BENZ` | 25 | CC has "All" makes, only global exclusion |
| `!=ASHOK LEYLAND,!=TATA,!=BHARAT BENZ` | 23 | CC targets both Ashok Leyland and TATA |
| `!=TATA,!=BHARAT BENZ` | 10 | CC targets TATA only |
| `!=MARUTI,!=TATA,!=BHARAT BENZ` | 4 | CC targets Maruti and TATA |
| `TATA,TATA MOTORS,...ASHOK LEYLAND,...` | 3 | AOTP CC rows (specific makes, not exclusion) |
| `!=BAJAJ,!=BHARAT BENZ` | 2 | CC targets BAJAJ only |
| `TATA MOTORS LTD` | 1 | Others rule already has specific make |

---

## Needs Review (4 rows)

| Cell | Location | Reason |
|------|----------|--------|
| `CC,Others:30%` | CHHATTISGARH / Misc D CE | CC not found for Misc D CE segment |
| `CC,Others:30%` | LUCKNOW / Misc D CE | CC not found for Misc D CE segment |
| `CC,OTHERS\|NEW:50%` | TRIPURA / SCV <2450 GVW Old | CC not found for TRIPURA SCV |
| `CC,OTHERS\|NEW:50%` | TRIPURA / SCV >= 2450 GVW Old | CC not found for TRIPURA SCV |

---

## Code Location

| Component | File | Lines |
|-----------|------|-------|
| CC+X detection (CV_Comp) | `scripts/process_cv_grid.py` | 1486-1488 |
| CC resolution + make collection | `scripts/process_cv_grid.py` | 1549-1584 |
| Others make exclusion (CV_Comp) | `scripts/process_cv_grid.py` | 1613-1621 |
| Others make exclusion (AOTP) | `scripts/process_cv_grid.py` | 1081-1088 |
| CC+X parsing | `scripts/cell_value_parser.py` | 670-739 |

---

## How CC+X Processing Works (Step by Step)

For a cell like `CC,Others:30%` at BIHAR / LCV 3.5-7.5T:

1. **Parse**: `parse_cell_value("CC,Others:30%")` returns:
   - Rule 1: `commission=0%, raw='CC'` (placeholder)
   - Rule 2: `commission=30%, make=None, raw='Others:30%'`

2. **Resolve CC**: `resolve_cc_all_rates(BIHAR, LCV 3.5-7.5T)` returns:
   - ASHOK LEYLAND at 40% (rule 2025_BR_111)
   - TATA at 35% (rule 2025_BR_112)

3. **Collect CC makes**: `cc_makes_set = {'ASHOK LEYLAND', 'TATA MOTORS LTD'}`

4. **Build CC output rules**:
   - Rule A: `commission=40%, make='ASHOK LEYLAND'`
   - Rule B: `commission=35%, make='TATA MOTORS LTD'`

5. **Apply make exclusion to Others**:
   - Rule 2 make was `None`, now becomes `!=ASHOK LEYLAND,!=TATA,!=BHARAT BENZ`
   - This means: 30% for all makes EXCEPT Ashok Leyland, TATA, and Bharat Benz

6. **Output**: 3 distinct rows with no overlapping makes.

---

## Output Files

| File | Purpose |
|------|---------|
| `output/CC_Plus_X_Hybrid_Cells.xlsx` | Analysis spreadsheet (39 cells, resolution details) |
| `CC_PLUS_X_HANDLING.md` | This document |
