"""
CV Grid Cell Value Parser

Parses complex cell values from CV Grid into structured rules.
Handles patterns like:
- Simple: "20%"
- No business: "No Biz", "Decline" -> 0%
- Council Call: "CC" -> needs_review
- Policy split: "AOTP:25%,Comp:20%"
- Age condition: ">=6 yrs:35%,Others:15%"
- Make condition: "M&M:20%"
- Complex: "New|TATA:10%,Old:10%"

Two-stage parsing:
1. First checks complex_cell_value_mapping.json for pre-built rule definitions
2. Falls back to dynamic parsing for values not in the mapping
"""

import re
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class ParsedRule:
    """Represents a single parsed rule from a cell value"""
    commission_pct: float = 0.0
    policy_type: Optional[str] = None  # Third Party, Comprehensive
    case_type: Optional[str] = None  # New, Old/Used
    years: Optional[str] = None  # Age range like "0-5.99", "6.01-99"
    make: Optional[str] = None  # Make filter
    model: Optional[str] = None  # Model filter (e.g., "Super Carry")
    rto_sub_cluster: Optional[str] = None  # Sub-cluster filter (e.g., "HR1", "UK1")
    owner_type: Optional[str] = None  # Corp, Individual
    zd_nzd: Optional[str] = None  # ZD/NZD
    seating_capacity: Optional[str] = None  # Seating capacity override (e.g., "37-999", "18-36")
    city_taxi_meter: Optional[str] = None  # City Taxi Meter flag ("Yes" or None)
    needs_review: bool = False
    review_reason: Optional[str] = None
    raw_condition: str = ""  # Original condition text for debugging


# ============================================================================
# Complex Cell Value Mapping - Pre-built lookup
# ============================================================================

# Global mapping dict - loaded once on first use
_COMPLEX_CELL_VALUE_MAPPING = None


def _load_complex_cell_value_mapping() -> Dict[str, Any]:
    """Load the complex cell value mapping JSON file."""
    global _COMPLEX_CELL_VALUE_MAPPING
    if _COMPLEX_CELL_VALUE_MAPPING is not None:
        return _COMPLEX_CELL_VALUE_MAPPING

    mapping_path = Path(__file__).parent.parent / "config" / "complex_cell_value_mapping.json"
    if not mapping_path.exists():
        print(f"  Warning: complex_cell_value_mapping.json not found at {mapping_path}")
        _COMPLEX_CELL_VALUE_MAPPING = {}
        return _COMPLEX_CELL_VALUE_MAPPING

    with open(mapping_path, 'r') as f:
        data = json.load(f)

    # Remove the _comment key
    data.pop('_comment', None)

    _COMPLEX_CELL_VALUE_MAPPING = data
    print(f"  Loaded complex_cell_value_mapping.json: {len(data)} entries")
    return _COMPLEX_CELL_VALUE_MAPPING


