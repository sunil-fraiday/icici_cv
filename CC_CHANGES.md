# CC (Council Call) — Changes Log

All changes relate to how CC cells in the CV Grid are resolved to actual commission rates and assigned to the correct RTOs.

---

## 1. SCV Sub-Weight Tonnage Patterns

**File:** `scripts/council_call_mapper.py` — `TONNAGE_TO_CV_COLUMN` dict

**Problem:** Both `GCV GVW <=3.5 TON - <=2450KG` and `GCV GVW <=3.5 TON - >2450KG` normalized to contain the generic token `GCVGVW<=3.5TON`, so both CC rules matched the generic `"SCV"` column. This caused rules for `SCV >= 2450 GVW` (e.g. rule `2024_PB_131` for Mahindra) to bleed into the `SCV <2450 GVW` segment.

**Fix:** Added specific sub-weight patterns **before** the generic entry so the most specific match wins:

```python
"GCVGVW<=3.5TON-<=2450KG": "SCV <2450 GVW",
"GCVGVW<=3.5TON-<=2450":   "SCV <2450 GVW",
"GCVGVW<=3.5TON->2450KG":  "SCV >= 2450 GVW",
"GCVGVW<=3.5TON->2450":    "SCV >= 2450 GVW",
"GCVGVW<=3.5TON":           "SCV",          # generic fallback
```

---

## 2. Tonnage Pattern Fallthrough Fix

**File:** `scripts/council_call_mapper.py` — `_tonnage_matches_cv_column()`

**Problem:** After the specific pattern `GCVGVW<=3.5TON->2450KG` matched the tonnage line and correctly determined the rule targets `SCV >= 2450 GVW` (not our target column), the inner `for pattern` loop did **not** break. It continued to the generic `GCVGVW<=3.5TON` pattern, which mapped to `"SCV"`, and `"SCV" in "SCV <2450 GVW NEW"` returned `True` — a false match.

**Fix:** Added `break` after the pattern matched the tonnage line but the cv_column didn't align. This prevents less-specific patterns from spuriously matching once a more specific pattern has already identified the tonnage line's category:

```python
# After the staff bus check — still inside `if pattern_normalized in line_normalized:`
# Pattern matched this line but targets a different CV column.
# Stop checking less-specific patterns for this line.
break
```

**Result:** Rule `2024_PB_131` (Mahindra, `>2450KG` tonnage) no longer matches `SCV <2450 GVW New`.

---

## 3. `_matches_transaction` — Token-Based Matching

**File:** `scripts/council_call_mapper.py` — `_matches_transaction()`

**Problem:** The check `'NEW' in case_upper` used naive substring matching. Since `case_type='Used,Renewal,Renewal Breakin'` contains the word `RENEWAL`, which itself contains `NEW` as a substring, NEW-transaction CC rules incorrectly matched Old/Renewal columns.

**Fix:** Changed to token-based matching — split `case_type` on commas and spaces, then check if `'NEW'` is an exact token:

```python
# Before (broken):
if 'NEW' in rule_txn_upper and 'NEW' in case_upper:
    return True

# After (fixed):
case_tokens = set(t.strip() for t in case_upper.replace(',', ' ').split() if t.strip())
if 'NEW' in rule_txn_upper:
    if 'NEW' in case_tokens:   # exact token, not substring
        return True
```

**Result:** Rule `2023_PB_9` (txn=NEW, Tata, 35%) no longer appears in the `SCV <2450 GVW Old` output.

---

## 4. `resolve_cc_all_rates` — Pass `case_type` Through

**File:** `scripts/council_call_mapper.py` — `resolve_cc_all_rates()`

**Problem:** `resolve_cc_all_rates` accepted a `case_type` parameter but called `find_matching_rules` with `case_type=None` hardcoded. This meant all CC rules (New, Old, All) matched regardless of which column was being processed.

**Fix:** Pass `case_type` through to `find_matching_rules`:

```python
# Before:
all_matches = self.find_matching_rules(
    rto_cluster, cv_column, make, years=None, case_type=None, ...
)

# After:
all_matches = self.find_matching_rules(
    rto_cluster, cv_column, make, years=None, case_type=case_type, ...
)
```

---

## 5. Space-Separated City Names in `rto_location`

**File:** `scripts/select_district_mapper.py` — `get_rto_codes_for_districts()`

