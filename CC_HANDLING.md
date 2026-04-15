# Handling "CC" (Council Call) Cells in CV Grid

## What Is a CC Cell?

In the CV Grid, some cells contain the text `CC` instead of a numeric commission percentage. This means the commission rate for that location + segment combination is determined by a **Council Call** -- a special rule defined in the CC sheet of the same Excel file.

The CC sheet contains 166 rules, each with a state, tonnage (vehicle category), age restriction, transaction type (New/Old), manufacturer filter, policy type, and a COA% (commission percentage).

When the pipeline encounters a `CC` cell, it must:
1. Look up the matching Council Call rule(s)
2. Extract the commission rate
3. Generate output rows with the correct rate, potentially splitting by age/transaction/manufacturer

---

## CC vs CC,Others

This document covers **pure CC cells** -- cells containing exactly `CC` with no other commission values.

Cells like `CC,Others:20%` or `CC,Others:45%` are a different pattern: they mean "use the CC rule for specific conditions, and 20%/45% for everything else". Those are handled by the cell_value_parser as CC+Others combos and documented separately in OTHERS_HANDLING.md.

---

## Scale

### April 2026 Grid

| Metric | Value |
|--------|-------|
| Total CC cells | 274 |
| CV_Comp CC cells | 132 |
| CV_AOTP CC cells | 142 |
| Resolved (high confidence) | 263 (96.0%) |
| Needs review (low confidence) | 3 (1.1%) |
| Not found (no matching rule) | 8 (2.9%) |
| Unique CC rules used | 42 (out of 166 in CC sheet) |

### CC Sheet Statistics

| Metric | Value |
|--------|-------|
| Total CC rules | 166 |
| Unique states | 24 |
| CC sheet columns | Zone, State, Tonnage, Age, Transaction, Manufacturer, Model, RTO Location, Comp/TP, COA%, Council Call Status, Fuel Type, Council call ID, Remark |

---

## The Matching Algorithm

### Overview

The Council Call mapper (`scripts/council_call_mapper.py`) uses a **scoring-based matching system**. Each CC rule is scored against the cell's location and segment. The best-scoring rule provides the commission rate.

### Matching Steps

```
Input: (rto_cluster, cv_column)
  e.g. ("WESTBENGAL", "MHCV 12-20T Tanker")

Step 1: Normalize state
  "WESTBENGAL" -> "WEST BENGAL"
  Match against CC rule states

Step 2: Match tonnage
  Map CC tonnage pattern to CV column
  e.g. "GCVGVW>12TON&<=20TON(TANKER)" -> "MHCV 12-20T Tanker"

Step 3: Match manufacturer (if applicable)
  e.g. "Tata Motors" matches make "TATA MOTORS LTD"

Step 4: Match transaction (if applicable)
  e.g. "OLD" matches case_type "Used,Renewal,Renewal Breakin"

Step 5: Match age (if applicable)
  e.g. ">5" matches years "5.01-99"

Step 6: Score and select best match
```

### Scoring System

| Match Type | Points | Notes |
|-----------|--------|-------|
| State exact match | +5 | Required (no match = skip rule) |
| State partial match | +3 | e.g. city within state |
| Tonnage/CV column match | +5 | Required (no match = skip rule) |
| Vehicle subtype match | +3 | Truck, Tanker, Tipper, Trailer |
| Specific manufacturer | +2 | Rule specifies "TATA" not "All" |
| Specific transaction | +1 | Rule specifies "NEW" or "OLD" not "All" |
| Age range match | +2 | Both rule and query have age ranges |
| Age range unmatched | -1 | Rule has age but query doesn't |

### Score Thresholds

| Score | Status | Meaning |
|-------|--------|---------|
| >= 10 | `resolved` | High confidence match |
| 8-9 | `needs_review` | Low confidence, likely correct but flagged |
| < 8 | `needs_review` | Very low confidence |
| 0 (no matches) | `not_found` | No matching CC rule exists |

### State Normalization

The mapper normalizes city/cluster names to state names for matching. Key mappings:

| Grid Location | Normalized State | Notes |
|--------------|-----------------|-------|
| WESTBENGAL | WEST BENGAL | Spacing |
| KOLKATA | WEST BENGAL | City -> state |
| MUMBAI | MAHARASHTRA | City -> state |
| PUNE | MAHARASHTRA | City -> state |
| NASHIK | MAHARASHTRA | City -> state |
| NAGPUR | MAHARASHTRA | City -> state |
| NCR | DELHI | Alias |
| PATNA | BIHAR | City -> state |
| RANCHI | JHARKHAND | City -> state |
| JAIPUR | RAJASTHAN | City -> state |
| BANGALORE | KARNATAKA | City -> state |
| VARANASI | UTTAR PRADESH | City -> state |
| UP-EAST | UTTAR PRADESH | Region -> state |
| VIJAYWADA | ANDHRA PRADESH | City -> state |
| COCHIN | KERALA | City -> state |
| VAPI | GUJARAT | City -> state |