def lookup_mapping(cell_value: str) -> Optional[List[ParsedRule]]:
    """
    Look up a cell value in the complex_cell_value_mapping.json.

    If found, converts the JSON rule definitions into ParsedRule objects.
    Returns None if the value is not in the mapping (caller should fall back to dynamic parsing).

    Args:
        cell_value: The exact cell value string from the CV Grid

    Returns:
        List of ParsedRule objects if found, None if not in mapping
    """
    mapping = _load_complex_cell_value_mapping()

    if cell_value not in mapping:
        return None

    json_rules = mapping[cell_value]
    if not isinstance(json_rules, list):
        return None

    parsed_rules = []
    for jr in json_rules:
        rule = ParsedRule(
            commission_pct=jr.get('commission_pct', 0.0),
            policy_type=jr.get('policy_type'),
            case_type=jr.get('case_type'),
            years=jr.get('years'),
            make=jr.get('make'),
            model=jr.get('model'),
            rto_sub_cluster=jr.get('rto_sub_cluster'),
            owner_type=jr.get('owner_type'),
            zd_nzd=jr.get('zd_nzd'),
            seating_capacity=jr.get('seating_capacity'),
            city_taxi_meter=jr.get('city_taxi_meter'),
            needs_review=jr.get('needs_review', False),
            review_reason=jr.get('review_reason'),
            raw_condition=cell_value,
        )

        # Store extra fields that ParsedRule doesn't have natively
        # These will be read by the processor for special handling
        if jr.get('specific_rto_codes'):
            rule._specific_rto_codes = jr['specific_rto_codes']
        if jr.get('fuel_type'):
            rule._fuel_type = jr['fuel_type']
        if jr.get('city_inclusion'):
            rule._city_inclusion = jr['city_inclusion']
        if jr.get('vehicle_cc'):
            rule._vehicle_cc = jr['vehicle_cc']
        if jr.get('vehicle_sub_type'):
            rule._vehicle_sub_type = jr['vehicle_sub_type']
        if jr.get('select_district'):
            rule._select_district = True
        if jr.get('gross_weight'):
            rule._gross_weight = jr['gross_weight']

        # If years contains comma-separated ranges (e.g., "0-3.99,5.01-99"),
        # split into separate ParsedRule objects — one per range — because
        # the uploader does not support comma-separated years in a single row.
        if rule.years and ',' in str(rule.years):
            year_parts = [y.strip() for y in str(rule.years).split(',') if y.strip()]
            for yp in year_parts:
                import copy
                split_rule = copy.copy(rule)
                split_rule.years = yp
                parsed_rules.append(split_rule)
        else:
            parsed_rules.append(rule)

    return parsed_rules


def normalize_make(make_str: str) -> str:
    """Normalize make name to standard format"""
    make_map = {
        "M&M": "MAHINDRA AND MAHINDRA",
        "MAHINDRA": "MAHINDRA AND MAHINDRA",
        "TATA": "TATA",
        "AL": "ASHOK LEYLAND",
        "ASHOKLEYLAND": "ASHOK LEYLAND",
        "EICHER": "EICHER MOTORS",
        "EITCHER": "EICHER MOTORS",
        "PIAGGIO": "PIAGGIO",
        "BAJAJ": "BAJAJ",
        "MARUTI": "MARUTI",
        "TATAMOTORS": "TATA",
    }
    make_upper = make_str.strip().upper()
    return make_map.get(make_upper, make_str.strip().upper())


def expand_make_with_variations(make: str) -> str:
    """
    Expand make name to include common variations.
    Reference file uses multiple name variations to ensure matching in uploader.

    Examples:
    - "MAHINDRA AND MAHINDRA" -> "Mahindra,MAHINDRA AND MAHINDRA"
    - "MARUTI SUZUKI" -> "Maruti,MARUTI SUZUKI"
    - "EICHER MOTORS" -> "EICHER MOTORS,EICHER"
    NOTE: Simplified - no longer adds extra variations. Each make maps to itself only.
    Kept for backward compatibility with existing call sites.
    """
    if make is None:
        return make
    return make


def parse_combined_makes(make_str: str) -> str:
    """
    Parse semicolon-separated makes into comma-separated normalized format.

    Examples:
    - "ASHOKLEYLAND;TATAMOTORS" -> "ASHOK LEYLAND,TATA MOTORS LTD"
    - "M&M;TATA" -> "MAHINDRA AND MAHINDRA,TATA MOTORS LTD"
    """
    if ';' not in make_str:
        return normalize_make(make_str)

    makes = [normalize_make(m.strip()) for m in make_str.split(';') if m.strip()]
    return ','.join(makes)


def create_exclusion_make(excluded_makes: list, include_bharat_benz: bool = True) -> str:
    """
    Create an exclusion Make string for "Others" condition.

    Args:
        excluded_makes: List of makes to exclude
        include_bharat_benz: Whether to include BHARAT BENZ in exclusion (default True)

    Returns:
        String like "!=MAKE1,MAKE2,BHARAT BENZ"

    Examples:
    - excluded_makes=["TATA MOTORS LTD"] -> "!=TATA MOTORS LTD,BHARAT BENZ"
    - excluded_makes=["MAHINDRA AND MAHINDRA", "TATA MOTORS LTD"] -> "!=MAHINDRA AND MAHINDRA,TATA MOTORS LTD,BHARAT BENZ"
    """
    all_exclusions = list(excluded_makes)
    if include_bharat_benz and "BHARAT BENZ" not in all_exclusions:
        all_exclusions.append("BHARAT BENZ")

    return "!=" + ",".join(all_exclusions)