**Problem:** Some CC rules store multiple cities in `rto_location` separated by spaces (e.g. `"Udaipur Jodhpur"`) rather than commas. `parse_rto_location()` returns this as a single string `['Udaipur Jodhpur']`, which fails the district lookup.

**Fix:** Added a last-resort space-split fallback. If a multi-word district string fails all lookups, it is split by spaces and each token resolved individually. The result is accepted only if **every** token resolves (to avoid breaking genuine multi-word city names like `"Sawai Madhopur"`):

```python
parts = district_upper.split()
if len(parts) > 1:
    part_codes_all = []
    all_resolved = True
    for part in parts:
        # ... resolve each token ...
        if not part_codes:
            all_resolved = False
            break
    if all_resolved and part_codes_all:
        rto_codes.extend(part_codes_all)
        matched = True
```

**Result:** `"Udaipur Jodhpur"` → `['RJ19', 'RJ27']`; `"Sawai Madhopur"` still resolves as a single city → `['RJ25']`.

---

## 6. Location Split — Mixed CC Cells (`process_cv_grid.py`)

**File:** `scripts/process_cv_grid.py` — mixed CC block (the `CC,Others:X%` handling)

### 6a. Initial Location Split (Udaipur/Jodhpur)

**Problem/Context:** Rule `2023_RJ_63` for GCV 3W has `rto_location='Udaipur Jodhpur'` (include mode). Without any location awareness, the CC rate (40%) was being assigned to all 53 Rajasthan RTOs when it should only apply to Jodhpur and Udaipur.

**Fix:** Added a location split pass in the mixed CC block. After resolving `cc_all_rates`, the first CC rule's `rto_location` is inspected:
- **include mode** → CC rules get those RTOs; Others rules get the complement
- **exclude mode** → CC rules get the non-excluded RTOs; Others rules get the excluded RTOs

Each resolved rule has `_specific_rto_codes` set to restrict it to its own RTO subset.

### 6b. Per-Rule Location Split (Jaipur + Bhilwara)

**Problem:** The initial fix used a single `break` after the first CC rule, meaning ALL CC rules inherited the first rule's RTO set. In cases where multiple CC rules each target different locations (e.g. rule A → Jaipur, rule B → Bhilwara), only the first rule's RTOs were used for all rules. Bhilwara's Tata rule was incorrectly assigned Jaipur RTOs.

**Fix:** Pre-compute a per-rule RTO map (`cc_rate_rto_map`) by iterating all CC rules before entering the resolved-rules loop:

```python
all_claimed_rtos: set = set()
cc_rate_rto_map: list = []          # one entry per cc_all_rates entry

for _cc_comm, _cc_status, _cc_rule in cc_all_rates:
    if _cc_rule has a location-specific include/exclude:
        resolve its RTOs -> rule_rtos
        cc_rate_rto_map.append(rule_rtos)
        all_claimed_rtos.update(rule_rtos)
    else:
        cc_rate_rto_map.append(None)    # no restriction

# Others RTOs = cluster minus all claimed RTOs
others_rtos = [c for c in cluster_rto_codes if c not in all_claimed_rtos]

# Fill None entries with others_rtos (or full cluster if no split)
cc_rate_rto_map = [
    rtos if rtos is not None else (others_rtos if location_split else cluster_rto_codes)
    for rtos in cc_rate_rto_map
]
```

Each CC rule in the inner loop then uses `cc_rate_rto_map[cc_idx]` for its `_specific_rto_codes`. Others rules use `others_rtos`.

**Result for Rajasthan SCV <2450 GVW New:**

| Rule | Make | RTOs |
|------|------|------|
| `2023_RJ_90` | Maruti 35% | RJ47, RJ52 (Jaipur) |
| `2023_RJ_13` | Tata 45% | RJ06 (Bhilwara) |
| Others 45% | !=BharatBenz | 50 remaining RJ codes |

---

## Summary of Files Changed

| File | Changes |
|------|---------|
| `scripts/council_call_mapper.py` | SCV sub-weight patterns, tonnage fallthrough `break`, token-based `_matches_transaction`, `case_type` passthrough in `resolve_cc_all_rates` |
| `scripts/select_district_mapper.py` | Space-split fallback in `get_rto_codes_for_districts` |
| `scripts/process_cv_grid.py` | Location split for mixed CC cells (initial + per-rule redesign) |