### Tonnage-to-CV-Column Mapping

The CC sheet uses tonnage patterns which map to CV Grid columns:

| CC Tonnage Pattern | CV Grid Column |
|-------------------|---------------|
| `GCVGVW<=3.5TON-<=2450KG` | SCV <2450 GVW |
| `GCVGVW<=3.5TON->2450KG` | SCV >= 2450 GVW |
| `GCVGVW<=3.5TON` | SCV (generic) |
| `GCVGVW>3.5TON&<=7.5TON` | LCV 3.5-7.5T |
| `GCVGVW>7.5TON&<=12TON` | LCV 7.5-12T |
| `GCVGVW>12TON&<=20TON` | MHCV 12-20T |
| `GCVGVW>20TON&<=40TON` | MHCV 20-40T |
| `GCVGVW>40TON` | MHCV >40T |
| `PCV(3W)` / `PCV3W` | PCV 3W |
| `GCV(3W)` / `GCV3W` | GCV 3W |
| `PCVCC>18&<=36_STAFFBUS` | Staff Bus >18 |

Vehicle subtypes (Truck, Tanker, Tipper, Trailer) are detected within the tonnage string and matched against the CV column suffix.

---

## Multi-Rate Resolution

Some CC locations have multiple rules for the same state + tonnage but different ages/transactions/manufacturers. The `resolve_cc_all_rates()` method returns ALL distinct rate combinations, allowing the pipeline to generate age-split rows.

Example: WEST BENGAL MHCV 12-20T Truck has rules for:
- Age >5, OLD, Tata & AL -> 25%
- Age 0-5, OLD, Tata & AL -> 18%

This generates two output rows: one for Old vehicles aged 0-5 at 18%, another for Old vehicles aged >5 at 25%.

---

## All CC Cells by Location

### ALLAHABAD (4 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | PCV 3W Others (Diesel) | 20% | 2023_UP_39 | 10 |
| CV_Comp | PCV 3W Petrol/CNG New | 20% | 2023_UP_39 | 10 |
| CV_Comp | PCV 3W Petrol/CNG Old | 20% | 2023_UP_39 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |

Rule 2023_UP_39: UP PCV 3W, All ages/transactions, M&M + Tata, COA 20%
Rule 2023_UP_80: UP SCV >2450, New, M&M + Tata, COA 45%

### ANDAMAN & NICOBAR (0 Comp, 3 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T Tanker | 35% | 2024_AN_140 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 35% | 2024_AN_140 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 35% | 2024_AN_140 | 12 |

Rule 2024_AN_140: Andaman MHCV 12-20T (all subtypes), All ages/transactions, COA 35%

### ANDHRAPRADESH (7 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | SCV <2450 GVW New | 35% | 2024_AP_128 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 35% | 2024_AP_127 | 10 |
| CV_Comp | MHCV 12-20T Truck | 35% | 2024_AP_141 | 12 |
| CV_Comp | MHCV 20-40T Truck | 25% | 2023_AP_65 | 12 |
| CV_Comp | MHCV >40T Tanker | 15% | 2023_AP_99 | 10 |
| CV_Comp | MHCV >40T Tipper/Dumper | 15% | 2023_AP_99 | 10 |
| CV_Comp | MHCV >40T Trailer | 15% | 2023_AP_99 | 10 |
| CV_AOTP | MHCV 12-20T Tanker | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 25% | 2023_AP_65 | 12 |

Rule 2024_AP_128: AP SCV <2450, New, M&M, COA 35%
Rule 2024_AP_127: AP SCV >=2450, New, M&M + Tata, COA 35%
Rule 2024_AP_141: AP MHCV 12-20T (all subtypes), >5 yrs, OLD, Tata+AL, TP, Except Cuddapah/Chittoor/Amlapuram, COA 35%
Rule 2023_AP_65: AP MHCV 20-40T Truck, >5 yrs, OLD, All mfr, COA 25%
Rule 2023_AP_99: AP MHCV >40T, All ages, All transactions, Tata+AL, COA 15%

### BANGALORE (2 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | GCV 3W Electric | 55% | 2023_KA_26 | 10 |
| CV_Comp | Staff Bus >18 | 45% | 2023_KA_25 | 10 |
| CV_AOTP | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |

Rule 2023_KA_26: Karnataka GCV 3W Electric, COA 55%
Rule 2023_KA_25: Karnataka Staff Bus >18, COA 45%
Rule 2023_KA_91: Karnataka MHCV 12-20T Truck, >5 yrs, OLD, Tata+AL, COA 17%

### BHUBANESHWAR & CUTTAK (4 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV >40T Tanker | 10% | 2024_OD_124 | 10 |
| CV_Comp | MHCV >40T Tipper/Dumper | 10% | 2024_OD_124 | 10 |
| CV_Comp | MHCV >40T Trailer | 10% | 2024_OD_124 | 10 |
| CV_Comp | MHCV >40T Truck | 10% | 2024_OD_124 | 10 |

Rule 2024_OD_124: Odisha MHCV >40T, All ages/transactions, COA 10%

### BIHAR (4 Comp, 3 AOTP) -- 1 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | MHCV 12-20T Tanker | 21% | 2024_MHCV_BR | 13 | resolved |
| CV_Comp | MHCV 12-20T Tipper | -- | -- | 0 | **not_found** |
| CV_Comp | MHCV 20-40T Tanker | 25% | 2024_MHCV_BR | 13 | resolved |
| CV_Comp | MHCV 20-40T Truck | 20% | 2024_MHCV_BR | 13 | resolved |
| CV_AOTP | MHCV 12-20T Tanker | 21% | 2024_MHCV_BR | 13 | resolved |
| CV_AOTP | MHCV 20-40T Tipper | 27% | 2024_MHCV_BR | 13 | resolved |
| CV_AOTP | MHCV 20-40T Truck | 20% | 2024_MHCV_BR | 13 | resolved |

**Gap**: BIHAR / MHCV 12-20T Tipper has no matching CC rule. The CC sheet has Bihar rules for MHCV 12-20T but only for Tanker and Truck subtypes (not Tipper). This cell goes to `needs_review` in the output.

### CHANDIGARH (1 Comp, 0 AOTP) -- 1 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | Misc D CE (Excl CRANES) | -- | -- | 0 | **not_found** |

**Gap**: No CC rule exists for CHANDIGARH + Misc D CE. The CC sheet has 2 Chandigarh rules but none for CE/miscellaneous equipment.

### GOA (0 Comp, 2 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T Tanker | 45% | 2024_GO_146 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 45% | 2024_GO_146 | 12 |

Rule 2024_GO_146: Goa MHCV 12-20T, COA 45%

### GUJARAT (4 Comp, 3 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 20-40T Tanker | 28% | 2025_GJ_177 | 13 |
| CV_Comp | MHCV 20-40T Truck | 20% | 2024_GJ_136 | 13 |
| CV_Comp | MHCV >40T Tanker | 20% | 2025_GJ_170 | 12 |
| CV_Comp | MHCV >40T Truck | 15% | 2025_GJ_202 | 12 |
| CV_AOTP | MHCV 12-20T Tanker | 45% | 2024_GJ_139 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 45% | 2024_GJ_139 | 12 |
| CV_AOTP | MHCV 20-40T Trailer | 45% | 2024_GJ_139 | 12 |

### HIMACHALPRADESH (0 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T Tanker | 40% | 2024_HP_161 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 40% | 2024_HP_161 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 40% | 2024_HP_161 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 40% | 2024_HP_162 | 12 |

### JAIPUR (2 Comp, 0 AOTP) -- 1 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | PCV 3W Petrol/CNG New | 30% | 2023_RJ_23 | 10 | resolved |
| CV_Comp | Tractor New | -- | -- | 0 | **not_found** |

**Gap**: No CC rule exists for JAIPUR / Tractor New. The CC sheet has Rajasthan rules but none for Tractors.

### JAMMU AND KASHMIR (2 Comp, 7 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Tipper | 40% | 2024_JK_149 | 12 |
| CV_Comp | MHCV 12-20T Truck | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 12-20T Tanker | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 20-40T Tanker | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 20-40T Tipper | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 20-40T Trailer | 40% | 2024_JK_149 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 40% | 2024_JK_149 | 12 |

Rule 2024_JK_149: J&K MHCV 12-20T and 20-40T (multi-line tonnage), All ages/transactions, COA 40%