def extract_percentage(text: str) -> Optional[float]:
    """Extract percentage value from text like '20%' or '20'"""
    # Match patterns like "20%", "20", "0.5%"
    match = re.search(r'(\d+(?:\.\d+)?)\s*%?', text)
    if match:
        return float(match.group(1))
    return None


def parse_years_condition(condition: str) -> Optional[str]:
    """
    Parse age/years condition into standard format.

    Examples:
    - ">=6 yrs" -> "6.01-99"
    - ">5 Yrs" -> "5.01-99"
    - "<=10 yrs" -> "0-10"
    - "1-5 yrs" -> "1-5"
    - "6 - 10 Yrs" -> "6-10"
    - "1-3 yrs" -> "1-3"
    - ">3 yrs" -> "3.01-99"
    - "10+ yrs" -> "10.01-99"
    - "<21 & >40" -> "0-20.99,40.01-99" (compound: less than 21 OR greater than 40)
    - "Old" -> None (handled by case_type)
    """
    condition_lower = condition.lower().strip()

    # Pattern: Compound condition like "<21 & >40" (means age < 21 OR age > 40)
    compound_match = re.search(r'<\s*(\d+)\s*&\s*>\s*(\d+)', condition_lower)
    if compound_match:
        lower = float(compound_match.group(1)) - 0.01
        upper = float(compound_match.group(2)) + 0.01
        return f"0-{lower:.2f},{upper:.2f}-99"

    # Pattern: exactly "0 yrs" / "0 yr" / "0" — brand new vehicle (age = 0)
    match = re.match(r'^0\s*(?:yrs?|years?)?$', condition_lower)
    if match:
        return "0-0"

    # Pattern: <=X yrs (must check BEFORE >= to avoid "=" matching the >= pattern)
    match = re.search(r'<=\s*(\d+)\s*(?:yrs?|years?)?', condition_lower)
    if match:
        end = int(match.group(1))
        return f"0-{end}"

    # Pattern: >=X yrs or >X yrs (use proper regex - not [>>=]+ which matches lone '=')
    match = re.search(r'(?:>=|>)\s*(\d+)\s*(?:yrs?|years?)?', condition_lower)
    if match:
        start = float(match.group(1)) + 0.01
        return f"{start:.2f}-99"

    # Pattern: X+ yrs (e.g., "10+ yrs" means >10 years)
    match = re.search(r'(\d+)\s*\+\s*(?:yrs?|years?)?', condition_lower)
    if match:
        start = float(match.group(1)) + 0.01
        return f"{start:.2f}-99"

    # Pattern: X-Y yrs
    match = re.search(r'(\d+)\s*[-–]\s*(\d+)\s*(?:yrs?|years?)?', condition_lower)
    if match:
        return f"{match.group(1)}-{match.group(2)}"

    # Pattern: <X yrs (strict less than, not <=)
    match = re.search(r'<\s*(\d+)\s*(?:yrs?|years?)?', condition_lower)
    if match:
        end = float(match.group(1)) - 0.01
        return f"0-{end:.2f}"

    return None


