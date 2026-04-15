"""
Council Call Mapper for CV Grid

Resolves CC (Council Call) cell values to actual commission percentages
using the Council Calls sheet within the CV Grid file.
"""

import pandas as pd
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass


@dataclass
class CouncilCallRule:
    """Represents a Council Call rule"""
    state: str
    tonnage: str  # Vehicle category pattern
    age: str  # Age filter (All, >5, 0-5, etc.)
    transaction: str  # New, OLD, All
    manufacturer: str  # TATA & AL, All, etc.
    model: str  # All, specific exclusions
    rto_location: str  # All, WB1 RTO only, exclusions
    policy_type: str  # Comp, TP, All
    coa_pct: float  # Commission percentage
    status: str  # Continued, Continue, etc.
    fuel_type: str  # All, Electric
    council_call_id: str
    remark: str
    seating_capacity: Optional[str] = None  # Parsed seating capacity from tonnage (e.g., "19-36")


# Tonnage pattern to CV Grid column mapping
TONNAGE_TO_CV_COLUMN = {
    # GCV (Goods Carrying Vehicle) patterns
    "GCVGVW>12TON": "MHCV 12-20T",
    "GCVGVW>12TON <=20": "MHCV 12-20T",
    "GCVGVW>12TON&<=20TON": "MHCV 12-20T",
    "GCVGVW>20TON": "MHCV 20-40T",
    "GCVGVW>20TON&<=40TON": "MHCV 20-40T",
    "GCVGVW>40TON": "MHCV >40T",
    "GCVGVW>43TON": "MHCV >40T",
    "GCVGVW>7.5TON&<=12TON": "LCV 7.5-12T",
    "GCVGVW>3.5TON&<=7.5TON": "LCV 3.5-7.5T",
    # SCV sub-weight variants — must come BEFORE the generic "GCVGVW<=3.5TON" entry
    # so the more specific pattern matches first and prevents cross-weight bleeding.
    # CC rule tonnage examples:
    #   "GCV GVW <=3.5 TON - <=2450KG"  -> normalised: GCVGVW<=3.5TON-<=2450KG
    #   "GCV GVW <=3.5 TON - >2450KG"   -> normalised: GCVGVW<=3.5TON->2450KG
    "GCVGVW<=3.5TON-<=2450KG": "SCV <2450 GVW",
    "GCVGVW<=3.5TON-<=2450": "SCV <2450 GVW",
    "GCVGVW<=3.5TON->2450KG": "SCV >= 2450 GVW",
    "GCVGVW<=3.5TON->2450": "SCV >= 2450 GVW",
    "GCVGVW<=3.5TON": "SCV",
    # PCV (Passenger Carrying Vehicle) patterns
    "PCV(3W)": "PCV 3W",
    "PCV3W": "PCV 3W",
    "PCVCC>18&<=36_STAFFBUS": "Staff Bus >18",
    "PCVCC>18&<=36": "Staff Bus >18",
    "STAFFBUS": "Staff Bus",
    # GCV 3W patterns
    "GCV(3W)": "GCV 3W",
    "GCV3W": "GCV 3W",
}

# Fuel type mapping for PCV/GCV
FUEL_TYPE_CV_COLUMN = {
    "ELECTRIC": "Electric",
    "PETROL/CNG": "Petrol/CNG",
    "PETROL": "Petrol/CNG",
    "CNG": "Petrol/CNG",
}

# Vehicle subtype patterns
VEHICLE_SUBTYPE_PATTERNS = {
    "TANKER": "Tanker",
    "TIPPER": "Tipper",
    "DUMPER": "Tipper",
    "TIPPER/DUMPER": "Tipper",
    "TIPPER-DUMPER": "Tipper",
    "TRUCK": "Truck",
    "TRAILER": "Trailer",
}

