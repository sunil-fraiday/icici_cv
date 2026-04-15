"""
Compare Manual vs Generated at RTO Code Level

This script compares at individual RTO code level:
- For each RTO code in generated, find matching rule in manual
- Compare rates for exact match
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Set
import argparse
import re


# RTO Prefix to Cluster mapping
RTO_PREFIX_TO_CLUSTER = {
    "AN": "Andaman and Nicobar Islands",
    "AP": "Andhra Pradesh",
    "AR": "Arunachal Pradesh",
    "AS": "Assam",
    "BR": "Bihar",
    "CH": "Chandigarh",
    "CG": "Chhattisgarh",
    "DD": "Daman and Diu",
    "DL": "National Capital Territory of Delhi",
    "DN": "Dadra and Nagar Haveli",
    "GA": "Goa",
    "GJ": "Gujarat",
    "HP": "Himachal Pradesh",
    "HR": "Haryana",
    "JH": "Jharkhand",
    "JK": "Jammu and Kashmir",
    "KA": "Karnataka",
    "KL": "Kerala",
    "LA": "Leh",
    "LD": "Lakshadweep",
    "MH": "Maharashtra",
    "ML": "Meghalaya",
    "MN": "Manipur",
    "MP": "Madhya Pradesh",
    "MZ": "Mizoram",
    "NL": "Nagaland",
    "OD": "Odisha",
    "OR": "Odisha",
    "PB": "Punjab",
    "PY": "Puducherry",
    "RJ": "Rajasthan",
    "SK": "Sikkim",
    "TG": "Telangana",
    "TN": "Tamil Nadu",
    "TR": "Tripura",
    "TS": "Telangana",
    "UA": "Uttarakhand",  # Alternative prefix for Uttarakhand
    "UK": "Uttarakhand",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

# Segment definitions
# remarks_1: Used to filter manual file by 'Remarks 1' column
# fuel_type_filter: Used to filter generated file by fuel type (for Electric segments)
SEGMENTS = {
    "GCV 3W New": {
        "vehicle_type": "Goods Carrying Vehicle",  # GCV = Goods
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": "New",
        "remarks_1": "GCV 3W New",  # Manual file segment identifier
        "fuel_type_exclude": "Electric",  # Exclude Electric from this segment
    },
    "GCV 3W Old": {
        "vehicle_type": "Goods Carrying Vehicle",  # GCV = Goods
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": "Old",
        "remarks_1": "GCV 3W Old",  # Manual file segment identifier
        "fuel_type_exclude": "Electric",  # Exclude Electric from this segment
    },
    "GCV 3W Electric": {
        "vehicle_type": "Goods Carrying Vehicle",  # GCV = Goods
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": None,  # Electric has no case type distinction
        "remarks_1": "GCV 3W Electric",  # Manual file segment identifier
        "fuel_type_filter": "Electric",  # Only Electric vehicles
    },
    "PCV 3W New": {
        "vehicle_type": "Passenger Carrying Vehicle",  # PCV = Passenger
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": "New",
        "remarks_1": "PCV 3W New",  # Manual file segment identifier
        "fuel_type_exclude": "Electric",
    },
    "PCV 3W Old": {
        "vehicle_type": "Passenger Carrying Vehicle",  # PCV = Passenger
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": "Old",
        "remarks_1": "PCV 3W Old",  # Manual file segment identifier
        "fuel_type_exclude": "Electric",
    },
    "PCV 3W Electric": {
        "vehicle_type": "Passenger Carrying Vehicle",  # PCV = Passenger
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": None,
        "remarks_1": "PCV 3W Electric",  # Manual file segment identifier
        "fuel_type_filter": "Electric",
    },
    "LCV 7.5-12T": {
        "vehicle_type": "Goods Carrying Vehicle",
        "gross_weight": "7501-12000",
        "vehicle_sub_type": None,
        "remarks_1": "LCV 7.5-12T",
    },
    "MHCV 12-20T Tanker": {
        "vehicle_type": "Goods Carrying Vehicle",
        "gross_weight": "12001-20000",
        "vehicle_sub_type": "Tanker",
        "remarks_1": "MHCV 12-20T Tanker",
    },
}


class RTOLevelComparator:
    """Compare at individual RTO code level"""

    def __init__(self, generated_file: str, manual_file: str, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        print("Loading generated file...")
        self.generated_df = pd.read_excel(generated_file)
        print("Loading manual file...")
        self.manual_df = pd.read_excel(manual_file, engine='pyxlsb')

        print(f"Generated rows: {len(self.generated_df)}")
        print(f"Manual rows: {len(self.manual_df)}")

        # Manual lookup will be built per segment
        self.manual_lookup = {}

    def _normalize_field(self, val) -> str:
        """Normalize a field value for comparison"""
        if pd.isna(val):
            return "ALL"
        return str(val).strip().upper()

    def _build_manual_lookup(self, config: Dict):
        """Build lookup dict filtered by Remarks 1 column for the segment"""
        self.manual_lookup = {}

        # Get the Remarks 1 filter for this segment
        remarks_1_filter = config.get('remarks_1')

        # Filter manual data by Remarks 1 if specified
        if remarks_1_filter:
            filtered_manual = self.manual_df[
                self.manual_df['Remarks 1'].astype(str).str.strip() == remarks_1_filter
            ]
            print(f"  Filtered manual rows by Remarks 1 = '{remarks_1_filter}': {len(filtered_manual)}")
        else:
            filtered_manual = self.manual_df
            print(f"  Using all manual rows (no Remarks 1 filter): {len(filtered_manual)}")

        for _, row in filtered_manual.iterrows():
            cluster = row.get('RTO Code')
            if pd.isna(cluster):
                continue

            make = self._normalize_make(row.get('Make'))
            case = self._normalize_case(row.get('Case Type'))
            policy = self._normalize_policy(row.get('Policy Type'))
            fuel_type = self._normalize_field(row.get('Fuel Type'))
            seating = self._normalize_field(row.get('Seating Capacity'))
            vehicle_cc = self._normalize_field(row.get('Vehicle CC'))
            gw = self._normalize_field(row.get('Gross Weight'))
            vst = self._normalize_field(row.get('Vehicle Sub Type'))
            years = self._normalize_field(row.get('Years'))
            owner_type = self._normalize_field(row.get('Owner Type'))

            od = row.get('OD In Rate', 0)
            tp = row.get('TP In Rate', 0)

            # Full key with all attributes
            key = (cluster, make, case, policy, fuel_type, seating, vehicle_cc, gw, vst, years, owner_type)
            if key not in self.manual_lookup:
                self.manual_lookup[key] = {
                    'od_rate': od if pd.notna(od) else 0,
                    'tp_rate': tp if pd.notna(tp) else 0,
                    'raw_key': key,
                }

    def _normalize_make(self, make_val) -> str:
        if pd.isna(make_val):
            return "ALL"
        make_str = str(make_val).upper().strip()
        if make_str.startswith("!="):
            return "OTHERS"
        if "TATA" in make_str and ("ASHOK" in make_str or "LEYLAND" in make_str):
            return "AL_TATA"
        if "TATA" in make_str:
            return "TATA"
        if "ASHOK" in make_str or "LEYLAND" in make_str:
            return "AL"
        if "EICHER" in make_str:
            return "EICHER"
        if "BHARAT" in make_str and "BENZ" in make_str:
            return "BHARAT_BENZ"
        if "MAHINDRA" in make_str:
            return "MAHINDRA"
        if "MARUTI" in make_str:
            return "MARUTI"
        return make_str[:20]

    def _normalize_case(self, case_val) -> str:
        if pd.isna(case_val):
            return "ALL"
        case_str = str(case_val).upper().strip()
        if "NEW" in case_str and "USED" in case_str:
            return "ALL"
        if case_str == "NEW":
            return "NEW"
        if "USED" in case_str or "RENEWAL" in case_str:
            return "OLD"
        return case_str[:10]

    def _normalize_policy(self, policy_val) -> str:
        if pd.isna(policy_val):
            return "ALL"
        pt = str(policy_val).upper().strip()
        if "COMP" in pt:
            return "COMP"
        if "THIRD" in pt or "TP" in pt:
            return "TP"
        return pt[:10]

    def _get_rto_prefix(self, rto_code: str) -> str:
        """Extract prefix from RTO code (e.g., AP01 -> AP, DL-1 -> DL)"""
        # Remove hyphen and extract first 2 letters
        code = rto_code.replace('-', '').strip()
        letters = ''.join([c for c in code if c.isalpha()])
        # Return first 2 letters (standard RTO prefix)
        return letters[:2].upper() if len(letters) >= 2 else letters.upper()

    def _get_cluster_for_rto(self, rto_code: str) -> str:
        """Get cluster name for an RTO code"""
        prefix = self._get_rto_prefix(rto_code)
        return RTO_PREFIX_TO_CLUSTER.get(prefix, prefix)

    def _filter_segment(self, df: pd.DataFrame, config: Dict, is_generated: bool) -> pd.DataFrame:
        """Filter dataframe for segment"""
        filtered = df.copy()

        vehicle_type = config.get("vehicle_type")
        gw = config.get("gross_weight")
        vst = config.get("vehicle_sub_type")
        vst_contains = config.get("vehicle_sub_type_contains")
        vst_exclude = config.get("vehicle_sub_type_exclude")
        case_filter = config.get("case_type_filter")
        fuel_type_filter = config.get("fuel_type_filter")
        fuel_type_exclude = config.get("fuel_type_exclude")

        # Vehicle type filter (GCV vs PCV)
        if vehicle_type:
            vt_col = 'Vehicle Type*' if 'Vehicle Type*' in filtered.columns else 'Vehicle Type'
            filtered = filtered[filtered[vt_col].str.contains(vehicle_type, case=False, na=False)]

        # Gross weight filter
        if gw is not None:
            if isinstance(gw, list):
                filtered = filtered[filtered['Gross Weight'].isin(gw)]
            else:
                filtered = filtered[filtered['Gross Weight'] == gw]
        else:
            filtered = filtered[filtered['Gross Weight'].isna()]

        # Vehicle sub type filter
        if vst_contains:
            filtered = filtered[filtered['Vehicle Sub Type'].str.contains(vst_contains, case=False, na=False)]
        elif vst:
            filtered = filtered[filtered['Vehicle Sub Type'] == vst]
        elif vst_exclude:
            filtered = filtered[filtered['Vehicle Sub Type'] != vst_exclude]

        # Fuel type filter (for Electric segments)
        if fuel_type_filter:
            filtered = filtered[filtered['Fuel Type'].str.contains(fuel_type_filter, case=False, na=False)]

        # Fuel type exclude (for non-Electric segments)
        if fuel_type_exclude:
            filtered = filtered[~filtered['Fuel Type'].str.contains(fuel_type_exclude, case=False, na=False)]

        # Case type filter (only for generated)
        if case_filter and is_generated:
            if case_filter == "New":
                filtered = filtered[
                    (filtered['Case Type'] == 'New') |
                    (filtered['Case Type'].str.contains('New', na=False))
                ]
            elif case_filter == "Old":
                filtered = filtered[
                    (filtered['Case Type'] != 'New') |
                    (filtered['Case Type'].isna())
                ]

        return filtered

    def compare_segment(self, segment_name: str) -> Dict:
        """Compare segment at RTO code level"""
        if segment_name not in SEGMENTS:
            raise ValueError(f"Unknown segment: {segment_name}")

        config = SEGMENTS[segment_name]

        # Build manual lookup for this segment using Remarks 1 filter
        print(f"Building manual lookup for segment: {segment_name}")
        self._build_manual_lookup(config)
        print(f"  Manual lookup entries: {len(self.manual_lookup)}")

        # Filter generated data
        gen_df = self._filter_segment(self.generated_df, config, is_generated=True)

        results = {
            "segment": segment_name,
            "config": config,
            "generated_rows": len(gen_df),
            "rto_comparisons": [],
            "summary": {
                "total_rto_codes": 0,
                "matched": 0,
                "mismatched": 0,
                "not_found_in_manual": 0,
            }
        }

        if len(gen_df) == 0:
            results["error"] = "No generated rows found"
            return results

        # Process each generated row
        rto_results = {}  # (rto_code, make, case, policy) -> comparison result

        for _, gen_row in gen_df.iterrows():
            rto_codes_str = gen_row.get('RTO Code*', '')
            if pd.isna(rto_codes_str):
                continue

            # Parse RTO codes
            rto_codes = [r.strip() for r in str(rto_codes_str).split(',') if r.strip()]

            # Extract all fields from generated
            make_gen = self._normalize_make(gen_row.get('Make'))
            case_gen = self._normalize_case(gen_row.get('Case Type'))
            policy_col = 'Policy Type*' if 'Policy Type*' in gen_row else 'Policy Type'
            policy_gen = self._normalize_policy(gen_row.get(policy_col))
            fuel_gen = self._normalize_field(gen_row.get('Fuel Type'))
            seating_gen = self._normalize_field(gen_row.get('Seating Capacity'))
            cc_gen = self._normalize_field(gen_row.get('Vehicle CC'))
            gw_gen = self._normalize_field(gen_row.get('Gross Weight'))
            vst_gen = self._normalize_field(gen_row.get('Vehicle Sub Type'))
            years_gen = self._normalize_field(gen_row.get('Years'))
            owner_gen = self._normalize_field(gen_row.get('Owner Type'))

            od_gen = gen_row.get('Total OD Commission*', 0)
            tp_gen = gen_row.get('Total TP Commission*', 0)

            for rto_code in rto_codes:
                cluster = self._get_cluster_for_rto(rto_code)

                # Build full key for matching
                gen_attrs = (make_gen, case_gen, policy_gen, fuel_gen, seating_gen, cc_gen, gw_gen, vst_gen, years_gen, owner_gen)

                # Try to find in manual lookup with various fallback strategies
                found = False
                manual_rate = None
                match_type = None

                # Strategy 1: Exact match with all fields
                full_key = (cluster,) + gen_attrs
                if full_key in self.manual_lookup:
                    manual_rate = self.manual_lookup[full_key]
                    found = True
                    match_type = "EXACT"

                # Strategy 2: Match with case=ALL
                if not found:
                    key_with_all_case = (cluster, make_gen, "ALL", policy_gen, fuel_gen, seating_gen, cc_gen, gw_gen, vst_gen, years_gen, owner_gen)
                    if key_with_all_case in self.manual_lookup:
                        manual_rate = self.manual_lookup[key_with_all_case]
                        found = True
                        match_type = "CASE_ALL"

                # Strategy 3: Flexible match - cluster + make + case + policy + vst (ignore other fields)
                if not found:
                    for man_key, man_val in self.manual_lookup.items():
                        if (man_key[0] == cluster and  # cluster
                            man_key[1] == make_gen and  # make
                            man_key[2] in [case_gen, "ALL"] and  # case
                            man_key[3] == policy_gen and  # policy
                            man_key[8] == vst_gen):  # vehicle sub type
                            manual_rate = man_val
                            found = True
                            match_type = "FLEXIBLE_VST"
                            break

                # Strategy 4: Most flexible - cluster + make + policy only
                if not found:
                    for man_key, man_val in self.manual_lookup.items():
                        if (man_key[0] == cluster and
                            man_key[1] == make_gen and
                            man_key[3] == policy_gen):
                            manual_rate = man_val
                            found = True
                            match_type = "FLEXIBLE_BASIC"
                            break

                # Build result key with all fields for uniqueness
                result_key = (rto_code, make_gen, case_gen, policy_gen, fuel_gen, seating_gen, cc_gen, years_gen, owner_gen)
                if result_key in rto_results:
                    continue  # Already processed

                if found and manual_rate:
                    od_man = manual_rate['od_rate']
                    tp_man = manual_rate['tp_rate']

                    od_match = abs(float(od_gen) - float(od_man)) < 0.01
                    tp_match = abs(float(tp_gen) - float(tp_man)) < 0.01

                    if od_match and tp_match:
                        status = "MATCH"
                        results["summary"]["matched"] += 1
                    else:
                        status = "MISMATCH"
                        results["summary"]["mismatched"] += 1

                    rto_results[result_key] = {
                        "rto_code": rto_code,
                        "cluster": cluster,
                        "make": make_gen,
                        "case": case_gen,
                        "policy": policy_gen,
                        "fuel": fuel_gen,
                        "seating": seating_gen,
                        "cc": cc_gen,
                        "years": years_gen,
                        "owner": owner_gen,
                        "gen_od": od_gen,
                        "gen_tp": tp_gen,
                        "man_od": od_man,
                        "man_tp": tp_man,
                        "status": status,
                        "match_type": match_type,
                    }
                else:
                    status = "NOT_FOUND"
                    results["summary"]["not_found_in_manual"] += 1
                    rto_results[result_key] = {
                        "rto_code": rto_code,
                        "cluster": cluster,
                        "make": make_gen,
                        "case": case_gen,
                        "policy": policy_gen,
                        "fuel": fuel_gen,
                        "seating": seating_gen,
                        "cc": cc_gen,
                        "years": years_gen,
                        "owner": owner_gen,
                        "gen_od": od_gen,
                        "gen_tp": tp_gen,
                        "man_od": None,
                        "man_tp": None,
                        "status": status,
                        "match_type": None,
                    }

                results["summary"]["total_rto_codes"] += 1

        results["rto_comparisons"] = list(rto_results.values())
        return results

    def generate_report(self, results: Dict) -> str:
        """Generate report"""
        lines = []

        lines.append("=" * 130)
        lines.append(f"RTO LEVEL COMPARISON REPORT: {results['segment']}")
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("=" * 130)

        lines.append(f"\nConfig: {results['config']}")
        lines.append(f"Generated rows: {results['generated_rows']}")

        if "error" in results:
            lines.append(f"\nERROR: {results['error']}")
            return "\n".join(lines)

        s = results['summary']
        lines.append(f"\nSUMMARY:")
        lines.append(f"  Total RTO codes checked: {s['total_rto_codes']}")
        lines.append(f"  Matched: {s['matched']}")
        lines.append(f"  Mismatched: {s['mismatched']}")
        lines.append(f"  Not found in manual: {s['not_found_in_manual']}")

        # Group by cluster for readability
        by_cluster = {}
        for r in results['rto_comparisons']:
            cluster = r['cluster']
            if cluster not in by_cluster:
                by_cluster[cluster] = {"MATCH": [], "MISMATCH": [], "NOT_FOUND": []}
            by_cluster[cluster][r['status']].append(r)

        # Summary table by cluster
        lines.append(f"\n{'=' * 130}")
        lines.append("CLUSTER SUMMARY")
        lines.append("=" * 130)
        header = f"{'CLUSTER':<35} | {'TOTAL':>6} | {'MATCH':>6} | {'MISMATCH':>8} | {'NOT_FOUND':>9} | STATUS"
        lines.append(header)
        lines.append("-" * 130)

        for cluster in sorted(by_cluster.keys()):
            data = by_cluster[cluster]
            total = len(data["MATCH"]) + len(data["MISMATCH"]) + len(data["NOT_FOUND"])
            match = len(data["MATCH"])
            mismatch = len(data["MISMATCH"])
            not_found = len(data["NOT_FOUND"])

            if mismatch == 0 and not_found == 0:
                status = "OK"
            else:
                status = "ISSUES"

            row = f"{cluster:<35} | {total:>6} | {match:>6} | {mismatch:>8} | {not_found:>9} | {status}"
            lines.append(row)

        # Detailed mismatches
        lines.append(f"\n{'=' * 180}")
        lines.append("DETAILED MISMATCHES")
        lines.append("=" * 180)

        header = f"{'RTO':<8} | {'CLUSTER':<20} | {'MAKE':<10} | {'CASE':<5} | {'POL':<4} | {'FUEL':<6} | {'SEAT':<5} | {'CC':<6} | {'YRS':<6} | {'OWNR':<5} | {'G_OD':>5} | {'M_OD':>5} | {'G_TP':>5} | {'M_TP':>5}"
        lines.append(header)
        lines.append("-" * 180)

        mismatches = [r for r in results['rto_comparisons'] if r['status'] == 'MISMATCH']
        for r in sorted(mismatches, key=lambda x: (x['cluster'], x['rto_code']))[:100]:
            man_od = f"{r['man_od']:.0f}" if r['man_od'] is not None else "N/A"
            man_tp = f"{r['man_tp']:.0f}" if r['man_tp'] is not None else "N/A"
            fuel = r.get('fuel', 'ALL')[:6]
            seating = r.get('seating', 'ALL')[:5]
            cc = r.get('cc', 'ALL')[:6]
            years = r.get('years', 'ALL')[:6]
            owner = r.get('owner', 'ALL')[:5]
            row = f"{r['rto_code']:<8} | {r['cluster'][:20]:<20} | {r['make'][:10]:<10} | {r['case'][:5]:<5} | {r['policy'][:4]:<4} | {fuel:<6} | {seating:<5} | {cc:<6} | {years:<6} | {owner:<5} | {r['gen_od']:>5.0f} | {man_od:>5} | {r['gen_tp']:>5.0f} | {man_tp:>5}"
            lines.append(row)

        if len(mismatches) > 100:
            lines.append(f"... and {len(mismatches) - 100} more mismatches")

        # Not found (limited)
        not_found = [r for r in results['rto_comparisons'] if r['status'] == 'NOT_FOUND']
        if not_found:
            lines.append(f"\n{'=' * 130}")
            lines.append(f"NOT FOUND IN MANUAL (showing first 50 of {len(not_found)})")
            lines.append("=" * 130)
            header = f"{'RTO':<8} | {'CLUSTER':<25} | {'MAKE':<12} | {'CASE':<6} | {'POLICY':<6} | {'GEN_OD':>6} | {'GEN_TP':>6}"
            lines.append(header)
            lines.append("-" * 100)
            for r in sorted(not_found, key=lambda x: (x['cluster'], x['rto_code']))[:50]:
                row = f"{r['rto_code']:<8} | {r['cluster'][:25]:<25} | {r['make'][:12]:<12} | {r['case'][:6]:<6} | {r['policy'][:6]:<6} | {r['gen_od']:>6.0f} | {r['gen_tp']:>6.0f}"
                lines.append(row)

        return "\n".join(lines)

    def run_comparison(self, segment_name: str) -> str:
        """Run comparison and save report"""
        print(f"\nComparing segment: {segment_name}")

        results = self.compare_segment(segment_name)
        report = self.generate_report(results)

        # Determine status for filename
        s = results['summary']
        total_issues = s['mismatched'] + s['not_found_in_manual']
        if total_issues == 0:
            status = "ALL_MATCHED"
        else:
            status = f"ISSUES_{total_issues}"

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        segment_slug = segment_name.replace(" ", "_").replace("/", "_")
        filename = f"rto_compare_{segment_slug}_{timestamp}_{status}.txt"
        filepath = self.output_dir / filename

        with open(filepath, 'w') as f:
            f.write(report)

        print(f"Report saved to: {filepath}")
        return report


def main():
    parser = argparse.ArgumentParser(description="Compare at RTO code level")
    parser.add_argument("--segment", type=str, required=True, help="Segment name")
    parser.add_argument("--generated", type=str, help="Generated file path")
    parser.add_argument("--manual", type=str, help="Manual file path")
    parser.add_argument("--output", type=str, help="Output directory")

    args = parser.parse_args()

    base_dir = Path(__file__).parent.parent
    generated_file = args.generated or str(base_dir / "output" / "CV_Grid_20260219_122437_Uploader_Pay-In.xlsx")
    manual_file = args.manual or str(base_dir / "input" / "ICICI Master_Nov_25.xlsb")
    output_dir = args.output or str(base_dir / "output" / "comparison_reports")

    comparator = RTOLevelComparator(generated_file, manual_file, output_dir)
    report = comparator.run_comparison(args.segment)
    print("\n" + report)


if __name__ == "__main__":
    main()