def parse_seating_capacity_condition(condition: str, min_seating: int = None) -> Optional[str]:
    """
    Parse seating capacity condition into standard format.

    Args:
        condition: The condition string to parse
        min_seating: Minimum seating capacity for the segment (e.g., 19 for Staff Bus >18)
                    If provided, adjusts range start to be at least this value

    Examples:
    - ">36 stg cap" -> "37-999"
    - "18-36 stg cap" -> "19-36" (if min_seating=19 for Staff Bus)
    - ">36 Stg Cap" -> "37-999"
    - ">36 CC" -> "37-999" (CC = Carrying Capacity)
    - "18-36 Stg Cap" -> "19-36" (if min_seating=19)
    - ">36" (when context is seating) -> "37-999"
    """
    condition_lower = condition.lower().strip()

    # Check if this is a seating capacity condition
    # CC can mean "Carrying Capacity" (seating), not just "Council Call"
    is_seating_condition = (
        'stg' in condition_lower or
        'cap' in condition_lower or
        'seat' in condition_lower or
        # CC followed by nothing or end of string (Carrying Capacity)
        re.search(r'>\s*\d+\s*cc\s*$', condition_lower) or
        re.search(r'\d+\s*[-–]\s*\d+\s*cc\s*$', condition_lower)
    )

    if not is_seating_condition:
        return None

    # Pattern: >X stg cap or >X CC (greater than X)
    match = re.search(r'>\s*(\d+)\s*(?:stg|seat|cc)', condition_lower)
    if match:
        start = int(match.group(1)) + 1
        return f"{start}-999"

    # Pattern: X-Y stg cap or X-Y CC (range)
    match = re.search(r'(\d+)\s*[-–]\s*(\d+)\s*(?:stg|seat|cc)', condition_lower)
    if match:
        start = int(match.group(1))
        end = int(match.group(2))
        # Adjust start if min_seating is specified (e.g., Staff Bus >18 means start at 19)
        if min_seating and start < min_seating:
            start = min_seating
        return f"{start}-{end}"

    # Pattern: <X stg cap or <X CC (less than X)
    match = re.search(r'<\s*(\d+)\s*(?:stg|seat|cc)', condition_lower)
    if match:
        end = int(match.group(1)) - 1
        return f"0-{end}"

    return None


def parse_simple_value(value: str) -> List[ParsedRule]:
    """Parse simple values like '20%', 'No Biz', 'Decline', 'CC'"""
    value_clean = str(value).strip()
    value_upper = value_clean.upper()

    # Handle No Biz / Decline -> 0%
    if value_upper in ['NO BIZ', 'NOBIZ', 'NO-BIZ', 'DECLINE', 'DECLINED']:
        return [ParsedRule(
            commission_pct=0.0,
            raw_condition=value_clean
        )]

    # Handle CC -> needs_review
    if value_upper == 'CC':
        return [ParsedRule(
            commission_pct=0.0,
            needs_review=True,
            review_reason="Council Call (CC)",
            raw_condition=value_clean
        )]

    # Handle simple percentage
    pct = extract_percentage(value_clean)
    if pct is not None:
        return [ParsedRule(
            commission_pct=pct,
            raw_condition=value_clean
        )]

    return []


def parse_policy_split(value: str) -> List[ParsedRule]:
    """
    Parse policy type splits like 'AOTP:25%,Comp:20%'

    Returns list of rules, one per policy type.
    """
    rules = []
    value_clean = str(value).strip()

    # Split by comma
    parts = re.split(r',\s*', value_clean)

    for part in parts:
        part = part.strip()
        if not part:
            continue

        # Check for policy type prefix
        policy_match = re.match(r'(AOTP|TP|Comp|OD\d*)\s*[:\-]?\s*(.+)', part, re.IGNORECASE)
        if policy_match:
            policy_key = policy_match.group(1).upper()
            rest = policy_match.group(2)

            # Map policy type
            policy_type = None
            if policy_key in ['AOTP', 'TP']:
                policy_type = "Third Party"
            elif policy_key in ['COMP']:
                policy_type = "Comprehensive"
            elif policy_key.startswith('OD'):
                policy_type = "Comprehensive"

            # Extract percentage
            pct = extract_percentage(rest)
            if pct is not None:
                rules.append(ParsedRule(
                    commission_pct=pct,
                    policy_type=policy_type,
                    raw_condition=part
                ))

    return rules