### JHARKHAND (11 Comp, 8 AOTP) -- 1 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | MHCV 12-20T Tanker | 15% | 2024_MHCV_JH1 | 12 | resolved |
| CV_Comp | MHCV 12-20T Tipper | 18% | 2024_MHCV_JH1 | 12 | resolved |
| CV_Comp | MHCV 12-20T Truck | 20% | 2024_MHCV_JH1 | 12 | resolved |
| CV_Comp | MHCV 20-40T Tanker | 22% | 2024_MHCV_JH1 | 13 | resolved |
| CV_Comp | MHCV 20-40T Tipper | 25% | 2024_MHCV_JH1 | 13 | resolved |
| CV_Comp | MHCV 20-40T Trailer | 20% | 2024_MHCV_JH1 | 12 | resolved |
| CV_Comp | MHCV 20-40T Truck | 20% | 2024_MHCV_JH1 | 13 | resolved |
| CV_Comp | MHCV >40T Tanker | 22% | 2024_MHCV_JH1 | 13 | resolved |
| CV_Comp | MHCV >40T Tipper/Dumper | 18% | 2024_MHCV_JH1 | 12 | resolved |
| CV_Comp | MHCV >40T Trailer | 18% | 2024_MHCV_JH1 | 13 | resolved |
| CV_Comp | PCV 3W Petrol/CNG New | -- | -- | 0 | **not_found** |
| CV_AOTP | MHCV 12-20T Tanker | 15% | 2024_MHCV_JH1 | 12 | resolved |
| CV_AOTP | MHCV 12-20T Tipper | 18% | 2024_MHCV_JH1 | 12 | resolved |
| CV_AOTP | MHCV 12-20T Truck | 20% | 2024_MHCV_JH1 | 12 | resolved |
| CV_AOTP | MHCV 20-40T Tanker | 22% | 2024_MHCV_JH1 | 13 | resolved |
| CV_AOTP | MHCV 20-40T Tipper | 25% | 2024_MHCV_JH1 | 13 | resolved |
| CV_AOTP | MHCV 20-40T Trailer | 20% | 2024_MHCV_JH1 | 12 | resolved |
| CV_AOTP | MHCV 20-40T Truck | 20% | 2024_MHCV_JH1 | 13 | resolved |
| CV_AOTP | MHCV >40T Trailer | 18% | 2024_MHCV_JH1 | 13 | resolved |

**Gap**: JHARKHAND / PCV 3W Petrol/CNG New -- No CC rule for Jharkhand PCV 3W vehicles. The CC sheet has 30 Jharkhand rules but all are for GCV (goods carrying) segments.

### KANPUR (4 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | PCV 3W Others (Diesel) | 20% | 2023_UP_39 | 10 |
| CV_Comp | PCV 3W Petrol/CNG New | 20% | 2023_UP_39 | 10 |
| CV_Comp | PCV 3W Petrol/CNG Old | 20% | 2023_UP_39 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |

### KARNATAKA (1 Comp, 2 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 20-40T Tipper | 20% | 2023_KA_93 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |
| CV_AOTP | MHCV 20-40T Tipper | 20% | 2023_KA_93 | 12 |

### KERALA (0 Comp, 3 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T Tanker | 30% | 2024_KL_151 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 30% | 2024_KL_151 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 30% | 2024_KL_151 | 12 |

### KOLKATA (7 Comp, 5 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Tanker | 25% | 2024_MHCV_WB | 13 |
| CV_Comp | MHCV 20-40T Tanker | 35% | 2024_WB_152 | 12 |
| CV_Comp | MHCV 20-40T Tipper | 35% | 2024_WB_152 | 12 |
| CV_Comp | MHCV 20-40T Truck | 35% | 2024_WB_152 | 12 |
| CV_Comp | MHCV >40T Tipper/Dumper | 20% | 2024_MHCV_WB | 12 |
| CV_Comp | MHCV >40T Trailer | 10% | 2024_MHCV_WB | 13 |
| CV_Comp | MHCV >40T Truck | 12% | 2024_MHCV_WB | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 18% | 2024_MHCV_WB | 13 |
| CV_AOTP | MHCV 12-20T Truck | 25% | 2024_MHCV_WB | 12 |
| CV_AOTP | MHCV 20-40T Tanker | 35% | 2024_WB_152 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 35% | 2024_WB_152 | 12 |
| CV_AOTP | MHCV >40T Trailer | 10% | 2024_MHCV_WB | 13 |

### LUCKNOW (4 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |
| CV_Comp | PCV 3W Others (Diesel) | 20% | 2023_UP_39 | 10 |
| CV_Comp | PCV 3W Petrol/CNG New | 20% | 2023_UP_39 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |
| CV_AOTP | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |

### LUDHIANA (4 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | SCV <2450 GVW New | 35% | 2023_PB_9 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2024_PB_130 | 10 |
| CV_Comp | SCV >= 2450 GVW Old | 45% | 2024_PB_130 | 10 |
| CV_Comp | MHCV 12-20T Truck | 25% | 2024_PB_157 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 25% | 2024_PB_157 | 12 |

### MAHARASHTRA (4 Comp, 11 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV >40T (all subtypes) | 15% | 2023_MH_52 | 10 |
| CV_AOTP | MHCV 12-20T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV >40T (all subtypes) | 15% | 2023_MH_52 | 10 |

Rule 2024_MH_153: Maharashtra MHCV 12-20T and 20-40T, All ages, All transactions, All mfr, TP, COA 35%
Rule 2023_MH_52: Maharashtra MHCV >40T, All ages, All transactions, All mfr, COA 15%

### MANGALORE (1 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |

### MUMBAI (8 Comp, 10 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 20-40T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_Comp | MHCV >40T (all subtypes) | 15% | 2023_MH_52 | 10 |
| CV_AOTP | MHCV 12-20T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV >40T Tipper/Dumper/Trailer/Truck | 15% | 2023_MH_52 | 10 |

### MYSORE (1 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 17% | 2023_KA_91 | 12 |

### NAGPUR (0 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 20-40T Tanker | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T Tipper | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T Trailer | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 35% | 2024_MH_153 | 12 |

### NASHIK (0 Comp, 8 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T Tanker/Tipper/Truck | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV >40T Tanker/Tipper/Dumper | 15% | 2023_MH_52 | 10 |

### NCR (3 Comp, 2 AOTP) -- 2 needs_review

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | MHCV 12-20T Tanker | 15% | 2023_DL_70 | 12 | resolved |
| CV_Comp | MHCV 12-20T Tipper | 15% | 2023_DL_70 | 12 | resolved |
| CV_Comp | MHCV 12-20T Truck | 15% | 2023_DL_70 | 12 | resolved |
| CV_Comp | LCV 7.5-12T | 15% | 2023_DL_70 | 9 | **needs_review** |
| CV_AOTP | LCV 7.5-12T | 15% | 2023_DL_70 | 9 | **needs_review** |

**Needs review**: NCR / LCV 7.5-12T scores 9 (just below threshold). Rule 2023_DL_70 has multi-line tonnage that includes `GCV GVW >7.5 TON & <=12 TON` which matches LCV 7.5-12T, but the state match is partial (NCR -> DELHI = +3 instead of +5), bringing the score to 9 instead of 11. The match is likely correct but flagged for manual verification.

### ODISHA (4 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV >40T (all subtypes) | 10% | 2024_OD_124 | 10 |
| CV_AOTP | MHCV >40T (all subtypes) | 10% | 2024_OD_124 | 10 |

### PATNA (3 Comp, 2 AOTP) -- 2 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | MHCV 12-20T Tanker | 21% | 2024_MHCV_BR | 13 | resolved |
| CV_Comp | MHCV 12-20T Tipper | -- | -- | 0 | **not_found** |
| CV_Comp | MHCV 12-20T Truck | -- | -- | 0 | **not_found** |
| CV_AOTP | MHCV 12-20T Tanker | 21% | 2024_MHCV_BR | 13 | resolved |
| CV_AOTP | MHCV 20-40T Tipper | 27% | 2024_MHCV_BR | 13 | resolved |

**Gap**: PATNA / MHCV 12-20T Tipper and PATNA / MHCV 12-20T Truck have no matching CC rule. Rule 2024_MHCV_BR covers Bihar MHCV 12-20T but only Tanker subtype (not Tipper or Truck for Patna specifically). The Tanker matches because the CC rule tonnage line explicitly includes `(TANKER)`.

### PUNE (0 Comp, 13 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 12-20T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV 20-40T (all subtypes) | 35% | 2024_MH_153 | 12 |
| CV_AOTP | MHCV >40T (all subtypes) | 15% | 2023_MH_52 | 10 |

### PUNJAB (6 Comp, 5 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | SCV >= 2450 GVW New | 45% | 2024_PB_130 | 10 |
| CV_Comp | SCV >= 2450 GVW Old | 45% | 2024_PB_130 | 10 |
| CV_Comp | MHCV 12-20T (Tanker/Tipper/Truck) | 25% | 2024_PB_157 | 12 |
| CV_Comp | MHCV 20-40T Truck | 25% | 2024_PB_157 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 25% | 2024_PB_157 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 25% | 2024_PB_157 | 12 |
| CV_AOTP | MHCV 20-40T (Tanker/Tipper/Truck) | 25% | 2024_PB_157 | 12 |

