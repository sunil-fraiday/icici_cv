"""
CV Grid Processor

Processes CV Grid Excel file and generates uploader files.
Following the same pattern as private_car_processing.

Pipeline:
1. Parse CV Grid cells into structured rules
2. Map RTO clusters to RTO codes
3. Generate enriched intermediate file
4. Generate uploader file (main + needs_review)
5. Generate aggregated file
"""

import argparse
import re
import pandas as pd
import os
import sys
from datetime import date
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "config"))

from cell_value_parser import parse_cell_value, ParsedRule
from rto_mapper import RTOMapper
from select_district_mapper import SelectDistrictMapper
from council_call_mapper import CouncilCallMapper
from cfw_make_mapper import CFWMakeMapper
from cv_column_mapping import CV_COLUMN_MAPPING, MAKE_NORMALIZATION
from cv_notes_rules import (
    get_make_exclusion_string,
    GLOBAL_MAKE_EXCLUSIONS,
    apply_maruti_scv_rule,
    MARUTI_SCV_RULE,
    AOTP_GRID_RULE,
    AOTP_GRID_COLUMNS,
    get_aotp_makes,
    get_aotp_years,
    get_aotp_policy_type,
)
from valid_rto_codes import VALID_RTO_CODES


# Mapping from Council Call manufacturer names to make values for ParsedRule
# When a CC rule has a specific manufacturer (not "All"), we set the make on the generated row.
CC_MANUFACTURER_TO_MAKE = {
    "bajaj auto ltd": "BAJAJ",
    "bajaj": "BAJAJ",
    "tata motors": "TATA",
    "tata & al": "TATA,ASHOK LEYLAND",
    "ashok leyland": "ASHOK LEYLAND",
    "m & m": "MAHINDRA",
    "m&m": "MAHINDRA",
    "maruti": "MARUTI",
    "jcb india limited": "JCB",
    "jcb": "JCB",
}


def get_make_from_cc_rule(cc_rule) -> str:
    """
    Extract make from a Council Call rule's manufacturer field.

    If manufacturer is "All" or generic, returns None (no make restriction).
    If manufacturer is specific (e.g., "Bajaj Auto Ltd"), returns the
    canonical make name for the ParsedRule.

    For multi-line manufacturer fields (e.g., "Tata Motors\nAshok Leyland"),
    returns comma-separated makes.

    Args:
        cc_rule: CouncilCallRule instance

    Returns:
        Make string or None if manufacturer is "All"
    """
    if not cc_rule or not cc_rule.manufacturer:
        return None

    mfr = cc_rule.manufacturer.strip()
    mfr_upper = mfr.upper()

    # Skip generic/all manufacturer
    if mfr_upper in ('ALL', 'NAN', ''):
        return None

    # Handle "ALL OTHER THAN X" patterns - convert to exclusion
    if mfr_upper.startswith('ALL OTHER THAN'):
        excluded = mfr_upper.replace('ALL OTHER THAN', '').strip()
        # Look up the excluded make
        excluded_lower = excluded.lower().strip()
        if excluded_lower in CC_MANUFACTURER_TO_MAKE:
            return f"!={CC_MANUFACTURER_TO_MAKE[excluded_lower]}"
        return f"!={excluded}"

    # Handle multi-line manufacturer (e.g., "Tata Motors\nAshok Leyland")
    lines = [l.strip() for l in mfr.replace('\r\n', '\n').replace('\r', '\n').split('\n') if l.strip()]

    makes = []
    for line in lines:
        line_lower = line.lower().strip()
        if line_lower in CC_MANUFACTURER_TO_MAKE:
            makes.append(CC_MANUFACTURER_TO_MAKE[line_lower])
        else:
            # Try partial matching
            matched = False
            for key, val in CC_MANUFACTURER_TO_MAKE.items():
                if key in line_lower or line_lower in key:
                    makes.append(val)
                    matched = True
                    break
            if not matched:
                # Use the raw manufacturer name uppercased
                makes.append(line.upper())

    if makes:
        # Deduplicate while preserving order
        seen = set()
        unique_makes = []
        for m in makes:
            if m not in seen:
                seen.add(m)
                unique_makes.append(m)
        return ','.join(unique_makes)

    return None


# Hardcoded city/district name -> RTO codes mapping for sub-cluster splitting
# When a cell value like "Nadia:0%,Midnapur:0%,Others:40%" is encountered,
# these mappings resolve which RTO codes belong to each named city/district.
# Key format: (CLUSTER_NAME, city_name_lowercase) -> [RTO codes]
CITY_SUB_CLUSTER_RTO_MAP = {
    # WEST BENGAL sub-clusters
    ("WESTBENGAL", "nadia"):       ["WB51", "WB52"],
    ("WESTBENGAL", "midnapur"):    ["WB33", "WB34", "WB36"],  # East Midnapore + West Midnapore
    ("WESTBENGAL", "birbhum"):     ["WB53", "WB54"],
    ("WESTBENGAL", "jalpaiguri"):  ["WB71", "WB72"],
    ("WESTBENGAL", "purulia"):     ["WB55", "WB56", "WB81"],
    # ASSAM sub-clusters
    ("ASSAM", "darrang"):   ["AS13"],
    ("ASSAM", "hojai"):     ["AS31"],
    ("ASSAM", "sonitpur"):  ["AS12", "AS32"],
    ("ASSAM", "nalbari"):   ["AS14"],
    ("ASSAM", "cachar"):    ["AS11"],
    ("ASSAM", "majuli"):    [],  # Not in RTO master - will be marked needs_review
    # NCR sub-clusters (DL vs Non-DL)
    # Non-DL = Gurgaon(HR26), Faridabad(HR38), Rewari/Dharuhera(HR51), Manesar(HR55),
    #          Palwal(HR72), Sohna(HR87), Jhajjar(HR98), Ghaziabad(UP14), Noida(UP16)
    ("NCR", "non-dl"): ["HR26", "HR38", "HR51", "HR55", "HR72", "HR87", "HR98", "UP14", "UP16"],
}


def resolve_city_sub_cluster_rtos(
    raw_condition: str,
    cluster_name: str,
    cluster_rto_codes: list,
    all_parsed_rules: list,
) -> tuple:
    """
    Resolve RTO codes for a city-based sub-cluster condition.

    For conditions like "Nadia:0%", looks up the hardcoded mapping to get
    specific RTO codes. For "Others:X%", computes the remainder RTOs
    (all cluster RTOs minus named cities in the same cell).

    Args:
        raw_condition: The individual rule's raw condition (e.g., "Nadia:0%")
        cluster_name: Normalized cluster name (e.g., "WESTBENGAL")
        cluster_rto_codes: Full list of RTO codes for the cluster
        all_parsed_rules: All parsed rules from the same cell (to compute "Others")

    Returns:
        (rto_codes, status) where status is 'matched', 'others', or None (not a city sub-cluster)
    """
    if not raw_condition or ':' not in raw_condition:
        return None, None

    # Extract the city name (part before the colon, ignoring the percentage)
    city_part = raw_condition.split(':')[0].strip().lower()

    # Normalize cluster name
    norm_cluster = cluster_name.upper().replace(" ", "")

    # Handle "Others" - compute remainder RTOs
    if city_part == 'others':
        # Collect all RTO codes claimed by named cities in the same cell
        claimed_codes = set()
        for r in all_parsed_rules:
            if not r.raw_condition or ':' not in r.raw_condition:
                continue
            other_city = r.raw_condition.split(':')[0].strip().lower()
            if other_city == 'others':
                continue
            key = (norm_cluster, other_city)
            if key in CITY_SUB_CLUSTER_RTO_MAP:
                claimed_codes.update(CITY_SUB_CLUSTER_RTO_MAP[key])

        if not claimed_codes:
            # No named cities found in map - not a city sub-cluster pattern
            return None, None

        # Others = all cluster RTOs minus claimed ones
        others_codes = [c for c in cluster_rto_codes if c not in claimed_codes]
        return others_codes, 'others'

    # Check if this city name is in the hardcoded map
    key = (norm_cluster, city_part)
    if key in CITY_SUB_CLUSTER_RTO_MAP:
        city_codes = CITY_SUB_CLUSTER_RTO_MAP[key]
        if not city_codes:
            # Empty list means city not found in RTO master
            return [], 'not_found'
        # Filter to only codes that exist in the cluster's RTO list
        matched_codes = [c for c in city_codes if c in cluster_rto_codes]
        return matched_codes, 'matched'

    return None, None


# RTO Cluster name normalization to match manual file naming
RTO_CLUSTER_NORMALIZATION = {
    # Spelling variations
    "CHHATTISGARH": "CHATTISGARH",
    "VISHAKAPATTNAM": "VISAKHAPATNAM",
    # Space/format variations
    "AHMEDABAD & GANDHINAGAR": "AHMEDABAD&GANDHINAGAR",
}


def normalize_rto_cluster(cluster_name: str) -> str:
    """
    Normalize RTO cluster name to match manual file naming convention.

    Args:
        cluster_name: Original cluster name from CV Grid

    Returns:
        Normalized cluster name
    """
    if not cluster_name:
        return cluster_name

    # Check direct mapping
    if cluster_name in RTO_CLUSTER_NORMALIZATION:
        return RTO_CLUSTER_NORMALIZATION[cluster_name]

    return cluster_name


def adjust_seating_capacity(seating_capacity: str, column_config: dict) -> str:
    """
    Adjust seating capacity based on segment rules.

    For Staff Bus >18 segments, seating capacity must start at 19, not 18.
    If a range starts at 18 (e.g., "18-36"), adjust to start at 19 (e.g., "19-36").

    Args:
        seating_capacity: The seating capacity string (e.g., "18-36", "19-999")
        column_config: Column configuration to check segment type

    Returns:
        Adjusted seating capacity
    """
    if not seating_capacity:
        return seating_capacity

    # Check if this is a Staff Bus >18 segment (needs minimum seating of 19)
    vehicle_sub_usage = column_config.get('vehicle_sub_usage_type', '')
    if vehicle_sub_usage and 'Contract Bus Staff' in vehicle_sub_usage:
        # Staff Bus is >18, so seating must start at 19
        if seating_capacity.startswith('18-'):
            # Adjust 18-X to 19-X
            return '19-' + seating_capacity[3:]

    return seating_capacity


def build_description(row: Dict[str, Any]) -> str:
    """
    Build description by concatenating key fields with ' - ' separator.
    Similar to private car processing.
    """
    description_fields = [
        'Policy Type*', 'Insurer*', 'Vehicle Type*', 'Vehicle Sub Type',
        'Make', 'Fuel Type', 'Gross Weight', 'Years', 'Case Type',
        'Seating Capacity', 'Vehicle CC', 'Owner Type', 'ZD/NZD', 'City Taxi Meter'
    ]

    parts = []
    for field in description_fields:
        if field in row:
            value = row[field]
            if value is not None and str(value).strip() != '' and str(value).strip().lower() != 'nan':
                parts.append(str(value))

    return ' - '.join(parts)


def _copy_dynamic_attrs(source: ParsedRule, target: ParsedRule) -> None:
    """
    Copy dynamically set _-prefixed attributes from source ParsedRule to target.

    These attributes are set outside the dataclass constructor (e.g. _fuel_type,
    _vehicle_sub_type, _vehicle_cc, _gross_weight) and must be manually propagated
    when creating a derived TP rule from an existing Comprehensive rule.
    Without this, the TP row falls back to the column_config defaults instead of
    inheriting the mapping-level overrides.
    """
    for attr in (
        '_fuel_type', '_vehicle_sub_type', '_vehicle_cc', '_gross_weight',
        '_specific_rto_codes', '_city_inclusion', '_select_district',
    ):
        val = getattr(source, attr, None)
        if val is not None:
            setattr(target, attr, val)


