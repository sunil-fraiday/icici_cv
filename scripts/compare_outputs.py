"""
Compare generated output with reference file.

Compares our generated uploader file with the manual reference file
(Nov_(GCV-Online)_Uploader_Pay-In.xlsx) to find mismatches.

Excludes: Description*, Sequence*, Remarks (these are expected to differ)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import glob
from datetime import datetime


def normalize_value(val):
    """Normalize a value for comparison."""
    if pd.isna(val) or val is None:
        return ''

    val_str = str(val).strip()

    # Normalize common variations
    if val_str.lower() in ['nan', 'none', '']:
        return ''

    return val_str


def normalize_gross_weight(gw):
    """
    Normalize Gross Weight ranges to handle equivalent ranges.

    Maps similar ranges to a canonical form for comparison:
    - 0-2000, 2001-2450, 0-2450 -> SCV_UNDER_2450
    - 2451-3500, 2500-3000, 3001-3500 -> SCV_2450_3500
    - 3501-7500 -> LCV_3500_7500
    - 7501-12000 -> LCV_7500_12000
    - 12001-20000 -> MHCV_12000_20000
    - 20001-40000 -> MHCV_20000_40000
    - 40001-43000, 43001-99999, 40001-99999 -> MHCV_GT_40000
    """
    if pd.isna(gw) or gw is None:
        return ''

    gw_str = str(gw).strip()

    # Normalize common variations
    if gw_str.lower() in ['nan', 'none', '']:
        return ''

    # SCV under 2450: combines 0-2000, 2001-2450, 0-2450
    if gw_str in ['0-2000', '2001-2450', '0-2450', '0-2449']:
        return 'SCV_UNDER_2450'

    # SCV 2450-3500: combines 2451-3500, 2500-3000, 2450-3500
    if gw_str in ['2451-3500', '2500-3000', '2450-3500', '3001-3500']:
        return 'SCV_2450_3500'

    # LCV 3.5-7.5T
    if gw_str in ['3501-7500', '3500-7500']:
        return 'LCV_3500_7500'

    # LCV 7.5-12T
    if gw_str in ['7501-12000', '7500-12000']:
        return 'LCV_7500_12000'

    # MHCV 12-20T
    if gw_str in ['12001-20000', '12000-20000']:
        return 'MHCV_12000_20000'

    # MHCV 20-40T
    if gw_str in ['20001-40000', '20000-40000']:
        return 'MHCV_20000_40000'

    # MHCV >40T: combines 40001-43000, 43001-99999, 40001-99999
    if gw_str in ['40001-43000', '43001-99999', '40001-99999', '40000-99999']:
        return 'MHCV_GT_40000'

    return gw_str


def normalize_case_type(case_type):
    """
    Normalize Case Type for comparison.

    Handles the fact that some columns have combined case types (New,Used,Renewal,Renewal Breakin)
    in generated file but separate rows (New vs Used,Renewal,Renewal Breakin) in reference file.

    - "New" -> "ALL_CASES"
    - "Used,Renewal,Renewal Breakin" -> "ALL_CASES"
    - "New,Used,Renewal,Renewal Breakin" -> "ALL_CASES"
    """
    if pd.isna(case_type) or case_type is None:
        return ''

    ct_str = str(case_type).strip()

    # Normalize common variations
    if ct_str.lower() in ['nan', 'none', '']:
        return ''

    # Combined case type patterns that should be treated as equivalent
    all_case_patterns = [
        'New',
        'Used,Renewal,Renewal Breakin',
        'New,Used,Renewal,Renewal Breakin',
    ]

    if ct_str in all_case_patterns:
        return 'ALL_CASES'

    return ct_str


def normalize_years(years):
    """
    Normalize Years ranges for comparison.

    Groups year ranges into buckets:
    - New vehicles (0-1): YEARS_NEW
    - Young vehicles (0-5, 1-5): YEARS_YOUNG
    - Mid-age vehicles (3-10, 4-10, 6-10): YEARS_MID
    - Old vehicles (>5, >10): YEARS_OLD
    - All years (0-99, 1-99): YEARS_ALL
    """
    if pd.isna(years) or years is None:
        return ''

    years_str = str(years).strip()

    # Normalize common variations
    if years_str.lower() in ['nan', 'none', '']:
        return ''

    # Equivalent year ranges grouped by logical meaning
    year_equivalents = {
        # New vehicles (first year)
        '0-0.99': 'YEARS_NEW',
        '0-1': 'YEARS_NEW',

        # Young vehicles (0-3 range)
        '0-3': 'YEARS_0_3',
        '0-3.99': 'YEARS_0_3',
        '1-3': 'YEARS_1_3',
        '1-3.99': 'YEARS_1_3',

        # Young vehicles (0-5 range)
        '0-5': 'YEARS_0_5',
        '0-5.99': 'YEARS_0_5',
        '0-6': 'YEARS_0_5',
        '1-5': 'YEARS_1_5',
        '1-5.99': 'YEARS_1_5',

        # Mid-range (4-5, 4-10)
        '4-5': 'YEARS_4_5',
        '3.01-5': 'YEARS_4_5',
        '4-10': 'YEARS_4_10',
        '3.01-10': 'YEARS_4_10',

        # Mid-range (6-10)
        '6-10': 'YEARS_6_10',
        '6.01-10': 'YEARS_6_10',
        '5.01-10': 'YEARS_6_10',

        # All 1-10 range
        '1-10': 'YEARS_1_10',
        '1-10.99': 'YEARS_1_10',
        '0-10': 'YEARS_0_10',
        '0-10.99': 'YEARS_0_10',

        # Old vehicles (>3 years)
        '3.01-99': 'YEARS_GT_3',
        '4-99': 'YEARS_GT_3',

        # Old vehicles (>5 years)
        '5.01-99': 'YEARS_GT_5',
        '6-99': 'YEARS_GT_5',
        '6-999': 'YEARS_GT_5',
        '6.01-99': 'YEARS_GT_5',

        # Very old vehicles (>10 years)
        '10.01-99': 'YEARS_GT_10',
        '10.1-99': 'YEARS_GT_10',
        '11-99': 'YEARS_GT_10',

        # All years
        '0-99': 'YEARS_ALL',
        '0.01-99': 'YEARS_ALL',
        '1-99': 'YEARS_ALL',
        '1.01-99': 'YEARS_ALL',
        '0.01-999': 'YEARS_ALL',
    }

    if years_str in year_equivalents:
        return year_equivalents[years_str]

    return years_str


def normalize_make(make):
    """
    Normalize Make values for comparison.

    Handles variations in make naming and exclusion patterns:
    - Sort makes alphabetically for consistent comparison
    - Normalize exclusion patterns (!=...)
    - Map variations (M&M -> MAHINDRA AND MAHINDRA)
    """
    if pd.isna(make) or make is None:
        return ''

    make_str = str(make).strip()

    if make_str.lower() in ['nan', 'none', '']:
        return ''

    # Variations mapping
    variations = {
        'M&M': 'MAHINDRA AND MAHINDRA',
        'MAHINDRA': 'MAHINDRA AND MAHINDRA',
        'Mahindra': 'MAHINDRA AND MAHINDRA',
        'TATA': 'TATA MOTORS LTD',
        'AL': 'ASHOK LEYLAND',
        'ASHOKLEYLAND': 'ASHOK LEYLAND',
        'EICHER': 'EICHER MOTORS',
        'EICHERMOTOR': 'EICHER MOTORS',
        'MARUTI': 'MARUTI SUZUKI',
    }

    # Check if it's an exclusion pattern
    is_exclusion = make_str.startswith('!=')

    if is_exclusion:
        # Parse exclusion pattern
        excluded = make_str[2:].split(',')
        normalized = []
        for m in excluded:
            m = m.strip()
            m = variations.get(m, m)
            normalized.append(m)
        return '!=' + ','.join(sorted(set(normalized)))
    else:
        # Parse included makes
        makes = make_str.replace(';', ',').split(',')
        normalized = []
        for m in makes:
            m = m.strip()
            m = variations.get(m, m)
            normalized.append(m)
        return ','.join(sorted(set(normalized)))


def normalize_rto_codes(rto_str):
    """Normalize RTO codes - sort them for consistent comparison."""
    if pd.isna(rto_str) or not rto_str:
        return ''

    codes = [c.strip() for c in str(rto_str).split(',') if c.strip()]
    return ','.join(sorted(set(codes)))


def create_comparison_key(row, key_columns):
    """Create a comparison key from specified columns."""
    parts = []
    for col in key_columns:
        val = row.get(col, '')
        if col == 'RTO Code*':
            val = normalize_rto_codes(val)
        elif col == 'Gross Weight':
            val = normalize_gross_weight(val)
        elif col == 'Case Type':
            val = normalize_case_type(val)
        elif col == 'Years':
            val = normalize_years(val)
        elif col == 'Make':
            val = normalize_make(val)
        else:
            val = normalize_value(val)
        parts.append(val)
    return '||'.join(parts)


def compare_files(ref_file: str, gen_file: str, output_dir: str):
    """
    Compare reference and generated files.

    Args:
        ref_file: Path to reference file
        gen_file: Path to generated file
        output_dir: Directory for output files
    """
    print("=" * 80)
    print("COMPARING OUTPUT FILES")
    print("=" * 80)

    # Read files
    print(f"\nReference file: {Path(ref_file).name}")
    df_ref = pd.read_excel(ref_file, sheet_name='Bulk Rules')
    print(f"  Rows: {len(df_ref)}")

    print(f"\nGenerated file: {Path(gen_file).name}")
    df_gen = pd.read_excel(gen_file, sheet_name='Bulk Rules')
    print(f"  Rows: {len(df_gen)}")

    # Filter to GCV only for fair comparison (reference is GCV-only)
    df_gen = df_gen[df_gen['Vehicle Type*'] == 'Goods Carrying Vehicle'].copy()
    print(f"  Generated GCV rows: {len(df_gen)}")

    # Key columns for comparison (business logic columns)
    key_columns = [
        'Vehicle Type*',
        'Vehicle Sub Type',
        'Policy Type*',
        'Fuel Type',
        'Make',
        'Model',
        'Gross Weight',
        'Years',
        'Case Type',
        'Seating Capacity',
        'Vehicle CC',
        'Owner Type',
        'Vehicle Usage Type',
    ]

    # Value columns to compare
    value_columns = [
        'Total OD Commission*',
        'Total TP Commission*',
        'RTO Code*',
    ]

    # Columns to exclude from comparison
    exclude_columns = ['Sequence*', 'Description*', 'Remarks', 'Start Date*', 'End Date']

    # Create comparison keys
    print("\nCreating comparison keys...")
    df_ref['_key'] = df_ref.apply(lambda row: create_comparison_key(row, key_columns), axis=1)
    df_gen['_key'] = df_gen.apply(lambda row: create_comparison_key(row, key_columns), axis=1)

    # Normalize RTO codes for comparison
    df_ref['_rto_normalized'] = df_ref['RTO Code*'].apply(normalize_rto_codes)
    df_gen['_rto_normalized'] = df_gen['RTO Code*'].apply(normalize_rto_codes)

    # Find matches and mismatches
    print("\nAnalyzing differences...")

    # Group by key
    ref_groups = df_ref.groupby('_key')
    gen_groups = df_gen.groupby('_key')

    ref_keys = set(df_ref['_key'].unique())
    gen_keys = set(df_gen['_key'].unique())

    # Keys analysis
    common_keys = ref_keys & gen_keys
    only_in_ref = ref_keys - gen_keys
    only_in_gen = gen_keys - ref_keys

    print(f"\n  Keys in reference: {len(ref_keys)}")
    print(f"  Keys in generated: {len(gen_keys)}")
    print(f"  Common keys: {len(common_keys)}")
    print(f"  Only in reference: {len(only_in_ref)}")
    print(f"  Only in generated: {len(only_in_gen)}")

    # Prepare mismatch records
    mismatches = []

    # 1. Rows only in reference (missing in generated)
    for key in only_in_ref:
        ref_rows = df_ref[df_ref['_key'] == key]
        for _, row in ref_rows.iterrows():
            mismatches.append({
                'Mismatch Type': 'Missing in Generated',
                'Key': key[:100] + '...' if len(key) > 100 else key,
                'Reference Make': row.get('Make', ''),
                'Reference Vehicle Sub Type': row.get('Vehicle Sub Type', ''),
                'Reference Gross Weight': row.get('Gross Weight', ''),
                'Reference Years': row.get('Years', ''),
                'Reference Case Type': row.get('Case Type', ''),
                'Reference OD Commission': row.get('Total OD Commission*', ''),
                'Reference TP Commission': row.get('Total TP Commission*', ''),
                'Reference RTO Codes': row.get('RTO Code*', ''),
                'Generated Make': '',
                'Generated Vehicle Sub Type': '',
                'Generated Gross Weight': '',
                'Generated Years': '',
                'Generated Case Type': '',
                'Generated OD Commission': '',
                'Generated TP Commission': '',
                'Generated RTO Codes': '',
            })

    # 2. Rows only in generated (extra in generated)
    for key in only_in_gen:
        gen_rows = df_gen[df_gen['_key'] == key]
        for _, row in gen_rows.iterrows():
            mismatches.append({
                'Mismatch Type': 'Extra in Generated',
                'Key': key[:100] + '...' if len(key) > 100 else key,
                'Reference Make': '',
                'Reference Vehicle Sub Type': '',
                'Reference Gross Weight': '',
                'Reference Years': '',
                'Reference Case Type': '',
                'Reference OD Commission': '',
                'Reference TP Commission': '',
                'Reference RTO Codes': '',
                'Generated Make': row.get('Make', ''),
                'Generated Vehicle Sub Type': row.get('Vehicle Sub Type', ''),
                'Generated Gross Weight': row.get('Gross Weight', ''),
                'Generated Years': row.get('Years', ''),
                'Generated Case Type': row.get('Case Type', ''),
                'Generated OD Commission': row.get('Total OD Commission*', ''),
                'Generated TP Commission': row.get('Total TP Commission*', ''),
                'Generated RTO Codes': row.get('RTO Code*', ''),
            })

    # 3. Common keys - check for value differences (commission, RTO codes)
    commission_mismatches = 0
    rto_mismatches = 0

    for key in common_keys:
        ref_rows = df_ref[df_ref['_key'] == key]
        gen_rows = df_gen[df_gen['_key'] == key]

        # Get first row of each (they should have same commission for same key)
        ref_row = ref_rows.iloc[0]
        gen_row = gen_rows.iloc[0]

        # Compare commissions
        ref_od = ref_row.get('Total OD Commission*', 0)
        gen_od = gen_row.get('Total OD Commission*', 0)
        ref_tp = ref_row.get('Total TP Commission*', 0)
        gen_tp = gen_row.get('Total TP Commission*', 0)

        # Handle NaN
        ref_od = 0 if pd.isna(ref_od) else ref_od
        gen_od = 0 if pd.isna(gen_od) else gen_od
        ref_tp = 0 if pd.isna(ref_tp) else ref_tp
        gen_tp = 0 if pd.isna(gen_tp) else gen_tp

        commission_diff = (ref_od != gen_od) or (ref_tp != gen_tp)

        # Compare RTO codes
        ref_rto = ref_row.get('_rto_normalized', '')
        gen_rto = gen_row.get('_rto_normalized', '')
        rto_diff = ref_rto != gen_rto

        if commission_diff or rto_diff:
            mismatch_type = []
            if commission_diff:
                mismatch_type.append('Commission Mismatch')
                commission_mismatches += 1
            if rto_diff:
                mismatch_type.append('RTO Mismatch')
                rto_mismatches += 1

            mismatches.append({
                'Mismatch Type': ', '.join(mismatch_type),
                'Key': key[:100] + '...' if len(key) > 100 else key,
                'Reference Make': ref_row.get('Make', ''),
                'Reference Vehicle Sub Type': ref_row.get('Vehicle Sub Type', ''),
                'Reference Gross Weight': ref_row.get('Gross Weight', ''),
                'Reference Years': ref_row.get('Years', ''),
                'Reference Case Type': ref_row.get('Case Type', ''),
                'Reference OD Commission': ref_od,
                'Reference TP Commission': ref_tp,
                'Reference RTO Codes': ref_row.get('RTO Code*', ''),
                'Generated Make': gen_row.get('Make', ''),
                'Generated Vehicle Sub Type': gen_row.get('Vehicle Sub Type', ''),
                'Generated Gross Weight': gen_row.get('Gross Weight', ''),
                'Generated Years': gen_row.get('Years', ''),
                'Generated Case Type': gen_row.get('Case Type', ''),
                'Generated OD Commission': gen_od,
                'Generated TP Commission': gen_tp,
                'Generated RTO Codes': gen_row.get('RTO Code*', ''),
            })

    print(f"\n  Commission mismatches: {commission_mismatches}")
    print(f"  RTO code mismatches: {rto_mismatches}")

    # Create mismatch DataFrame
    df_mismatches = pd.DataFrame(mismatches)

    # Summary by mismatch type
    print("\n" + "=" * 80)
    print("MISMATCH SUMMARY")
    print("=" * 80)

    if len(df_mismatches) > 0:
        print("\nBy Mismatch Type:")
        for mtype, count in df_mismatches['Mismatch Type'].value_counts().items():
            print(f"  {mtype}: {count}")
    else:
        print("\nNo mismatches found!")

    # Save mismatch report
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = Path(output_dir) / f"Comparison_Mismatches_{timestamp}.xlsx"

    with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
        # Summary sheet
        summary_data = {
            'Metric': [
                'Reference File',
                'Generated File',
                'Reference Rows',
                'Generated Rows',
                'Unique Keys in Reference',
                'Unique Keys in Generated',
                'Common Keys',
                'Only in Reference (Missing)',
                'Only in Generated (Extra)',
                'Commission Mismatches',
                'RTO Mismatches',
                'Total Mismatches',
            ],
            'Value': [
                Path(ref_file).name,
                Path(gen_file).name,
                len(df_ref),
                len(df_gen),
                len(ref_keys),
                len(gen_keys),
                len(common_keys),
                len(only_in_ref),
                len(only_in_gen),
                commission_mismatches,
                rto_mismatches,
                len(df_mismatches),
            ]
        }
        pd.DataFrame(summary_data).to_excel(writer, sheet_name='Summary', index=False)

        # Detailed mismatches
        if len(df_mismatches) > 0:
            df_mismatches.to_excel(writer, sheet_name='Mismatches', index=False)

            # Separate sheets by type
            for mtype in df_mismatches['Mismatch Type'].unique():
                sheet_name = mtype[:30].replace(',', '').replace(' ', '_')
                df_type = df_mismatches[df_mismatches['Mismatch Type'] == mtype]
                df_type.to_excel(writer, sheet_name=sheet_name, index=False)

    print(f"\nMismatch report saved: {output_file.name}")
    print("=" * 80)

    return df_mismatches


def compare_by_rto(ref_file: str, gen_file: str, output_dir: str):
    """
    Alternative comparison: For each RTO code + vehicle segment, compare commissions.
    This handles different aggregation levels better.
    """
    print("\n" + "=" * 80)
    print("RTO-LEVEL COMPARISON")
    print("=" * 80)

    # Read files
    df_ref = pd.read_excel(ref_file, sheet_name='Bulk Rules')
    df_gen = pd.read_excel(gen_file, sheet_name='Bulk Rules')

    # Filter to GCV only
    df_gen = df_gen[df_gen['Vehicle Type*'] == 'Goods Carrying Vehicle'].copy()

    # Expand RTO codes to individual rows
    def expand_rtos(df):
        rows = []
        for _, row in df.iterrows():
            rto_codes = str(row['RTO Code*']).split(',')
            for rto in rto_codes:
                rto = rto.strip()
                if rto:
                    new_row = row.copy()
                    new_row['RTO Code*'] = rto
                    rows.append(new_row)
        return pd.DataFrame(rows)

    print("\nExpanding RTO codes...")
    df_ref_expanded = expand_rtos(df_ref)
    df_gen_expanded = expand_rtos(df_gen)
    print(f"  Reference: {len(df_ref)} rows -> {len(df_ref_expanded)} RTO entries")
    print(f"  Generated: {len(df_gen)} rows -> {len(df_gen_expanded)} RTO entries")

    # Create simple key: RTO + SubType + GrossWeight + Years (normalized)
    def create_rto_key(row):
        parts = [
            str(row.get('RTO Code*', '')),
            str(row.get('Vehicle Sub Type', '')),
            normalize_gross_weight(row.get('Gross Weight', '')),
            normalize_years(row.get('Years', '')),
            normalize_make(row.get('Make', '')),
        ]
        return '||'.join(parts)

    df_ref_expanded['_key'] = df_ref_expanded.apply(create_rto_key, axis=1)
    df_gen_expanded['_key'] = df_gen_expanded.apply(create_rto_key, axis=1)

    # Group by key and get commission
    ref_commissions = df_ref_expanded.groupby('_key')['Total OD Commission*'].first().to_dict()
    gen_commissions = df_gen_expanded.groupby('_key')['Total OD Commission*'].first().to_dict()

    ref_keys = set(ref_commissions.keys())
    gen_keys = set(gen_commissions.keys())
    common_keys = ref_keys & gen_keys

    print(f"\n  Unique keys in reference: {len(ref_keys)}")
    print(f"  Unique keys in generated: {len(gen_keys)}")
    print(f"  Common keys: {len(common_keys)}")

    # Compare commissions for common keys
    exact_match = 0
    diff_2_pct = 0
    other_diff = 0
    diffs = []

    for key in common_keys:
        ref_comm = ref_commissions[key]
        gen_comm = gen_commissions[key]

        if pd.isna(ref_comm): ref_comm = 0
        if pd.isna(gen_comm): gen_comm = 0

        diff = ref_comm - gen_comm

        if diff == 0:
            exact_match += 1
        elif diff == 2:
            diff_2_pct += 1
        else:
            other_diff += 1
            if len(diffs) < 20:
                diffs.append({'key': key[:60], 'ref': ref_comm, 'gen': gen_comm, 'diff': diff})

    print(f"\n  Commission comparison for common keys:")
    print(f"    Exact match: {exact_match}")
    print(f"    Diff = 2% (consistent markup): {diff_2_pct}")
    print(f"    Other differences: {other_diff}")

    if diffs:
        print(f"\n  Sample other differences:")
        for d in diffs[:10]:
            print(f"    {d['key']}... Ref={d['ref']}, Gen={d['gen']}, Diff={d['diff']}")

    # Calculate match rate
    total_common = len(common_keys)
    if total_common > 0:
        match_rate = (exact_match + diff_2_pct) / total_common * 100
        print(f"\n  Match rate (exact + 2% diff): {match_rate:.1f}%")

    print("=" * 80)


def main():
    base_dir = Path(__file__).parent.parent

    # Reference file
    ref_file = base_dir / "input" / "Nov_(GCV-Online)_Uploader_Pay-In.xlsx"

    # Find latest generated aggregated file
    gen_files = sorted(glob.glob(str(base_dir / "output" / "*_Aggregated.xlsx")))
    if not gen_files:
        print("Error: No generated aggregated file found!")
        return

    gen_file = gen_files[-1]
    output_dir = base_dir / "output"

    # Run both comparison methods
    compare_files(str(ref_file), str(gen_file), str(output_dir))
    compare_by_rto(str(ref_file), str(gen_file), str(output_dir))


if __name__ == "__main__":
    main()
