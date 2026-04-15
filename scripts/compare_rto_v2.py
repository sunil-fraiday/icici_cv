"""
Compare Generated vs Manual at RTO Code Level (V2)

Matching Key: RTO Code + Segment
Comparison: All criteria columns + OD/TP rates
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional
import argparse


# Column mappings between Generated and Manual files
COLUMN_MAPPING = {
    # Matching keys
    "rto_code": {"generated": "RTO Code*", "manual": "Zone ID"},
    "segment": {"generated": None, "manual": "Remarks 1"},  # Segment derived from filters in generated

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
    "GCV 3W New":           {"remarks_1": "GCV 3W New"},
    "GCV 3W Old":           {"remarks_1": "GCV 3W Old"},
    "GCV 3W Electric":      {"remarks_1": "GCV 3W Electric"},
    "PCV 3W New":           {"remarks_1": "PCV 3W New"},
    "PCV 3W Old":           {"remarks_1": "PCV 3W Old"},
    "SCV <2450 GVW New":    {"remarks_1": "SCV <2450 GVW New"},
    "SCV <2450 GVW Old":    {"remarks_1": "SCV <2450 GVW Old"},
    "SCV >= 2450 GVW New":  {"remarks_1": "SCV >= 2450 GVW New"},
    "SCV >= 2450 GVW Old":  {"remarks_1": "SCV >= 2450 GVW Old"},
    "LCV 3.5-7.5T":         {"remarks_1": "LCV 3.5-7.5T"},
    "LCV 7.5-12T":          {"remarks_1": "LCV 7.5-12T"},
    "MHCV 12-20T Tanker":   {"remarks_1": "MHCV 12-20T Tanker"},
    "MHCV 12-20T Tipper":   {"remarks_1": "MHCV 12-20T Tipper"},
    "MHCV 12-20T Truck":    {"remarks_1": "MHCV 12-20T Truck"},
    "MHCV 20-40T Tanker":   {"remarks_1": "MHCV 20-40T Tanker"},
    "MHCV 20-40T Tipper":   {"remarks_1": "MHCV 20-40T Tipper"},
    "MHCV 20-40T Truck":    {"remarks_1": "MHCV 20-40T Truck"},
    "MHCV 20-40T Trailer":  {"remarks_1": "MHCV 20-40T Trailer"},
    "MHCV >40T Tanker":     {"remarks_1": "MHCV >40T Tanker"},
    "MHCV >40T Tipper/ Dumper": {"remarks_1": "MHCV >40T Tipper/ Dumper"},
    "MHCV >40T Trailer":    {"remarks_1": "MHCV >40T Trailer"},
    "MHCV >40T Truck":      {"remarks_1": "MHCV >40T Truck"},
}


class RTOComparatorV2:
    """Compare at RTO code level using all criteria columns"""

    def __init__(self, generated_file: str, manual_file: str, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        print("Loading generated file...")
        self.generated_df = pd.read_excel(generated_file)
        print(f"  Loaded {len(self.generated_df)} rows")

        print("Loading manual file...")
        self.manual_df = pd.read_excel(manual_file, engine='pyxlsb')
        print(f"  Loaded {len(self.manual_df)} rows")

    def _normalize_value(self, val) -> str:
        """Normalize a value for comparison"""
        if pd.isna(val) or val is None:
            return "N/A"
        val_str = str(val).strip()
        if val_str.upper() in ["NAN", "NONE", "", "N/A", "NA"]:
            return "N/A"
        return val_str

    def _filter_generated(self, segment_name: str) -> pd.DataFrame:
        """Filter generated file by _Column == segment_name (exact text match)"""
        if segment_name not in SEGMENTS:
            raise ValueError(f"Unknown segment: {segment_name}")

        return self.generated_df[self.generated_df['_Column'] == segment_name].copy()

    def _normalize_rto_code(self, rto: str) -> str:
        """Normalize RTO code format (DL-1 -> DL01, DL1 -> DL01)"""
        if pd.isna(rto):
            return ""
        rto = str(rto).strip().upper()
        # Remove hyphens
        rto = rto.replace("-", "")
        # Pad single digit numbers (DL1 -> DL01)
        import re
        match = re.match(r'^([A-Z]{2})(\d)$', rto)
        if match:
            rto = f"{match.group(1)}0{match.group(2)}"
        return rto

    def _build_manual_lookup(self, segment_name: str) -> Dict:
        """Build lookup from manual file filtered by segment"""
        if segment_name not in SEGMENTS:
            raise ValueError(f"Unknown segment: {segment_name}")

        remarks_1 = SEGMENTS[segment_name]["remarks_1"]

        # Filter manual by Remarks 1
        filtered = self.manual_df[
            self.manual_df['Remarks 1'].astype(str).str.strip() == remarks_1
        ]
        print(f"  Manual rows for segment '{segment_name}': {len(filtered)}")

        # Build lookup by Zone ID (RTO Code)
        lookup = {}
        for _, row in filtered.iterrows():
            zone_id = self._normalize_rto_code(row.get('Zone ID'))
            if not zone_id:
                continue

            # Build criteria key from all columns
            criteria = {}
            for field, cols in COLUMN_MAPPING.items():
                if field in ["rto_code", "segment", "od_rate", "tp_rate"]:
                    continue
                manual_col = cols.get("manual")
                if manual_col and manual_col in row:
                    criteria[field] = self._normalize_value(row.get(manual_col))
                else:
                    criteria[field] = "N/A"

            # Get rates
            od_rate = row.get('OD In Rate', 0)
            tp_rate = row.get('TP In Rate', 0)
            od_rate = float(od_rate) if pd.notna(od_rate) else 0
            tp_rate = float(tp_rate) if pd.notna(tp_rate) else 0

            # Store in lookup - key is (rto_code, tuple of criteria)
            criteria_tuple = tuple(sorted(criteria.items()))
            key = (zone_id, criteria_tuple)

            if key not in lookup:
                lookup[key] = {
                    "od_rate": od_rate,
                    "tp_rate": tp_rate,
                    "criteria": criteria,
                    "raw_row": row.to_dict(),
                }

            # Also store by just RTO code for flexible matching
            if zone_id not in lookup:
                lookup[zone_id] = []
            lookup[zone_id].append({
                "od_rate": od_rate,
                "tp_rate": tp_rate,
                "criteria": criteria,
                "raw_row": row.to_dict(),
            })

        return lookup

    def _extract_rto_codes(self, rto_string: str) -> List[str]:
        """Extract individual RTO codes from comma-separated string"""
        if pd.isna(rto_string):
            return []
        codes = [self._normalize_rto_code(r.strip()) for r in str(rto_string).split(',')]
        return [c for c in codes if c]

    def _get_generated_criteria(self, row) -> Dict:
        """Extract criteria from generated row"""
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

    # All casing variants of BHARAT BENZ in the CFW system
    BHARAT_BENZ_VARIANTS = {
        'BHARATBENZ', 'BHARAT BENZ', 'Bharat Benz', 'BharatBenz', 'bharat benz'
    }

    # Words that are not brand names — used to skip when extracting canonical brand
    GENERIC_MAKE_WORDS = {
        'AND', '&', 'LTD', 'LTD.', 'LIMITED', 'MOTORS', 'MOTOR', 'AUTO', 'AUTOS',
        'INDIA', 'PRIVATE', 'PVT', 'PVT.', 'COMPANY', 'CO', 'CO.', 'CORP',
        'TRACTOR', 'TRACTORS', 'INTERNATIONAL', 'INTL', 'INDUSTRIES', 'INDUSTRY',
        'AUTOMOTIVE', 'AUTOMOTIVES', 'VEHICLES', 'VEHICLE', 'NAVISTAR',
        'CONSTRUCTION', 'EQUIPMENTS', 'EQUIPMENT', 'MOBILITY', 'LAST', 'MILE',
        'SSANGYONG', 'GUJARAT', 'UDYOG', 'HITACHI', 'TELCO', 'LEBRERO',
        'NANDAN', 'BUSINESS', 'GARAGE', 'SHREE',
    }

    def _canonical_brand(self, make_token: str) -> str:
        """
        Extract the canonical brand name from a single make token.
        e.g. 'MARUTI SUZUKI' -> 'MARUTI'
             'Mahindra & Mahindra' -> 'MAHINDRA'
             'TATA MOTORS LTD' -> 'TATA'
             'Maruti Udyog Ltd.' -> 'MARUTI'
        """
        words = make_token.upper().replace('.', ' ').split()
        for word in words:
            if word not in self.GENERIC_MAKE_WORDS and len(word) > 1:
                return word
        # Fallback: return first word uppercased
        return words[0] if words else make_token.upper()

    def _normalize_make_for_comparison(self, make_val: str) -> str:
        """
        Normalize make field for comparison:
        1. Strip BHARAT BENZ variants (global decline — manual does not encode it)
        2. Collapse CFW-expanded make lists to canonical brand name
           e.g. 'MARUTI,Maruti,MARUTI SUZUKI,Maruti Suzuki,...' -> 'MARUTI'
           e.g. 'MAHINDRA,Mahindra,MAHINDRA INTL,...' -> 'MAHINDRA'
        3. Preserve exclusion prefix (!=) and normalize the brand within it
           e.g. '!=TATA MOTORS LTD' -> '!=TATA'
        """
        if make_val == "N/A":
            return "N/A"

        bb_norm = {v.upper().replace(' ', '') for v in self.BHARAT_BENZ_VARIANTS}

        parts = [p.strip() for p in make_val.split(',')]

        include_brands = set()
        exclude_brands = set()

        for part in parts:
            is_exclusion = part.startswith('!=') or part.startswith('!')
            clean = part.lstrip('!=').strip()

            # Skip BHARAT BENZ variants entirely
            if clean.upper().replace(' ', '') in bb_norm:
                continue

            if not clean:
                continue

            brand = self._canonical_brand(clean)

            if is_exclusion:
                exclude_brands.add(brand)
            else:
                include_brands.add(brand)

        # Build result
        if include_brands:
            return ','.join(sorted(include_brands))
        elif exclude_brands:
            return ','.join(f'!={b}' for b in sorted(exclude_brands))
        else:
            return "N/A"

    # Fields to exclude from criteria comparison
    # - booking_mode, fourth_year_renewal: manual does not populate these
    # - gross_weight: the SEGMENT name already encodes the GVW range (e.g. "SCV <2450 GVW New");
    #   within a segment the manual splits GVW into sub-ranges (0-2000 / 2001-2450) that always
    #   carry the same rate, while generated uses the full segment range (0-2450). Skipping avoids
    #   thousands of false criteria mismatches while not hiding any genuine rate differences.
    SKIP_CRITERIA_FIELDS = {'booking_mode', 'fourth_year_renewal', 'gross_weight'}

    # When generated applies a rule to ALL case types, this is the combined string produced
    ALL_CASE_TYPES_COMBINED = 'New,Used,Renewal,Renewal Breakin'

    def _normalize_case_type_for_comparison(self, case_type_val: str) -> str:
        """
        Treat 'all case types' generated value as equivalent to manual N/A.
        If generated has ALL_CASE_TYPES_COMBINED, collapse to N/A so it matches
        a manual row that doesn't restrict by case type (N/A).
        """
        if case_type_val == self.ALL_CASE_TYPES_COMBINED:
            return "N/A"
        return case_type_val

    def _compare_criteria(self, gen_criteria: Dict, man_criteria: Dict) -> Tuple[bool, List[str]]:
        """Compare criteria and return (match, list of differences)"""
        differences = []
        for field in gen_criteria:
            # Skip fields that manual does not populate
            if field in self.SKIP_CRITERIA_FIELDS:
                continue

            gen_val = gen_criteria.get(field, "N/A")
            man_val = man_criteria.get(field, "N/A")

            # For make field: normalize out BHARAT BENZ exclusions before comparing
            # (BHARAT BENZ is a global decline rule - manual does not encode it explicitly)
            if field == "make":
                gen_val = self._normalize_make_for_comparison(gen_val)
                man_val = self._normalize_make_for_comparison(man_val)

            # For case_type: treat all-case-types combined as equivalent to N/A
            if field == "case_type":
                gen_val = self._normalize_case_type_for_comparison(gen_val)
                man_val = self._normalize_case_type_for_comparison(man_val)

            # Both N/A is a match
            if gen_val == "N/A" and man_val == "N/A":
                continue

            # One N/A and one has value - might be okay if manual is more general
            if gen_val != man_val:
                differences.append(f"{field}: gen='{gen_val}' vs man='{man_val}'")

        return len(differences) == 0, differences

    def _find_best_match(self, rto_code: str, gen_criteria: Dict, lookup: Dict) -> Optional[Dict]:
        """Find best matching manual row for given RTO and criteria"""
        # Get all manual rows for this RTO
        if rto_code not in lookup:
            return None

        manual_rows = lookup[rto_code]
        if not manual_rows:
            return None

        # Try to find exact match first
        best_match = None
        best_diff_count = float('inf')

        for man_row in manual_rows:
            man_criteria = man_row["criteria"]
            is_match, differences = self._compare_criteria(gen_criteria, man_criteria)

            if is_match:
                return man_row  # Exact match

            # Track best partial match
            if len(differences) < best_diff_count:
                best_diff_count = len(differences)
                best_match = man_row
                best_match["differences"] = differences

        return best_match

    def compare_segment(self, segment_name: str) -> Dict:
        """Compare segment at RTO code level"""
        print(f"\nComparing segment: {segment_name}")

        # Filter generated file for this segment
        gen_filtered = self._filter_generated(segment_name)
        print(f"  Generated rows for segment: {len(gen_filtered)}")

        # Build manual lookup
        lookup = self._build_manual_lookup(segment_name)
        print(f"  Manual lookup entries (by RTO): {len([k for k in lookup.keys() if isinstance(k, str) and len(k) <= 6])}")

        results = {
            "segment": segment_name,
            "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "comparisons": [],
            "summary": {
                "total_comparisons": 0,
                "rate_match": 0,
                "rate_mismatch": 0,
                "criteria_mismatch": 0,
                "not_found": 0,
            }
        }

        # Process each generated row (filtered for segment)
        for _, gen_row in gen_filtered.iterrows():
            rto_codes_str = gen_row.get('RTO Code*', '')
            rto_codes = self._extract_rto_codes(rto_codes_str)

            if not rto_codes:
                continue

            gen_criteria = self._get_generated_criteria(gen_row)
            gen_od = float(gen_row.get('Total OD Commission*', 0) or 0)
            gen_tp = float(gen_row.get('Total TP Commission*', 0) or 0)

            for rto_code in rto_codes:
                results["summary"]["total_comparisons"] += 1

                # Find matching manual row
                match = self._find_best_match(rto_code, gen_criteria, lookup)

                if match is None:
                    results["summary"]["not_found"] += 1
                    results["comparisons"].append({
                        "rto_code": rto_code,
                        "status": "NOT_FOUND",
                        "gen_od": gen_od,
                        "gen_tp": gen_tp,
                        "man_od": None,
                        "man_tp": None,
                        "gen_criteria": gen_criteria,
                        "man_criteria": None,
                        "differences": ["RTO not found in manual"],
                    })
                    continue

                man_od = match["od_rate"]
                man_tp = match["tp_rate"]
                differences = match.get("differences", [])

                # Check if rates match
                od_match = abs(gen_od - man_od) < 0.01
                tp_match = abs(gen_tp - man_tp) < 0.01

                if od_match and tp_match:
                    if differences:
                        status = "CRITERIA_DIFF_RATE_MATCH"
                        results["summary"]["criteria_mismatch"] += 1
                    else:
                        status = "MATCH"
                        results["summary"]["rate_match"] += 1
                else:
                    status = "RATE_MISMATCH"
                    results["summary"]["rate_mismatch"] += 1
                    differences.append(f"OD: gen={gen_od} vs man={man_od}")
                    differences.append(f"TP: gen={gen_tp} vs man={man_tp}")

                results["comparisons"].append({
                    "rto_code": rto_code,
                    "status": status,
                    "gen_od": gen_od,
                    "gen_tp": gen_tp,
                    "man_od": man_od,
                    "man_tp": man_tp,
                    "gen_criteria": gen_criteria,
                    "man_criteria": match["criteria"],
                    "differences": differences,
                })

        return results

    def generate_report(self, results: Dict) -> str:
        """Generate comparison report"""
        lines = []

        lines.append("=" * 120)
        lines.append(f"RTO COMPARISON REPORT V2: {results['segment']}")
        lines.append(f"Generated: {results['timestamp']}")
        lines.append("=" * 120)

        s = results["summary"]
        lines.append(f"\nSUMMARY:")
        lines.append(f"  Total comparisons: {s['total_comparisons']}")
        lines.append(f"  Rate Match: {s['rate_match']}")
        lines.append(f"  Rate Mismatch: {s['rate_mismatch']}")
        lines.append(f"  Criteria Mismatch (rate OK): {s['criteria_mismatch']}")
        lines.append(f"  Not Found: {s['not_found']}")

        match_pct = (s['rate_match'] / s['total_comparisons'] * 100) if s['total_comparisons'] > 0 else 0
        lines.append(f"\n  Match Rate: {match_pct:.1f}%")

        # Rate mismatches
        mismatches = [c for c in results["comparisons"] if c["status"] == "RATE_MISMATCH"]
        if mismatches:
            lines.append(f"\n{'=' * 120}")
            lines.append(f"RATE MISMATCHES ({len(mismatches)} total)")
            lines.append("=" * 120)

            lines.append(f"{'RTO':<8} | {'G_OD':>6} | {'M_OD':>6} | {'G_TP':>6} | {'M_TP':>6} | DIFFERENCES")
            lines.append("-" * 120)

            for c in sorted(mismatches, key=lambda x: x["rto_code"]):
                diff_str = "; ".join([d for d in c["differences"] if not d.startswith("OD:") and not d.startswith("TP:")])[:80]
                lines.append(f"{c['rto_code']:<8} | {c['gen_od']:>6.1f} | {c['man_od']:>6.1f} | {c['gen_tp']:>6.1f} | {c['man_tp']:>6.1f} | {diff_str}")

        # Not found
        not_found = [c for c in results["comparisons"] if c["status"] == "NOT_FOUND"]
        if not_found:
            lines.append(f"\n{'=' * 120}")
            lines.append(f"NOT FOUND IN MANUAL ({len(not_found)} total)")
            lines.append("=" * 120)

            lines.append(f"{'RTO':<8} | {'G_OD':>6} | {'G_TP':>6}")
            lines.append("-" * 40)

            for c in sorted(not_found, key=lambda x: x["rto_code"]):
                lines.append(f"{c['rto_code']:<8} | {c['gen_od']:>6.1f} | {c['gen_tp']:>6.1f}")

        return "\n".join(lines)

    def run_comparison(self, segment_name: str) -> str:
        """Run comparison and save report"""
        results = self.compare_segment(segment_name)
        report = self.generate_report(results)

        # Determine filename
        s = results["summary"]
        total_issues = s["rate_mismatch"] + s["not_found"]
        status = "ALL_MATCH" if total_issues == 0 else f"ISSUES_{total_issues}"

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        segment_slug = segment_name.replace(" ", "_")
        filename = f"rto_compare_v2_{segment_slug}_{timestamp}_{status}.txt"
        filepath = self.output_dir / filename

        with open(filepath, 'w') as f:
            f.write(report)

        print(f"\nReport saved to: {filepath}")
        return report


def main():
    parser = argparse.ArgumentParser(description="Compare at RTO code level V2")
    parser.add_argument("--segment", type=str, required=True, help="Segment name")
    parser.add_argument("--generated", type=str, help="Generated file path")
    parser.add_argument("--manual", type=str, help="Manual file path")
    parser.add_argument("--output", type=str, help="Output directory")

    args = parser.parse_args()

    base_dir = Path(__file__).parent.parent
    generated_file = args.generated or str(base_dir / "output" / "CV_Grid_20260223_104236_enriched.xlsx")
    manual_file = args.manual or str(base_dir / "input" / "ICICI Master_Nov_25.xlsb")
    output_dir = args.output or str(base_dir / "output" / "comparison_reports")

    comparator = RTOComparatorV2(generated_file, manual_file, output_dir)
    report = comparator.run_comparison(args.segment)
    print("\n" + report)


if __name__ == "__main__":
    main()