def create_uploader_row(
    rto_cluster: str,
    column_name: str,
    column_config: Dict[str, Any],
    parsed_rule: ParsedRule,
    rto_codes: List[str],
    rto_status: str,
    start_date: date,
    end_date: date,
    gross_weight_override: str = None,
    original_cell_value: str = None,
    cfw_mapper: CFWMakeMapper = None
) -> Dict[str, Any]:
    """
    Create a single row for the uploader file.

    Args:
        rto_cluster: Original RTO cluster name
        column_name: CV Grid column name
        column_config: Column mapping configuration
        parsed_rule: Parsed rule from cell value
        rto_codes: List of RTO codes for the cluster
        rto_status: RTO matching status
        start_date: Start date
        end_date: End date
        gross_weight_override: Override gross_weight from config (used when config has list)

    Returns:
        Dictionary with uploader file columns
    """
    # Determine if needs review
    needs_review = False
    review_reasons = []

    if parsed_rule.needs_review:
        needs_review = True
        review_reasons.append(parsed_rule.review_reason or "Unparseable")

    if rto_status == "not_found":
        needs_review = True
        review_reasons.append("RTO cluster not found")

    # Get case type - prefer parsed rule, fallback to column config
    case_type = parsed_rule.case_type or column_config.get('case_type')

    # Get years from parsed rule
    years = parsed_rule.years

    # Adjust case_type based on years range
    # If years indicates >0 (e.g., "3.01-99", "5.01-99"), vehicle cannot be "New"
    # Only vehicles with 0 years (brand new) can have case_type = "New"
    if years and case_type:
        # Parse the start of the years range
        years_start = None
        if '-' in str(years):
            try:
                years_start = float(str(years).split('-')[0])
            except ValueError:
                pass
        elif str(years).replace('.', '').replace('-', '').isdigit():
            try:
                years_start = float(years)
            except ValueError:
                pass

        # If years starts > 0, remove "New" from case_type
        if years_start is not None and years_start > 0:
            # Remove "New" from case_type if present
            case_parts = [p.strip() for p in case_type.split(',')]
            case_parts = [p for p in case_parts if p.lower() != 'new']
            if case_parts:
                case_type = ','.join(case_parts)
            else:
                # If only "New" was there, default to Used/Renewal for >0 years
                case_type = "Used,Renewal,Renewal Breakin"

    # Get make from parsed rule
    # Apply CV Notes Rule #3: BHARAT BENZ is declined across the system
    # If no specific make is set, use the global make exclusion (!=BHARAT BENZ)
    # If a specific make is set, keep it (it's already not Bharat Benz)
    make = parsed_rule.make
    if make is None:
        # No specific make - apply global exclusion using != notation
        make = get_make_exclusion_string()  # Returns "!=BHARAT BENZ"

    # Convert make to CFW makes using the mapper
    if cfw_mapper and make:
        cfw_make, make_status = cfw_mapper.get_cfw_makes(make)
        if cfw_make:
            make = cfw_make

    # Get model from parsed rule; fall back to column config default
    # This allows segments like PCVTAXI_ELECTRIC to set a global model exclusion
    # (e.g., "!=Maruti->Eeco,Omni") that applies to every row in that segment
    # without overriding model values set explicitly by the cell parser or mapping.
    model = parsed_rule.model or column_config.get('model')

    # Apply CV Notes Rule #14: Maruti in SCV = Super Carry only
    # If this is an SCV column and make is Maruti, set model to "MARUTI SUZUKI->SUPER CARRY"
    make, model = apply_maruti_scv_rule(make, model, column_name)

    # Get policy type - prefer parsed rule, default to Comprehensive
    policy_type = parsed_rule.policy_type or "Comprehensive"

    # Get owner type from parsed rule
    owner_type = parsed_rule.owner_type

    # Get ZD/NZD from parsed rule
    zd_nzd = parsed_rule.zd_nzd

    # Commission - for Comprehensive, populate both OD and TP
    commission_pct = round(parsed_rule.commission_pct, 2) if parsed_rule.commission_pct else 0

    # Set OD and TP commission based on policy type
    # Note: For Third Party, both OD and TP are set to same value (matching reference file behavior)
    if policy_type == "Comprehensive":
        od_commission = commission_pct
        tp_commission = commission_pct
    elif policy_type == "Third Party":
        # Third Party: OD = TP (per reference file pattern)
        od_commission = commission_pct
        tp_commission = commission_pct
    else:
        od_commission = commission_pct
        tp_commission = commission_pct

    # Build RTO codes string
    rto_codes_str = ','.join(rto_codes) if rto_codes else ''

    # Build remarks
    remarks_parts = []
    if needs_review:
        remarks_parts.append(f"Cluster: {rto_cluster}")
        remarks_parts.append(f"Column: {column_name}")
        remarks_parts.append(f"Reason: {', '.join(review_reasons)}")
    if parsed_rule.raw_condition and parsed_rule.raw_condition != str(parsed_rule.commission_pct) + '%':
        remarks_parts.append(f"Condition: {parsed_rule.raw_condition}")

    remarks_str = '; '.join(remarks_parts) if remarks_parts else None
    if remarks_str and len(remarks_str) > 200:
        remarks_str = remarks_str[:197] + '...'

    # Get fuel type - prefer mapping override (e.g., "Petrol,CNG"), fallback to column config
    fuel_type = getattr(parsed_rule, '_fuel_type', None) or column_config.get('fuel_type')

    # Get gross weight - priority: mapping override > function param override > column config
    mapping_gross_weight = getattr(parsed_rule, '_gross_weight', None)
    config_gross_weight = column_config.get('gross_weight')
    if mapping_gross_weight:
        gross_weight = mapping_gross_weight
    elif gross_weight_override:
        gross_weight = gross_weight_override
    elif isinstance(config_gross_weight, list):
        # If gross_weight is a list, use first value (should not happen here)
        gross_weight = config_gross_weight[0] if config_gross_weight else None
    else:
        gross_weight = config_gross_weight

    # Create uploader row
    uploader_row = {
        'Sequence*': None,  # Will be assigned later
        'Rule Type*': 'Bulk',
        'Description*': None,  # Will be set after building
        'Start Date*': start_date.strftime('%Y-%b-%d'),
        'End Date': end_date.strftime('%Y-%b-%d'),
        'Insurer*': 'ICICI Lombard',
        'Vehicle Type*': column_config.get('vehicle_type'),
        'Vehicle Sub Type': getattr(parsed_rule, '_vehicle_sub_type', None) or column_config.get('vehicle_sub_type'),
        'Policy Type*': policy_type,
        'Fuel Type': fuel_type,
        'Vehicle Usage Type': None,
        'Make': make,
        'Model': model,
        'Vehicle CC': getattr(parsed_rule, '_vehicle_cc', None) or column_config.get('vehicle_cc'),
        'KWH': None,
        'Seating Capacity': adjust_seating_capacity(parsed_rule.seating_capacity or column_config.get('seating_capacity'), column_config),
        'Gross Weight': gross_weight,
        'Gross Weight Category': None,
        'NCB': None,
        'Is NCB': None,
        'ZD/NZD': zd_nzd,
        'CPA': None,
        'CPA Premium': None,
        'Years': years,
        'Case Type': case_type,
        'Booking Mode': 'Online,Offline',
        'Fourth Year Renewal*': 'Yes,No',
        'Inspection Type': None,
        'Inspection Agency': None,
        'OD Tenure': None,
        'TP Tenure': None,
        'OD Discount': None,
        'Owner Type': owner_type,
        'Vehicle Sub Usage Type': column_config.get('vehicle_sub_usage_type'),
        'GIBPL Retention': None,
        'Booking Code': None,
        'Is Rollover': None,
        'IMT 34': None,
        'Vehicle Permit Usage Types': None,
        'Kaali Peeli': None,
        'OLA / UBER': None,
        'Harvestor': None,
        'LPG Gas tanker': None,
        'Flat Beds': None,
        'Request ID': None,
        'Carrying Capacity': None,
        'Customer Name': None,
        'GCD Code': None,
        'GCD Type': None,
        'City Taxi Meter': parsed_rule.city_taxi_meter,
        'Source': None,
        'Sub Source': None,
        'IDV': None,
        'Remarks': remarks_str,
        'RTO Code*': rto_codes_str,
        'Commissionable Type*': 'Percentage',
        'OD Commissionable Base*': 'OD With AddOn',
        'TP Commissionable Base*': 'TP',
        'Total OD Commission*': od_commission,
        'Total TP Commission*': tp_commission,
        'Add. Reward': None,
        'Is Payd': None,
        'Is Kisan Suvidha': None,
    }

    # Build description
    uploader_row['Description*'] = build_description(uploader_row)

    # Add status for needs_review tracking
    if needs_review:
        uploader_row['Status'] = 'needs_review'

    # Add enrichment columns for intermediate file
    uploader_row['_RTO_Cluster'] = normalize_rto_cluster(rto_cluster)
    uploader_row['_Column'] = column_name
    uploader_row['_Raw_Value'] = parsed_rule.raw_condition
    uploader_row['_Original_Cell_Value'] = original_cell_value
    uploader_row['_RTO_Status'] = rto_status

    # Tracking columns (populated later during processing)
    uploader_row['_CC_Used'] = None
    uploader_row['_CC_Rules'] = None
    uploader_row['_Select_District_Used'] = None
    uploader_row['_Select_Districts'] = None
    uploader_row['_Source_Sheet'] = None

    return uploader_row


def filter_valid_rto_codes(rows: List[Dict]) -> Tuple[List[Dict], Dict]:
    """
    Filter RTO codes in each row to keep only valid codes from the VALID_RTO_CODES list.

    For each row:
    - Split RTO Code* into individual codes
    - Keep only codes present in VALID_RTO_CODES
    - Track invalid codes in Remarks
    - Remove rows that end up with zero valid RTO codes (mark as needs_review)

    Returns:
        Tuple of (filtered_rows, exclusion_summary)
    """
    valid_count = len(VALID_RTO_CODES)
    print(f"\n[RTO Validation] Filtering RTO codes against valid {valid_count} list...")

    exclusion_summary = {
        'total_rows_processed': 0,
        'rows_with_exclusions': 0,
        'rows_all_invalid': 0,
        'total_codes_checked': 0,
        'total_codes_excluded': 0,
        'total_codes_kept': 0,
    }

    filtered_rows = []

    for row in rows:
        exclusion_summary['total_rows_processed'] += 1

        rto_codes_str = row.get('RTO Code*', '')
        if not rto_codes_str or pd.isna(rto_codes_str):
            filtered_rows.append(row)
            continue

        # Split into individual codes
        all_codes = [c.strip() for c in str(rto_codes_str).split(',') if c.strip()]
        exclusion_summary['total_codes_checked'] += len(all_codes)

        # Filter to valid codes only
        valid_codes = [c for c in all_codes if c in VALID_RTO_CODES]
        invalid_codes = [c for c in all_codes if c not in VALID_RTO_CODES]

        exclusion_summary['total_codes_kept'] += len(valid_codes)
        exclusion_summary['total_codes_excluded'] += len(invalid_codes)

        if invalid_codes:
            exclusion_summary['rows_with_exclusions'] += 1

            # Append invalid codes info to Remarks
            invalid_note = f"invalid_rto_codes: {','.join(invalid_codes)}"
            existing_remarks = row.get('Remarks', '') or ''
            if existing_remarks:
                new_remarks = f"{existing_remarks}; {invalid_note}"
            else:
                new_remarks = invalid_note
            # Truncate to 200 chars
            row['Remarks'] = new_remarks[:200] if len(new_remarks) > 200 else new_remarks

        if valid_codes:
            # Update RTO codes to only valid ones
            row['RTO Code*'] = ','.join(valid_codes)
            filtered_rows.append(row)
        else:
            # All codes were invalid - mark as needs_review
            exclusion_summary['rows_all_invalid'] += 1
            row['RTO Code*'] = ''
            row['Status'] = 'needs_review'
            if 'Remarks' in row and row['Remarks']:
                row['Remarks'] = f"All RTO codes invalid; {row['Remarks']}"
            else:
                row['Remarks'] = f"All RTO codes invalid: {','.join(invalid_codes)}"
            row['Remarks'] = row['Remarks'][:200]
            filtered_rows.append(row)

    print(f"  Total rows processed: {exclusion_summary['total_rows_processed']}")
    print(f"  Total RTO codes checked: {exclusion_summary['total_codes_checked']}")
    print(f"  Valid codes kept: {exclusion_summary['total_codes_kept']}")
    print(f"  Invalid codes excluded: {exclusion_summary['total_codes_excluded']}")
    print(f"  Rows with some exclusions: {exclusion_summary['rows_with_exclusions']}")
    print(f"  Rows with ALL codes invalid: {exclusion_summary['rows_all_invalid']}")

    return filtered_rows, exclusion_summary


def assign_numeric_sequences(rows: List[Dict]) -> List[Dict]:
    """
    Sort rows by description and assign numeric sequences.
    Same description = same sequence.
    Ready rows first, then needs_review.
    """
    if not rows:
        return rows

    print("\nAssigning numeric sequences...")

    df = pd.DataFrame(rows)

    # Separate ready and needs_review
    if 'Status' in df.columns:
        needs_review_mask = df['Status'].notna() & (df['Status'] == 'needs_review')
        df_ready = df[~needs_review_mask].copy()
        df_review = df[needs_review_mask].copy()
    else:
        df_ready = df.copy()
        df_review = pd.DataFrame()

    # Sort by description
    if len(df_ready) > 0:
        df_ready = df_ready.sort_values('Description*', na_position='last').reset_index(drop=True)

    # Assign sequences to ready rows
    sequence_map = {}
    current_sequence = 1

    for idx, row in df_ready.iterrows():
        desc = row['Description*']
        if desc not in sequence_map:
            sequence_map[desc] = current_sequence
            current_sequence += 1
        df_ready.at[idx, 'Sequence*'] = sequence_map[desc]

    ready_count = current_sequence - 1
    print(f"  Ready rows: {len(df_ready)} rows, {ready_count} unique sequences")

    # Assign sequences to needs_review rows
    if len(df_review) > 0:
        df_review = df_review.sort_values('Description*', na_position='last').reset_index(drop=True)
        for idx, row in df_review.iterrows():
            desc = row['Description*']
            if desc not in sequence_map:
                sequence_map[desc] = current_sequence
                current_sequence += 1
            df_review.at[idx, 'Sequence*'] = sequence_map[desc]

        review_count = current_sequence - 1 - ready_count
        print(f"  Needs review rows: {len(df_review)} rows, {review_count} unique sequences")

    # Combine
    all_rows = df_ready.to_dict('records') + df_review.to_dict('records')
    print(f"  Total: {len(all_rows)} rows, {current_sequence - 1} unique sequences")

    return all_rows


def aggregate_rows(rows: List[Dict]) -> List[Dict]:
    """
    Aggregate rows with same attributes but different RTOs.
    Combines RTO codes, keeps other attributes the same.
    """
    print("\nAggregating rows...")

    df = pd.DataFrame(rows)

    # Separate ready and needs_review
    if 'Status' in df.columns:
        needs_review_mask = df['Status'].notna() & (df['Status'] == 'needs_review')
        df_ready = df[~needs_review_mask].copy()
        df_review = df[needs_review_mask].copy()
    else:
        df_ready = df.copy()
        df_review = pd.DataFrame()

    # Columns to group by (exclude RTO, Sequence, Description, and enrichment columns)
    exclude_cols = ['Sequence*', 'RTO Code*', 'Description*', 'Remarks',
                    '_RTO_Cluster', '_Column', '_Raw_Value', '_Original_Cell_Value', '_RTO_Status', '_Source', 'Status']
    groupby_cols = [col for col in df_ready.columns if col not in exclude_cols]

    # Aggregate ready rows
    aggregated_rows = []

    if len(df_ready) > 0:
        for group_key, group_df in df_ready.groupby(groupby_cols, dropna=False):
            first_row = group_df.iloc[0].to_dict()

            # Concatenate RTO codes
            rto_codes = []
            for _, row in group_df.iterrows():
                rto_code = row['RTO Code*']
                if pd.notna(rto_code) and rto_code:
                    codes = [c.strip() for c in str(rto_code).split(',')]
                    rto_codes.extend(codes)

            # Remove duplicates and sort
            rto_codes = sorted(set(rto_codes))
            first_row['RTO Code*'] = ','.join(rto_codes)

            # Clear enrichment columns
            for col in ['_RTO_Cluster', '_Column', '_Raw_Value', '_Original_Cell_Value', '_RTO_Status', '_Source']:
                if col in first_row:
                    del first_row[col]

            aggregated_rows.append(first_row)

    print(f"  Ready: {len(df_ready)} rows -> {len(aggregated_rows)} aggregated rows")

    # Add needs_review rows as-is
    review_rows = df_review.to_dict('records')
    for row in review_rows:
        for col in ['_RTO_Cluster', '_Column', '_Raw_Value', '_Original_Cell_Value', '_RTO_Status', '_Source']:
            if col in row:
                del row[col]

    print(f"  Needs review: {len(review_rows)} rows (not aggregated)")

    all_rows = aggregated_rows + review_rows

    # Re-assign sequences
    current_seq = 1
    for row in all_rows:
        row['Sequence*'] = current_seq
        current_seq += 1

    print(f"  Total aggregated: {len(all_rows)} rows")

    return all_rows