def parse_conditional_value(value: str) -> List[ParsedRule]:
    """
    Parse conditional values with various patterns:
    - Age: ">=6 yrs:35%,Others:15%"
    - Make: "M&M:20%,TATA:25%"
    - Case: "New:10%,Old:20%"
    - Complex: "New|TATA:10%,Old|M&M:20%"
    - Sub-cluster: "Old|Kolhapur; Chandrapur:50%"
    - With RTO sub-cluster: ">=3 yrs|TATA|HR1:48%"
    - With Model: ">=3 yrs|Maruti|Super Carry|HR1:48%"
    - Combined makes: "ASHOKLEYLAND;TATAMOTORS:28%"
    - Others exclusion: "M&M:20%,TATA:25%,Others:35%" -> Creates exclusion for Others
    """
    rules = []
    value_clean = str(value).strip()

    # Split by comma followed by a condition pattern (safer split)
    # Pattern: comma followed by something that ends with :percentage
    parts = re.split(r',\s*(?=[^,]*:\d+%?)', value_clean)

    # Known makes list (including variations)
    known_makes = ['TATA', 'TATAMOTORS', 'M&M', 'MAHINDRA', 'AL', 'ASHOKLEYLAND', 'ASHOK LEYLAND',
                   'EICHER', 'EITCHER', 'PIAGGIO', 'BAJAJ', 'MARUTI', 'FORCE', 'SML',
                   'ISUZU', 'SWARAJ', 'BHARAT BENZ', 'DAIMLER', 'VOLVO', 'SCANIA',
                   'AMW', 'MAN', 'ASIA MOTOR WORKS', 'BOLERO']

    # Known RTO sub-cluster codes (including regional codes like UP-East1, UP-West1)
    rto_sub_clusters = ['HR1', 'HR2', 'UK1', 'UK2', 'TN1', 'TN2', 'KA1', 'KA2',
                        'GJ1', 'GJ2', 'MH1', 'MH2', 'UP1', 'UP2', 'RJ1', 'RJ2',
                        'MP1', 'MP2', 'WB1', 'WB2', 'AP1', 'AP2', 'TS1', 'TS2',
                        # Regional sub-clusters (old format)
                        'UP-EAST1', 'UP-WEST1', 'UP-EAST2', 'UP-WEST2',
                        'MH-WEST', 'MH-EAST', 'MH-NORTH', 'MH-SOUTH',
                        'RJ-EAST', 'RJ-WEST', 'MP-EAST', 'MP-WEST',
                        # Feb 26 format: UP1-EAST, UP2-EAST, UP1-WEST, UP2-WEST
                        'UP1-EAST', 'UP2-EAST', 'UP1-WEST', 'UP2-WEST',
                        # Other regional sub-clusters
                        'ASSAM1', 'ASSAM2',
                        # J&K sub-clusters
                        'KASHMIR', 'JAMMU', 'JK1', 'JK2',
                        # NCR sub-clusters (DL vs Non-DL within NCR)
                        'NON-DL', 'DL']

    # Track specified makes for "Others" exclusion logic (use set to avoid duplicates)
    specified_makes = []
    _seen_specified_makes = set()

    def _add_specified_make(make_str: str):
        """Add a make to specified_makes, deduplicating by normalized name."""
        normalized = normalize_make(make_str)
        if normalized not in _seen_specified_makes:
            _seen_specified_makes.add(normalized)
            specified_makes.append(normalized)

    # First pass: identify all specified makes in the cell value
    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Check for semicolon-combined makes
        if ';' in part and ':' in part:
            condition_part = part.rsplit(':', 1)[0]
            for segment in condition_part.split('|'):
                segment = segment.strip()
                if ';' in segment:
                    for m in segment.split(';'):
                        m = m.strip().upper()
                        if m in known_makes or m in ['ASHOKLEYLAND', 'TATAMOTORS']:
                            _add_specified_make(m)
        else:
            # Check for single make conditions
            for segment in part.split('|'):
                segment = segment.strip().upper()
                # Strip the percentage part if present
                if ':' in segment:
                    segment = segment.split(':')[0].strip()
                if segment in known_makes:
                    _add_specified_make(segment)

    for part in parts:
        part = part.strip()
        if not part:
            continue

        rule = ParsedRule(raw_condition=part)
        is_others_condition = False

        # Check for pipe-separated conditions: "New|TATA:10%" or "Old|6 - 10 Yrs:25%"
        if '|' in part:
            # Split by last colon to get value
            if ':' in part:
                condition_part, value_part = part.rsplit(':', 1)
                rule.commission_pct = extract_percentage(value_part) or 0.0
            else:
                condition_part = part
                rule.commission_pct = 0.0

            # Parse pipe-separated conditions
            conditions = condition_part.split('|')
            unrecognized_conditions = []

            for cond in conditions:
                cond = cond.strip()
                cond_upper = cond.upper()

                # Check for policy type (AOTP, TP, Comp)
                if cond_upper in ['AOTP', 'TP']:
                    rule.policy_type = "Third Party"
                elif cond_upper in ['COMP', 'COMPREHENSIVE']:
                    rule.policy_type = "Comprehensive"

                # Check for case type
                elif cond_upper in ['NEW']:
                    rule.case_type = "New"
                elif cond_upper in ['OLD', 'USED', 'RENEWAL']:
                    rule.case_type = "Used,Renewal,Renewal Breakin"

                # Check for semicolon-combined makes (e.g., "ASHOKLEYLAND;TATAMOTORS")
                elif ';' in cond and any(m in cond_upper for m in ['TATA', 'ASHOK', 'LEYLAND', 'MAHINDRA', 'M&M', 'EICHER', 'MARUTI', 'PIAGGIO', 'BAJAJ']):
                    rule.make = parse_combined_makes(cond)

                # Check for single make — accumulate (don't overwrite) to handle TATA|AL|... chains
                elif cond_upper in known_makes:
                    new_make = normalize_make(cond)
                    if rule.make and not rule.make.startswith('!='):
                        rule.make = f"{rule.make},{new_make}"
                    else:
                        rule.make = new_make

                # Check for seating capacity condition (e.g., ">36 stg cap", "18-36 stg cap", ">36 CC")
                # Check this BEFORE years to catch patterns like ">36 CC" which could match years pattern
                elif ('STG' in cond_upper or 'CAP' in cond_upper or 'SEAT' in cond_upper or
                      re.search(r'>\s*\d+\s*CC\s*$', cond_upper) or
                      re.search(r'\d+\s*[-–]\s*\d+\s*CC\s*$', cond_upper)):
                    seating = parse_seating_capacity_condition(cond)
                    if seating:
                        rule.seating_capacity = seating

                # Check for "0 yrs" / "0 yr" — means brand new vehicle (case_type=New, not years)
                elif re.match(r'^0\s*(?:yrs?|years?)?$', cond.strip(), re.IGNORECASE):
                    rule.case_type = "New"

                # Check for years (including X+ pattern like "10+", <= pattern)
                elif 'YRS' in cond_upper or 'YEAR' in cond_upper or re.match(r'[><]=?\s*\d+', cond) or re.match(r'\d+\s*[-–]\s*\d+', cond) or re.match(r'\d+\s*\+', cond):
                    rule.years = parse_years_condition(cond)

                # Check for owner type
                elif cond_upper in ['CORP', 'CORPORATE']:
                    rule.owner_type = "Corporate"
                elif cond_upper in ['INDIVIDUAL', 'IND']:
                    rule.owner_type = "Individual"

                # Check for ZD/NZD
                elif cond_upper in ['ZD']:
                    rule.zd_nzd = "Yes"
                elif cond_upper in ['NZD']:
                    rule.zd_nzd = "No"

                # Check for RTO sub-cluster (HR1, UK1, etc.)
                elif cond_upper in rto_sub_clusters:
                    rule.rto_sub_cluster = cond_upper

                # Check for sub-cluster (contains district/location names with semicolons - not make combinations)
                elif ';' in cond and not any(m in cond_upper for m in ['TATA', 'ASHOK', 'LEYLAND', 'MAHINDRA', 'M&M', 'EICHER', 'MARUTI', 'PIAGGIO', 'BAJAJ']):
                    rule.rto_sub_cluster = cond

                # Check for "Others" keyword - means exclude specified makes
                elif cond_upper == 'OTHERS':
                    is_others_condition = True
                    if specified_makes:
                        rule.make = create_exclusion_make(specified_makes)

                # Check for Select District
                elif 'SELECT DISTRICT' in cond_upper:
                    # This is handled separately by Select District mapper
                    pass

                # Check for City Meter / City Taxi Meter condition
                elif 'CITY METER' in cond_upper or 'CITY TAXI' in cond_upper:
                    rule.city_taxi_meter = "Yes"

                else:
                    # Unrecognized - could be a model name
                    unrecognized_conditions.append(cond)

            # If we have a make and unrecognized conditions, treat as model
            if rule.make and unrecognized_conditions:
                rule.model = ' '.join(unrecognized_conditions)

        else:
            # Simple condition:value pattern
            if ':' in part:
                condition, value_part = part.rsplit(':', 1)
                condition = condition.strip()
                rule.commission_pct = extract_percentage(value_part) or 0.0

                condition_upper = condition.upper()

                # Check for seating capacity condition (e.g., ">36 stg cap", "18-36 stg cap")
                if 'STG' in condition_upper or 'CAP' in condition_upper or 'SEAT' in condition_upper:
                    seating = parse_seating_capacity_condition(condition)
                    if seating:
                        rule.seating_capacity = seating

                # Check for years condition (including <=, >=, >, X+)
                elif 'YRS' in condition_upper or 'YEAR' in condition_upper or '>=' in condition or '>' in condition or '<=' in condition or re.search(r'\d+\s*\+', condition):
                    rule.years = parse_years_condition(condition)

                # Check for semicolon-combined makes (e.g., "ASHOKLEYLAND;TATAMOTORS")
                elif ';' in condition and any(m in condition_upper for m in ['TATA', 'ASHOK', 'LEYLAND', 'MAHINDRA', 'M&M', 'EICHER', 'MARUTI', 'PIAGGIO', 'BAJAJ']):
                    rule.make = parse_combined_makes(condition)

                # Check for make
                elif condition_upper in ['TATA', 'M&M', 'MAHINDRA', 'AL', 'ASHOKLEYLAND', 'EICHER', 'PIAGGIO', 'BAJAJ', 'TATAMOTORS', 'MARUTI', 'BOLERO']:
                    rule.make = normalize_make(condition)

                # Check for RTO sub-cluster (HR1, GJ1, UP1-EAST, etc.) in simple condition
                elif condition_upper in rto_sub_clusters:
                    rule.rto_sub_cluster = condition_upper

                # Check for case type
                elif condition_upper in ['NEW']:
                    rule.case_type = "New"
                elif condition_upper in ['OLD', 'USED']:
                    rule.case_type = "Used,Renewal,Renewal Breakin"

                # Check for "Others" - means exclude specified makes
                elif condition_upper == 'OTHERS':
                    is_others_condition = True
                    if specified_makes:
                        rule.make = create_exclusion_make(specified_makes)

                # Check for policy type
                elif condition_upper in ['AOTP', 'TP']:
                    rule.policy_type = "Third Party"
                elif condition_upper in ['COMP']:
                    rule.policy_type = "Comprehensive"

            else:
                # No colon, might be simple percentage
                pct = extract_percentage(part)
                if pct is not None:
                    rule.commission_pct = pct

        # Keep all rules (including 0% commission - they represent "no business" for specific conditions)
        # If years contains comma-separated ranges, split into separate rules
        if rule.years and ',' in str(rule.years):
            import copy
            year_parts = [y.strip() for y in str(rule.years).split(',') if y.strip()]
            for yp in year_parts:
                split_rule = copy.copy(rule)
                split_rule.years = yp
                rules.append(split_rule)
        else:
            rules.append(rule)

    return rules