# State name normalization - maps to canonical form
# Includes city-to-state mappings for AOTP Grid clusters
STATE_NAME_MAP = {
    # Uttar Pradesh variations
    "UTTARPRADESH": "UTTAR PRADESH",
    "UTTAR PRADESH": "UTTAR PRADESH",
    "UP-EAST": "UTTAR PRADESH",
    "UP-WEST": "UTTAR PRADESH",
    "UPEAST": "UTTAR PRADESH",
    "UPWEST": "UTTAR PRADESH",
    "VARANASI": "UTTAR PRADESH",
    "LUCKNOW": "UTTAR PRADESH",
    "KANPUR": "UTTAR PRADESH",
    "ALLAHABAD": "UTTAR PRADESH",
    # Maharashtra variations
    "MAHARASHTRA": "MAHARASHTRA",
    "MUMBAI": "MAHARASHTRA",
    "PUNE": "MAHARASHTRA",
    "NASHIK": "MAHARASHTRA",
    "NAGPUR": "MAHARASHTRA",
    # West Bengal variations
    "WESTBENGAL": "WEST BENGAL",
    "WEST BENGAL": "WEST BENGAL",
    "KOLKATA": "WEST BENGAL",
    # Tamil Nadu variations
    "TAMILNADU": "TAMIL NADU",
    "TAMIL NADU": "TAMIL NADU",
    "CHENNAI": "TAMIL NADU",  # Chennai is in Tamil Nadu
    "COIMBATORE": "TAMIL NADU",
    # Andhra Pradesh variations
    "ANDHRAPRADESH": "ANDHRA PRADESH",
    "ANDHRA PRADESH": "ANDHRA PRADESH",
    "VIJAYWADA": "ANDHRA PRADESH",
    "VISHAKAPATTNAM": "ANDHRA PRADESH",
    # Telangana variations
    "TELANGANA": "TELANGANA",
    "HYDERABAD": "TELANGANA",
    # Karnataka variations
    "KARNATAKA": "KARNATAKA",
    "BANGALORE": "KARNATAKA",
    "MANGALORE": "KARNATAKA",
    "MYSORE": "KARNATAKA",
    # Kerala variations
    "KERALA": "KERALA",
    "COCHIN": "KERALA",
    # Gujarat variations
    "GUJARAT": "GUJARAT",
    "AHMEDABAD & GANDHINAGAR": "GUJARAT",
    "AHMEDABAD&GANDHINAGAR": "GUJARAT",
    "BARODA": "GUJARAT",
    "SURAT": "GUJARAT",
    "RAJKOT": "GUJARAT",
    "VAPI": "GUJARAT",
    # Rajasthan variations
    "RAJASTHAN": "RAJASTHAN",
    "JAIPUR": "RAJASTHAN",
    # Madhya Pradesh variations
    "MADHYAPRADESH": "MADHYA PRADESH",
    "MADHYA PRADESH": "MADHYA PRADESH",
    "MP-EAST": "MADHYA PRADESH",
    "MP-WEST": "MADHYA PRADESH",
    "INDORE": "MADHYA PRADESH",
    # Himachal Pradesh variations
    "HIMACHALPRADESH": "HIMACHAL PRADESH",
    "HIMACHAL PRADESH": "HIMACHAL PRADESH",
    # Odisha variations
    "ODISHA": "ODISHA",
    "BHUBANESHWAR&CUTTAK": "ODISHA",
    "BHUBANESHWAR & CUTTAK": "ODISHA",
    # Bihar variations
    "BIHAR": "BIHAR",
    "PATNA": "BIHAR",
    # Jharkhand variations
    "JHARKHAND": "JHARKHAND",
    "RANCHI": "JHARKHAND",
    # Assam variations
    "ASSAM": "ASSAM",
    "GUWAHATI": "ASSAM",
    # Punjab variations
    "PUNJAB": "PUNJAB",
    "LUDHIANA": "PUNJAB",
    # Uttarakhand variations
    "UTTARAKHAND": "UTTARAKHAND",
    "DEHRADUN": "UTTARAKHAND",
    # J&K variations
    "JAMMUANDKASHMIR": "JAMMU AND KASHMIR",
    "JAMMU AND KASHMIR": "JAMMU AND KASHMIR",
    "JAMMU&KASHMIR": "JAMMU AND KASHMIR",
    # Union territories
    "ANDAMAN&NICOBAR": "ANDAMAN&NICOBAR",
    "ANDAMAN & NICOBAR": "ANDAMAN&NICOBAR",
    "CHANDIGARH": "CHANDIGARH",
    "GOA": "GOA",
    "DELHI": "DELHI",
    "NCR": "DELHI",
}