def process_aotp_grid(
    input_file: str,
    rto_mapper: RTOMapper,
    council_call_mapper: CouncilCallMapper,
    start_date: date,
    end_date: date,
    cfw_mapper: CFWMakeMapper = None,
    segment_filter: Optional[List[str]] = None,
    select_district_mapper=None,
) -> Tuple[List[Dict], Dict]:
    """
    Process AOTP Grid sheet to generate Third Party rows.

    Rule #7 (Feb 26): For AOTP policies, refer to CV_AOTP sheet.
    - Applies to ALL makes (no TATA/AL restriction)
    - Applies to ALL years (no >5 year restriction)
    - Third Party rates for the 13 AOTP segments come from CV_AOTP
    - All other segments derive TP from CV_Comp as usual

    This generates ONE row per AOTP cell with no make/year restriction.

    Args:
        input_file: Path to CV Grid Excel file
        rto_mapper: RTO mapper instance
        council_call_mapper: Council Call mapper instance
        start_date: Start date
        end_date: End date
        segment_filter: Optional list of segment/column names to process.
                        If None, all columns are processed.

    Returns:
        Tuple of (list of rows, stats dict)
    """
    print("\n[AOTP] Processing AOTP Grid sheet...")

    # Read AOTP Grid
    df_aotp = pd.read_excel(input_file, sheet_name='CV_AOTP')
    # Normalize first column name to 'RTO Cluster' (Feb file uses 'Segment/ RTO cluster ')
    first_col = df_aotp.columns[0]
    if first_col != 'RTO Cluster':
        df_aotp = df_aotp.rename(columns={first_col: 'RTO Cluster'})
    print(f"  Loaded {len(df_aotp)} RTO clusters x {len(df_aotp.columns) - 1} segments")

    # Load CV_Comp sheet to detect when main grid cell is also CC (needed to avoid
    # duplicating TP rows that the main CC block already generates for GCV TP rules).
    try:
        df_comp = pd.read_excel(input_file, sheet_name='CV_Comp')
        comp_first = df_comp.columns[0]
        if comp_first != 'RTO Cluster':
            df_comp = df_comp.rename(columns={comp_first: 'RTO Cluster'})
        # Build {(cluster_upper, column): cell_value_upper} lookup
        comp_cc_lookup: dict = {}
        for _, comp_row in df_comp.iterrows():
            clus = str(comp_row['RTO Cluster']).strip().upper()
            for ccol in df_comp.columns:
                if ccol == 'RTO Cluster':
                    continue
                val = comp_row[ccol]
                if pd.notna(val):
                    comp_cc_lookup[(clus, ccol)] = str(val).strip().upper()
    except Exception:
        comp_cc_lookup = {}

    aotp_rows = []
    stats = {
        'total_cells': 0,
        'decline': 0,
        'cc': 0,
        'cc_resolved': 0,
        'cc_not_found': 0,
        'with_commission': 0,
        'skipped_empty': 0,
        'aotp_rows': 0,
    }

    # Fixed values for AOTP Grid rows (Feb 26: no make/year restriction)
    aotp_policy_type = get_aotp_policy_type()  # "Third Party"
    # aotp_makes and aotp_years are no longer restricted — all makes, all years

    # Get AOTP columns (all except RTO Cluster)
    aotp_columns = [col for col in df_aotp.columns if col != 'RTO Cluster']

    # Apply segment filter if specified
    if segment_filter:
        filtered_aotp = [col for col in aotp_columns if col in segment_filter]
        print(f"  Segment filter applied: {len(filtered_aotp)}/{len(aotp_columns)} AOTP columns selected")
        aotp_columns = filtered_aotp

    for idx, row in df_aotp.iterrows():
        rto_cluster = row['RTO Cluster']
        if pd.isna(rto_cluster):
            continue

        # Get RTO codes for this cluster
        cluster_rto_codes, rto_status = rto_mapper.get_rto_codes(str(rto_cluster))

        for column in aotp_columns:
            cell_value = row[column]
            stats['total_cells'] += 1

            # Skip empty cells
            if pd.isna(cell_value) or str(cell_value).strip() == '':
                stats['skipped_empty'] += 1
                continue

            cell_str = str(cell_value).strip().upper()

            # Get column config (moved before Decline handling)
            column_config = CV_COLUMN_MAPPING.get(column, {})
            if not column_config:
                print(f"  Warning: No mapping for AOTP column '{column}'")
                continue

            # Parse commission and case type from cell
            commission_pct = None
            case_type = None
            needs_review = False
            review_reason = None

            # RTO codes to use for the main row (may be split when CC has location exclusions)
            effective_rto_codes = cluster_rto_codes
            excluded_rto_codes = []   # RTOs that get 0% due to CC rto_location restriction
            cc_rule = None            # Set in CC block; needed for excluded-row generation

            # Handle Decline/No Biz cells - generate 0% rows instead of skipping
            if cell_str in ['DECLINE', 'NO BIZ', 'NOBIZ']:
                stats['decline'] += 1
                commission_pct = 0
                case_type = "Used,Renewal,Renewal Breakin"  # Old case types for AOTP
            # Handle CC (Council Call) cells — also matches "CC,Others:X%" mixed cells
            elif 'CC' in [p.strip() for p in cell_str.split(',')]:
                stats['cc'] += 1
                cell_str_original = str(cell_value).strip()

                # Parse "Others:X%" component if present (e.g. "CC,Others:15%")
                others_pct = None
                for _part in cell_str.split(','):
                    _part = _part.strip()
                    if _part.startswith('OTHERS:') and '%' in _part:
                        try:
                            others_pct = float(_part.split(':')[1].replace('%', '').strip())
                        except ValueError:
                            pass

                # FIX Bug 2: Use resolve_cc_all_rates to get every age-split / make-split rule
                cc_all_rates = council_call_mapper.resolve_cc_all_rates(
                    rto_cluster=str(rto_cluster),
                    cv_column=column,
                )

                cc_makes_set = set()      # tracks specific makes found in CC rules (for Others exclusion)
                cc_makes_case_types_aotp = {}  # make -> set of case_types covered by CC rules (AOTP)
                any_all_policy_resolved = False
                tp_handled_by_main_cc = False  # True when TP rules are skipped because main grid also has CC

                for cc_commission, cc_status, cc_rule in cc_all_rates:
                    if cc_status != 'resolved':
                        continue

                    # Determine policy type of this CC rule.
                    cc_pt_raw = str(cc_rule.policy_type).strip().upper() if cc_rule and cc_rule.policy_type else 'ALL'
                    is_all_policy = cc_pt_raw in ('ALL', 'NAN', '')
                    is_tp_specific = 'GCV TP' in cc_pt_raw or ('TP' in cc_pt_raw and 'COMP' not in cc_pt_raw)

                    if not is_all_policy:
                        if is_tp_specific:
                            # TP-specific CC rules are normally handled by the main CV_Comp CC block
                            # when the main grid cell is also CC.  But when the main grid cell is NOT
                            # CC (e.g. "COMP|GJ1|...:25%"), the TP rule has no other processing path
                            # and would be silently dropped → wrong 0% output.
                            # Check the main CV_Comp cell for this cluster/column:
                            main_val = comp_cc_lookup.get((str(rto_cluster).strip().upper(), column), '')
                            main_is_cc = 'CC' in [p.strip() for p in main_val.split(',')]
                            if main_is_cc:
                                # Main grid will handle this TP rule — skip here to avoid duplicates.
                                tp_handled_by_main_cc = True
                                continue
                            # Main grid is NOT CC → process this TP rule here (only path).
                        else:
                            # Comp-only or other non-TP rules: skip entirely in AOTP block.
                            continue

                    cc_make = get_make_from_cc_rule(cc_rule)
                    cc_years, cc_case_type = council_call_mapper.cc_rule_to_years_casetype(cc_rule)

                    # Track specific makes for the Others exclusion row
                    # Also track which case_types each make is covered for (gap-fill)
                    if cc_make and not cc_make.startswith('!='):
                        cc_ct = cc_case_type  # may be None = all case types
                        for _m in cc_make.split(','):
                            _m_clean = _m.strip()
                            cc_makes_set.add(_m_clean)
                            if _m_clean not in cc_makes_case_types_aotp:
                                cc_makes_case_types_aotp[_m_clean] = set()
                            if cc_ct:
                                for ct in cc_ct.split(','):
                                    cc_makes_case_types_aotp[_m_clean].add(ct.strip())
                            else:
                                cc_makes_case_types_aotp[_m_clean].update(['New', 'Used', 'Renewal', 'Renewal Breakin'])

                    # Apply RTO location restriction per rule
                    eff_rtos = cluster_rto_codes
                    excl_rtos: List[str] = []
                    if cc_rule.rto_location and select_district_mapper:
                        loc_mode, loc_cities = council_call_mapper.parse_rto_location(cc_rule.rto_location)
                        if loc_mode == 'exclude' and loc_cities:
                            excl_codes = select_district_mapper.get_rto_codes_for_districts(
                                loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                            )
                            if excl_codes:
                                excl_set = set(excl_codes)
                                eff_rtos  = [c for c in cluster_rto_codes if c not in excl_set]
                                excl_rtos = [c for c in cluster_rto_codes if c in excl_set]
                        elif loc_mode == 'include' and loc_cities:
                            incl_codes = select_district_mapper.get_rto_codes_for_districts(
                                loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                            )
                            if incl_codes:
                                incl_set = set(incl_codes)
                                eff_rtos  = [c for c in cluster_rto_codes if c in incl_set]
                                excl_rtos = [c for c in cluster_rto_codes if c not in incl_set]
                                if not eff_rtos:
                                    continue  # include-location resolves to a different cluster — skip
                            else:
                                continue  # location unresolvable — skip

                    any_all_policy_resolved = True
                    stats['cc_resolved'] += 1

                    pr = ParsedRule(
                        commission_pct=cc_commission,
                        policy_type=aotp_policy_type,
                        make=cc_make,
                        years=cc_years,
                        case_type=cc_case_type or "Used,Renewal,Renewal Breakin",
                        needs_review=False,
                        raw_condition=f"AOTP: CC (resolved: {cc_rule.council_call_id})"
                    )
                    row_aotp = create_uploader_row(
                        rto_cluster=str(rto_cluster),
                        column_name=column,
                        column_config=column_config,
                        parsed_rule=pr,
                        rto_codes=eff_rtos,
                        rto_status=rto_status,
                        start_date=start_date,
                        end_date=end_date,
                        original_cell_value=cell_str_original,
                        cfw_mapper=cfw_mapper
                    )
                    row_aotp['_Source'] = 'AOTP Grid'
                    aotp_rows.append(row_aotp)
                    stats['aotp_rows'] += 1

                    if excl_rtos:
                        pr_excl = ParsedRule(
                            commission_pct=0,
                            policy_type=aotp_policy_type,
                            make=cc_make,
                            years=cc_years,
                            case_type=cc_case_type or "Used,Renewal,Renewal Breakin",
                            needs_review=False,
                            raw_condition=f"AOTP CC location excluded: {cc_rule.rto_location}"
                        )
                        row_excl = create_uploader_row(
                            rto_cluster=str(rto_cluster),
                            column_name=column,
                            column_config=column_config,
                            parsed_rule=pr_excl,
                            rto_codes=excl_rtos,
                            rto_status=rto_status,
                            start_date=start_date,
                            end_date=end_date,
                            original_cell_value=cell_str_original,
                            cfw_mapper=cfw_mapper
                        )
                        row_excl['_Source'] = 'AOTP Grid'
                        aotp_rows.append(row_excl)
                        stats['aotp_rows'] += 1

                # Fallback: no "All" policy CC rule matched → 0% needs_review row.
                # Skip fallback when TP rules were skipped because main grid CC handles them.
                # Also skip when the cell is mixed (CC,Others:X%) — the Others rule
                # already provides coverage, so a 0% CC fallback is redundant.
                if not any_all_policy_resolved and not tp_handled_by_main_cc and others_pct is None:
                    stats['cc_not_found'] += 1
                    pr_fb = ParsedRule(
                        commission_pct=0,
                        policy_type=aotp_policy_type,
                        make=None,
                        years=None,
                        case_type="Used,Renewal,Renewal Breakin",
                        needs_review=True,
                        review_reason="AOTP CC: no matching CC rule found in CC Call sheet for this cluster/segment",
                        raw_condition=f"AOTP: {cell_str_original}"
                    )
                    row_fb = create_uploader_row(
                        rto_cluster=str(rto_cluster),
                        column_name=column,
                        column_config=column_config,
                        parsed_rule=pr_fb,
                        rto_codes=cluster_rto_codes,
                        rto_status=rto_status,
                        start_date=start_date,
                        end_date=end_date,
                        original_cell_value=cell_str_original,
                        cfw_mapper=cfw_mapper
                    )
                    row_fb['_Source'] = 'AOTP Grid'
                    aotp_rows.append(row_fb)
                    stats['aotp_rows'] += 1

                # FIX Bug 1: Generate "Others:X%" row for non-CC makes
                if others_pct is not None:
                    # Build a single != prefix with comma-separated makes
                    # Correct format: !=MAKE1,MAKE2,MAKE3  (not !=MAKE1,!=MAKE2,!=MAKE3)
                    all_excl_makes = sorted(cc_makes_set)
                    for excl in GLOBAL_MAKE_EXCLUSIONS:
                        if excl not in cc_makes_set:
                            all_excl_makes.append(excl)
                    others_make = f'!={",".join(all_excl_makes)}' if all_excl_makes else get_make_exclusion_string()

                    pr_oth = ParsedRule(
                        commission_pct=others_pct,
                        policy_type=aotp_policy_type,
                        make=others_make,
                        years=None,
                        case_type="Used,Renewal,Renewal Breakin",
                        needs_review=False,
                        raw_condition=f"AOTP: Others:{others_pct}%"
                    )
                    row_oth = create_uploader_row(
                        rto_cluster=str(rto_cluster),
                        column_name=column,
                        column_config=column_config,
                        parsed_rule=pr_oth,
                        rto_codes=cluster_rto_codes,
                        rto_status=rto_status,
                        start_date=start_date,
                        end_date=end_date,
                        original_cell_value=cell_str_original,
                        cfw_mapper=cfw_mapper
                    )
                    row_oth['_Source'] = 'AOTP Grid'
                    aotp_rows.append(row_oth)
                    stats['aotp_rows'] += 1

                    # Gap-fill: generate rows for CC makes whose case_types are not
                    # fully covered by CC rules (same logic as CV_Comp block).
                    if cc_makes_set and cc_makes_case_types_aotp:
                        all_case_types = {'New', 'Used', 'Renewal', 'Renewal Breakin'}
                        gap_makes_by_ct: dict = {}
                        for make_name in sorted(cc_makes_set):
                            covered = cc_makes_case_types_aotp.get(make_name, set())
                            uncovered = all_case_types - covered
                            if uncovered:
                                key = tuple(sorted(uncovered))
                                if key not in gap_makes_by_ct:
                                    gap_makes_by_ct[key] = []
                                gap_makes_by_ct[key].append(make_name)

                        for uncovered_cts, makes_list in gap_makes_by_ct.items():
                            pr_gap = ParsedRule(
                                commission_pct=others_pct,
                                policy_type=aotp_policy_type,
                                make=','.join(makes_list),
                                years=None,
                                case_type=','.join(uncovered_cts),
                                needs_review=False,
                                raw_condition=f"AOTP: Others:{others_pct}% (gap fill: {','.join(makes_list)} for {','.join(uncovered_cts)})"
                            )
                            row_gap = create_uploader_row(
                                rto_cluster=str(rto_cluster),
                                column_name=column,
                                column_config=column_config,
                                parsed_rule=pr_gap,
                                rto_codes=cluster_rto_codes,
                                rto_status=rto_status,
                                start_date=start_date,
                                end_date=end_date,
                                original_cell_value=cell_str_original,
                                cfw_mapper=cfw_mapper
                            )
                            row_gap['_Source'] = 'AOTP Grid'
                            aotp_rows.append(row_gap)
                            stats['aotp_rows'] += 1
                            print(f"    AOTP Gap-fill: {','.join(makes_list)} + {','.join(uncovered_cts)} @ {others_pct}%")

                continue  # Skip the single-row common section below

            else:
                # Parse the cell value for commission
                parsed_rules = parse_cell_value(cell_str)

                if not parsed_rules:
                    stats['skipped_empty'] += 1
                    continue

                # Use the first rule
                base_rule = parsed_rules[0]
                stats['with_commission'] += 1
                commission_pct = base_rule.commission_pct
                case_type = base_rule.case_type  # e.g., "Old" from "30% old"
                needs_review = base_rule.needs_review
                review_reason = base_rule.review_reason

            # Determine case type - if not parsed from cell, default to Old for AOTP
            if not case_type:
                case_type = "Used,Renewal,Renewal Breakin"  # Default Old case types

            # =================================================================
            # AOTP ROW: All makes, all years (Feb 26 — restriction removed)
            # =================================================================
            parsed_rule_aotp = ParsedRule(
                commission_pct=commission_pct,
                policy_type=aotp_policy_type,
                make=None,   # No make restriction — all makes
                years=None,  # No year restriction — all years
                case_type=case_type,
                needs_review=needs_review,
                review_reason=review_reason,
                raw_condition=f"AOTP: {cell_value}"
            )

            uploader_row_aotp = create_uploader_row(
                rto_cluster=str(rto_cluster),
                column_name=column,
                column_config=column_config,
                parsed_rule=parsed_rule_aotp,
                rto_codes=effective_rto_codes,
                rto_status=rto_status,
                start_date=start_date,
                end_date=end_date,
                original_cell_value=str(cell_value).strip(),
                cfw_mapper=cfw_mapper
            )

            uploader_row_aotp['_Source'] = 'AOTP Grid'
            aotp_rows.append(uploader_row_aotp)
            stats['aotp_rows'] += 1

            # Generate a 0% row for RTOs excluded by CC rto_location restriction
            # e.g. "ALL Except Cuddapah/Chittoor/Amlapuram" -> those RTOs get 0%
            if excluded_rto_codes:
                parsed_rule_excluded = ParsedRule(
                    commission_pct=0,
                    policy_type=aotp_policy_type,
                    make=None,
                    years=None,
                    case_type=case_type,
                    needs_review=False,
                    review_reason=None,
                    raw_condition=(
                        f"AOTP CC location exclusion: "
                        f"{cc_rule.rto_location if cc_rule else 'unknown'}"
                    )
                )
                uploader_row_excluded = create_uploader_row(
                    rto_cluster=str(rto_cluster),
                    column_name=column,
                    column_config=column_config,
                    parsed_rule=parsed_rule_excluded,
                    rto_codes=excluded_rto_codes,
                    rto_status=rto_status,
                    start_date=start_date,
                    end_date=end_date,
                    original_cell_value=str(cell_value).strip(),
                    cfw_mapper=cfw_mapper
                )
                uploader_row_excluded['_Source'] = 'AOTP Grid'
                aotp_rows.append(uploader_row_excluded)
                stats['aotp_rows'] += 1

    print(f"  AOTP stats:")
    print(f"    Total cells: {stats['total_cells']}")
    print(f"    Decline/No Biz: {stats['decline']}")
    print(f"    CC (Council Call): {stats['cc']}")
    print(f"      - Resolved: {stats['cc_resolved']}")
    print(f"      - Not found: {stats['cc_not_found']}")
    print(f"    With commission: {stats['with_commission']}")
    print(f"    Skipped empty: {stats['skipped_empty']}")
    print(f"    AOTP rows generated: {stats['aotp_rows']}")
    print(f"    Total AOTP rows generated: {len(aotp_rows)}")

    return aotp_rows, stats


