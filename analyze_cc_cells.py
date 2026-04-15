"""
Comprehensive CC Cell Analysis Script for CV Grid April

This script:
1. Reads CV Grid April file (CV_Comp and CV_AOTP sheets)
2. Extracts ALL cells that are exactly "CC" (not "CC,Others:X%" or variants)
3. Uses council_call_mapper.py to attempt resolution
4. Writes comprehensive analysis to Excel with detailed matching information
5. Prints summary statistics
"""

import sys
import os
import pandas as pd
from pathlib import Path
from typing import List, Dict, Tuple
import re

# Add scripts and config directories to path
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir / 'scripts'))
sys.path.insert(0, str(script_dir / 'config'))

from council_call_mapper import CouncilCallMapper, CouncilCallRule


class CCCellAnalyzer:
    """Analyzes all CC cells in CV Grid"""

    def __init__(self, cv_grid_file: str):
        self.cv_grid_file = cv_grid_file
        self.mapper = CouncilCallMapper(cv_grid_file)
        self.results = []

    def is_pure_cc(self, cell_value) -> bool:
        """Check if cell value is exactly 'CC' and nothing else"""
        if pd.isna(cell_value):
            return False

        value_str = str(cell_value).strip().upper()

        # Must be exactly "CC" - not "CC,Others:X%" or any variant
        if value_str == "CC":
            return True

        return False

    def extract_rto_cluster_from_location(self, location: str) -> str:
        """
        Extract RTO cluster/state from location string.
        Examples:
            "WEST BENGAL" -> "WEST BENGAL"
            "KERALA_Comp" -> "KERALA"
            "MUMBAI" -> "MUMBAI"
        """
        if pd.isna(location):
            return "UNKNOWN"

        location = str(location).strip()

        # Remove _Comp or _AOTP suffix
        location = re.sub(r'_(Comp|AOTP)$', '', location, flags=re.IGNORECASE)

        return location.strip()

    def analyze_sheet(self, sheet_name: str) -> None:
        """Analyze one sheet for CC cells"""
        print(f"\n{'='*80}")
        print(f"Analyzing sheet: {sheet_name}")
        print(f"{'='*80}")

        try:
            df = pd.read_excel(self.cv_grid_file, sheet_name=sheet_name)
            print(f"Loaded {len(df)} rows x {len(df.columns)} columns")

            # First column is location/RTO cluster
            location_col = df.columns[0]

            cc_count = 0

            # Iterate through all cells
            for row_idx, row in df.iterrows():
                location = row[location_col]
                rto_cluster = self.extract_rto_cluster_from_location(location)

                # Check each column (skip location column)
                for col_name in df.columns[1:]:
                    cell_value = row[col_name]

                    if self.is_pure_cc(cell_value):
                        cc_count += 1

                        # Try to resolve using council_call_mapper
                        self.resolve_and_record(
                            sheet_name=sheet_name,
                            row_num=row_idx + 2,  # Excel row number (1-indexed + header)
                            location=location,
                            rto_cluster=rto_cluster,
                            segment=col_name,
                            cell_value=cell_value
                        )

            print(f"Found {cc_count} pure CC cells in {sheet_name}")

        except Exception as e:
            print(f"Error analyzing sheet {sheet_name}: {e}")
            import traceback
            traceback.print_exc()

    def resolve_and_record(
        self,
        sheet_name: str,
        row_num: int,
        location: str,
        rto_cluster: str,
        segment: str,
        cell_value: str
    ) -> None:
        """Attempt to resolve CC cell and record results"""

        # Try to resolve using council_call_mapper
        try:
            commission, status, best_rule = self.mapper.resolve_cc(
                rto_cluster=rto_cluster,
                cv_column=segment,
                make=None,
                years=None,
                case_type=None,
                policy_type=None
            )

            # Get all matching rules for detailed analysis
            all_matches = self.mapper.find_matching_rules(
                rto_cluster=rto_cluster,
                cv_column=segment,
                make=None,
                years=None,
                case_type=None,
                policy_type=None
            )

            # Build why_this_rule and issues
            why_this_rule = ""
            issues = ""

            if best_rule:
                # Build reasoning
                reasons = []
                if best_rule.state:
                    reasons.append(f"State matches: {best_rule.state}")
                if best_rule.tonnage:
                    reasons.append(f"Tonnage pattern: {best_rule.tonnage[:40]}...")
                if best_rule.manufacturer and best_rule.manufacturer.upper() != "ALL":
                    reasons.append(f"Manufacturer: {best_rule.manufacturer}")
                if best_rule.age and str(best_rule.age).upper() != "ALL":
                    reasons.append(f"Age: {best_rule.age}")
                if best_rule.transaction and best_rule.transaction.upper() != "ALL":
                    reasons.append(f"Transaction: {best_rule.transaction}")

                why_this_rule = "; ".join(reasons) if reasons else "Generic match (All filters)"

                # Check for issues
                issue_list = []
                if status == "needs_review":
                    if len(all_matches) > 1:
                        issue_list.append(f"Multiple rules match (top {min(3, len(all_matches))} scores: {', '.join(str(m[1]) for m in all_matches[:3])})")
                    else:
                        issue_list.append("Low confidence match (score < 10)")

                if status == "resolved":
                    # Check if there are other close matches
                    if len(all_matches) > 1 and all_matches[1][1] >= all_matches[0][1] - 2:
                        issue_list.append(f"Another close match exists (score diff <= 2)")

                issues = "; ".join(issue_list) if issue_list else ""

            else:
                # Not found
                why_this_rule = ""
                issues = f"No matching CC rule found for {rto_cluster} / {segment}"

            # Record result
            result = {
                '#': len(self.results) + 1,
                'Sheet': sheet_name,
                'Excel Row': row_num,
                'Location': location,
                'RTO Cluster': rto_cluster,
                'Segment': segment,
                'Cell Value': cell_value,
                'Resolution Status': status,
                'Commission %': commission if status != "not_found" else "",
                'Matched CC Rule ID': best_rule.council_call_id if best_rule else "",
                'CC Rule State': best_rule.state if best_rule else "",
                'CC Rule Tonnage': best_rule.tonnage if best_rule else "",
                'CC Rule Age': best_rule.age if best_rule else "",
                'CC Rule Transaction': best_rule.transaction if best_rule else "",
                'CC Rule Manufacturer': best_rule.manufacturer if best_rule else "",
                'CC Rule Policy Type': best_rule.policy_type if best_rule else "",
                'CC Rule RTO Location': best_rule.rto_location if best_rule else "",
                'CC Rule COA%': f"{best_rule.coa_pct * 100:.2f}%" if best_rule else "",
                'Match Score': all_matches[0][1] if all_matches else 0,
                'Why This Rule': why_this_rule,
                'Issues/Gaps': issues,
                'Total Matching Rules': len(all_matches),
                'Top 3 Rule IDs': ", ".join([m[0].council_call_id for m in all_matches[:3]]) if len(all_matches) >= 1 else "",
            }

            self.results.append(result)

        except Exception as e:
            print(f"Error resolving CC cell at {sheet_name} row {row_num}, {segment}: {e}")
            import traceback
            traceback.print_exc()

            # Record error
            result = {
                '#': len(self.results) + 1,
                'Sheet': sheet_name,
                'Excel Row': row_num,
                'Location': location,
                'RTO Cluster': rto_cluster,
                'Segment': segment,
                'Cell Value': cell_value,
                'Resolution Status': 'error',
                'Commission %': "",
                'Matched CC Rule ID': "",
                'CC Rule State': "",
                'CC Rule Tonnage': "",
                'CC Rule Age': "",
                'CC Rule Transaction': "",
                'CC Rule Manufacturer': "",
                'CC Rule Policy Type': "",
                'CC Rule RTO Location': "",
                'CC Rule COA%': "",
                'Match Score': 0,
                'Why This Rule': "",
                'Issues/Gaps': f"ERROR: {str(e)}",
                'Total Matching Rules': 0,
                'Top 3 Rule IDs': "",
            }

            self.results.append(result)

    def write_output(self, output_file: str) -> None:
        """Write results to Excel file"""
        print(f"\n{'='*80}")
        print(f"Writing output to: {output_file}")
        print(f"{'='*80}")

        if not self.results:
            print("No results to write!")
            return

        df = pd.DataFrame(self.results)

        # Create output directory if needed
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Write to Excel with formatting
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='CC_Analysis', index=False)

            # Get worksheet
            worksheet = writer.sheets['CC_Analysis']

            # Set column widths
            column_widths = {
                'A': 8,   # #
                'B': 12,  # Sheet
                'C': 10,  # Excel Row
                'D': 25,  # Location
                'E': 20,  # RTO Cluster
                'F': 30,  # Segment
                'G': 12,  # Cell Value
                'H': 18,  # Resolution Status
                'I': 15,  # Commission %
                'J': 18,  # Matched CC Rule ID
                'K': 20,  # CC Rule State
                'L': 40,  # CC Rule Tonnage
                'M': 15,  # CC Rule Age
                'N': 18,  # CC Rule Transaction
                'O': 25,  # CC Rule Manufacturer
                'P': 18,  # CC Rule Policy Type
                'Q': 30,  # CC Rule RTO Location
                'R': 15,  # CC Rule COA%
                'S': 12,  # Match Score
                'T': 50,  # Why This Rule
                'U': 50,  # Issues/Gaps
                'V': 18,  # Total Matching Rules
                'W': 40,  # Top 3 Rule IDs
            }

            for col, width in column_widths.items():
                worksheet.column_dimensions[col].width = width

            # Color code by status
            from openpyxl.styles import PatternFill

            green_fill = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
            yellow_fill = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
            red_fill = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

            # Apply colors based on status
            for idx, row in df.iterrows():
                row_num = idx + 2  # Excel row (1-indexed + header)
                status = row['Resolution Status']
                status_cell = worksheet[f'H{row_num}']

                if status == 'resolved':
                    status_cell.fill = green_fill
                elif status == 'needs_review':
                    status_cell.fill = yellow_fill
                elif status == 'not_found':
                    status_cell.fill = red_fill

        print(f"Successfully wrote {len(self.results)} rows to {output_file}")

    def print_summary(self) -> None:
        """Print summary statistics"""
        print(f"\n{'='*80}")
        print("SUMMARY STATISTICS")
        print(f"{'='*80}")

        if not self.results:
            print("No results to summarize!")
            return

        df = pd.DataFrame(self.results)

        # Overall stats
        total = len(df)
        print(f"\nTotal CC cells analyzed: {total}")

        # By sheet
        print("\nBy Sheet:")
        for sheet in df['Sheet'].unique():
            sheet_df = df[df['Sheet'] == sheet]
            print(f"  {sheet}: {len(sheet_df)} cells")

            resolved = len(sheet_df[sheet_df['Resolution Status'] == 'resolved'])
            needs_review = len(sheet_df[sheet_df['Resolution Status'] == 'needs_review'])
            not_found = len(sheet_df[sheet_df['Resolution Status'] == 'not_found'])

            print(f"    - Resolved: {resolved} ({resolved/len(sheet_df)*100:.1f}%)")
            print(f"    - Needs Review: {needs_review} ({needs_review/len(sheet_df)*100:.1f}%)")
            print(f"    - Not Found: {not_found} ({not_found/len(sheet_df)*100:.1f}%)")

        # Overall resolution status
        print("\nOverall Resolution Status:")
        status_counts = df['Resolution Status'].value_counts()
        for status, count in status_counts.items():
            print(f"  {status}: {count} ({count/total*100:.1f}%)")

        # Not found details
        not_found_df = df[df['Resolution Status'] == 'not_found']
        if len(not_found_df) > 0:
            print(f"\n{'='*80}")
            print(f"NOT FOUND CELLS ({len(not_found_df)}):")
            print(f"{'='*80}")

            for _, row in not_found_df.iterrows():
                print(f"  [{row['Sheet']}] Row {row['Excel Row']}: {row['Location']} / {row['Segment']}")

        # Commission distribution for resolved cells
        resolved_df = df[df['Resolution Status'] == 'resolved']
        if len(resolved_df) > 0:
            print(f"\n{'='*80}")
            print("COMMISSION DISTRIBUTION (Resolved cells):")
            print(f"{'='*80}")

            comm_counts = resolved_df['Commission %'].value_counts().sort_index()
            for comm, count in comm_counts.items():
                print(f"  {comm}%: {count} cells")

        # Top RTO clusters with CC cells
        print(f"\n{'='*80}")
        print("TOP 10 RTO CLUSTERS WITH CC CELLS:")
        print(f"{'='*80}")

        rto_counts = df['RTO Cluster'].value_counts().head(10)
        for rto, count in rto_counts.items():
            print(f"  {rto}: {count} cells")


def main():
    """Main execution"""
    print("="*80)
    print("CV Grid April - Comprehensive CC Cell Analysis")
    print("="*80)

    # Set up paths
    base_dir = Path(__file__).parent
    input_file = base_dir / "input" / "CV Grid_April 26_Old Format.xlsx"
    output_file = base_dir / "output" / "CC_Cells_Analysis.xlsx"

    print(f"\nInput file: {input_file}")
    print(f"Output file: {output_file}")

    if not input_file.exists():
        print(f"\nERROR: Input file not found: {input_file}")
        return

    # Initialize analyzer
    analyzer = CCCellAnalyzer(str(input_file))

    # Analyze both sheets
    sheets_to_analyze = ['CV_Comp', 'CV_AOTP']

    for sheet in sheets_to_analyze:
        analyzer.analyze_sheet(sheet)

    # Write output
    analyzer.write_output(str(output_file))

    # Print summary
    analyzer.print_summary()

    print(f"\n{'='*80}")
    print("Analysis complete!")
    print(f"{'='*80}")
    print(f"\nOutput written to: {output_file}")


if __name__ == "__main__":
    main()