class CouncilCallMapper:
    """Maps CC cells to actual commission using Council Calls sheet"""

    def __init__(self, cv_grid_file: str):
        """
        Initialize mapper with CV Grid file.

        Args:
            cv_grid_file: Path to CV Grid Excel file containing Council Calls sheet
        """
        self.cv_grid_file = cv_grid_file
        self.rules: List[CouncilCallRule] = []
        self._load_council_calls()

    def _parse_seating_capacity_from_tonnage(self, tonnage: str) -> Optional[str]:
        """
        Parse seating capacity from tonnage field.

        Examples:
        - "PCV CC >18 & <=36_STAFF BUS" -> "19-36"
        - "PCV CC >36_SCHOOL BUS" -> "37-999"
        - "PCV CC <=17" -> "0-17"

        Returns:
            Seating capacity string (e.g., "19-36") or None if not found
        """
        tonnage_upper = tonnage.upper()

        # Pattern: >X & <=Y or >X&<=Y (range)
        match = re.search(r'>\s*(\d+)\s*&?\s*<=?\s*(\d+)', tonnage_upper)
        if match:
            start = int(match.group(1)) + 1  # >18 means starting from 19
            end = int(match.group(2))
            return f"{start}-{end}"

        # Pattern: >X (greater than X)
        match = re.search(r'CC\s*>\s*(\d+)', tonnage_upper)
        if match:
            start = int(match.group(1)) + 1
            return f"{start}-999"

        # Pattern: <=X (less than or equal to X)
        match = re.search(r'CC\s*<=?\s*(\d+)', tonnage_upper)
        if match:
            end = int(match.group(1))
            return f"0-{end}"

        return None

    def _load_council_calls(self):
        """Load and parse Council Calls sheet. Only Active rules are loaded."""
        try:
            df = pd.read_excel(self.cv_grid_file, sheet_name='CC')
            print(f"Loaded CC sheet with {len(df)} rows")

            skipped_inactive = 0
            for _, row in df.iterrows():
                # Skip non-Active rules
                status = str(row.get('Council Call Status', '')).strip()
                if status.upper() != 'ACTIVE':
                    skipped_inactive += 1
                    continue

                tonnage = str(row.get('Tonnage', '')).strip()
                # Parse seating capacity from tonnage field
                seating_capacity = self._parse_seating_capacity_from_tonnage(tonnage)

                rule = CouncilCallRule(
                    state=str(row.get('State', '')).strip().upper(),
                    tonnage=tonnage,
                    age=str(row.get('Age', 'All')).strip(),
                    transaction=str(row.get('Transaction', 'All')).strip(),
                    manufacturer=str(row.get('Manufacturer', 'All')).strip(),
                    model=str(row.get('Model', 'All')).strip(),
                    rto_location=str(row.get('RTO Location', 'All')).strip(),
                    policy_type=str(row.get('Comp/ TP ', 'All')).strip(),
                    coa_pct=float(row.get('COA%', 0)) if pd.notna(row.get('COA%')) else 0,
                    status=status,
                    fuel_type=str(row.get('Fuel Type', 'All')).strip(),
                    council_call_id=str(row.get('Council call ID', '')).strip(),
                    remark=str(row.get('Remark', '')).strip() if pd.notna(row.get('Remark')) else '',
                    seating_capacity=seating_capacity
                )
                self.rules.append(rule)

            print(f"  Parsed {len(self.rules)} Active Council Call rules (skipped {skipped_inactive} non-Active)")

        except Exception as e:
            print(f"Warning: Could not load Council Calls sheet: {e}")

    def _normalize_state(self, state: str) -> str:
        """Normalize state name for matching"""
        state_upper = state.upper().replace(" ", "")
        for key, val in STATE_NAME_MAP.items():
            if key.replace(" ", "") == state_upper:
                return val
        return state.upper()

    def _parse_tonnage(self, tonnage: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Parse tonnage string to extract CV column and vehicle subtype.

        Returns:
            Tuple of (cv_column_pattern, vehicle_subtype)
        """
        tonnage_upper = tonnage.upper()

        # Find matching CV column
        cv_column = None
        for pattern, col in TONNAGE_TO_CV_COLUMN.items():
            if pattern.upper() in tonnage_upper:
                cv_column = col
                break

        # Find vehicle subtype
        subtype = None
        for pattern, st in VEHICLE_SUBTYPE_PATTERNS.items():
            if pattern in tonnage_upper:
                subtype = st
                break

        return cv_column, subtype

    def _tonnage_matches_cv_column(self, tonnage: str, cv_column: str, rule_fuel_type: str = None) -> Tuple[bool, Optional[str]]:
        """
        Check if a tonnage string (possibly multi-line) matches a CV column.
        Handles inconsistent spacing in tonnage patterns.

        Args:
            tonnage: Raw tonnage string from Council Calls (may contain multiple lines)
            cv_column: CV Grid column name (e.g., "LCV 3.5-7.5T", "MHCV 12-20T Truck")
            rule_fuel_type: Fuel type from the Council Call rule (e.g., "Electric", "All")

        Returns:
            Tuple of (matches, vehicle_subtype_if_found)
        """
        cv_column_upper = cv_column.upper()

        # Split tonnage into lines and check each one
        tonnage_lines = tonnage.replace('\r\n', '\n').replace('\r', '\n').split('\n')

        for line in tonnage_lines:
            line = line.strip()
            if not line:
                continue

            # Normalize: remove all spaces from line for pattern matching
            line_normalized = line.upper().replace(' ', '').replace('&', '&')

            # Check each tonnage pattern
            for pattern, mapped_col in TONNAGE_TO_CV_COLUMN.items():
                pattern_normalized = pattern.upper().replace(' ', '')

                if pattern_normalized in line_normalized:
                    # Pattern matches - check if this matches our target CV column
                    mapped_col_upper = mapped_col.upper()

                    # For PCV/GCV 3W, also check fuel type
                    if "PCV 3W" in mapped_col_upper or "GCV 3W" in mapped_col_upper:
                        # Check if fuel type matches
                        fuel_match = self._fuel_type_matches(cv_column, line, rule_fuel_type)
                        if not fuel_match:
                            continue

                    if mapped_col_upper in cv_column_upper:
                        # Found a matching tonnage! Now check for vehicle subtype
                        subtype = None
                        line_upper = line.upper()
                        for subtype_pattern, subtype_name in VEHICLE_SUBTYPE_PATTERNS.items():
                            if subtype_pattern in line_upper:
                                subtype = subtype_name
                                break

                        # Check if subtype matches CV column (if CV column has subtype)
                        if subtype:
                            if subtype.upper() in cv_column_upper:
                                return True, subtype
                            # Subtype doesn't match - continue checking other lines
                            continue
                        else:
                            # No subtype in rule - matches if CV column also has no subtype
                            # or if we're matching a generic column
                            has_subtype_in_cv = any(
                                st.upper() in cv_column_upper
                                for st in VEHICLE_SUBTYPE_PATTERNS.values()
                            )
                            if not has_subtype_in_cv:
                                return True, None
                            # CV column has subtype but rule doesn't - this is a generic rule
                            # It can match, but with lower priority (handled by caller)
                            return True, None

                    # Also check Staff Bus patterns specifically
                    if "STAFF BUS" in mapped_col_upper and "STAFF BUS" in cv_column_upper:
                        # Check capacity match: Staff Bus >18 needs CC >18
                        if ">18" in cv_column_upper or ">18" in mapped_col_upper:
                            return True, None

                    # This tonnage pattern matched the line but targets a different
                    # CV column category. Stop checking less-specific patterns for this
                    # line — prevents e.g. "GCVGVW<=3.5TON" (SCV generic) from matching
                    # after "GCVGVW<=3.5TON->2450KG" already identified the line as
                    # belonging to "SCV >= 2450 GVW".
                    break

        return False, None

    def _fuel_type_matches(self, cv_column: str, tonnage_line: str, rule_fuel_type: str) -> bool:
        """
        Check if the fuel type in CV column matches the Council Call rule.

        Args:
            cv_column: CV Grid column name (e.g., "PCV 3W Electric", "PCV 3W Petrol/CNG Old")
            tonnage_line: Tonnage line from Council Call
            rule_fuel_type: Fuel type from Council Call rule

        Returns:
            True if fuel types match
        """
        cv_column_upper = cv_column.upper()
        tonnage_upper = tonnage_line.upper()
        rule_fuel_upper = (rule_fuel_type or "").upper()

        # Check if CV column has specific fuel type
        cv_has_electric = "ELECTRIC" in cv_column_upper
        cv_has_petrol_cng = "PETROL" in cv_column_upper or "CNG" in cv_column_upper

        # Check if tonnage line specifies fuel type
        tonnage_has_electric = "_ELECTRIC" in tonnage_upper or "ELECTRIC" in tonnage_upper

        # If CV column is Electric, rule must be Electric
        if cv_has_electric:
            return tonnage_has_electric or rule_fuel_upper == "ELECTRIC"

        # If CV column is Petrol/CNG, rule must NOT be Electric (unless All)
        if cv_has_petrol_cng:
            if tonnage_has_electric:
                return False  # Electric rule won't match Petrol/CNG column
            return True  # Non-electric rule matches Petrol/CNG

        # CV column doesn't specify fuel type - any rule matches
        return True

    def _parse_age(self, age_str: str) -> Tuple[Optional[float], Optional[float]]:
        """
        Parse age string to min/max years.

        Returns:
            Tuple of (min_years, max_years) or (None, None) for All
        """
        age_str = str(age_str).strip().lower()

        if age_str in ['all', 'nan', '']:
            return None, None

        # >5 years, >5, >5 yrs
        match = re.search(r'>\s*(\d+)', age_str)
        if match:
            return float(match.group(1)) + 0.01, 99

        # 0-5 years, 0-5 yrs
        match = re.search(r'(\d+)\s*[-–]\s*(\d+)', age_str)
        if match:
            return float(match.group(1)), float(match.group(2))

        # 10+ Yrs
        match = re.search(r'(\d+)\s*\+', age_str)
        if match:
            return float(match.group(1)), 99

        return None, None

    def _matches_manufacturer(self, rule_mfr: str, make: str = None) -> bool:
        """Check if manufacturer matches"""
        rule_mfr_upper = rule_mfr.upper()

        if rule_mfr_upper in ['ALL', 'NAN', '']:
            return True

        if not make:
            return True  # No make filter, match all

        make_upper = make.upper()

        # Check common patterns
        if 'TATA' in rule_mfr_upper and 'TATA' in make_upper:
            return True
        if ('AL' in rule_mfr_upper or 'ASHOK' in rule_mfr_upper) and 'ASHOK' in make_upper:
            return True
        if 'TATA & AL' in rule_mfr_upper:
            if 'TATA' in make_upper or 'ASHOK' in make_upper:
                return True

        return False

    def _matches_policy_type(self, rule_policy_type: str, requested_policy_type: str = None) -> bool:
        """
        Check if a CC rule's Comp/TP field is compatible with the requested policy type.

        CC field values: 'All', 'Comp', 'Comprehensive', 'GCV TP', 'AOTP'
        Requested: 'Comprehensive', 'Third Party', or None (match all)

        Returns:
            True if the rule is compatible with the requested policy type.
        """
        if not requested_policy_type:
            return True  # No filter requested — all rules match

        rule_pt = str(rule_policy_type).strip().upper() if rule_policy_type else 'ALL'
        if rule_pt in ('ALL', 'NAN', ''):
            return True  # Rule applies to all policy types

        req_upper = requested_policy_type.strip().upper()

        if req_upper in ('COMPREHENSIVE', 'COMP'):
            # Comprehensive request matches rules with Comp/Comprehensive
            return rule_pt in ('COMP', 'COMPREHENSIVE')
        elif req_upper in ('THIRD PARTY', 'TP', 'GCV TP', 'AOTP'):
            # TP request matches rules with GCV TP/AOTP/TP
            return 'TP' in rule_pt or rule_pt == 'AOTP'
        return True  # Unknown policy type — don't filter

    def _matches_transaction(self, rule_txn: str, case_type: str = None) -> bool:
        """Check if transaction/case type matches"""
        rule_txn_upper = rule_txn.upper()

        if rule_txn_upper in ['ALL', 'NAN', '']:
            return True

        if not case_type:
            return True

        case_upper = case_type.upper()

        # Use token-based matching to avoid 'NEW' matching as substring of 'RENEWAL'.
        # Split case_type on commas and spaces to get individual tokens.
        case_tokens = set(t.strip() for t in case_upper.replace(',', ' ').split() if t.strip())

        if 'NEW' in rule_txn_upper:
            # 'New' case_type token is exactly 'NEW' (not 'RENEWAL')
            if 'NEW' in case_tokens:
                return True
        if 'OLD' in rule_txn_upper:
            if any(x in case_tokens for x in ['USED', 'RENEWAL', 'BREAKIN', 'OLD']):
                return True

        return 'ALL' in rule_txn_upper

    def _is_rule_expired(self, status: str, reference_date: str = "Feb 2026") -> bool:
        """
        Check if a Council Call rule has expired.

        Args:
            status: Council Call Status string (e.g., "Continue till 31st May'25")
            reference_date: Reference date for comparison (default: Feb 2026)

        Returns:
            True if rule is expired, False otherwise
        """
        status_lower = status.lower()

        # Extract month and year from status
        # Patterns: "till 31st May'25", "till May'25", "till 31 May 2025"
        month_map = {
            'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
            'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
        }

        # Reference: Feb 2026 = month 2, year 2026
        ref_month = 2
        ref_year = 2026

        for month_name, month_num in month_map.items():
            if month_name in status_lower:
                # Found month, now find year after the month name
                # Patterns: "May'25", "May 2025", "May'2025"
                month_pos = status_lower.find(month_name)
                after_month = status_lower[month_pos + len(month_name):]

                # Look for year pattern after month: '25, 2025, '2025
                year_match = re.search(r"'?(\d{2,4})", after_month)
                if year_match:
                    year = int(year_match.group(1))
                    if year < 100:
                        year += 2000  # Convert '25 to 2025

                    # Compare with reference date
                    if year < ref_year:
                        return True
                    elif year == ref_year and month_num < ref_month:
                        return True

                break

        return False

    def find_matching_rules(
        self,
        rto_cluster: str,
        cv_column: str,
        make: str = None,
        years: str = None,
        case_type: str = None,
        policy_type: str = None
    ) -> List[Tuple[CouncilCallRule, int]]:
        """
        Find all matching Council Call rules.

        Args:
            rto_cluster: RTO cluster name (e.g., "WEST BENGAL", "HARYANA")
            cv_column: CV Grid column name (e.g., "MHCV 12-20T Tanker")
            make: Make filter (e.g., "TATA MOTORS LTD")
            years: Age range (e.g., "3.01-99")
            case_type: Case type (e.g., "New", "Used")
            policy_type: Policy type (e.g., "Comprehensive", "Third Party")

        Returns:
            List of (rule, match_score) tuples, sorted by score descending
        """
        matches = []
        rto_clean = self._normalize_state(rto_cluster)
        cv_column_upper = cv_column.upper()

        # Parse years for age matching
        year_min, year_max = None, None
        if years:
            parts = years.split('-')
            if len(parts) == 2:
                try:
                    year_min = float(parts[0])
                    year_max = float(parts[1])
                except ValueError:
                    pass

        for rule in self.rules:
            score = 0

            # Match state
            rule_state = self._normalize_state(rule.state)
            if rule_state != rto_clean:
                # Try partial match
                if rto_clean not in rule_state and rule_state not in rto_clean:
                    continue
                score += 3
            else:
                score += 5

            # Match tonnage/vehicle category using improved multi-line matching
            tonnage_matches, matched_subtype = self._tonnage_matches_cv_column(rule.tonnage, cv_column, rule.fuel_type)
            if not tonnage_matches:
                continue  # CV column must match
            score += 5

            # Add score for subtype match
            if matched_subtype:
                score += 3  # Explicit subtype match

            # Match manufacturer
            if not self._matches_manufacturer(rule.manufacturer, make):
                continue
            if make and 'ALL' not in rule.manufacturer.upper():
                score += 2

            # Match transaction/case type
            if not self._matches_transaction(rule.transaction, case_type):
                continue
            if case_type and 'ALL' not in rule.transaction.upper():
                score += 1

            # Match age
            rule_min, rule_max = self._parse_age(rule.age)
            if rule_min is not None and year_min is not None:
                # Check if age ranges overlap
                if year_max < rule_min or year_min > rule_max:
                    continue  # Age doesn't match
                score += 2
            elif rule_min is not None:
                # Rule has age restriction but no years provided
                score -= 1  # Lower priority

            # Non-Active rules are already filtered out during loading.
            # No additional status-based scoring needed here.

            # Match policy type (Comp/TP).
            # When caller provides a specific policy_type, filter out incompatible rules
            # and boost score for matching specific rules.
            if policy_type:
                if not self._matches_policy_type(rule.policy_type, policy_type):
                    continue  # Rule's Comp/TP doesn't match what caller needs
                rule_pt = str(rule.policy_type).strip().upper() if rule.policy_type else 'ALL'
                if rule_pt not in ('ALL', 'NAN', ''):
                    score += 2  # Specific policy type match → higher confidence

            matches.append((rule, score))

        # Sort by score descending
        matches.sort(key=lambda x: x[1], reverse=True)
        return matches

    def resolve_cc(
        self,
        rto_cluster: str,
        cv_column: str,
        make: str = None,
        years: str = None,
        case_type: str = None,
        policy_type: str = None
    ) -> Tuple[float, str, Optional[CouncilCallRule]]:
        """
        Resolve CC cell to actual commission.

        Returns:
            Tuple of (commission_pct, status, matched_rule)
            Status: "resolved", "needs_review", "not_found"
        """
        matches = self.find_matching_rules(
            rto_cluster, cv_column, make, years, case_type, policy_type
        )

        if not matches:
            return 0.0, "not_found", None

        best_rule, best_score = matches[0]

        # If score is high enough, use the rule
        if best_score >= 10:
            commission = round(best_rule.coa_pct * 100)  # Convert 0.45 to 45% (rounded)
            return commission, "resolved", best_rule

        # If multiple rules with similar scores, mark as needs_review
        if len(matches) > 1 and matches[1][1] >= best_score - 2:
            return 0.0, "needs_review", best_rule

        # Low confidence match
        commission = round(best_rule.coa_pct * 100)
        return commission, "needs_review", best_rule


    def cc_rule_to_years_casetype(self, rule: 'CouncilCallRule') -> Tuple[Optional[str], Optional[str]]:
        """
        Convert a CouncilCallRule's age / transaction to ParsedRule years and case_type.

        Examples:
            Age=0,  Transaction=NEW  -> (None, 'New')
            Age=0,  Transaction=OLD  -> (None, 'Used,Renewal,Renewal Breakin')
            Age=>5, Transaction=OLD  -> ('5.01-99', 'Used,Renewal,Renewal Breakin')
            Age=1-5,Transaction=OLD  -> ('1-5',     'Used,Renewal,Renewal Breakin')
            Age=All,Transaction=All  -> (None, None)

        Returns:
            Tuple of (years, case_type) — either may be None.
        """
        age = str(rule.age).strip().lower()
        txn = str(rule.transaction).strip().upper()

        # Explicit NEW transaction = brand new vehicle
        if txn == 'NEW':
            return None, 'New'

        # Age=0 means "no age restriction" — follow Transaction to determine case_type.
        # e.g. Age=0, Transaction=OLD = "all old/renewal vehicles, no minimum age"
        # Do NOT treat Age=0 as 'New' when Transaction explicitly says OLD/USED/RENEWAL.
        if age in ('0', '0.0'):
            if 'OLD' in txn or 'USED' in txn or 'RENEWAL' in txn:
                return None, 'Used,Renewal,Renewal Breakin'
            return None, 'New'

        # Parse numeric age range
        min_age, max_age = self._parse_age(rule.age)

        if min_age is None:
            # "All" ages — restrict by transaction only
            if 'OLD' in txn or 'USED' in txn or 'RENEWAL' in txn:
                return None, 'Used,Renewal,Renewal Breakin'
            return None, None

        # Build years string
        # Open-ended ranges (e.g., ">5 yrs") have max_age=99 from _parse_age().
        # Bounded ranges (e.g., "6-10 yrs") have a specific max_age like 10.
        # Only use open-ended format for truly open-ended input.
        if max_age >= 99:
            years = f"{round(min_age, 2)}-99"
        else:
            years = f"{int(min_age)}-{int(max_age)}"

        # Derive case_type from transaction
        if 'OLD' in txn or 'USED' in txn or 'RENEWAL' in txn:
            case_type = 'Used,Renewal,Renewal Breakin'
        else:
            case_type = None

        return years, case_type

    def resolve_cc_all_rates(
        self,
        rto_cluster: str,
        cv_column: str,
        make: str = None,
        case_type: str = None,
        policy_type: str = None,
    ) -> List[Tuple[float, str, Optional['CouncilCallRule']]]:
        """
        Return ALL distinct commission rate / age combinations for a CC cell.

        Unlike resolve_cc() which returns only the single best match, this method
        returns one entry per distinct (age, transaction, coa_pct) combination so
        that callers can generate age-split rows (e.g. New=21%, 1-5yrs=15%, >5yrs=21%).

        Returns:
            List of (commission_pct, status, rule) tuples where status is one of:
                'resolved'    — high-confidence match
                'needs_review'— low-confidence match
                'not_found'   — no matching rule found
        """
        all_matches = self.find_matching_rules(
            rto_cluster, cv_column, make, years=None, case_type=case_type,
            policy_type=policy_type
        )

        if not all_matches:
            return [(0.0, 'not_found', None)]

        best_score = all_matches[0][1]

        # Very low confidence — fall back to single needs_review result
        if best_score < 8:
            return [(0.0, 'needs_review', all_matches[0][0])]

        # Collect distinct (age, transaction, rounded_commission, policy_type, rto_location) combinations
        # policy_type and rto_location are included so that rules for the same commission rate
        # but different Comp/TP restriction or different location restriction are kept separate
        # (e.g., MH 35% TP-only for "ALL Except..." vs 35% TP-only for "Pune All RTO")
        seen_keys: set = set()
        results: List[Tuple[float, str, 'CouncilCallRule']] = []

        for rule, score in all_matches:
            # Stop once scores drop far below the best (rules are sorted descending)
            if score < best_score - 3:
                break

            key = (
                str(rule.age).strip().lower(),
                str(rule.transaction).strip().upper(),
                round(rule.coa_pct * 100),
                str(rule.policy_type).strip().upper(),
                str(rule.rto_location).strip().upper(),
            )
            if key not in seen_keys:
                seen_keys.add(key)
                commission = round(rule.coa_pct * 100)
                status = 'resolved' if score >= 10 else 'needs_review'
                results.append((commission, status, rule))

        return results if results else [(0.0, 'not_found', None)]

    def parse_rto_location(self, rto_location: str) -> Tuple[str, List[str]]:
        """
        Parse rto_location field into a mode and city/district list.

        Examples:
            "ALL"                                       -> ('all', [])
            "ALL Except Cuddapah/Chittoor/Amlapuram"   -> ('exclude', ['Cuddapah', 'Chittoor', 'Amlapuram'])
            "ALL Except Beed/Latur/Osmanabad"           -> ('exclude', ['Beed', 'Latur', 'Osmanabad'])
            "WB1 RTO only"                              -> ('include', ['WB1 RTO only'])

        Returns:
            Tuple of (mode, city_list) where:
                - ('all', [])         — no restriction, applies to all cluster RTOs
                - ('exclude', [...])  — all cluster RTOs except listed cities/districts
                - ('include', [...])  — only listed cities/districts
        """
        if not rto_location or str(rto_location).strip().upper() in ('ALL', 'NAN', ''):
            return 'all', []

        loc = str(rto_location).strip()
        loc_upper = loc.upper()

        if 'EXCEPT' in loc_upper:
            except_idx = loc_upper.index('EXCEPT')
            excluded_part = loc[except_idx + len('EXCEPT'):].strip()
            cities = [c.strip() for c in re.split(r'[/,\n]', excluded_part) if c.strip()]
            return 'exclude', cities

        cities = [c.strip() for c in re.split(r'[/,\n]', loc) if c.strip()]
        if cities:
            return 'include', cities

        return 'all', []


def test_council_call_mapper():
    """Test the Council Call mapper"""
    base_dir = Path(__file__).parent.parent
    cv_grid_file = base_dir / "input" / "CV Grid_April 26_Old Format.xlsx"

    mapper = CouncilCallMapper(str(cv_grid_file))

    print("\n" + "=" * 80)
    print("Council Call Mapper Test")
    print("=" * 80)

    # Test cases
    test_cases = [
        ("WEST BENGAL", "MHCV 12-20T Tanker", "TATA MOTORS LTD", None, None),
        ("WEST BENGAL", "MHCV 12-20T Tipper", "ASHOK LEYLAND", None, None),
        ("WEST BENGAL", "MHCV 20-40T Truck", "TATA MOTORS LTD", "6-10", "Used"),
        ("ANDAMAN&NICOBAR", "MHCV 12-20T Tanker", "TATA MOTORS LTD", "6-10", None),
        ("UTTARAKHAND", "MHCV 12-20T Truck", None, "6-10", "Used"),
    ]

    for rto, cv_col, make, years, case_type in test_cases:
        print(f"\nQuery: {rto} | {cv_col} | Make={make} | Years={years} | Case={case_type}")
        commission, status, rule = mapper.resolve_cc(rto, cv_col, make, years, case_type)
        print(f"  Commission: {commission}%")
        print(f"  Status: {status}")
        if rule:
            print(f"  Matched Rule: {rule.council_call_id}")
            print(f"  Rule Details: {rule.tonnage[:50]}... | Age={rule.age} | Mfr={rule.manufacturer}")


if __name__ == "__main__":
    test_council_call_mapper()