def main():
    # Parse CLI arguments
    parser = argparse.ArgumentParser(description='CV Grid Processor')
    parser.add_argument(
        '--segments',
        type=str,
        default=None,
        help=(
            'Comma-separated list of segment/column names to process. '
            'If not specified, all segments are processed (default behaviour). '
            'Example: --segments "PCV 3W Petrol/CNG New,PCV 3W Electric,School Bus <18"'
        )
    )
    parser.add_argument(
        '--skip-master',
        action='store_true',
        default=False,
        help='Skip master file, dedup, and duplicate detection (faster — only generates enriched, uploader, needs_review, aggregated)'
    )
    args = parser.parse_args()

    # Build segment filter list (None means process everything)
    segment_filter: Optional[List[str]] = None
    if args.segments:
        segment_filter = [s.strip() for s in args.segments.split(',') if s.strip()]

    skip_master = args.skip_master

    print("\n" + "=" * 80)
    print("CV GRID PROCESSOR")
    print("=" * 80)

    if segment_filter:
        print(f"\nSegment filter active ({len(segment_filter)} segments):")
        for seg in segment_filter:
            print(f"  - {seg}")

    # File paths
    base_dir = Path(__file__).parent.parent
    input_file = base_dir / "input" / "CV Grid_April 26_Old Format.xlsx"
    rto_master_file = base_dir / "input" / "RTO Code master_Updated_01.08.26.xlsx"
    template_file = base_dir / "input" / "Nov_(GCV-Online)_Uploader_Pay-In.xlsx"
    cfw_mmv_file = base_dir / "input" / "cfw_mmv_complete_CV.csv"

    # Output directory
    output_dir = base_dir / "output"
    os.makedirs(output_dir, exist_ok=True)

    # Output file names
    timestamp = pd.Timestamp.now().strftime("%Y%m%d_%H%M%S")
    output_enriched = output_dir / f"CV_Grid_{timestamp}_enriched.xlsx"
    output_main = output_dir / f"CV_Grid_{timestamp}_Uploader_Pay-In.xlsx"
    output_review = output_dir / f"CV_Grid_{timestamp}_Needs_Review.xlsx"
    output_aggregated = output_dir / f"CV_Grid_{timestamp}_Aggregated.xlsx"
    output_master = output_dir / f"CV_Grid_{timestamp}_Master.xlsx"

    # Dates
    start_date = date(2026, 4, 1)
    end_date = date(2026, 4, 30)

    print(f"\nInput file: {input_file.name}")
    print(f"Date range: {start_date} to {end_date}")

    # Show applied global rules from CV Notes
    print(f"\nApplying CV Notes global rules:")
    if GLOBAL_MAKE_EXCLUSIONS:
        print(f"  - Rule #3: BHARAT BENZ declined - Make exclusion: {get_make_exclusion_string()}")
    print(f"  - Rule #7: CV_AOTP sheet for Third Party (all makes, all years)")
    print(f"  - Rule #14: Maruti in SCV = Super Carry only - Model: {MARUTI_SCV_RULE['model_format']}")

    # Step 1: Load RTO mapper
    print("\n[1/7] Loading RTO mapper...")
    rto_mapper = RTOMapper(str(rto_master_file))

    # Step 1b: Load Select District mapper
    print("\n[2/7] Loading Select District mapper...")
    select_district_mapper = SelectDistrictMapper(str(input_file), str(rto_master_file))

    # Step 2b: Load Council Call mapper
    print("\n[2b/7] Loading Council Call mapper...")
    council_call_mapper = CouncilCallMapper(str(input_file))

    # Step 2c: Load CFW Make mapper
    print("\n[2c/7] Loading CFW Make mapper...")
    cfw_mapper = CFWMakeMapper(str(cfw_mmv_file))

    # Step 3: Read CV Grid
    print("\n[3/7] Reading CV Grid...")
    df_cv = pd.read_excel(input_file, sheet_name='CV_Comp')
    # Normalize first column name to 'RTO Cluster' (Feb file uses 'Segment/RTO Cluster')
    first_col = df_cv.columns[0]
    if first_col != 'RTO Cluster':
        df_cv = df_cv.rename(columns={first_col: 'RTO Cluster'})
    print(f"  Loaded {len(df_cv)} RTO clusters x {len(df_cv.columns) - 1} vehicle categories")

    # Step 4: Process each cell
    print("\n[4/7] Processing cells...")

    all_rows = []
    stats = {
        'total_cells': 0,
        'simple_pct': 0,
        'no_biz_decline': 0,
        'cc': 0,
        'cc_resolved': 0,
        'cc_not_found': 0,
        'conditional': 0,
        'skipped_empty': 0,
        'rto_matched': 0,
        'rto_not_found': 0,
        'select_district_matched': 0,
        'select_district_not_found': 0,
    }

    # Get vehicle category columns (all except RTO Cluster)
    category_columns = [col for col in df_cv.columns if col != 'RTO Cluster']

    # Apply segment filter if specified
    if segment_filter:
        unknown = [s for s in segment_filter if s not in category_columns]
        if unknown:
            print(f"\n  WARNING: These segments were not found in the CV Grid and will be skipped:")
            for u in unknown:
                print(f"    - {u}")
        category_columns = [col for col in category_columns if col in segment_filter]
        print(f"\n  Segment filter applied: processing {len(category_columns)} of {len([col for col in df_cv.columns if col != 'RTO Cluster'])} columns")

    for idx, row in df_cv.iterrows():
        rto_cluster = row['RTO Cluster']
        if pd.isna(rto_cluster):
            continue

        # Get RTO codes for this cluster (default)
        cluster_rto_codes, rto_status = rto_mapper.get_rto_codes(str(rto_cluster))
        if rto_status == 'matched':
            stats['rto_matched'] += 1
        else:
            stats['rto_not_found'] += 1

        # Process each vehicle category column
        for column in category_columns:
            cell_value = row[column]
            stats['total_cells'] += 1

            # Skip empty cells
            if pd.isna(cell_value) or str(cell_value).strip() == '':
                stats['skipped_empty'] += 1
                continue

            # Get column config
            column_config = CV_COLUMN_MAPPING.get(column, {})
            if not column_config:
                print(f"  Warning: No mapping for column '{column}'")
                continue

            # Parse cell value
            cell_str = str(cell_value).strip()

            # Check if this is a CC (Council Call) cell
            if cell_str.upper() == 'CC':
                stats['cc'] += 1
                parsed_rules = []

                # Resolve ALL age-split rates for this CC cell
                cc_all_rates = council_call_mapper.resolve_cc_all_rates(
                    rto_cluster=str(rto_cluster),
                    cv_column=column,
                    make=None,
                    case_type=column_config.get('case_type'),
                    policy_type=None,
                )

                for cc_commission, cc_status, cc_rule in cc_all_rates:
                    if cc_status == 'resolved':
                        stats['cc_resolved'] += 1

                        # Convert CC rule age/transaction → years / case_type
                        cc_years, cc_case_type = council_call_mapper.cc_rule_to_years_casetype(cc_rule)
                        cc_make = get_make_from_cc_rule(cc_rule)

                        # Map CC rule Comp/TP field to ParsedRule policy_type so that
                        # GCV-TP-only CC rules don't incorrectly generate Comprehensive rows.
                        # CC field values: "All", "GCV TP", "Comp", "Comprehensive", "AOTP", etc.
                        cc_pt_raw = str(cc_rule.policy_type).strip().upper() if cc_rule and cc_rule.policy_type else 'ALL'
                        if cc_pt_raw in ('ALL', 'NAN', ''):
                            cc_parsed_policy_type = None  # Both Comp and TP rows will be generated
                        elif 'GCV TP' in cc_pt_raw or ('TP' in cc_pt_raw and 'COMP' not in cc_pt_raw):
                            cc_parsed_policy_type = "Third Party"
                        elif 'COMP' in cc_pt_raw:
                            cc_parsed_policy_type = "Comprehensive"
                        else:
                            cc_parsed_policy_type = None  # Unknown → generate both

                        # Apply rto_location restriction (split cluster RTOs into included / excluded)
                        included_rtos = cluster_rto_codes
                        excluded_rtos: List[str] = []
                        if cc_rule.rto_location and select_district_mapper:
                            loc_mode, loc_cities = council_call_mapper.parse_rto_location(cc_rule.rto_location)
                            if loc_mode == 'exclude' and loc_cities:
                                excl_codes = select_district_mapper.get_rto_codes_for_districts(
                                    loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                                )
                                if excl_codes:
                                    excl_set = set(excl_codes)
                                    included_rtos = [c for c in cluster_rto_codes if c not in excl_set]
                                    excluded_rtos  = [c for c in cluster_rto_codes if c in excl_set]
                            elif loc_mode == 'include' and loc_cities:
                                incl_codes = select_district_mapper.get_rto_codes_for_districts(
                                    loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                                )
                                if incl_codes:
                                    incl_set = set(incl_codes)
                                    included_rtos = [c for c in cluster_rto_codes if c in incl_set]
                                    if not included_rtos:
                                        # All resolved RTOs belong to a different cluster.
                                        # This CC rule does not apply here — skip it silently.
                                        # It will be applied when that other cluster is processed.
                                        continue
                                    excluded_rtos = [c for c in cluster_rto_codes if c not in incl_set]
                                else:
                                    # Location string could not be resolved to any RTO codes.
                                    # Skip rather than silently applying to ALL cluster RTOs.
                                    continue

                        # ParsedRule for included RTOs at CC rate
                        rule = ParsedRule(
                            commission_pct=cc_commission,
                            make=cc_make,
                            years=cc_years,
                            case_type=cc_case_type,
                            seating_capacity=cc_rule.seating_capacity if cc_rule else None,
                            raw_condition=f"CC (resolved: {cc_rule.council_call_id})"
                        )
                        # Propagate Comp/TP restriction from CC rule to ParsedRule
                        rule.policy_type = cc_parsed_policy_type
                        if excluded_rtos:
                            # Restrict this rule to the included RTOs only
                            rule._specific_rto_codes = included_rtos
                        parsed_rules.append(rule)

                        # ParsedRule for excluded RTOs at 0% (location restriction)
                        if excluded_rtos:
                            excl_rule = ParsedRule(
                                commission_pct=0,
                                make=cc_make,
                                years=cc_years,
                                case_type=cc_case_type,
                                raw_condition=f"CC location excluded: {cc_rule.rto_location}"
                            )
                            excl_rule.policy_type = cc_parsed_policy_type
                            excl_rule._specific_rto_codes = excluded_rtos
                            parsed_rules.append(excl_rule)

                    elif cc_status == 'needs_review':
                        stats['cc_not_found'] += 1
                        cc_make = get_make_from_cc_rule(cc_rule) if cc_rule else None
                        rule = ParsedRule(
                            commission_pct=cc_commission,
                            make=cc_make,
                            seating_capacity=cc_rule.seating_capacity if cc_rule else None,
                            needs_review=True,
                            review_reason=f"CC: low confidence match ({cc_rule.council_call_id if cc_rule else 'no rule'})",
                            raw_condition="CC"
                        )
                        parsed_rules.append(rule)

                    else:  # not_found
                        stats['cc_not_found'] += 1
                        rule = ParsedRule(
                            commission_pct=0,
                            needs_review=True,
                            review_reason="CC: no matching Council Call found",
                            raw_condition="CC"
                        )
                        parsed_rules.append(rule)
            else:
                # Normal cell value parsing
                parsed_rules = parse_cell_value(cell_str)

                # For mixed cells like "CC,Others:35%", parse_cell_value returns a 0%
                # placeholder for the CC component.  Resolve any such CC sub-rule through
                # the CC mapper so it gets the actual commission (e.g. 40% for RJ).
                if any(pr.raw_condition == 'CC' and pr.commission_pct == 0
                       for pr in parsed_rules):
                    stats['cc'] += 1
                    cc_all_rates = council_call_mapper.resolve_cc_all_rates(
                        rto_cluster=str(rto_cluster),
                        cv_column=column,
                        make=None,
                        case_type=column_config.get('case_type'),
                    )

                    # --- Per-rule location split ---
                    # Each CC rule may target a different location (e.g. rule A→Jaipur,
                    # rule B→Bhilwara).  Pre-compute the RTO codes for every cc_all_rates
                    # entry individually, then assign each resolved rule its own RTO set.
                    # "Others" rules receive the RTOs that are NOT claimed by any
                    # location-specific CC rule.
                    all_claimed_rtos: set = set()
                    # cc_rate_rto_map[i] = explicit RTO list for cc_all_rates[i], or None
                    # if the rule has no location restriction.
                    cc_rate_rto_map: list = []

                    if select_district_mapper:
                        for _cc_comm, _cc_status, _cc_rule in cc_all_rates:
                            if _cc_rule and _cc_rule.rto_location:
                                loc_mode, loc_cities = council_call_mapper.parse_rto_location(
                                    _cc_rule.rto_location
                                )
                                if loc_mode == 'include' and loc_cities:
                                    incl_codes = select_district_mapper.get_rto_codes_for_districts(
                                        loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                                    )
                                    if incl_codes:
                                        rule_rtos = [c for c in cluster_rto_codes if c in set(incl_codes)]
                                        if rule_rtos:
                                            cc_rate_rto_map.append(rule_rtos)
                                            all_claimed_rtos.update(rule_rtos)
                                            continue
                                        else:
                                            # Include-mode RTOs don't overlap with this cluster.
                                            # This CC rule doesn't apply here — skip it.
                                            # Use sentinel empty list; will be filtered out during
                                            # rule generation below.
                                            print(f"    CC rule {_cc_rule.council_call_id}: include-location "
                                                  f"'{_cc_rule.rto_location}' resolved to {incl_codes} "
                                                  f"but none overlap with cluster {rto_cluster} — skipping")
                                            cc_rate_rto_map.append([])  # empty = skip
                                            continue
                                elif loc_mode == 'exclude' and loc_cities:
                                    excl_codes = select_district_mapper.get_rto_codes_for_districts(
                                        loc_cities, rto_cluster=str(rto_cluster), cv_column=column
                                    )
                                    if excl_codes:
                                        rule_rtos = [c for c in cluster_rto_codes if c not in set(excl_codes)]
                                        cc_rate_rto_map.append(rule_rtos)
                                        all_claimed_rtos.update(rule_rtos)
                                        continue
                            cc_rate_rto_map.append(None)   # no location restriction
                    else:
                        cc_rate_rto_map = [None] * len(cc_all_rates)

                    location_split = bool(all_claimed_rtos)

                    # RTOs not claimed by any location-specific CC rule.
                    # Used by: (a) location-agnostic CC rules, (b) Others rules.
                    others_rtos = [c for c in cluster_rto_codes if c not in all_claimed_rtos]

                    # Replace None entries: assign others_rtos when a split occurred,
                    # otherwise the full cluster list (no split = no restriction).
                    cc_rate_rto_map = [
                        rtos if rtos is not None
                        else (others_rtos if location_split else cluster_rto_codes)
                        for rtos in cc_rate_rto_map
                    ]

                    resolved_rules = []
                    # Collect all specific makes from resolved CC rules so that
                    # "Others" rules can exclude them (avoid overlap).
                    cc_makes_set: set = set()
                    cc_makes_case_types: dict = {}  # make -> set of case_types covered by CC rules

                    # Detect mixed cells: if there are non-CC rules alongside
                    # the CC placeholder, unresolved CC fallback rows (0%) are
                    # redundant — the Others/percentage rules already cover
                    # those makes.  Drop them to avoid inconsistent
                    # needs_review status within the same cell.
                    has_non_cc_rules = any(
                        pr.raw_condition != 'CC' or pr.commission_pct != 0
                        for pr in parsed_rules
                    )

                    for pr in parsed_rules:
                        if pr.raw_condition == 'CC' and pr.commission_pct == 0:
                            for cc_idx, (cc_commission, cc_status, cc_rule) in enumerate(cc_all_rates):
                                # Skip CC rules whose include-location RTOs don't overlap
                                # with this cluster (empty list sentinel from location split)
                                if cc_rate_rto_map and cc_idx < len(cc_rate_rto_map) and cc_rate_rto_map[cc_idx] == []:
                                    continue
                                if cc_status == 'resolved':
                                    stats['cc_resolved'] += 1
                                    cc_years, cc_case_type = council_call_mapper.cc_rule_to_years_casetype(cc_rule)
                                    cc_make = get_make_from_cc_rule(cc_rule)
                                    cc_pt_raw = str(cc_rule.policy_type).strip().upper() if cc_rule and cc_rule.policy_type else 'ALL'
                                    if cc_pt_raw in ('ALL', 'NAN', ''):
                                        cc_parsed_policy_type = None
                                    elif 'GCV TP' in cc_pt_raw or ('TP' in cc_pt_raw and 'COMP' not in cc_pt_raw):
                                        cc_parsed_policy_type = "Third Party"
                                    elif 'COMP' in cc_pt_raw:
                                        cc_parsed_policy_type = "Comprehensive"
                                    else:
                                        cc_parsed_policy_type = None
                                    new_rule = ParsedRule(
                                        commission_pct=cc_commission,
                                        make=cc_make,
                                        years=cc_years,
                                        case_type=cc_case_type,
                                        raw_condition=f"CC (resolved: {cc_rule.council_call_id})"
                                    )
                                    new_rule.policy_type = cc_parsed_policy_type
                                    if location_split:
                                        new_rule._specific_rto_codes = cc_rate_rto_map[cc_idx]
                                    resolved_rules.append(new_rule)
                                    # Track specific makes from CC for Others exclusion
                                    # Also track which case_types each make is covered for
                                    if cc_make and not cc_make.startswith('!='):
                                        cc_ct = cc_case_type  # may be None = all case types
                                        for m in cc_make.split(','):
                                            m_clean = m.strip()
                                            cc_makes_set.add(m_clean)
                                            if m_clean not in cc_makes_case_types:
                                                cc_makes_case_types[m_clean] = set()
                                            if cc_ct:
                                                for ct in cc_ct.split(','):
                                                    cc_makes_case_types[m_clean].add(ct.strip())
                                            else:
                                                # None case_type = all case types covered
                                                cc_makes_case_types[m_clean].update(['New', 'Used', 'Renewal', 'Renewal Breakin'])
                                elif cc_status == 'needs_review':
                                    stats['cc_not_found'] += 1
                                    cc_make = get_make_from_cc_rule(cc_rule) if cc_rule else None
                                    new_rule = ParsedRule(
                                        commission_pct=cc_commission,
                                        make=cc_make,
                                        needs_review=True,
                                        review_reason=f"CC: low confidence match ({cc_rule.council_call_id if cc_rule else 'no rule'})",
                                        raw_condition="CC"
                                    )
                                    if location_split:
                                        new_rule._specific_rto_codes = cc_rate_rto_map[cc_idx]
                                    resolved_rules.append(new_rule)
                                else:  # not_found
                                    stats['cc_not_found'] += 1
                                    # In mixed cells (CC,Others:X%), skip the 0%
                                    # fallback — the Others rule already provides
                                    # coverage.  Only emit for pure CC cells.
                                    if has_non_cc_rules:
                                        continue
                                    new_rule = ParsedRule(
                                        commission_pct=0,
                                        needs_review=True,
                                        review_reason="CC: no matching Council Call found",
                                        raw_condition="CC"
                                    )
                                    resolved_rules.append(new_rule)
                        else:
                            # Non-CC rules (e.g. "Others:35%") — restricted to RTOs not
                            # claimed by any location-specific CC rule.
                            if location_split and others_rtos:
                                pr._specific_rto_codes = others_rtos

                            # Add make exclusions for CC-specific makes so that
                            # "Others" rules don't overlap with CC-resolved rules.
                            # Mirrors the AOTP handler logic.
                            # Correct format: !=MAKE1,MAKE2,MAKE3  (single != prefix)
                            if pr.make is None and cc_makes_set:
                                all_excl_makes = sorted(cc_makes_set)
                                for excl in GLOBAL_MAKE_EXCLUSIONS:
                                    if excl not in cc_makes_set:
                                        all_excl_makes.append(excl)
                                pr.make = f'!={",".join(all_excl_makes)}' if all_excl_makes else None
                            resolved_rules.append(pr)
                    parsed_rules = resolved_rules

                    # Gap-fill: if CC makes are only covered for certain case_types
                    # (e.g. Used/Renewal/Renewal Breakin), generate additional rows at
                    # the Others commission for the uncovered case_types (e.g. New).
                    # This prevents gaps like "New TATA vehicles have no rule" when CC
                    # only covers Old/Used/Renewal for TATA but Others excludes TATA.
                    if cc_makes_set and cc_makes_case_types:
                        all_case_types = {'New', 'Used', 'Renewal', 'Renewal Breakin'}
                        # Find the Others rule to get its commission rate
                        others_rule = None
                        for pr in parsed_rules:
                            if pr.raw_condition and 'Others' in str(pr.raw_condition) and pr.make and str(pr.make).startswith('!='):
                                others_rule = pr
                                break

                        if others_rule:
                            # Group makes by their uncovered case_types (to minimize output rows)
                            gap_makes_by_ct: dict = {}
                            for make_name in sorted(cc_makes_set):
                                covered = cc_makes_case_types.get(make_name, set())
                                uncovered = all_case_types - covered
                                if uncovered:
                                    key = tuple(sorted(uncovered))
                                    if key not in gap_makes_by_ct:
                                        gap_makes_by_ct[key] = []
                                    gap_makes_by_ct[key].append(make_name)

                            for uncovered_cts, makes_list in gap_makes_by_ct.items():
                                gap_rule = ParsedRule(
                                    commission_pct=others_rule.commission_pct,
                                    make=','.join(makes_list),
                                    case_type=','.join(uncovered_cts),
                                    years=others_rule.years,
                                    needs_review=False,
                                    raw_condition=f"{others_rule.raw_condition} (gap fill: {','.join(makes_list)} for {','.join(uncovered_cts)})"
                                )
                                parsed_rules.append(gap_rule)
                                print(f"    Gap-fill: {','.join(makes_list)} + {','.join(uncovered_cts)} @ {others_rule.commission_pct}%")

            # Track stats
            if not parsed_rules:
                stats['skipped_empty'] += 1
                continue

            # Check if any rule in the cell has an explicit Third Party (AOTP) rate
            # If so, we should NOT auto-generate Third Party from Comprehensive rules
            # The AOTP rate takes precedence for Third Party
            has_explicit_tp_rate = any(r.policy_type == "Third Party" for r in parsed_rules)

            # Check if any rule has an explicit Comprehensive policy type qualifier
            # (e.g. "COMP|OLD:30%", "COMP|BOLERO:0%"). When a cell explicitly says
            # COMP, it means rates are for Comprehensive ONLY — TP should NOT be
            # auto-duplicated.  TP rates come from CV_AOTP for AOTP segments; for
            # non-AOTP segments with explicit COMP, there is simply no TP rate.
            has_explicit_comp_rate = any(r.policy_type == "Comprehensive" for r in parsed_rules)

            # ============================================================
            # Detect sub-cluster RTO overlap (e.g., JK1/JK2 sharing RTOs)
            # If multiple sub-cluster groups resolve to overlapping RTO codes,
            # it creates contradictory commission rules → mark all as needs_review.
            # ============================================================
            _sub_cluster_overlap_detected = False
            if select_district_mapper:
                # Collect RTOs per sub-cluster
                _sub_cluster_rtos: dict = {}  # sub_cluster_name -> set of RTO codes
                for _r in parsed_rules:
                    if _r.rto_sub_cluster:
                        sc_name = _r.rto_sub_cluster
                        if sc_name not in _sub_cluster_rtos:
                            # Try expanded sheet to get districts for this sub-cluster
                            _sc_districts, _sc_status = select_district_mapper.get_districts_from_expanded(
                                cv_column=column,
                                rto_cluster=str(rto_cluster),
                                sub_cluster=sc_name,
                                make=None
                            )
                            if _sc_status == 'matched' and _sc_districts:
                                _sc_rto_codes = select_district_mapper.get_rto_codes_for_districts(
                                    _sc_districts, rto_cluster=str(rto_cluster)
                                )
                                if _sc_rto_codes:
                                    # Filter to cluster's valid codes
                                    _sc_filtered = set(c for c in _sc_rto_codes if c in set(cluster_rto_codes))
                                    _sub_cluster_rtos[sc_name] = _sc_filtered

                # Check for overlaps between different sub-clusters
                if len(_sub_cluster_rtos) >= 2:
                    _sc_names = list(_sub_cluster_rtos.keys())
                    for _i in range(len(_sc_names)):
                        for _j in range(_i + 1, len(_sc_names)):
                            _overlap = _sub_cluster_rtos[_sc_names[_i]] & _sub_cluster_rtos[_sc_names[_j]]
                            if _overlap:
                                _sub_cluster_overlap_detected = True
                                _overlap_codes = sorted(_overlap)
                                print(f"    WARNING: Sub-cluster overlap detected between "
                                      f"{_sc_names[_i]} and {_sc_names[_j]}: "
                                      f"{','.join(_overlap_codes[:10])}{'...' if len(_overlap_codes) > 10 else ''} "
                                      f"({len(_overlap_codes)} codes) — marking all as needs_review")
                                # Mark all rules in this cell as needs_review
                                for _r in parsed_rules:
                                    _r.needs_review = True
                                    _r.review_reason = (f"Sub-cluster overlap: {_sc_names[_i]} and "
                                                       f"{_sc_names[_j]} share {len(_overlap_codes)} RTO codes "
                                                       f"({','.join(_overlap_codes[:5])}{'...' if len(_overlap_codes) > 5 else ''})")
                                break
                        if _sub_cluster_overlap_detected:
                            break

            for rule in parsed_rules:
                if rule.needs_review and 'CC' not in rule.raw_condition:
                    stats['cc'] += 1
                elif rule.commission_pct == 0:
                    stats['no_biz_decline'] += 1
                elif rule.years or rule.make or rule.case_type != column_config.get('case_type'):
                    stats['conditional'] += 1
                else:
                    stats['simple_pct'] += 1

                # Check if this is a Select District rule (either explicit "Select District" or sub-cluster code like HR1)
                # IMPORTANT: Check the individual rule's raw_condition, NOT the entire cell_str
                # This ensures that rules like ">1 Yrs|ASHOKLEYLAND:20%" are NOT flagged as Select District
                # even if the same cell also contains "Old|TATA|Select District:28%"
                rto_codes = cluster_rto_codes
                current_rto_status = rto_status

                # ============================================================
                # Handle mapping-specific fields: specific_rto_codes, city_inclusion, select_district
                # ============================================================

                # Track select district usage for this rule
                _sd_used = False
                _sd_districts = []

                # Handle specific_rto_codes from mapping (e.g., KA01-05, TN10)
                # These are exact RTO codes that the rule applies to within the cluster
                mapping_specific_rtos = getattr(rule, '_specific_rto_codes', None)
                if mapping_specific_rtos:
                    # Filter to only codes that exist in the cluster's RTO list
                    matched_codes = [c for c in mapping_specific_rtos if c in cluster_rto_codes]
                    if matched_codes:
                        rto_codes = matched_codes
                        current_rto_status = 'matched'
                        stats['select_district_matched'] += 1
                        _sd_used = True
                        _sd_districts = [f"specific_rto:{','.join(matched_codes[:5])}"]
                    else:
                        # Specific codes not found in this cluster - still use them
                        # They may be valid codes not in the cluster mapping
                        rto_codes = mapping_specific_rtos
                        current_rto_status = 'matched'

                # Handle city_inclusion from mapping (e.g., "Nadia", "Kolhapur,Chandrapur,Raigad")
                mapping_city_inclusion = getattr(rule, '_city_inclusion', None)
                if mapping_city_inclusion and not mapping_specific_rtos:
                    if mapping_city_inclusion == 'Others':
                        # "Others" means: all cluster RTOs except those claimed by named cities in the same cell
                        claimed_codes = set()
                        _other_cities = []
                        for other_rule in parsed_rules:
                            other_city = getattr(other_rule, '_city_inclusion', None)
                            if other_city and other_city != 'Others':
                                _other_cities.append(other_city)
                                # Look up each named city
                                for city_name in other_city.split(','):
                                    city_name = city_name.strip().lower()
                                    norm_cluster = str(rto_cluster).upper().replace(" ", "")
                                    key = (norm_cluster, city_name)
                                    if key in CITY_SUB_CLUSTER_RTO_MAP:
                                        claimed_codes.update(CITY_SUB_CLUSTER_RTO_MAP[key])
                        if claimed_codes:
                            rto_codes = [c for c in cluster_rto_codes if c not in claimed_codes]
                            current_rto_status = 'matched'
                            stats['select_district_matched'] += 1
                            _sd_used = True
                            _sd_districts = [f"Others (excl {','.join(_other_cities)})"]
                    else:
                        # Named city/cities - look up in CITY_SUB_CLUSTER_RTO_MAP
                        norm_cluster = str(rto_cluster).upper().replace(" ", "")
                        city_matched_codes = []
                        for city_name in mapping_city_inclusion.split(','):
                            city_name = city_name.strip().lower()
                            key = (norm_cluster, city_name)
                            if key in CITY_SUB_CLUSTER_RTO_MAP:
                                city_matched_codes.extend(CITY_SUB_CLUSTER_RTO_MAP[key])
                        if city_matched_codes:
                            rto_codes = [c for c in city_matched_codes if c in cluster_rto_codes]
                            if rto_codes:
                                current_rto_status = 'matched'
                                stats['select_district_matched'] += 1
                            else:
                                rto_codes = city_matched_codes
                                current_rto_status = 'matched'
                            _sd_used = True
                            _sd_districts = [d.strip() for d in mapping_city_inclusion.split(',')]
                        else:
                            # City not in hardcoded map - fall back to Select District lookup
                            districts = mapping_city_inclusion.split(',')
                            district_rto_codes = select_district_mapper.get_rto_codes_for_districts(
                                [d.strip() for d in districts], rto_cluster=str(rto_cluster)
                            )
                            if district_rto_codes:
                                rto_codes = district_rto_codes
                                current_rto_status = 'matched'
                                stats['select_district_matched'] += 1
                                _sd_used = True
                                _sd_districts = [d.strip() for d in districts]
                            else:
                                stats['select_district_not_found'] += 1
                                rule.needs_review = True
                                rule.review_reason = f"City inclusion '{mapping_city_inclusion}' not found in RTO master"

                # Handle select_district flag from mapping
                mapping_select_district = getattr(rule, '_select_district', False)
                if mapping_select_district and not mapping_specific_rtos and not mapping_city_inclusion:
                    # Trigger Select District lookup
                    districts, sd_status = select_district_mapper.get_districts_for_condition(
                        cv_column=column,
                        rto_cluster=str(rto_cluster),
                        make=rule.make,
                        years=rule.years,
                        case_type=rule.case_type
                    )
                    if sd_status == 'matched' and districts:
                        district_rto_codes = select_district_mapper.get_rto_codes_for_districts(
                            districts, rto_cluster=str(rto_cluster)
                        )
                        if district_rto_codes:
                            rto_codes = district_rto_codes
                            current_rto_status = 'matched'
                            stats['select_district_matched'] += 1
                            _sd_used = True
                            _sd_districts = districts
                        else:
                            stats['select_district_not_found'] += 1
                            rule.needs_review = True
                            rule.review_reason = "Select District: districts found but no RTO codes"
                    else:
                        # Fall back to expanded sheet
                        if rule.rto_sub_cluster:
                            districts, sd_status = select_district_mapper.get_districts_from_expanded(
                                cv_column=column,
                                rto_cluster=str(rto_cluster),
                                sub_cluster=rule.rto_sub_cluster,
                                make=None  # Ignore make-specific filtering per district mapping
                            )
                            if sd_status == 'matched' and districts:
                                district_rto_codes = select_district_mapper.get_rto_codes_for_districts(
                                    districts, rto_cluster=str(rto_cluster)
                                )
                                if district_rto_codes:
                                    rto_codes = district_rto_codes
                                    current_rto_status = 'matched'
                                    stats['select_district_matched'] += 1
                                    _sd_used = True
                                    _sd_districts = districts
                                else:
                                    stats['select_district_not_found'] += 1
                                    rule.needs_review = True
                                    rule.review_reason = "Select District: districts found but no RTO codes"
                            else:
                                stats['select_district_not_found'] += 1
                                rule.needs_review = True
                                rule.review_reason = "Select District: no matching condition"
                        else:
                            stats['select_district_not_found'] += 1
                            rule.needs_review = True
                            rule.review_reason = "Select District: no matching condition"

                # ============================================================
                # Legacy handling for rules NOT from the mapping
                # (city sub-cluster, NCR DL/Non-DL, Select District from parser)
                # Only runs if mapping didn't already handle the RTO resolution
                # ============================================================
                if not mapping_specific_rtos and not mapping_city_inclusion and not mapping_select_district:

                    # Try city-based sub-cluster resolution first (e.g., "Nadia:0%", "Midnapur:0%", "Others:40%")
                    city_rto_codes, city_status = resolve_city_sub_cluster_rtos(
                        raw_condition=rule.raw_condition,
                        cluster_name=str(rto_cluster),
                        cluster_rto_codes=cluster_rto_codes,
                        all_parsed_rules=parsed_rules,
                    )
                    if city_status == 'matched' or city_status == 'others':
                        rto_codes = city_rto_codes
                        current_rto_status = 'matched'
                        stats['select_district_matched'] += 1
                        _sd_used = True
                        # Extract city name from raw condition (e.g., "Nadia:0%" -> "Nadia")
                        _city_part = rule.raw_condition.split(':')[0] if rule.raw_condition else 'city sub-cluster'
                        _sd_districts = [_city_part]
                    elif city_status == 'not_found':
                        # City name in map but has no RTO codes (e.g., Majuli)
                        rto_codes = cluster_rto_codes
                        rule.needs_review = True
                        rule.review_reason = f"City sub-cluster '{rule.raw_condition.split(':')[0]}' not found in RTO master"
                        stats['select_district_not_found'] += 1

                # Handle NCR DL/Non-DL sub-cluster filtering via CITY_SUB_CLUSTER_RTO_MAP
                # When parser sets rto_sub_cluster to "NON-DL" or "DL", filter cluster RTOs accordingly
                if rule.rto_sub_cluster and not mapping_specific_rtos and not mapping_city_inclusion and not mapping_select_district:
                    sub_key = (str(rto_cluster).upper().replace(" ", ""), rule.rto_sub_cluster.lower())
                    if sub_key in CITY_SUB_CLUSTER_RTO_MAP:
                        sub_codes = CITY_SUB_CLUSTER_RTO_MAP[sub_key]
                        matched_sub = [c for c in sub_codes if c in cluster_rto_codes]
                        if matched_sub:
                            rto_codes = matched_sub
                            current_rto_status = 'matched'
                            stats['select_district_matched'] += 1
                            _sd_used = True
                            _sd_districts = [rule.rto_sub_cluster]
                            # Clear rto_sub_cluster so it doesn't trigger Select District lookup below
                            rule.rto_sub_cluster = None
                    elif rule.rto_sub_cluster.upper() == 'DL':
                        # "DL" = all DL-prefix RTOs within the cluster (inverse of Non-DL)
                        non_dl_key = (str(rto_cluster).upper().replace(" ", ""), "non-dl")
                        if non_dl_key in CITY_SUB_CLUSTER_RTO_MAP:
                            non_dl_codes = set(CITY_SUB_CLUSTER_RTO_MAP[non_dl_key])
                            dl_codes = [c for c in cluster_rto_codes if c not in non_dl_codes]
                            if dl_codes:
                                rto_codes = dl_codes
                                current_rto_status = 'matched'
                                stats['select_district_matched'] += 1
                                _sd_used = True
                                _sd_districts = ['DL']
                                rule.rto_sub_cluster = None

                rule_raw_lower = rule.raw_condition.lower() if rule.raw_condition else ""
                is_select_district = 'select district' in rule_raw_lower or rule.rto_sub_cluster is not None

                if is_select_district:
                    districts = []
                    sd_status = 'not_found'

                    # First try Select District sheet (authoritative CV Grid source)
                    districts, sd_status = select_district_mapper.get_districts_for_condition(
                        cv_column=column,
                        rto_cluster=str(rto_cluster),
                        make=rule.make,
                        years=rule.years,
                        case_type=rule.case_type
                    )

                    # Fall back to expanded sheet if there's a sub-cluster and Select District didn't match
                    if sd_status != 'matched' and rule.rto_sub_cluster:
                        districts, sd_status = select_district_mapper.get_districts_from_expanded(
                            cv_column=column,
                            rto_cluster=str(rto_cluster),
                            sub_cluster=rule.rto_sub_cluster,
                            make=None  # Ignore make-specific filtering per district mapping
                        )

                    if sd_status == 'matched' and districts:
                        # Pass rto_cluster to filter RTO codes to the correct state
                        district_rto_codes = select_district_mapper.get_rto_codes_for_districts(
                            districts, rto_cluster=str(rto_cluster)
                        )
                        if district_rto_codes:
                            # Filter against cluster's valid codes to avoid sub-city overlap
                            # e.g., CUTTACK district codes (OD05/OR05) belong to BHUBANESHWAR&CUTTAK
                            # and must not appear in ODISHA rows
                            cluster_set = set(cluster_rto_codes)
                            filtered = [c for c in district_rto_codes if c in cluster_set]
                            rto_codes = filtered if filtered else district_rto_codes
                            current_rto_status = 'matched'
                            stats['select_district_matched'] += 1
                            _sd_used = True
                            _sd_districts = districts
                        else:
                            stats['select_district_not_found'] += 1
                            # Mark for review if no RTO codes found for districts
                            rule.needs_review = True
                            rule.review_reason = f"Select District: districts found but no RTO codes"
                    else:
                        stats['select_district_not_found'] += 1
                        # Fall back to full cluster RTOs but mark for review
                        rule.needs_review = True
                        sub_cluster_info = f" (sub-cluster: {rule.rto_sub_cluster})" if rule.rto_sub_cluster else ""
                        rule.review_reason = f"Select District{sub_cluster_info}: no matching condition in Select District sheet"

                # Prepare select district metadata for this rule
                _sd_info = {
                    'used': 'Yes' if _sd_used else None,
                    'districts': ','.join(_sd_districts) if _sd_districts else None,
                }

                # Check if gross_weight is a list (need to generate multiple rows)
                config_gross_weight = column_config.get('gross_weight')

                # Check if this is an AOTP Grid segment
                # For AOTP segments: TP comes from CV_AOTP sheet (processed separately) — no TP from CV_Comp
                # For non-AOTP segments: TP uses same CV Grid rate as Comprehensive
                is_aotp_segment = column in AOTP_GRID_COLUMNS

                if isinstance(config_gross_weight, list):
                    # Generate a row for each gross weight value
                    for gw_value in config_gross_weight:
                        uploader_row = create_uploader_row(
                            rto_cluster=str(rto_cluster),
                            column_name=column,
                            column_config=column_config,
                            parsed_rule=rule,
                            rto_codes=rto_codes,
                            rto_status=current_rto_status,
                            start_date=start_date,
                            end_date=end_date,
                            gross_weight_override=gw_value,
                            original_cell_value=cell_str,
                            cfw_mapper=cfw_mapper
                        )
                        uploader_row['_Select_District_Used'] = _sd_info['used']
                        uploader_row['_Select_Districts'] = _sd_info['districts']
                        all_rows.append(uploader_row)

                        # Generate Third Party row(s)
                        # For AOTP segments, TP comes from CV_AOTP sheet (processed separately)
                        # For non-AOTP segments, TP uses same CV Grid rate as Comp
                        if not is_aotp_segment:
                            if rule.policy_type != "Third Party" and not has_explicit_tp_rate and not has_explicit_comp_rate:
                                tp_rule = ParsedRule(
                                    commission_pct=rule.commission_pct,
                                    policy_type="Third Party",
                                    case_type=rule.case_type,
                                    make=rule.make,
                                    years=rule.years,
                                    model=rule.model,
                                    owner_type=rule.owner_type,
                                    zd_nzd=rule.zd_nzd,
                                    needs_review=rule.needs_review,
                                    review_reason=rule.review_reason,
                                    raw_condition=rule.raw_condition,
                                    rto_sub_cluster=rule.rto_sub_cluster
                                )
                                _copy_dynamic_attrs(rule, tp_rule)
                                tp_row = create_uploader_row(
                                    rto_cluster=str(rto_cluster),
                                    column_name=column,
                                    column_config=column_config,
                                    parsed_rule=tp_rule,
                                    rto_codes=rto_codes,
                                    rto_status=current_rto_status,
                                    start_date=start_date,
                                    end_date=end_date,
                                    gross_weight_override=gw_value,
                                    original_cell_value=cell_str,
                                    cfw_mapper=cfw_mapper
                                )
                                tp_row['_Select_District_Used'] = _sd_info['used']
                                tp_row['_Select_Districts'] = _sd_info['districts']
                                all_rows.append(tp_row)
                else:
                    # Single gross weight value
                    uploader_row = create_uploader_row(
                        rto_cluster=str(rto_cluster),
                        column_name=column,
                        column_config=column_config,
                        parsed_rule=rule,
                        rto_codes=rto_codes,
                        rto_status=current_rto_status,
                        start_date=start_date,
                        end_date=end_date,
                        original_cell_value=cell_str,
                        cfw_mapper=cfw_mapper
                    )
                    uploader_row['_Select_District_Used'] = _sd_info['used']
                    uploader_row['_Select_Districts'] = _sd_info['districts']
                    all_rows.append(uploader_row)

                    # Generate Third Party row(s)
                    # For AOTP segments, TP comes from CV_AOTP sheet (processed separately)
                    # For non-AOTP segments, TP uses same CV Grid rate as Comp
                    if not is_aotp_segment:
                        if rule.policy_type != "Third Party" and not has_explicit_tp_rate and not has_explicit_comp_rate:
                            tp_rule = ParsedRule(
                                commission_pct=rule.commission_pct,
                                policy_type="Third Party",
                                case_type=rule.case_type,
                                make=rule.make,
                                years=rule.years,
                                model=rule.model,
                                owner_type=rule.owner_type,
                                zd_nzd=rule.zd_nzd,
                                seating_capacity=rule.seating_capacity,  # Pass seating from CC rule
                                city_taxi_meter=rule.city_taxi_meter,  # Pass city_taxi_meter for TAXI segments
                                needs_review=rule.needs_review,
                                review_reason=rule.review_reason,
                                raw_condition=rule.raw_condition,
                                rto_sub_cluster=rule.rto_sub_cluster
                            )
                            _copy_dynamic_attrs(rule, tp_rule)
                            tp_row = create_uploader_row(
                                rto_cluster=str(rto_cluster),
                                column_name=column,
                                column_config=column_config,
                                parsed_rule=tp_rule,
                                rto_codes=rto_codes,
                                rto_status=current_rto_status,
                                start_date=start_date,
                                end_date=end_date,
                                original_cell_value=cell_str,
                                cfw_mapper=cfw_mapper
                            )
                            tp_row['_Select_District_Used'] = _sd_info['used']
                            tp_row['_Select_Districts'] = _sd_info['districts']
                            all_rows.append(tp_row)

    print(f"\n  Processing stats:")
    print(f"    Total cells: {stats['total_cells']}")
    print(f"    Simple %: {stats['simple_pct']}")
    print(f"    No Biz/Decline (0%): {stats['no_biz_decline']}")
    print(f"    CC (Council Call): {stats['cc']}")
    print(f"      - Resolved: {stats['cc_resolved']}")
    print(f"      - Not found/needs review: {stats['cc_not_found']}")
    print(f"    Conditional rules: {stats['conditional']}")
    print(f"    Skipped empty: {stats['skipped_empty']}")
    print(f"    RTO matched: {stats['rto_matched']}")
    print(f"    RTO not found: {stats['rto_not_found']}")
    print(f"    Select District matched: {stats['select_district_matched']}")
    print(f"    Select District not found: {stats['select_district_not_found']}")
    print(f"    Total CV Grid rows generated: {len(all_rows)}")

    # Step 4b: Process AOTP Grid (Rule #6)
    print("\n[4b/7] Processing AOTP Grid (Rule #6)...")
    aotp_rows, aotp_stats = process_aotp_grid(
        input_file=str(input_file),
        rto_mapper=rto_mapper,
        council_call_mapper=council_call_mapper,
        start_date=start_date,
        end_date=end_date,
        cfw_mapper=cfw_mapper,
        segment_filter=segment_filter,
        select_district_mapper=select_district_mapper,
    )

    # Combine CV Grid and AOTP Grid rows
    all_rows.extend(aotp_rows)
    print(f"\n  Combined total: {len(all_rows)} rows (CV Grid: {len(all_rows) - len(aotp_rows)}, AOTP Grid: {len(aotp_rows)})")

    # Append timestamp to all descriptions for unique identification across regenerations
    for row in all_rows:
        if row.get('Description*'):
            row['Description*'] = f"{row['Description*']} - {timestamp}"

    # Step 4c: Filter RTO codes against valid codes list
    valid_count = len(VALID_RTO_CODES)
    print(f"\n[4c/7] Validating RTO codes against {valid_count} valid codes list...")
    all_rows, rto_exclusion_summary = filter_valid_rto_codes(all_rows)

    # Step 4d: Apply segment-level vehicle sub-type exclusions and fix exclusion-prefix sub-types
    # Some segments define `exclude_vehicle_sub_types` in their column config to suppress rows
    # for specific sub-types (e.g. Crane/Mobile Crane in "MIsc D CE (Excluding CRANES)").
    # Also, "Others" rows from cells like "Crane:0%,Mobile Crane:0%,Others:49%" get
    # _vehicle_sub_type="!=Crane,Mobile Crane" from the parser; for CE segments this should
    # be the column config's default vehicle_sub_type (e.g. "Other than AG Tractor").
    excl_pre = len(all_rows)
    fixed_rows = []
    for row in all_rows:
        col_cfg = CV_COLUMN_MAPPING.get(row.get('_Column', ''), {})
        excl_sub_types_str = col_cfg.get('exclude_vehicle_sub_types', '')
        if excl_sub_types_str:
            excl_set = {s.strip() for s in excl_sub_types_str.split(',')}
            vst = str(row.get('Vehicle Sub Type', '') or '').strip()
            if vst in excl_set:
                continue  # Drop rows for excluded sub-types (e.g. Crane, Mobile Crane)
            # Fix exclusion-prefix sub-types (e.g. "!=Crane,Mobile Crane" → column default)
            if vst.startswith('!='):
                row = dict(row)
                row['Vehicle Sub Type'] = col_cfg.get('vehicle_sub_type', vst)
        fixed_rows.append(row)
    all_rows = fixed_rows
    removed = excl_pre - len(all_rows)
    if removed > 0:
        print(f"  [4d] Removed {removed} excluded vehicle sub-type rows")

    # Step 4e: Populate enrichment tracking columns (_CC_Used, _CC_Rules, _Source_Sheet)
    print("\n  [4e] Populating tracking columns (CC, Source Sheet)...")
    cc_pattern = re.compile(r'CC \(resolved:\s*([^)]+)\)')
    cc_tagged = 0
    for row in all_rows:
        # --- CC Used / CC Rules ---
        raw_val = row.get('_Raw_Value') or ''
        cc_matches = cc_pattern.findall(raw_val)
        if cc_matches:
            # cc_matches may contain comma-separated IDs within each match; flatten
            all_ids = []
            for m in cc_matches:
                all_ids.extend([x.strip() for x in m.split(',') if x.strip()])
            # Deduplicate while preserving order
            seen = set()
            unique_ids = []
            for cid in all_ids:
                if cid not in seen:
                    seen.add(cid)
                    unique_ids.append(cid)
            row['_CC_Used'] = 'Yes'
            row['_CC_Rules'] = ','.join(unique_ids)
            cc_tagged += 1

        # --- Source Sheet ---
        source = row.get('_Source')
        if source == 'AOTP Grid':
            row['_Source_Sheet'] = 'CV_AOTP'
        else:
            row['_Source_Sheet'] = 'CV_Comp'
    print(f"    CC tagged: {cc_tagged} rows")
    print(f"    Source Sheet: CV_Comp={sum(1 for r in all_rows if r.get('_Source_Sheet')=='CV_Comp')}, CV_AOTP={sum(1 for r in all_rows if r.get('_Source_Sheet')=='CV_AOTP')}")

    # Step 5: Assign sequences
    print("\n[5/7] Assigning sequences...")
    all_rows = assign_numeric_sequences(all_rows)

    # Create DataFrame
    df_all = pd.DataFrame(all_rows)

    # Step 5b: Apply force_needs_review overrides (ad-hoc, remove entries from config when resolved)
    _fnr_config = Path(__file__).parent.parent / "config" / "force_needs_review.json"
    if _fnr_config.exists():
        import json as _json
        _fnr_data = _json.loads(_fnr_config.read_text())
        _fnr_combos = {(e['cluster'], e['segment']) for e in _fnr_data.get('combos', [])}
        if _fnr_combos and '_RTO_Cluster' in df_all.columns and '_Column' in df_all.columns:
            _fnr_pairs = list(zip(
                df_all['_RTO_Cluster'].fillna('').astype(str),
                df_all['_Column'].fillna('').astype(str)
            ))
            _fnr_mask = pd.Series([p in _fnr_combos for p in _fnr_pairs], index=df_all.index)
            _fnr_count = int(_fnr_mask.sum())
            if _fnr_count > 0:
                df_all.loc[_fnr_mask, 'Status'] = 'needs_review'
                _remark = 'Force needs_review: conflicting rules detected for this cluster+segment (ad-hoc override)'
                if 'Remarks' in df_all.columns:
                    existing = df_all.loc[_fnr_mask, 'Remarks'].fillna('')
                    df_all.loc[_fnr_mask, 'Remarks'] = existing.apply(
                        lambda x: f"{x}; {_remark}" if x else _remark
                    )
                print(f"\n[5b] Force needs_review applied: {_fnr_count} rows across {len(_fnr_combos)} cluster+segment combos")

    # Step 6: Propagate needs_review and save files
    print(f"\n[6/7] Saving enriched file...")

    # Remove enrichment columns for final output
    output_columns = [col for col in df_all.columns if not col.startswith('_')]

    # Extra enrichment columns to include in the needs_review file for debugging
    review_extra_cols = [
        '_Column', '_Raw_Value', '_Original_Cell_Value', '_RTO_Status',
        '_CC_Used', '_CC_Rules', '_Select_District_Used', '_Select_Districts',
        '_Source_Sheet', '_Source',
    ]
    review_columns = output_columns + [c for c in review_extra_cols if c in df_all.columns]

    # Propagate needs_review: if ANY row for a (cluster, segment) combo is needs_review,
    # mark ALL rows for that combo as needs_review. This ensures we don't have partial
    # automation — either the entire location+segment is ready, or it all goes to review.
    if 'Status' in df_all.columns and '_RTO_Cluster' in df_all.columns and '_Column' in df_all.columns:
        nr_mask = df_all['Status'].notna() & (df_all['Status'] == 'needs_review')
        if nr_mask.any():
            # Find all (cluster, segment) combos that have at least one needs_review row
            nr_combos = df_all.loc[nr_mask, ['_RTO_Cluster', '_Column']].drop_duplicates()
            nr_combo_set = set(zip(nr_combos['_RTO_Cluster'], nr_combos['_Column']))

            # Vectorized propagation (much faster than iterrows)
            combo_series = list(zip(df_all['_RTO_Cluster'], df_all['_Column']))
            propagate_mask = pd.Series(
                [k in nr_combo_set for k in combo_series], index=df_all.index
            ) & (df_all['Status'] != 'needs_review')

            propagated_count = int(propagate_mask.sum())
            if propagated_count > 0:
                df_all.loc[propagate_mask, 'Status'] = 'needs_review'
                remark_msg = "Status propagated: another rule for this location+segment requires review"
                if 'Remarks' in df_all.columns:
                    existing = df_all.loc[propagate_mask, 'Remarks'].fillna('')
                    df_all.loc[propagate_mask, 'Remarks'] = existing.apply(
                        lambda x: f"{x}; {remark_msg}" if x else remark_msg
                    )
                print(f"  Propagated needs_review to {propagated_count} additional rows across {len(nr_combo_set)} location+segment combos")

    # Save enriched file (after propagation so it reflects final statuses)
    df_all.to_excel(output_enriched, index=False, sheet_name='Enriched Data')
    print(f"  Saved: {output_enriched.name}")

    # Step 7: Split and save uploader files
    print(f"\n[7/7] Creating uploader files...")

    # Separate ready and needs_review
    if 'Status' in df_all.columns:
        needs_review_mask = df_all['Status'].notna() & (df_all['Status'] == 'needs_review')
        df_ready = df_all[~needs_review_mask][output_columns].copy()
        df_review = df_all[needs_review_mask][review_columns].copy()

        # Remove Status from main file
        if 'Status' in df_ready.columns:
            df_ready = df_ready.drop(columns=['Status'])
    else:
        df_ready = df_all[output_columns].copy()
        df_review = pd.DataFrame()

    # Read template for sheet structure
    df_template_slab = pd.read_excel(template_file, sheet_name='Slab Rules')
    df_template_normal = pd.read_excel(template_file, sheet_name='Normal Rules')

    # Save main uploader file
    with pd.ExcelWriter(output_main, engine='openpyxl') as writer:
        df_ready.to_excel(writer, sheet_name='Bulk Rules', index=False)
        df_template_slab.head(0).to_excel(writer, sheet_name='Slab Rules', index=False)
        df_template_normal.head(0).to_excel(writer, sheet_name='Normal Rules', index=False)
    print(f"  Main file: {output_main.name} ({len(df_ready)} rows)")

    # Save needs_review file
    if len(df_review) > 0:
        with pd.ExcelWriter(output_review, engine='openpyxl') as writer:
            df_review.to_excel(writer, sheet_name='Bulk Rules', index=False)
            df_template_slab.head(0).to_excel(writer, sheet_name='Slab Rules', index=False)
            df_template_normal.head(0).to_excel(writer, sheet_name='Normal Rules', index=False)
        print(f"  Needs review file: {output_review.name} ({len(df_review)} rows)")

    # Create aggregated file
    print("\n[BONUS] Creating aggregated file...")
    aggregated_rows = aggregate_rows(all_rows)
    df_aggregated = pd.DataFrame(aggregated_rows)

    # Remove enrichment columns
    agg_columns = [col for col in df_aggregated.columns if not col.startswith('_')]
    df_aggregated = df_aggregated[agg_columns]

    with pd.ExcelWriter(output_aggregated, engine='openpyxl') as writer:
        df_aggregated.to_excel(writer, sheet_name='Bulk Rules', index=False)
        df_template_slab.head(0).to_excel(writer, sheet_name='Slab Rules', index=False)
        df_template_normal.head(0).to_excel(writer, sheet_name='Normal Rules', index=False)
    print(f"  Aggregated file: {output_aggregated.name} ({len(df_aggregated)} rows)")

    # Steps 6b / 6b-dedup / 6c: Master file + dedup + duplicate detection
    # These are optional heavy steps — skip with --skip-master for faster runs
    df_master = None
    _total_removed = _exact_removed = _p2_removed = 0
    output_duplicates = None

    if not skip_master:
        # Step 6b: Create master file (one RTO code per row) using vectorized explode
        print(f"\n[6b] Creating master file (one RTO per row)...")
        rto_col = 'RTO Code*'
        df_master = df_all.copy()
        df_master[rto_col] = df_master[rto_col].astype(str).str.split(',')
        df_master = df_master.explode(rto_col)
        df_master[rto_col] = df_master[rto_col].str.strip()
        df_master = df_master[
            df_master[rto_col].notna() & (df_master[rto_col] != '') & (df_master[rto_col] != 'nan')
        ].reset_index(drop=True)
        print(f"  Expanded {len(df_all)} enriched rows → {len(df_master)} master rows")

        # Step 6b-dedup: Deduplicate master file
        print(f"\n[6b-dedup] Deduplicating master file...")
        _dedup_cond_cols = [
            'RTO Code*', 'Vehicle Type*', 'Vehicle Sub Type', 'Policy Type*',
            'Case Type', 'Years', 'Make', 'Model', 'Fuel Type',
            'Gross Weight', 'Vehicle CC', 'Seating Capacity', 'KWH',
            'NCB', 'Is NCB', 'ZD/NZD', 'OD Tenure', 'TP Tenure', 'Owner Type',
        ]
        _dedup_cond_cols = [c for c in _dedup_cond_cols if c in df_master.columns]
        _dedup_comm_cols = [c for c in ['Total OD Commission*', 'Total TP Commission*']
                            if c in df_master.columns]
        _full_key = _dedup_cond_cols + _dedup_comm_cols
        _before = len(df_master)

        if 'Status' in df_master.columns:
            _nr_mask = df_master['Status'].astype(str).str.strip().str.lower() == 'needs_review'
            _df_nr = df_master[_nr_mask].copy()
            _df_work = df_master[~_nr_mask].copy()
        else:
            _df_nr = pd.DataFrame(columns=df_master.columns)
            _df_work = df_master.copy()

        _norm_key = _df_work[_full_key].fillna('').astype(str).apply(lambda s: s.str.strip())
        _df_work = _df_work[~_norm_key.duplicated(subset=_full_key, keep='first')].copy()
        _exact_removed = _before - len(_df_nr) - len(_df_work)
        print(f"  Pass 1 (exact dedup):    removed {_exact_removed:,} rows")

        _CK = '__dedup_cond_key__'
        _df_work[_CK] = (
            _df_work[_dedup_cond_cols]
            .fillna('').astype(str)
            .apply(lambda row: '|'.join(row.str.strip()), axis=1)
        )
        _key_counts = _df_work[_CK].value_counts()
        _conflict_keys = set(_key_counts[_key_counts > 1].index)

        _p2_removed = 0
        if _conflict_keys and '_Source_Sheet' in _df_work.columns:
            _is_aotp = _df_work['_Source_Sheet'] == 'CV_AOTP'
            _df_conflict = _df_work[_df_work[_CK].isin(_conflict_keys)].copy()
            _has_cc = _df_conflict.groupby(_CK)['_Source_Sheet'].transform(
                lambda s: any(v != 'CV_AOTP' for v in s)
            )
            _drop_mask = _has_cc & _is_aotp.reindex(_df_conflict.index, fill_value=False)
            _rows_to_drop = _df_conflict[_drop_mask].index.tolist()
            if _rows_to_drop:
                _df_work = _df_work[~_df_work.index.isin(_rows_to_drop)].copy()
                _p2_removed = len(_rows_to_drop)

        _df_work.drop(columns=[_CK], inplace=True, errors='ignore')
        print(f"  Pass 2 (CC over AOTP):   removed {_p2_removed:,} conflict rows")

        df_master = pd.concat([_df_work, _df_nr], ignore_index=True)
        _total_removed = _before - len(df_master)
        print(f"  Total dedup removed:     {_total_removed:,} rows → {len(df_master):,} remaining")

        df_master.to_excel(output_master, index=False, sheet_name='Master Data')
        print(f"  Master file: {output_master.name} ({len(df_master)} rows)")

        # Step 6c: Duplicate detection report
        print(f"\n[6c] Running duplicate detection on master file...")
        output_duplicates = output_dir / f"CV_Grid_{timestamp}_Duplicates.xlsx"
        condition_cols = [
            '_Column',  # segment — must match for a true duplicate
            'RTO Code*', 'Vehicle Type*', 'Vehicle Sub Type', 'Policy Type*',
            'Case Type', 'Years', 'Make', 'Model', 'Fuel Type',
            'Gross Weight', 'Vehicle CC', 'Seating Capacity', 'KWH',
            'NCB', 'Is NCB', 'ZD/NZD', 'OD Tenure', 'TP Tenure', 'Owner Type',
        ]
        condition_cols = [c for c in condition_cols if c in df_master.columns]

        df_dup_check = df_master.copy()
        if 'Status' in df_dup_check.columns:
            df_dup_check = df_dup_check[df_dup_check['Status'] != 'needs_review']

        for col in condition_cols:
            df_dup_check[col] = df_dup_check[col].fillna('').astype(str).str.strip()

        dup_mask = df_dup_check.duplicated(subset=condition_cols, keep=False)
        df_dups = df_dup_check[dup_mask].copy()

        group_keys = df_dups.groupby(condition_cols, dropna=False)
        dup_type_map = {}
        for _, group in group_keys:
            od_vals = group['Total OD Commission*'].unique()
            tp_vals = group['Total TP Commission*'].unique()
            tag = 'conflict' if (len(od_vals) > 1 or len(tp_vals) > 1) else 'exact'
            for idx in group.index:
                dup_type_map[idx] = tag

        df_dups['_Duplicate_Type'] = df_dups.index.map(dup_type_map)

        sort_cols = ['_RTO_Cluster', '_Column', 'RTO Code*', '_Duplicate_Type']
        sort_cols = [c for c in sort_cols if c in df_dups.columns]
        df_dups = df_dups.sort_values(sort_cols)

        df_conflicts = df_dups[df_dups['_Duplicate_Type'] == 'conflict']
        df_exact = df_dups[df_dups['_Duplicate_Type'] == 'exact']

        with pd.ExcelWriter(output_duplicates, engine='openpyxl') as writer:
            df_conflicts.to_excel(writer, sheet_name='Conflicting', index=False)
            df_exact.to_excel(writer, sheet_name='Exact Duplicates', index=False)

        print(f"  Conflicting duplicates: {len(df_conflicts)} rows")
        print(f"  Exact duplicates: {len(df_exact)} rows")
        print(f"  Duplicates file: {output_duplicates.name}")

    # Summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Input: {input_file.name}")
    print(f"Date range: {start_date} to {end_date}")
    print(f"\nCells processed: {stats['total_cells']}")
    print(f"Rows generated: {len(all_rows)}")
    print(f"  - Ready: {len(df_ready)}")
    print(f"  - Needs review: {len(df_review)}")
    print(f"  - Aggregated: {len(df_aggregated)}")
    if df_master is not None:
        print(f"  - Master (1 RTO/row): {len(df_master)} (dedup removed {_total_removed:,}: {_exact_removed:,} exact + {_p2_removed:,} CC/AOTP conflict)")
    print(f"\nRTO Validation ({len(VALID_RTO_CODES)} valid codes):")
    print(f"  Codes checked: {rto_exclusion_summary['total_codes_checked']}")
    print(f"  Codes kept: {rto_exclusion_summary['total_codes_kept']}")
    print(f"  Codes excluded: {rto_exclusion_summary['total_codes_excluded']}")
    print(f"  Rows with exclusions: {rto_exclusion_summary['rows_with_exclusions']}")
    print(f"  Rows with ALL codes invalid: {rto_exclusion_summary['rows_all_invalid']}")
    print(f"\nOutput files:")
    print(f"  1. Enriched: {output_enriched.name}")
    print(f"  2. Main uploader: {output_main.name}")
    if len(df_review) > 0:
        print(f"  3. Needs review: {output_review.name}")
    print(f"  4. Aggregated: {output_aggregated.name}")
    if df_master is not None:
        print(f"  5. Master: {output_master.name}")
    if output_duplicates is not None:
        print(f"  6. Duplicates: {output_duplicates.name}")
    print("=" * 80)


if __name__ == "__main__":
    main()