### RAJASTHAN (2 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 20% | 2025_RJ_194 | 12 |
| CV_Comp | MHCV >40T Truck | 20% | 2025_RJ_194 | 12 |

### RAJKOT (1 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 20-40T Tanker | 28% | 2025_GJ_177 | 13 |

### RANCHI (2 Comp, 0 AOTP) -- 2 not_found

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | MHCV >40T Truck | -- | -- | 0 | **not_found** |
| CV_Comp | PCV 3W Petrol/CNG Old | -- | -- | 0 | **not_found** |

**Gap**: RANCHI / MHCV >40T Truck -- Rule 2024_MHCV_JH1 covers Jharkhand MHCV >40T but only Tanker/Tipper/Trailer subtypes, not Truck.
RANCHI / PCV 3W Petrol/CNG Old -- No Jharkhand CC rule exists for PCV 3W (same gap as JHARKHAND/PCV 3W New).

### TELANGANA (0 Comp, 2 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 20-40T Truck | 20% | 2023_TS_66 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 20% | 2023_TS_66 | 12 |

### TRIPURA (1 Comp, 0 AOTP) -- 1 needs_review

| Sheet | Segment | Commission | Rule ID | Score | Status |
|-------|---------|-----------|---------|-------|--------|
| CV_Comp | SCV >= 2450 GVW Old | 45% | 2023_TR_3 | 9 | **needs_review** |

**Needs review**: Score 9 (state=5 + tonnage=5 - 1 for unmatched age). Rule 2023_TR_3 covers Tripura SCV >=2450 but with an age restriction that doesn't match the query. The match is likely correct but flagged.

### UP-EAST (3 Comp, 8 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |
| CV_Comp | PCV 3W Petrol/CNG New | 20% | 2023_UP_39 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |
| CV_AOTP | MHCV 12-20T (Tanker/Tipper) | 35% | 2024_UP_159 | 12 |
| CV_AOTP | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |
| CV_AOTP | MHCV 20-40T (Tanker/Tipper/Truck) | 25% | 2025_UP_196 | 12 |
| CV_AOTP | MHCV 20-40T Trailer | 35% | 2024_UP_159 | 12 |

### UP-WEST (1 Comp, 0 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |

### UTTARAKHAND (1 Comp, 6 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 25% | 2024_UK_160 | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 25% | 2024_UK_160 | 12 |
| CV_AOTP | MHCV 20-40T (all subtypes) | 25% | 2024_UK_160 | 12 |

### VAPI (0 Comp, 1 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_AOTP | MHCV 20-40T Tanker | 28% | 2025_GJ_177 | 13 |

VAPI normalizes to GUJARAT state, matching rule 2025_GJ_177.

### VARANASI (3 Comp, 8 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |
| CV_Comp | PCV 3W Petrol/CNG New | 20% | 2023_UP_39 | 10 |
| CV_Comp | SCV >= 2450 GVW New | 45% | 2023_UP_80 | 10 |
| CV_AOTP | MHCV 12-20T Truck | 16% | 2023_UP_46 | 12 |
| CV_AOTP | MHCV 20-40T (Tanker/Tipper/Truck) | 25% | 2025_UP_196 | 12 |
| CV_AOTP | MHCV 12-20T (Tanker/Tipper) | 35% | 2024_UP_159 | 12 |
| CV_AOTP | MHCV 20-40T Trailer | 35% | 2024_UP_159 | 12 |

### VIJAYWADA (3 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 35% | 2024_AP_141 | 12 |
| CV_Comp | MHCV 20-40T Tipper | 25% | 2023_AP_15 | 12 |
| CV_Comp | MHCV 20-40T Truck | 25% | 2023_AP_65 | 12 |
| CV_AOTP | MHCV 12-20T (Tanker/Tipper/Truck) | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 25% | 2023_AP_65 | 12 |

### VISHAKAPATTNAM (1 Comp, 4 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Truck | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 12-20T (Tanker/Tipper/Truck) | 35% | 2024_AP_141 | 12 |
| CV_AOTP | MHCV 20-40T Truck | 25% | 2023_AP_65 | 12 |

### WESTBENGAL (10 Comp, 8 AOTP)