def parse_cell_value(value: str) -> List[ParsedRule]:
    """
    Main parser function - parses any cell value into list of rules.

    Two-stage approach:
    1. Look up value in complex_cell_value_mapping.json (pre-built definitions)
    2. Fall back to dynamic parsing if not found in mapping

    Args:
        value: Cell value string from CV Grid

    Returns:
        List of ParsedRule objects
    """
    if value is None or str(value).strip() == '' or str(value).lower() == 'nan':
        return []

    value_clean = str(value).strip()
    value_upper = value_clean.upper()

    # Handle simple cases that don't need mapping lookup
    if value_upper in ['NO BIZ', 'NOBIZ', 'NO-BIZ', 'DECLINE', 'DECLINED']:
        return parse_simple_value(value_clean)

    if value_upper == 'CC':
        return parse_simple_value(value_clean)

    # Check if it's a simple percentage (no conditions) - no need for mapping
    if re.match(r'^\d+(?:\.\d+)?\s*%?$', value_clean):
        return parse_simple_value(value_clean)

    # ============================================================
    # Stage 1: Look up in complex_cell_value_mapping.json
    # ============================================================
    mapped_rules = lookup_mapping(value_clean)
    if mapped_rules is not None:
        return mapped_rules

    # ============================================================
    # Stage 2: Dynamic parsing (fallback for unmapped values)
    # ============================================================

    # Check for policy split pattern (AOTP:X%,Comp:Y%)
    if re.search(r'(AOTP|Comp|TP)[:\-]', value_clean, re.IGNORECASE):
        rules = parse_policy_split(value_clean)
        if rules:
            return rules

    # Check for make-specific pattern (Make:X%)
    if re.search(r'(M&M|TATA|AL|Piaggio|Mahindra|Eicher)[:\-]', value_clean, re.IGNORECASE):
        return parse_conditional_value(value_clean)

    # Check for conditional patterns (condition:value)
    if ':' in value_clean or '|' in value_clean:
        rules = parse_conditional_value(value_clean)
        if rules:
            return rules

    # Fallback: try to extract any percentage
    pct = extract_percentage(value_clean)
    if pct is not None:
        return [ParsedRule(commission_pct=pct, raw_condition=value_clean)]

    # Cannot parse - mark for review
    return [ParsedRule(
        commission_pct=0.0,
        needs_review=True,
        review_reason=f"Cannot parse: {value_clean}",
        raw_condition=value_clean
    )]


