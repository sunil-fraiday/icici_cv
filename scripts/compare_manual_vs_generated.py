"""
Compare Manual ICICI Master vs Generated Output

This script compares the generated Pay-In output against the manual ICICI Master file
for each CV Grid segment, checking:
1. RTO codes per location match
2. All attributes match (Make, Years, Case Type, Policy Type, Commission rates)
3. Identifies missing/extra rules on either side

Usage:
    python compare_manual_vs_generated.py --segment "MHCV 12-20T Tanker"
    python compare_manual_vs_generated.py --all
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Set, Optional
import argparse
import re


# Segment definitions: (name, gross_weight_range, vehicle_sub_type)
# Note: Some segments have different gross_weight values in generated vs manual files
# GCV 3W = Three Wheeler = Vehicle Sub Type contains "Auto" (Gross Weight is NaN)
SEGMENTS = {
    "GCV 3W New": {
        "gross_weight": None,  # 3W has no gross weight
        "vehicle_sub_type_contains": "Auto",  # 3W is identified by Vehicle Sub Type = Auto
        "case_type_filter": "New",
    },
    "GCV 3W Old": {
        "gross_weight": None,
        "vehicle_sub_type_contains": "Auto",
        "case_type_filter": "Old",
    },
    "SCV <2450 New": {
        "gross_weight": ["0-2000", "2001-2450"],  # Manual has 0-2000 and 2001-2450
        "gross_weight_generated": "0-2450",  # Generated combines them
        "case_type_filter": "New",
        "vehicle_sub_type": None,
    },
    "SCV <2450 Old": {
        "gross_weight": ["0-2000", "2001-2450"],
        "gross_weight_generated": "0-2450",
        "case_type_filter": "Old",
        "vehicle_sub_type": None,
    },
    "SCV >=2450 New": {
        "gross_weight": "2451-3500",
        "case_type_filter": "New",
        "vehicle_sub_type": None,
    },
    "SCV >=2450 Old": {
        "gross_weight": "2451-3500",
        "case_type_filter": "Old",
        "vehicle_sub_type": None,
    },
    "LCV 3.5-7.5T": {
        "gross_weight": "3501-7500",
        "vehicle_sub_type": None,  # All vehicle sub types
    },
    "LCV 7.5-12T": {
        "gross_weight": "7501-12000",
        "vehicle_sub_type": None,
    },
    "MHCV 12-20T Tanker": {
        "gross_weight": "12001-20000",
        "vehicle_sub_type": "Tanker",
    },
    "MHCV 12-20T Non-Tanker": {
        "gross_weight": "12001-20000",
        "vehicle_sub_type_exclude": "Tanker",  # Exclude Tanker
    },
    "MHCV 20-40T Tanker": {
        "gross_weight": "20001-40000",
        "vehicle_sub_type": "Tanker",
    },
    "MHCV 20-40T Non-Tanker": {
        "gross_weight": "20001-40000",
        "vehicle_sub_type_exclude": "Tanker",
    },
    "MHCV 40T+ Tanker": {
        "gross_weight": "40001-99999",
        "vehicle_sub_type": "Tanker",
    },
    "MHCV 40T+ Non-Tanker": {
        "gross_weight": "40001-99999",
        "vehicle_sub_type_exclude": "Tanker",
    },
}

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
    "OR": "Odisha",  # Alternative prefix
    "PB": "Punjab",
    "PY": "Puducherry",
    "RJ": "Rajasthan",
    "SK": "Sikkim",
    "TG": "Telangana",
    "TN": "Tamil Nadu",
    "TR": "Tripura",
    "TS": "Telangana",  # Alternative prefix
    "UK": "Uttarakhand",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

# Comparison keys (fields to match on)
MATCH_KEYS = ['Make', 'Years', 'Case Type', 'Policy Type']

# Comparison value fields
VALUE_FIELDS = ['OD Rate', 'TP Rate']


class SegmentComparator:
    """Compare manual vs generated output for a specific segment"""

    def __init__(self, generated_file: str, manual_file: str, output_dir: str):
        self.generated_file = generated_file
        self.manual_file = manual_file
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Load data
        print("Loading generated file...")
        self.generated_df = pd.read_excel(generated_file)
        print("Loading manual file...")
        self.manual_df = pd.read_excel(manual_file, engine='pyxlsb')

        print(f"Generated rows: {len(self.generated_df)}")
        print(f"Manual rows: {len(self.manual_df)}")

    def _filter_segment(self, df: pd.DataFrame, segment_config: Dict, is_generated: bool) -> pd.DataFrame:
        """Filter dataframe for a specific segment"""
        # Get gross weight - may be different for generated vs manual
        if is_generated and "gross_weight_generated" in segment_config:
            gross_weight = segment_config.get("gross_weight_generated")
        else:
            gross_weight = segment_config.get("gross_weight")

        vehicle_sub_type = segment_config.get("vehicle_sub_type")
        vehicle_sub_type_exclude = segment_config.get("vehicle_sub_type_exclude")
        vehicle_sub_type_contains = segment_config.get("vehicle_sub_type_contains")
        case_type_filter = segment_config.get("case_type_filter")

        gw_col = "Gross Weight"
        vst_col = "Vehicle Sub Type"

        # Start with full dataframe
        filtered = df.copy()

        # Filter by gross weight
        if gross_weight is not None:
            if isinstance(gross_weight, list):
                # Multiple gross weight values
                filtered = filtered[filtered[gw_col].isin(gross_weight)]
            else:
                filtered = filtered[filtered[gw_col] == gross_weight]
        else:
            # If gross_weight is None, filter for rows where gross weight is NaN
            # (e.g., 3W vehicles don't have gross weight)
            filtered = filtered[filtered[gw_col].isna()]

        # Filter by vehicle sub type
        if vehicle_sub_type_contains:
            # Vehicle sub type contains a string (e.g., "Auto" for 3W)
            filtered = filtered[filtered[vst_col].str.contains(vehicle_sub_type_contains, case=False, na=False)]
        elif vehicle_sub_type:
            filtered = filtered[filtered[vst_col] == vehicle_sub_type]
        elif vehicle_sub_type_exclude:
            filtered = filtered[filtered[vst_col] != vehicle_sub_type_exclude]

        # Filter by case type if specified
        if case_type_filter:
            case_col = "Case Type"
            if case_type_filter == "New":
                # New only - filter rows where Case Type is exactly "New" or contains only New
                filtered = filtered[
                    (filtered[case_col] == "New") |
                    (filtered[case_col].isna())  # NaN case type includes all
                ]
            elif case_type_filter == "Old":
                # Old = Used/Renewal/Renewal Breakin - exclude "New" only rows
                filtered = filtered[
                    (filtered[case_col] != "New") |
                    (filtered[case_col].isna())
                ]

        return filtered

    def _normalize_make(self, make_val) -> str:
        """Normalize make value for comparison"""
        if pd.isna(make_val):
            return "ALL"

        make_str = str(make_val).upper().strip()

        # Check for exclusion pattern
        if make_str.startswith("!="):
            # Extract excluded makes
            excluded = make_str[2:].split(",")
            excluded_clean = sorted(set([m.strip().upper() for m in excluded if m.strip()]))
            # Normalize common exclusion patterns
            if "BHARAT BENZ" in make_str or "BHARATBENZ" in make_str:
                return "!=BHARAT BENZ"
            if "ASHOK LEYLAND" in make_str and "TATA" in make_str:
                return "!=AL,TATA,BB"
            return f"!={','.join(excluded_clean[:3])}"  # First 3 for brevity

        # Normalize common make names
        if "TATA" in make_str:
            if "ASHOK" in make_str or "LEYLAND" in make_str:
                return "AL,TATA"
            return "TATA"
        if "ASHOK" in make_str or "LEYLAND" in make_str:
            return "ASHOK LEYLAND"
        if "EICHER" in make_str:
            return "EICHER"
        if "BHARAT" in make_str and "BENZ" in make_str:
            return "BHARAT BENZ"

        return make_str[:30]  # Truncate for display

    def _normalize_years(self, years_val) -> str:
        """Normalize years value for comparison"""
        if pd.isna(years_val):
            return "ALL"
        return str(years_val).strip()

    def _normalize_case_type(self, case_type_val) -> str:
        """Normalize case type for comparison"""
        if pd.isna(case_type_val):
            return "ALL"

        case_str = str(case_type_val).upper().strip()

        # Normalize common patterns
        if "NEW" in case_str and "USED" in case_str and "RENEWAL" in case_str:
            return "ALL"
        if case_str == "NEW":
            return "NEW"
        if "USED" in case_str and "RENEWAL" in case_str and "NEW" not in case_str:
            return "OLD"  # Used/Renewal/Renewal Breakin

        return case_str[:20]

    def _normalize_policy_type(self, policy_type_val) -> str:
        """Normalize policy type for comparison"""
        if pd.isna(policy_type_val):
            return "ALL"

        pt = str(policy_type_val).upper().strip()
        if "COMP" in pt:
            return "COMP"
        if "THIRD" in pt or "TP" in pt:
            return "TP"
        return pt

    def _extract_rto_cluster(self, rto_codes: str) -> str:
        """Extract cluster name from RTO codes"""
        if pd.isna(rto_codes):
            return "UNKNOWN"

        # Get first RTO code prefix
        codes = str(rto_codes).split(",")
        if codes:
            first_code = codes[0].strip()
            # Extract prefix (letters only)
            prefix = ''.join([c for c in first_code if c.isalpha()])
            return RTO_PREFIX_TO_CLUSTER.get(prefix.upper(), prefix.upper())

        return "UNKNOWN"

    def _build_rule_key(self, row: pd.Series, is_generated: bool) -> Tuple:
        """Build a normalized key for rule matching"""
        if is_generated:
            make = self._normalize_make(row.get('Make'))
            years = self._normalize_years(row.get('Years'))
            case_type = self._normalize_case_type(row.get('Case Type'))
            policy_type = self._normalize_policy_type(row.get('Policy Type*'))
        else:
            make = self._normalize_make(row.get('Make'))
            years = self._normalize_years(row.get('Years'))
            case_type = self._normalize_case_type(row.get('Case Type'))
            policy_type = self._normalize_policy_type(row.get('Policy Type'))

        return (make, years, case_type, policy_type)

    def _get_cluster_from_generated(self, rto_codes: str) -> Set[str]:
        """Get set of clusters from generated RTO codes"""
        if pd.isna(rto_codes):
            return set()

        clusters = set()
        codes = str(rto_codes).split(",")
        for code in codes:
            code = code.strip()
            if code:
                prefix = ''.join([c for c in code if c.isalpha()])
                cluster = RTO_PREFIX_TO_CLUSTER.get(prefix.upper(), prefix.upper())
                clusters.add(cluster)

        return clusters

    def compare_segment(self, segment_name: str) -> Dict:
        """Compare a specific segment between manual and generated"""
        if segment_name not in SEGMENTS:
            raise ValueError(f"Unknown segment: {segment_name}")

        config = SEGMENTS[segment_name]

        # Filter data
        gen_df = self._filter_segment(self.generated_df, config, is_generated=True)
        man_df = self._filter_segment(self.manual_df, config, is_generated=False)

        results = {
            "segment": segment_name,
            "config": config,
            "generated_rows": len(gen_df),
            "manual_rows": len(man_df),
            "cluster_comparisons": [],
            "summary": {
                "matching_rules": 0,
                "rate_mismatches": 0,
                "missing_in_generated": 0,
                "extra_in_generated": 0,
            }
        }

        if len(gen_df) == 0:
            results["error"] = "No generated rows found for this segment"
            return results

        if len(man_df) == 0:
            results["error"] = "No manual rows found for this segment"
            return results

        # Get unique clusters from manual file
        manual_clusters = man_df['RTO Code'].dropna().unique()

        # Compare each cluster
        for cluster in sorted(manual_clusters):
            cluster_result = self._compare_cluster(gen_df, man_df, cluster)
            results["cluster_comparisons"].append(cluster_result)

            # Update summary
            results["summary"]["matching_rules"] += cluster_result["matching_rules"]
            results["summary"]["rate_mismatches"] += len(cluster_result["rate_mismatches"])
            results["summary"]["missing_in_generated"] += len(cluster_result["missing_in_generated"])
            results["summary"]["extra_in_generated"] += len(cluster_result["extra_in_generated"])

        return results

    def _compare_cluster(self, gen_df: pd.DataFrame, man_df: pd.DataFrame, cluster: str) -> Dict:
        """Compare rules for a specific cluster/location"""
        # Filter manual data for this cluster
        man_cluster = man_df[man_df['RTO Code'] == cluster].copy()

        # Filter generated data for this cluster (by RTO prefix)
        cluster_prefixes = [k for k, v in RTO_PREFIX_TO_CLUSTER.items() if v == cluster]
        if not cluster_prefixes:
            # Try direct match
            cluster_prefixes = [cluster[:2].upper()]

        # Build regex pattern
        pattern = '|'.join([f'{p}[0-9]' for p in cluster_prefixes])
        gen_cluster = gen_df[gen_df['RTO Code*'].str.contains(pattern, regex=True, na=False)].copy()

        result = {
            "cluster": cluster,
            "cluster_prefixes": cluster_prefixes,
            "manual_rows": len(man_cluster),
            "generated_rows": len(gen_cluster),
            "matching_rules": 0,
            "rate_mismatches": [],
            "missing_in_generated": [],
            "extra_in_generated": [],
            "rto_code_comparison": {
                "manual_rto_codes": cluster,  # Manual uses cluster name
                "generated_rto_codes": [],
            }
        }

        # Get generated RTO codes for this cluster
        if len(gen_cluster) > 0:
            all_rto_codes = set()
            for rto_str in gen_cluster['RTO Code*'].dropna():
                for code in str(rto_str).split(","):
                    code = code.strip()
                    prefix = ''.join([c for c in code if c.isalpha()])
                    if prefix.upper() in cluster_prefixes:
                        all_rto_codes.add(code)
            result["rto_code_comparison"]["generated_rto_codes"] = sorted(all_rto_codes)[:20]  # First 20

        # Build rule sets
        manual_rules = {}
        for _, row in man_cluster.iterrows():
            key = self._build_rule_key(row, is_generated=False)
            od_rate = row.get('OD In Rate', 0)
            tp_rate = row.get('TP In Rate', 0)
            if key not in manual_rules:
                manual_rules[key] = {
                    "od_rate": od_rate if pd.notna(od_rate) else 0,
                    "tp_rate": tp_rate if pd.notna(tp_rate) else 0,
                    "raw_make": row.get('Make'),
                    "raw_years": row.get('Years'),
                    "raw_case_type": row.get('Case Type'),
                    "raw_policy_type": row.get('Policy Type'),
                }

        generated_rules = {}
        for _, row in gen_cluster.iterrows():
            key = self._build_rule_key(row, is_generated=True)
            od_rate = row.get('Total OD Commission*', 0)
            tp_rate = row.get('Total TP Commission*', 0)
            if key not in generated_rules:
                generated_rules[key] = {
                    "od_rate": od_rate if pd.notna(od_rate) else 0,
                    "tp_rate": tp_rate if pd.notna(tp_rate) else 0,
                    "raw_make": row.get('Make'),
                    "raw_years": row.get('Years'),
                    "raw_case_type": row.get('Case Type'),
                    "raw_policy_type": row.get('Policy Type*'),
                }

        # Compare rules
        all_keys = set(manual_rules.keys()) | set(generated_rules.keys())

        for key in all_keys:
            man_rule = manual_rules.get(key)
            gen_rule = generated_rules.get(key)

            if man_rule and gen_rule:
                # Both have the rule - compare rates
                od_match = abs(float(man_rule["od_rate"]) - float(gen_rule["od_rate"])) < 0.01
                tp_match = abs(float(man_rule["tp_rate"]) - float(gen_rule["tp_rate"])) < 0.01

                if od_match and tp_match:
                    result["matching_rules"] += 1
                else:
                    result["rate_mismatches"].append({
                        "key": key,
                        "manual_od": man_rule["od_rate"],
                        "manual_tp": man_rule["tp_rate"],
                        "generated_od": gen_rule["od_rate"],
                        "generated_tp": gen_rule["tp_rate"],
                    })

            elif man_rule and not gen_rule:
                # Missing in generated
                result["missing_in_generated"].append({
                    "key": key,
                    "od_rate": man_rule["od_rate"],
                    "tp_rate": man_rule["tp_rate"],
                    "raw": man_rule,
                })

            elif gen_rule and not man_rule:
                # Extra in generated
                result["extra_in_generated"].append({
                    "key": key,
                    "od_rate": gen_rule["od_rate"],
                    "tp_rate": gen_rule["tp_rate"],
                    "raw": gen_rule,
                })

        return result

    def generate_report(self, results: Dict) -> str:
        """Generate a text report from comparison results"""
        lines = []

        lines.append("=" * 120)
        lines.append(f"SEGMENT COMPARISON REPORT: {results['segment']}")
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("=" * 120)

        lines.append(f"\nConfig: {results['config']}")
        lines.append(f"Generated rows: {results['generated_rows']} | Manual rows: {results['manual_rows']}")

        if "error" in results:
            lines.append(f"\nERROR: {results['error']}")
            return "\n".join(lines)

        summary = results['summary']
        lines.append(f"\nTOTAL: Match={summary['matching_rules']} | Mismatch={summary['rate_mismatches']} | Missing={summary['missing_in_generated']} | Extra={summary['extra_in_generated']}")

        # Cluster-wise summary table
        lines.append(f"\n{'=' * 120}")
        lines.append("CLUSTER SUMMARY TABLE")
        lines.append("=" * 120)

        # Header
        header = f"{'CLUSTER':<35} | {'GEN':>4} | {'MAN':>4} | {'MATCH':>5} | {'MISMATCH':>8} | {'MISSING':>7} | {'EXTRA':>5} | STATUS"
        lines.append(header)
        lines.append("-" * 120)

        # Rows
        clusters_with_issues = []
        for cr in results['cluster_comparisons']:
            cluster = cr['cluster'][:35]
            gen_rows = cr['generated_rows']
            man_rows = cr['manual_rows']
            match = cr['matching_rules']
            mismatch = len(cr['rate_mismatches'])
            missing = len(cr['missing_in_generated'])
            extra = len(cr['extra_in_generated'])

            if mismatch == 0 and missing == 0 and extra == 0:
                status = "OK"
            elif gen_rows == 0:
                status = "NO DATA"
            else:
                status = "ISSUES"
                clusters_with_issues.append(cr)

            row = f"{cluster:<35} | {gen_rows:>4} | {man_rows:>4} | {match:>5} | {mismatch:>8} | {missing:>7} | {extra:>5} | {status}"
            lines.append(row)

        # Detailed issues section
        if clusters_with_issues:
            lines.append(f"\n{'=' * 120}")
            lines.append("DETAILED ISSUES BY CLUSTER")
            lines.append("=" * 120)

            for cr in clusters_with_issues:
                cluster = cr['cluster']
                lines.append(f"\n--- {cluster} ---")

                # Rate mismatches in single-line format
                if cr['rate_mismatches']:
                    lines.append(f"  RATE MISMATCHES:")
                    lines.append(f"  {'MAKE':<25} | {'YEARS':<8} | {'CASE':<8} | {'POLICY':<6} | {'MAN_OD':>6} | {'GEN_OD':>6} | {'MAN_TP':>6} | {'GEN_TP':>6}")
                    lines.append(f"  {'-'*100}")
                    for m in cr['rate_mismatches'][:15]:
                        key = m['key']
                        make, years, case, policy = key[0][:25], key[1][:8], key[2][:8], key[3][:6]
                        row = f"  {make:<25} | {years:<8} | {case:<8} | {policy:<6} | {m['manual_od']:>6.0f} | {m['generated_od']:>6.0f} | {m['manual_tp']:>6.0f} | {m['generated_tp']:>6.0f}"
                        lines.append(row)
                    if len(cr['rate_mismatches']) > 15:
                        lines.append(f"  ... and {len(cr['rate_mismatches']) - 15} more")

                # Missing in generated
                if cr['missing_in_generated']:
                    lines.append(f"  MISSING IN GENERATED:")
                    lines.append(f"  {'MAKE':<25} | {'YEARS':<8} | {'CASE':<8} | {'POLICY':<6} | {'OD':>6} | {'TP':>6}")
                    lines.append(f"  {'-'*75}")
                    for m in cr['missing_in_generated'][:15]:
                        key = m['key']
                        make, years, case, policy = key[0][:25], key[1][:8], key[2][:8], key[3][:6]
                        row = f"  {make:<25} | {years:<8} | {case:<8} | {policy:<6} | {m['od_rate']:>6.0f} | {m['tp_rate']:>6.0f}"
                        lines.append(row)
                    if len(cr['missing_in_generated']) > 15:
                        lines.append(f"  ... and {len(cr['missing_in_generated']) - 15} more")

                # Extra in generated
                if cr['extra_in_generated']:
                    lines.append(f"  EXTRA IN GENERATED:")
                    lines.append(f"  {'MAKE':<25} | {'YEARS':<8} | {'CASE':<8} | {'POLICY':<6} | {'OD':>6} | {'TP':>6}")
                    lines.append(f"  {'-'*75}")
                    for m in cr['extra_in_generated'][:15]:
                        key = m['key']
                        make, years, case, policy = key[0][:25], key[1][:8], key[2][:8], key[3][:6]
                        row = f"  {make:<25} | {years:<8} | {case:<8} | {policy:<6} | {m['od_rate']:>6.0f} | {m['tp_rate']:>6.0f}"
                        lines.append(row)
                    if len(cr['extra_in_generated']) > 15:
                        lines.append(f"  ... and {len(cr['extra_in_generated']) - 15} more")

        return "\n".join(lines)

    def run_comparison(self, segment_name: str, save_report: bool = True) -> str:
        """Run comparison for a segment and optionally save report"""
        print(f"\n{'=' * 60}")
        print(f"Comparing segment: {segment_name}")
        print(f"{'=' * 60}")

        results = self.compare_segment(segment_name)
        report = self.generate_report(results)

        if save_report:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            segment_slug = segment_name.replace(" ", "_").replace("/", "_")

            # Determine status for filename
            if "error" in results:
                status = "ERROR"
            else:
                summary = results['summary']
                total_issues = summary['rate_mismatches'] + summary['missing_in_generated'] + summary['extra_in_generated']
                if total_issues == 0:
                    status = "ALL_MATCHED"
                else:
                    status = f"ISSUES_{total_issues}"

            filename = f"comparison_{segment_slug}_{timestamp}_{status}.txt"
            filepath = self.output_dir / filename

            with open(filepath, 'w') as f:
                f.write(report)

            print(f"Report saved to: {filepath}")

        return report

    def run_all_comparisons(self):
        """Run comparison for all segments"""
        for segment_name in SEGMENTS.keys():
            try:
                self.run_comparison(segment_name, save_report=True)
            except Exception as e:
                print(f"Error comparing {segment_name}: {e}")


def main():
    parser = argparse.ArgumentParser(description="Compare manual vs generated CV Grid output")
    parser.add_argument("--segment", type=str, help="Segment name to compare")
    parser.add_argument("--all", action="store_true", help="Compare all segments")
    parser.add_argument("--generated", type=str, help="Path to generated file")
    parser.add_argument("--manual", type=str, help="Path to manual file")
    parser.add_argument("--output", type=str, help="Output directory for reports")

    args = parser.parse_args()

    # Default paths
    base_dir = Path(__file__).parent.parent
    generated_file = args.generated or str(base_dir / "output" / "CV_Grid_20260219_122437_Uploader_Pay-In.xlsx")
    manual_file = args.manual or str(base_dir / "input" / "ICICI Master_Nov_25.xlsb")
    output_dir = args.output or str(base_dir / "output" / "comparison_reports")

    # Create comparator
    comparator = SegmentComparator(generated_file, manual_file, output_dir)

    if args.all:
        comparator.run_all_comparisons()
    elif args.segment:
        report = comparator.run_comparison(args.segment)
        print("\n" + report)
    else:
        # Default: list available segments
        print("\nAvailable segments:")
        for seg in SEGMENTS.keys():
            print(f"  - {seg}")
        print("\nUsage:")
        print("  python compare_manual_vs_generated.py --segment 'MHCV 12-20T Tanker'")
        print("  python compare_manual_vs_generated.py --all")


if __name__ == "__main__":
    main()