| Sheet | Segment | Commission | Rule ID | Score |
|-------|---------|-----------|---------|-------|
| CV_Comp | MHCV 12-20T Tanker | 25% | 2024_MHCV_WB | 13 |
| CV_Comp | MHCV 12-20T Tipper | 18% | 2024_MHCV_WB | 13 |
| CV_Comp | MHCV 12-20T Truck | 20% | 2024_MHCV_WB | 12 |
| CV_Comp | MHCV 20-40T (all subtypes) | 35% | 2024_WB_152 | 12 |
| CV_Comp | MHCV >40T Tanker | 25% | 2024_MHCV_WB | 13 |
| CV_Comp | MHCV >40T Tipper/Dumper | 20% | 2024_MHCV_WB | 12 |
| CV_Comp | MHCV >40T Truck | 12% | 2024_MHCV_WB | 12 |
| CV_AOTP | MHCV 12-20T Tipper | 18% | 2024_MHCV_WB | 13 |
| CV_AOTP | MHCV 12-20T Truck | 25% | 2024_MHCV_WB | 12 |
| CV_AOTP | MHCV 20-40T (all subtypes) | 35% | 2024_WB_152 | 12 |
| CV_AOTP | MHCV >40T Tanker | 25% | 2024_MHCV_WB | 13 |
| CV_AOTP | MHCV >40T Tipper/Dumper | 20% | 2024_MHCV_WB | 12 |
| CV_AOTP | MHCV >40T Trailer | 10% | 2024_MHCV_WB | 13 |
| CV_AOTP | MHCV >40T Truck | 12% | 2024_MHCV_WB | 12 |

---

## Not-Found Cells (8 total)

These cells contain `CC` in the grid but no matching CC rule exists in the CC sheet:

| # | Location | Segment | Root Cause |
|---|----------|---------|------------|
| 1 | BIHAR | MHCV 12-20T Tipper | CC rule 2024_MHCV_BR covers Bihar MHCV 12-20T but only Tanker subtype |
| 2 | PATNA | MHCV 12-20T Tipper | Same as above -- PATNA normalizes to BIHAR |
| 3 | PATNA | MHCV 12-20T Truck | CC rule for Bihar MHCV 12-20T covers Tanker only, not Truck |
| 4 | JHARKHAND | PCV 3W Petrol/CNG New | All 30 Jharkhand CC rules are for GCV segments, none for PCV 3W |
| 5 | RANCHI | PCV 3W Petrol/CNG Old | Same gap -- RANCHI normalizes to JHARKHAND |
| 6 | RANCHI | MHCV >40T Truck | Rule 2024_MHCV_JH1 covers >40T Tanker/Tipper/Trailer but not Truck |
| 7 | CHANDIGARH | Misc D CE (Excl CRANES) | No CC rule for Chandigarh + CE/miscellaneous equipment |
| 8 | JAIPUR | Tractor New | No CC rule for Rajasthan Tractors |

### Pattern in Not-Found Cells

- **Bihar/Patna (3 cells)**: Missing Tipper/Truck subtypes in MHCV 12-20T CC rules
- **Jharkhand/Ranchi (3 cells)**: Missing PCV 3W rules entirely; missing >40T Truck subtype
- **Chandigarh (1 cell)**: Misc D CE is a niche segment with no CC coverage
- **Jaipur (1 cell)**: Tractor is a niche segment with no CC coverage in Rajasthan

These 8 cells produce output rows with status `not_found` -> `needs_review` in the uploader file.

---

## Needs-Review Cells (3 total)

These cells match a CC rule but with a score below the confidence threshold of 10:

| # | Location | Segment | Sheet | Rule | Commission | Score | Reason |
|---|----------|---------|-------|------|-----------|-------|--------|
| 1 | TRIPURA | SCV >= 2450 GVW Old | CV_Comp | 2023_TR_3 | 45% | 9 | State match (+5) + tonnage (+5) - age mismatch penalty (-1) = 9 |
| 2 | NCR | LCV 7.5-12T | CV_Comp | 2023_DL_70 | 15% | 9 | Partial state match: NCR->DELHI (+3) + tonnage (+5) + age (+2) - mismatch (-1) = 9 |
| 3 | NCR | LCV 7.5-12T | CV_AOTP | 2023_DL_70 | 15% | 9 | Same as above for AOTP sheet |

All three are likely correct matches that score just below the threshold due to:
- NCR: State normalization from NCR to DELHI yields a partial match (+3) instead of exact (+5)
- TRIPURA: Rule has an age filter that creates a -1 penalty

---

## Most-Used CC Rules