def test_parser():
    """Test the parser with various examples"""
    test_cases = [
        "20%",
        "No Biz",
        "Decline",
        "CC",
        "AOTP:25%,Comp:20%",
        ">=6 yrs:35%,Others:15%",
        "M&M:20%",
        "New|TATA:10%,New|Others:25%,Old:10%",
        "1-5 yrs:15%",
        "Old|1 - 3 Yrs|M&M:37%, Old|Others:42%",
        "Piaggio:50%",
        ">5 Yrs:28%",
        "Comp|New|ASHOKLEYLAND;TATAMOTORS|ZD:30%,>5 Yrs:23%",
        ">=6 yrs|Corp:40%",
    ]

    print("Cell Value Parser Test Results")
    print("=" * 80)

    for test in test_cases:
        print(f"\nInput: {test}")
        rules = parse_cell_value(test)
        for i, rule in enumerate(rules):
            print(f"  Rule {i+1}:")
            print(f"    Commission: {rule.commission_pct}%")
            if rule.policy_type:
                print(f"    Policy Type: {rule.policy_type}")
            if rule.case_type:
                print(f"    Case Type: {rule.case_type}")
            if rule.years:
                print(f"    Years: {rule.years}")
            if rule.make:
                print(f"    Make: {rule.make}")
            if rule.owner_type:
                print(f"    Owner Type: {rule.owner_type}")
            if rule.zd_nzd:
                print(f"    ZD/NZD: {rule.zd_nzd}")
            if rule.needs_review:
                print(f"    NEEDS REVIEW: {rule.review_reason}")


if __name__ == "__main__":
    test_parser()
