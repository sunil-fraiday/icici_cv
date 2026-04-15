"""
Compare Generated vs Manual at RTO Code Level (V3)

Improvements over V2:
- Bidirectional comparison: catches RTOs/rules in manual but missing from generated
- Shows Policy Type in mismatch output for easier debugging
- Adds --all flag to run all segments at once

Matching Key: RTO Code + Segment
Comparison: All criteria columns + OD/TP rates
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Set
import argparse
import re


# Column mappings between Generated and Manual files
COLUMN_MAPPING = {
    # Matching keys
    "rto_code": {"generated": "RTO Code*", "manual": "Zone ID"},
    "segment": {"generated": None, "manual": "Remarks 1"},

    # Criteria columns (25 columns)
    "vehicle_type": {"generated": "Vehicle Type*", "manual": "Vehicle type"},
    "vehicle_sub_type": {"generated": "Vehicle Sub Type", "manual": "Vehicle Sub Type"},
    "policy_type": {"generated": "Policy Type*", "manual": "Policy Type"},
    "fuel_type": {"generated": "Fuel Type", "manual": "Fuel Type"},
    "make": {"generated": "Make", "manual": "Make"},
    "model": {"generated": "Model", "manual": "Model"},
    "vehicle_cc": {"generated": "Vehicle CC", "manual": "Vehicle CC"},
    "seating_capacity": {"generated": "Seating Capacity", "manual": "Seating Capacity"},
    "gross_weight": {"generated": "Gross Weight", "manual": "Gross Weight"},
    "ncb": {"generated": "NCB", "manual": "NCB"},
    "zd_nzd": {"generated": "ZD/NZD", "manual": "ZD/NZD"},
    "cpa_premium": {"generated": "CPA Premium", "manual": "CPA Premium"},
    "years": {"generated": "Years", "manual": "Years"},
    "case_type": {"generated": "Case Type", "manual": "Case Type"},
    "booking_mode": {"generated": "Booking Mode", "manual": "Booking Mode"},
    "fourth_year_renewal": {"generated": "Fourth Year Renewal*", "manual": "Fourth Year Renewal"},
    "od_tenure": {"generated": "OD Tenure", "manual": "OD Tenure"},
    "tp_tenure": {"generated": "TP Tenure", "manual": "TP Tenure"},
    "od_discount": {"generated": "OD Discount", "manual": "OD Discount"},
    "owner_type": {"generated": "Owner Type", "manual": "Owner Type"},
    "vehicle_sub_usage_type": {"generated": "Vehicle Sub Usage Type", "manual": "Vehicle Sub Usage Type"},
    "imt_34": {"generated": "IMT 34", "manual": "IMT 34"},
    "kaali_peeli": {"generated": "Kaali Peeli", "manual": "Kaali Peeli"},
    "flat_beds": {"generated": "Flat Beds", "manual": "Flat Bed"},
    "idv": {"generated": "IDV", "manual": "IDV"},

    # Rate columns (to compare)
    "od_rate": {"generated": "Total OD Commission*", "manual": "OD In Rate"},
    "tp_rate": {"generated": "Total TP Commission*", "manual": "TP In Rate"},
}

# Segment definitions
# Key = _Column value in generated file = Remarks 1 value in manual file
SEGMENTS = {
    # GCV Master sheet segments
    "GCV 3W New":           {"remarks_1": "GCV 3W New", "sheet": "GCV Master"},
    "GCV 3W Old":           {"remarks_1": "GCV 3W Old", "sheet": "GCV Master"},
    "GCV 3W Electric":      {"remarks_1": "GCV 3W Electric", "sheet": "GCV Master"},
    "SCV <2450 GVW New":    {"remarks_1": "SCV <2450 GVW New", "sheet": "GCV Master"},
    "SCV <2450 GVW Old":    {"remarks_1": "SCV <2450 GVW Old", "sheet": "GCV Master"},
    "SCV >= 2450 GVW New":  {"remarks_1": "SCV >= 2450 GVW New", "sheet": "GCV Master"},
    "SCV >= 2450 GVW Old":  {"remarks_1": "SCV >= 2450 GVW Old", "sheet": "GCV Master"},
    "LCV 3.5-7.5T":         {"remarks_1": "LCV 3.5-7.5T", "sheet": "GCV Master"},
    "LCV 7.5-12T":          {"remarks_1": "LCV 7.5-12T", "sheet": "GCV Master"},
    "MHCV 12-20T Tanker":   {"remarks_1": "MHCV 12-20T Tanker", "sheet": "GCV Master"},
    "MHCV 12-20T Tipper":   {"remarks_1": "MHCV 12-20T Tipper", "sheet": "GCV Master"},
    "MHCV 12-20T Truck":    {"remarks_1": "MHCV 12-20T Truck", "sheet": "GCV Master"},
    "MHCV 20-40T Tanker":   {"remarks_1": "MHCV 20-40T Tanker", "sheet": "GCV Master"},
    "MHCV 20-40T Tipper":   {"remarks_1": "MHCV 20-40T Tipper", "sheet": "GCV Master"},
    "MHCV 20-40T Truck":    {"remarks_1": "MHCV 20-40T Truck", "sheet": "GCV Master"},
    "MHCV 20-40T Trailer":  {"remarks_1": "MHCV 20-40T Trailer", "sheet": "GCV Master"},
    "MHCV >40T Tanker":     {"remarks_1": "MHCV >40T Tanker", "sheet": "GCV Master"},
    "MHCV >40T Tipper/ Dumper": {"remarks_1": "MHCV >40T Tipper/ Dumper", "sheet": "GCV Master"},
    "MHCV >40T Trailer":    {"remarks_1": "MHCV >40T Trailer", "sheet": "GCV Master"},
    "MHCV >40T Truck":      {"remarks_1": "MHCV >40T Truck", "sheet": "GCV Master"},

    # "Other than GCV" sheet segments
    "PCV 3W Petrol/CNG New":    {"remarks_1": "PCV 3W Petrol/CNG New", "sheet": "Other than GCV"},
    "PCV 3W Petrol/CNG Old":    {"remarks_1": "PCV 3W Petrol/CNG Old", "sheet": "Other than GCV"},
    "PCV 3W Electric":           {"remarks_1": "PCV 3W Electric", "sheet": "Other than GCV"},
    "PCV 3W Others (Diesel)":    {"remarks_1": "PCV 3W Others (Diesel)", "sheet": "Other than GCV"},
    "PCV(2W)":                   {"remarks_1": "PCV(2W)", "sheet": "Other than GCV"},
    "PCVTAXI<=1000CC":           {"remarks_1": "PCVTAXI<=1000CC", "sheet": "Other than GCV"},
    "PCVTAXI>1000CC":            {"remarks_1": "PCVTAXI>1000CC", "sheet": "Other than GCV"},
    "PCVTAXI_ELECTRIC":          {"remarks_1": "PCVTAXI_ELECTRIC", "sheet": "Other than GCV"},
    "MIsc D CE (Excluding CRANES)": {"remarks_1": "MIsc D CE (Excluding CRANES)", "sheet": "Other than GCV"},
    "Tractor New":               {"remarks_1": "Tractor New", "sheet": "Other than GCV"},
    "Tractor Old":               {"remarks_1": "Tractor Old", "sheet": "Other than GCV"},
    "School Bus <18":            {"remarks_1": "School Bus <18", "sheet": "Other than GCV"},
    "School Bus 18-36":          {"remarks_1": "School Bus 18-36", "sheet": "Other than GCV"},
    "School Bus >36":            {"remarks_1": "School Bus >36", "sheet": "Other than GCV"},
    "Staff Bus >18":             {"remarks_1": "Staff Bus >18", "sheet": "Other than GCV"},
}


class RTOComparatorV3:
    """Compare at RTO code level with bidirectional matching"""

    # All casing variants of BHARAT BENZ in the CFW system
    BHARAT_BENZ_VARIANTS = {
        'BHARATBENZ', 'BHARAT BENZ', 'Bharat Benz', 'BharatBenz', 'bharat benz'
    }

    # Words that are not brand names
    GENERIC_MAKE_WORDS = {
        'AND', '&', 'LTD', 'LTD.', 'LIMITED', 'MOTORS', 'MOTOR', 'AUTO', 'AUTOS',
        'INDIA', 'PRIVATE', 'PVT', 'PVT.', 'COMPANY', 'CO', 'CO.', 'CORP',
        'TRACTOR', 'TRACTORS', 'INTERNATIONAL', 'INTL', 'INDUSTRIES', 'INDUSTRY',
        'AUTOMOTIVE', 'AUTOMOTIVES', 'VEHICLES', 'VEHICLE', 'NAVISTAR',
        'CONSTRUCTION', 'EQUIPMENTS', 'EQUIPMENT', 'MOBILITY', 'LAST', 'MILE',
        'SSANGYONG', 'GUJARAT', 'UDYOG', 'HITACHI', 'TELCO', 'LEBRERO',
        'NANDAN', 'BUSINESS', 'GARAGE', 'SHREE',
    }

    # Fields to exclude from criteria comparison
    SKIP_CRITERIA_FIELDS = {'booking_mode', 'fourth_year_renewal'}

    # When generated applies a rule to ALL case types
    ALL_CASE_TYPES_COMBINED = 'New,Used,Renewal,Renewal Breakin'

    # vehicle_sub_type equivalences: sets of values treated as identical during comparison.
    # Used to absorb structural naming differences between generated and manual
    # without modifying the underlying column config or output data.
    # e.g. generated="Bus" vs manual="School Bus" for School Bus segments.
    VEHICLE_SUB_TYPE_EQUIVALENCES: List[frozenset] = [
        frozenset(["Bus", "School Bus"]),          # generated="Bus"; manual="School Bus"
        frozenset(["Contract Bus Staff", "Staff Bus"]),  # generated="Contract Bus Staff"; manual="Staff Bus"
        frozenset(["Car", "E- Taxi", "Taxi"]),     # generated="Car"; manual="E- Taxi" (PCVTAXI_ELECTRIC) or "Taxi" (PCVTAXI<=1000CC, PCVTAXI>1000CC)
        frozenset(["Bike", "Two Wheeler"]),        # generated="Bike"; manual="Two Wheeler" (PCV(2W))
    ]

    # gross_weight range equivalences: sets of range strings treated as identical during comparison.
    # Used when generated output emits a single combined range but the manual splits it into
    # two sub-bands with the same rate. All values in a set normalise to the same canonical string.
    #
    # SCV <2450 GVW: generated emits "0-2450" (single band from column config) but
    # the ICICI Master splits it into "0-2000" and "2001-2450". All three are equivalent
    # for comparison purposes — they cover the same vehicle population.
    GROSS_WEIGHT_RANGE_EQUIVALENCES: List[frozenset] = [
        frozenset(["0-2450", "0-2000", "2001-2450"]),  # SCV <2450 GVW: generated="0-2450"; manual uses "0-2000" and "2001-2450"
    ]

    def __init__(self, generated_file: str, manual_file: str, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        print("Loading generated file...")
        self.generated_df = pd.read_excel(generated_file)
        print(f"  Loaded {len(self.generated_df)} rows")

        print("Loading manual file (GCV Master sheet)...")
        self.manual_df = pd.read_excel(manual_file, engine='pyxlsb', sheet_name='GCV Master')
        print(f"  Loaded {len(self.manual_df)} rows")

        print("Loading manual file (Other than GCV sheet)...")
        self.manual_df_other = pd.read_excel(manual_file, engine='pyxlsb', sheet_name='Other than GCV')
        print(f"  Loaded {len(self.manual_df_other)} rows")

    # ── Normalization helpers ──────────────────────────────────────────

    def _normalize_value(self, val) -> str:
        if pd.isna(val) or val is None:
            return "N/A"
        val_str = str(val).strip()
        if val_str.upper() in ["NAN", "NONE", "", "N/A", "NA"]:
            return "N/A"
        return val_str

    def _normalize_rto_code(self, rto) -> str:
        if pd.isna(rto):
            return ""
        rto = str(rto).strip().upper()
        rto = rto.replace("-", "")
        match = re.match(r'^([A-Z]{2})(\d)$', rto)
        if match:
            rto = f"{match.group(1)}0{match.group(2)}"
        return rto

    def _canonical_brand(self, make_token: str) -> str:
        words = make_token.upper().replace('.', ' ').split()
        for word in words:
            if word not in self.GENERIC_MAKE_WORDS and len(word) > 1:
                return word
        return words[0] if words else make_token.upper()

    def _normalize_make_for_comparison(self, make_val: str) -> str:
        if make_val == "N/A":
            return "N/A"

        bb_norm = {v.upper().replace(' ', '') for v in self.BHARAT_BENZ_VARIANTS}
        parts = [p.strip() for p in make_val.split(',')]

        include_brands = set()
        exclude_brands = set()

        for part in parts:
            is_exclusion = part.startswith('!=') or part.startswith('!')
            clean = part.lstrip('!=').strip()
            if clean.upper().replace(' ', '') in bb_norm:
                continue
            if not clean:
                continue
            brand = self._canonical_brand(clean)
            if is_exclusion:
                exclude_brands.add(brand)
            else:
                include_brands.add(brand)

        if include_brands:
            return ','.join(sorted(include_brands))
        elif exclude_brands:
            return ','.join(f'!={b}' for b in sorted(exclude_brands))
        else:
            return "N/A"

    def _normalize_case_type_for_comparison(self, case_type_val: str) -> str:
        if case_type_val == self.ALL_CASE_TYPES_COMBINED:
            return "N/A"
        return case_type_val

    def _normalize_vehicle_sub_type_for_comparison(self, val: str) -> str:
        """Collapse equivalent vehicle_sub_type values to a canonical form.

        Returns the sorted, joined members of the matching equivalence set so
        both sides resolve to the same string when they are considered equal.
        e.g. "Bus" -> "Bus|School Bus"  and  "School Bus" -> "Bus|School Bus"
        """
        for equiv_set in self.VEHICLE_SUB_TYPE_EQUIVALENCES:
            if val in equiv_set:
                return "|".join(sorted(equiv_set))
        return val

    def _normalize_gross_weight_for_comparison(self, val: str) -> str:
        """Collapse equivalent gross_weight range strings to a canonical form.

        Handles the case where generated output emits a single combined range
        (e.g. "0-2450") but the manual splits that range into two sub-bands
        (e.g. "0-2000" and "2001-2450"). All values in the same equivalence set
        resolve to the same canonical string so comparison treats them as equal.
        e.g. "0-2000" -> "0-2000|0-2450|2001-2450"
             "0-2450" -> "0-2000|0-2450|2001-2450"
        """
        for equiv_set in self.GROSS_WEIGHT_RANGE_EQUIVALENCES:
            if val in equiv_set:
                return "|".join(sorted(equiv_set))
        return val

    # ── Filtering helpers ──────────────────────────────────────────────

    def _filter_generated(self, segment_name: str) -> pd.DataFrame:
        if segment_name not in SEGMENTS:
            raise ValueError(f"Unknown segment: {segment_name}")
        return self.generated_df[self.generated_df['_Column'] == segment_name].copy()

    def _extract_rto_codes(self, rto_string) -> List[str]:
        if pd.isna(rto_string):
            return []
        codes = [self._normalize_rto_code(r.strip()) for r in str(rto_string).split(',')]
        return [c for c in codes if c]

    # ── Criteria extraction ────────────────────────────────────────────

    def _get_generated_criteria(self, row) -> Dict:
        criteria = {}
        for field, cols in COLUMN_MAPPING.items():
            if field in ["rto_code", "segment", "od_rate", "tp_rate"]:
                continue
            gen_col = cols.get("generated")
            if gen_col and gen_col in row:
                criteria[field] = self._normalize_value(row.get(gen_col))
            else:
                criteria[field] = "N/A"
        return criteria

    # Column overrides for "Other than GCV" sheet
    OTHER_GCV_COLUMN_OVERRIDES = {
        "vehicle_sub_type": "Vehicle Subtype Code",
    }

    def _get_manual_criteria(self, row, sheet: str = "GCV Master") -> Dict:
        criteria = {}
        for field, cols in COLUMN_MAPPING.items():
            if field in ["rto_code", "segment", "od_rate", "tp_rate"]:
                continue
            manual_col = cols.get("manual")
            # Use column override for "Other than GCV" sheet
            if sheet == "Other than GCV" and field in self.OTHER_GCV_COLUMN_OVERRIDES:
                manual_col = self.OTHER_GCV_COLUMN_OVERRIDES[field]
            if manual_col and manual_col in row:
                criteria[field] = self._normalize_value(row.get(manual_col))
            else:
                criteria[field] = "N/A"
        return criteria

    # ── Comparison logic ───────────────────────────────────────────────

    def _compare_criteria(self, gen_criteria: Dict, man_criteria: Dict) -> Tuple[bool, List[str]]:
        differences = []
        for field in gen_criteria:
            if field in self.SKIP_CRITERIA_FIELDS:
                continue

            gen_val = gen_criteria.get(field, "N/A")
            man_val = man_criteria.get(field, "N/A")

            if field == "make":
                gen_val = self._normalize_make_for_comparison(gen_val)
                man_val = self._normalize_make_for_comparison(man_val)

            if field == "case_type":
                gen_val = self._normalize_case_type_for_comparison(gen_val)
                man_val = self._normalize_case_type_for_comparison(man_val)

            if field == "vehicle_sub_type":
                gen_val = self._normalize_vehicle_sub_type_for_comparison(gen_val)
                man_val = self._normalize_vehicle_sub_type_for_comparison(man_val)

            if field == "gross_weight":
                gen_val = self._normalize_gross_weight_for_comparison(gen_val)
                man_val = self._normalize_gross_weight_for_comparison(man_val)

            if gen_val == "N/A" and man_val == "N/A":
                continue

            if gen_val != man_val:
                differences.append(f"{field}: gen='{gen_val}' vs man='{man_val}'")

        return len(differences) == 0, differences

    def _find_best_match_in_manual(self, rto_code: str, gen_criteria: Dict,
                                    manual_lookup: Dict) -> Optional[Dict]:
        """Find best matching manual row for a generated row"""
        if rto_code not in manual_lookup:
            return None

        manual_rows = manual_lookup[rto_code]
        if not manual_rows:
            return None

        best_match = None
        best_diff_count = float('inf')

        for man_row in manual_rows:
            man_criteria = man_row["criteria"]
            is_match, differences = self._compare_criteria(gen_criteria, man_criteria)

            if is_match:
                return {**man_row, "differences": []}

            if len(differences) < best_diff_count:
                best_diff_count = len(differences)
                best_match = {**man_row, "differences": differences}

        return best_match

    def _find_best_match_in_generated(self, rto_code: str, man_criteria: Dict,
                                       generated_lookup: Dict) -> Optional[Dict]:
        """Find best matching generated row for a manual row"""
        if rto_code not in generated_lookup:
            return None

        gen_rows = generated_lookup[rto_code]
        if not gen_rows:
            return None

        best_match = None
        best_diff_count = float('inf')

        for gen_row in gen_rows:
            gen_criteria = gen_row["criteria"]
            is_match, differences = self._compare_criteria(gen_criteria, man_criteria)

            if is_match:
                return {**gen_row, "differences": []}

            if len(differences) < best_diff_count:
                best_diff_count = len(differences)
                best_match = {**gen_row, "differences": differences}

        return best_match

    # ── Lookup builders ────────────────────────────────────────────────

    def _build_manual_lookup(self, segment_name: str) -> Dict[str, List[Dict]]:
        """Build lookup: RTO code -> list of manual rows"""
        remarks_1 = SEGMENTS[segment_name]["remarks_1"]
        sheet = SEGMENTS[segment_name].get("sheet", "GCV Master")
        manual_source = self.manual_df_other if sheet == "Other than GCV" else self.manual_df

        filtered = manual_source[
            manual_source['Remarks 1'].astype(str).str.strip() == remarks_1
        ]
        print(f"  Manual rows for segment '{segment_name}': {len(filtered)}")

        lookup: Dict[str, List[Dict]] = {}
        for _, row in filtered.iterrows():
            zone_id = self._normalize_rto_code(row.get('Zone ID'))
            if not zone_id:
                continue

            criteria = self._get_manual_criteria(row, sheet=sheet)

            od_rate = row.get('OD In Rate', 0)
            tp_rate = row.get('TP In Rate', 0)
            od_rate = float(od_rate) if pd.notna(od_rate) else 0
            tp_rate = float(tp_rate) if pd.notna(tp_rate) else 0

            entry = {
                "od_rate": od_rate,
                "tp_rate": tp_rate,
                "criteria": criteria,
                "policy_type": self._normalize_value(row.get('Policy Type')),
            }

            if zone_id not in lookup:
                lookup[zone_id] = []
            lookup[zone_id].append(entry)

        return lookup

    def _build_generated_lookup(self, gen_filtered: pd.DataFrame) -> Dict[str, List[Dict]]:
        """Build lookup: RTO code -> list of generated rows"""
        lookup: Dict[str, List[Dict]] = {}

        for _, row in gen_filtered.iterrows():
            rto_codes = self._extract_rto_codes(row.get('RTO Code*', ''))
            if not rto_codes:
                continue

            criteria = self._get_generated_criteria(row)
            gen_od = float(row.get('Total OD Commission*', 0) or 0)
            gen_tp = float(row.get('Total TP Commission*', 0) or 0)

            entry = {
                "od_rate": gen_od,
                "tp_rate": gen_tp,
                "criteria": criteria,
                "policy_type": criteria.get("policy_type", "N/A"),
            }

            for rto_code in rto_codes:
                if rto_code not in lookup:
                    lookup[rto_code] = []
                lookup[rto_code].append(entry)

        return lookup

    # ── Main comparison ────────────────────────────────────────────────

    def compare_segment(self, segment_name: str) -> Dict:
        """Bidirectional comparison at RTO code level"""
        print(f"\nComparing segment: {segment_name}")

        # Filter generated
        gen_filtered = self._filter_generated(segment_name)
        print(f"  Generated rows for segment: {len(gen_filtered)}")

        # Build lookups
        manual_lookup = self._build_manual_lookup(segment_name)
        generated_lookup = self._build_generated_lookup(gen_filtered)

        manual_rto_count = len(manual_lookup)
        generated_rto_count = len(generated_lookup)
        print(f"  Manual RTOs: {manual_rto_count} | Generated RTOs: {generated_rto_count}")

        results = {
            "segment": segment_name,
            "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "generated_rows": len(gen_filtered),
            "manual_rto_count": manual_rto_count,
            "generated_rto_count": generated_rto_count,

            # Forward: generated -> manual
            "forward_comparisons": [],
            "forward_summary": {
                "total": 0,
                "rate_match": 0,
                "rate_mismatch": 0,
                "criteria_mismatch": 0,
                "not_in_manual": 0,
            },

            # Reverse: manual -> generated
            "reverse_comparisons": [],
            "reverse_summary": {
                "total": 0,
                "rate_match": 0,
                "rate_mismatch": 0,
                "criteria_mismatch": 0,
                "not_in_generated": 0,
            },
        }

        # ── Forward pass: for each generated row, find match in manual ──
        # Track which manual rows were matched (to avoid double-counting in reverse)
        matched_manual_keys: Set[Tuple] = set()

        for _, gen_row in gen_filtered.iterrows():
            rto_codes = self._extract_rto_codes(gen_row.get('RTO Code*', ''))
            if not rto_codes:
                continue

            gen_criteria = self._get_generated_criteria(gen_row)
            gen_od = float(gen_row.get('Total OD Commission*', 0) or 0)
            gen_tp = float(gen_row.get('Total TP Commission*', 0) or 0)
            gen_policy = gen_criteria.get("policy_type", "N/A")

            for rto_code in rto_codes:
                results["forward_summary"]["total"] += 1

                match = self._find_best_match_in_manual(rto_code, gen_criteria, manual_lookup)

                if match is None:
                    results["forward_summary"]["not_in_manual"] += 1
                    results["forward_comparisons"].append({
                        "rto_code": rto_code,
                        "status": "NOT_IN_MANUAL",
                        "gen_od": gen_od,
                        "gen_tp": gen_tp,
                        "man_od": None,
                        "man_tp": None,
                        "gen_policy": gen_policy,
                        "man_policy": None,
                        "differences": ["RTO not found in manual"],
                    })
                    continue

                man_od = match["od_rate"]
                man_tp = match["tp_rate"]
                man_policy = match.get("policy_type", "N/A")
                differences = match.get("differences", [])

                od_ok = abs(gen_od - man_od) < 0.01
                tp_ok = abs(gen_tp - man_tp) < 0.01

                if od_ok and tp_ok:
                    if differences:
                        status = "CRITERIA_DIFF_RATE_MATCH"
                        results["forward_summary"]["criteria_mismatch"] += 1
                    else:
                        status = "MATCH"
                        results["forward_summary"]["rate_match"] += 1
                else:
                    status = "RATE_MISMATCH"
                    results["forward_summary"]["rate_mismatch"] += 1
                    differences.append(f"OD: gen={gen_od} vs man={man_od}")
                    differences.append(f"TP: gen={gen_tp} vs man={man_tp}")

                results["forward_comparisons"].append({
                    "rto_code": rto_code,
                    "status": status,
                    "gen_od": gen_od,
                    "gen_tp": gen_tp,
                    "man_od": man_od,
                    "man_tp": man_tp,
                    "gen_policy": gen_policy,
                    "man_policy": man_policy,
                    "differences": differences,
                })

                # Mark this manual row as matched
                matched_manual_keys.add((rto_code, man_policy))

        # ── Reverse pass: for each manual row, find match in generated ──
        for rto_code, man_rows in manual_lookup.items():
            for man_row in man_rows:
                results["reverse_summary"]["total"] += 1

                man_criteria = man_row["criteria"]
                man_od = man_row["od_rate"]
                man_tp = man_row["tp_rate"]
                man_policy = man_row.get("policy_type", "N/A")

                match = self._find_best_match_in_generated(rto_code, man_criteria, generated_lookup)

                if match is None:
                    # If manual has 0% OD and 0% TP, not having a generated row
                    # is effectively the same (no business = no row needed).
                    # Count this as a match rather than a gap.
                    if abs(man_od) < 0.01 and abs(man_tp) < 0.01:
                        results["reverse_summary"]["rate_match"] += 1
                        results["reverse_comparisons"].append({
                            "rto_code": rto_code,
                            "status": "MATCH_ZERO_RATE",
                            "man_od": man_od,
                            "man_tp": man_tp,
                            "gen_od": 0,
                            "gen_tp": 0,
                            "man_policy": man_policy,
                            "gen_policy": None,
                            "differences": [],
                        })
                        continue

                    results["reverse_summary"]["not_in_generated"] += 1
                    results["reverse_comparisons"].append({
                        "rto_code": rto_code,
                        "status": "NOT_IN_GENERATED",
                        "man_od": man_od,
                        "man_tp": man_tp,
                        "gen_od": None,
                        "gen_tp": None,
                        "man_policy": man_policy,
                        "gen_policy": None,
                        "differences": ["RTO not found in generated"],
                    })
                    continue

                gen_od = match["od_rate"]
                gen_tp = match["tp_rate"]
                gen_policy = match.get("policy_type", "N/A")
                differences = match.get("differences", [])

                od_ok = abs(gen_od - man_od) < 0.01
                tp_ok = abs(gen_tp - man_tp) < 0.01

                if od_ok and tp_ok:
                    if differences:
                        status = "CRITERIA_DIFF_RATE_MATCH"
                        results["reverse_summary"]["criteria_mismatch"] += 1
                    else:
                        status = "MATCH"
                        results["reverse_summary"]["rate_match"] += 1
                else:
                    status = "RATE_MISMATCH"
                    results["reverse_summary"]["rate_mismatch"] += 1
                    differences.append(f"OD: man={man_od} vs gen={gen_od}")
                    differences.append(f"TP: man={man_tp} vs gen={gen_tp}")

                results["reverse_comparisons"].append({
                    "rto_code": rto_code,
                    "status": status,
                    "man_od": man_od,
                    "man_tp": man_tp,
                    "gen_od": gen_od,
                    "gen_tp": gen_tp,
                    "man_policy": man_policy,
                    "gen_policy": gen_policy,
                    "differences": differences,
                })

        return results

    # ── Report generation ──────────────────────────────────────────────

    def generate_report(self, results: Dict) -> str:
        lines = []

        lines.append("=" * 140)
        lines.append(f"RTO COMPARISON REPORT V3: {results['segment']}")
        lines.append(f"Generated: {results['timestamp']}")
        lines.append("=" * 140)

        lines.append(f"\nGenerated rows: {results['generated_rows']}")
        lines.append(f"Manual RTOs: {results['manual_rto_count']} | Generated RTOs: {results['generated_rto_count']}")

        # ── Forward summary ──
        fs = results["forward_summary"]
        lines.append(f"\n{'─' * 70}")
        lines.append("FORWARD COMPARISON (Generated -> Manual)")
        lines.append(f"{'─' * 70}")
        lines.append(f"  Total comparisons: {fs['total']}")
        lines.append(f"  Rate Match:           {fs['rate_match']}")
        lines.append(f"  Rate Mismatch:        {fs['rate_mismatch']}")
        lines.append(f"  Criteria Mismatch:    {fs['criteria_mismatch']}")
        lines.append(f"  Not in Manual:        {fs['not_in_manual']}")
        fwd_pct = (fs['rate_match'] / fs['total'] * 100) if fs['total'] > 0 else 0
        lines.append(f"  Match Rate:           {fwd_pct:.1f}%")

        # ── Reverse summary ──
        rs = results["reverse_summary"]
        lines.append(f"\n{'─' * 70}")
        lines.append("REVERSE COMPARISON (Manual -> Generated)")
        lines.append(f"{'─' * 70}")
        lines.append(f"  Total comparisons: {rs['total']}")
        lines.append(f"  Rate Match:           {rs['rate_match']}")
        lines.append(f"  Rate Mismatch:        {rs['rate_mismatch']}")
        lines.append(f"  Criteria Mismatch:    {rs['criteria_mismatch']}")
        lines.append(f"  Not in Generated:     {rs['not_in_generated']}")
        rev_pct = (rs['rate_match'] / rs['total'] * 100) if rs['total'] > 0 else 0
        lines.append(f"  Match Rate:           {rev_pct:.1f}%")

        # ── Forward: Rate mismatches ──
        fwd_mismatches = [c for c in results["forward_comparisons"] if c["status"] == "RATE_MISMATCH"]
        if fwd_mismatches:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"FORWARD: RATE MISMATCHES ({len(fwd_mismatches)} total)")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'G_POL':<15} | {'M_POL':<15} | {'G_OD':>6} | {'M_OD':>6} | {'G_TP':>6} | {'M_TP':>6} | DIFFERENCES")
            lines.append("-" * 140)

            for c in sorted(fwd_mismatches, key=lambda x: x["rto_code"]):
                g_pol = str(c.get('gen_policy', 'N/A'))[:15]
                m_pol = str(c.get('man_policy', 'N/A'))[:15]
                diff_str = "; ".join([d for d in c["differences"]
                                      if not d.startswith("OD:") and not d.startswith("TP:")])[:60]
                lines.append(
                    f"{c['rto_code']:<8} | {g_pol:<15} | {m_pol:<15} | "
                    f"{c['gen_od']:>6.1f} | {c['man_od']:>6.1f} | "
                    f"{c['gen_tp']:>6.1f} | {c['man_tp']:>6.1f} | {diff_str}"
                )

        # ── Forward: Criteria mismatches (rate OK) ──
        fwd_criteria = [c for c in results["forward_comparisons"] if c["status"] == "CRITERIA_DIFF_RATE_MATCH"]
        if fwd_criteria:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"FORWARD: CRITERIA DIFFERENCES (rate matched) ({len(fwd_criteria)} total)")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'G_POL':<15} | {'M_POL':<15} | {'OD':>6} | {'TP':>6} | CRITERIA DIFFERENCES")
            lines.append("-" * 140)

            for c in sorted(fwd_criteria, key=lambda x: x["rto_code"]):
                g_pol = str(c.get('gen_policy', 'N/A'))[:15]
                m_pol = str(c.get('man_policy', 'N/A'))[:15]
                diff_str = "; ".join(c.get("differences", []))[:80]
                lines.append(
                    f"{c['rto_code']:<8} | {g_pol:<15} | {m_pol:<15} | "
                    f"{c['gen_od']:>6.1f} | {c['gen_tp']:>6.1f} | {diff_str}"
                )

        # ── Forward: Not in manual ──
        fwd_not_found = [c for c in results["forward_comparisons"] if c["status"] == "NOT_IN_MANUAL"]
        if fwd_not_found:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"FORWARD: NOT IN MANUAL ({len(fwd_not_found)} total)")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'G_POL':<15} | {'G_OD':>6} | {'G_TP':>6}")
            lines.append("-" * 50)

            for c in sorted(fwd_not_found, key=lambda x: x["rto_code"]):
                g_pol = str(c.get('gen_policy', 'N/A'))[:15]
                lines.append(f"{c['rto_code']:<8} | {g_pol:<15} | {c['gen_od']:>6.1f} | {c['gen_tp']:>6.1f}")

        # ── Reverse: Rate mismatches ──
        rev_mismatches = [c for c in results["reverse_comparisons"] if c["status"] == "RATE_MISMATCH"]
        if rev_mismatches:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"REVERSE: RATE MISMATCHES ({len(rev_mismatches)} total)")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'M_POL':<15} | {'G_POL':<15} | {'M_OD':>6} | {'G_OD':>6} | {'M_TP':>6} | {'G_TP':>6} | DIFFERENCES")
            lines.append("-" * 140)

            for c in sorted(rev_mismatches, key=lambda x: x["rto_code"]):
                m_pol = str(c.get('man_policy', 'N/A'))[:15]
                g_pol = str(c.get('gen_policy', 'N/A'))[:15]
                diff_str = "; ".join([d for d in c["differences"]
                                      if not d.startswith("OD:") and not d.startswith("TP:")])[:60]
                g_od = c['gen_od'] if c['gen_od'] is not None else 0
                g_tp = c['gen_tp'] if c['gen_tp'] is not None else 0
                lines.append(
                    f"{c['rto_code']:<8} | {m_pol:<15} | {g_pol:<15} | "
                    f"{c['man_od']:>6.1f} | {g_od:>6.1f} | "
                    f"{c['man_tp']:>6.1f} | {g_tp:>6.1f} | {diff_str}"
                )

        # ── Reverse: Criteria mismatches (rate OK) ──
        rev_criteria = [c for c in results["reverse_comparisons"] if c["status"] == "CRITERIA_DIFF_RATE_MATCH"]
        if rev_criteria:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"REVERSE: CRITERIA DIFFERENCES (rate matched) ({len(rev_criteria)} total)")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'M_POL':<15} | {'G_POL':<15} | {'OD':>6} | {'TP':>6} | CRITERIA DIFFERENCES")
            lines.append("-" * 140)

            for c in sorted(rev_criteria, key=lambda x: x["rto_code"]):
                m_pol = str(c.get('man_policy', 'N/A'))[:15]
                g_pol = str(c.get('gen_policy', 'N/A'))[:15]
                diff_str = "; ".join(c.get("differences", []))[:80]
                g_od = c['gen_od'] if c['gen_od'] is not None else 0
                g_tp = c['gen_tp'] if c['gen_tp'] is not None else 0
                lines.append(
                    f"{c['rto_code']:<8} | {m_pol:<15} | {g_pol:<15} | "
                    f"{c['man_od']:>6.1f} | {c['man_tp']:>6.1f} | {diff_str}"
                )

        # ── Reverse: Not in generated ──
        rev_not_found = [c for c in results["reverse_comparisons"] if c["status"] == "NOT_IN_GENERATED"]
        if rev_not_found:
            lines.append(f"\n{'=' * 140}")
            lines.append(f"REVERSE: NOT IN GENERATED ({len(rev_not_found)} total)")
            lines.append("  These are RTO+rule combinations present in manual but MISSING from generated output.")
            lines.append("=" * 140)
            lines.append(f"{'RTO':<8} | {'M_POL':<15} | {'M_OD':>6} | {'M_TP':>6}")
            lines.append("-" * 50)

            for c in sorted(rev_not_found, key=lambda x: x["rto_code"]):
                m_pol = str(c.get('man_policy', 'N/A'))[:15]
                lines.append(f"{c['rto_code']:<8} | {m_pol:<15} | {c['man_od']:>6.1f} | {c['man_tp']:>6.1f}")

        return "\n".join(lines)

    def run_comparison(self, segment_name: str, save_report: bool = True) -> str:
        """Run comparison and save report"""
        results = self.compare_segment(segment_name)
        report = self.generate_report(results)

        if save_report:
            fs = results["forward_summary"]
            rs = results["reverse_summary"]
            total_issues = (fs["rate_mismatch"] + fs["not_in_manual"]
                            + rs["rate_mismatch"] + rs["not_in_generated"])
            status = "ALL_MATCH" if total_issues == 0 else f"ISSUES_{total_issues}"

            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            segment_slug = segment_name.replace(" ", "_").replace("/", "_")
            filename = f"rto_compare_v3_{segment_slug}_{timestamp}_{status}.txt"
            filepath = self.output_dir / filename

            with open(filepath, 'w') as f:
                f.write(report)

            print(f"\nReport saved to: {filepath}")

        return report

    def run_all_comparisons(self):
        """Run comparison for all segments"""
        for segment_name in SEGMENTS.keys():
            try:
                self.run_comparison(segment_name, save_report=True)
            except Exception as e:
                print(f"Error comparing {segment_name}: {e}")


def main():
    parser = argparse.ArgumentParser(description="Compare at RTO code level V3 (bidirectional)")
    parser.add_argument("--segment", type=str, help="Segment name (or use --all)")
    parser.add_argument("--all", action="store_true", help="Compare all segments")
    parser.add_argument("--generated", type=str, help="Generated file path")
    parser.add_argument("--manual", type=str, help="Manual file path")
    parser.add_argument("--output", type=str, help="Output directory")

    args = parser.parse_args()

    base_dir = Path(__file__).parent.parent
    if args.generated:
        generated_file = args.generated
    else:
        # Auto-pick the latest enriched file
        enriched_files = sorted((base_dir / "output").glob("CV_Grid_*_enriched.xlsx"))
        if not enriched_files:
            raise FileNotFoundError("No enriched files found in cv/output/. Run process_cv_grid.py first.")
        generated_file = str(enriched_files[-1])
        print(f"Auto-selected latest enriched file: {enriched_files[-1].name}")
    manual_file = args.manual or str(base_dir / "input" / "ICICI Master_Nov_25.xlsb")
    output_dir = args.output or str(base_dir / "output" / "comparison_reports")

    comparator = RTOComparatorV3(generated_file, manual_file, output_dir)

    if args.all:
        comparator.run_all_comparisons()
    elif args.segment:
        report = comparator.run_comparison(args.segment)
        print("\n" + report)
    else:
        print("\nAvailable segments:")
        for seg in SEGMENTS.keys():
            print(f"  - {seg}")
        print("\nUsage:")
        print("  python3 compare_rto_v3.py --segment 'GCV 3W New'")
        print("  python3 compare_rto_v3.py --all")


if __name__ == "__main__":
    main()