| Rule ID | Cells Matched | Locations | Primary Segments |
|---------|--------------|-----------|-----------------|
| 2024_MH_153 | 35 | MAHARASHTRA, MUMBAI, NAGPUR, NASHIK, PUNE | MHCV 12-20T, MHCV 20-40T (35%) |
| 2023_MH_52 | 23 | MAHARASHTRA, MUMBAI, NASHIK, PUNE | MHCV >40T (15%) |
| 2024_MHCV_JH1 | 20 | JHARKHAND, RANCHI | MHCV 12-20T/20-40T/>40T (15-25%) |
| 2024_MHCV_WB | 18 | WESTBENGAL, KOLKATA | MHCV 12-20T/>40T (10-25%) |
| 2024_AP_141 | 12 | ANDHRAPRADESH, VIJAYWADA, VISHAKAPATTNAM | MHCV 12-20T (35%) |
| 2024_WB_152 | 12 | WESTBENGAL, KOLKATA | MHCV 20-40T (35%) |
| 2024_OD_124 | 12 | ODISHA, BHUBANESHWAR&CUTTAK | MHCV >40T (10%) |
| 2024_MHCV_BR | 11 | BIHAR, PATNA | MHCV 12-20T/20-40T (20-27%) |
| 2023_UP_39 | 11 | ALLAHABAD, KANPUR, LUCKNOW, UP-EAST | PCV 3W (20%) |
| 2024_PB_157 | 11 | PUNJAB, LUDHIANA | MHCV 12-20T/20-40T (25%) |

---

## Implementation Details

### Key Code Locations

| File | Location | Purpose |
|------|----------|---------|
| `scripts/council_call_mapper.py:16-31` | `CouncilCallRule` dataclass | CC rule data structure |
| `scripts/council_call_mapper.py:35-65` | `TONNAGE_TO_CV_COLUMN` | Tonnage pattern -> CV column mapping |
| `scripts/council_call_mapper.py:88-181` | `STATE_NAME_MAP` | State normalization dictionary |
| `scripts/council_call_mapper.py:233-265` | `_load_council_calls()` | Parses CC sheet into rule objects |
| `scripts/council_call_mapper.py:300-382` | `_tonnage_matches_cv_column()` | Multi-line tonnage matching with fuel type |
| `scripts/council_call_mapper.py:420-447` | `_parse_age()` | Age string -> (min, max) years |
| `scripts/council_call_mapper.py:546-637` | `find_matching_rules()` | Core scoring algorithm |
| `scripts/council_call_mapper.py:639-675` | `resolve_cc()` | Single best match resolution |
| `scripts/council_call_mapper.py:730-790` | `resolve_cc_all_rates()` | Multi-rate resolution for age splits |
| `scripts/council_call_mapper.py:792-824` | `parse_rto_location()` | RTO location filtering (All/Except/Include) |
| `scripts/council_call_mapper.py:678-728` | `cc_rule_to_years_casetype()` | Convert CC age/transaction to output fields |

### How CC Resolution Integrates with the Pipeline

```
process_cv_grid.py
  |
  |-- For each grid cell:
  |     parse_cell_value(cell_text)
  |       |
  |       |-- If cell_text == "CC":
  |       |     cc_mapper.resolve_cc_all_rates(location, segment)
  |       |     Returns list of (commission, status, rule) tuples
  |       |     Each tuple -> one or more output rows
  |       |
  |       |-- If cell_text == "CC,Others:X%":
  |       |     Split into CC part and Others part
  |       |     CC part: resolve_cc_all_rates() for matching conditions
  |       |     Others part: X% for non-matching conditions
```

### April 2026 Decision: All CC Rules Are Active

In the April grid, all CC rules have status `Active` (previously `Continued`/`Continue`). The code was simplified to treat ALL CC rules as active unconditionally, removing the date-based expiration logic that existed in the Feb version. See `council_call_mapper.py:630-631`.

---

## How to Handle New CC Gaps

When a new grid introduces CC cells that don't match any rule:

1. **Check the CC sheet** -- Is there a new rule that should match but doesn't due to tonnage/state normalization?
2. **Update `TONNAGE_TO_CV_COLUMN`** -- If a new tonnage pattern exists in the CC sheet, add the mapping
3. **Update `STATE_NAME_MAP`** -- If a new city/cluster appears in the grid, add its state mapping
4. **If no CC rule exists** -- The cell will output as `needs_review`. This is a genuine gap in the CC sheet that must be resolved with the insurer

---

## Reference Files

| File | Purpose |
|------|---------|
| `input/CV Grid_April 26_Old Format.xlsx` (CC sheet) | Source of all 166 Council Call rules |
| `scripts/council_call_mapper.py` | CC resolution implementation |
| `scripts/process_cv_grid.py` | Pipeline integration |
| `output/CC_Cells_Analysis.xlsx` | Full analysis of all 274 CC cells with matched rules |
