"""
RTO Cluster to RTO Codes Mapper

Maps CV Grid RTO Cluster names to individual RTO codes using the RTO Code master file.
Implements mutually exclusive RTO code sets - city RTOs are excluded from parent state RTOs.
"""

import pandas as pd
from pathlib import Path
from typing import Dict, List, Tuple, Set


# Manual mapping for clusters that don't match directly
# NOTE: Do NOT map cities to parent states here - they should remain separate
RTO_CLUSTER_MANUAL_MAPPING = {
    # Exact name mismatches (state name variations only)
    "ANDHRAPRADESH": "ANDHRA PRADESH",
    "ARUNACHALPRADESH": "ARUNACHAL PRADESH",
    "HIMACHALPRADESH": "HIMACHAL PRADESH",
    "MADHYAPRADESH": "MADHYA PRADESH",
    "WESTBENGAL": "WEST BENGAL",
    "TAMILNADU": "TAMIL NADU",
    "JAMMU&KASHMIR": "JAMMU AND KASHMIR",
    "JAMMUANDKASHMIR": "JAMMU AND KASHMIR",
    "CHHATTISGARH": "CHATTISGARH",

    # City name variations (city to city, not city to state)
    "VISHAKAPATTNAM": "VISAKHAPATNAM",
    "AHMEDABAD & GANDHINAGAR": "AHMEDABAD",
    "BARODA": "VADODARA",
}


# City-State mapping: Which cities belong to which states
# Used to create mutually exclusive RTO code sets
# When getting RTOs for a state, RTOs of its cities will be EXCLUDED
CITY_STATE_MAPPING = {
    "ANDHRA PRADESH": ["VISAKHAPATNAM", "VIJAYWADA"],
    "ASSAM": ["GUWAHATI"],
    "BIHAR": ["PATNA"],
    "GUJARAT": ["AHMEDABAD", "VADODARA", "RAJKOT", "SURAT", "VAPI"],
    "JHARKHAND": ["RANCHI"],
    "KARNATAKA": ["BANGALORE", "MANGALORE", "MYSORE"],
    "KERALA": ["COCHIN"],
    "MADHYA PRADESH": ["INDORE"],
    "MAHARASHTRA": ["MUMBAI", "NAGPUR", "NASHIK", "PUNE"],
    "ODISHA": ["BHUBANESHWAR&CUTTAK"],
    "PUNJAB": ["LUDHIANA", "CHANDIGARH"],
    "RAJASTHAN": ["JAIPUR"],
    "TAMIL NADU": ["CHENNAI", "COIMBATORE"],
    "TELANGANA": ["HYDERABAD"],
    "UP-EAST": ["ALLAHABAD", "KANPUR", "LUCKNOW", "VARANASI"],
    "UTTARAKHAND": ["DEHRADUN"],
    "WEST BENGAL": ["KOLKATA"],
}

# RTO code cluster overrides.
# The RTO master maps DD02, DD03 (Daman & Diu) to GUJARAT,
# but in the CV Grid, VAPI is a separate city cluster under GUJARAT.
# These codes should belong to VAPI, not the generic GUJARAT pool.
RTO_CLUSTER_OVERRIDES = {
    "DD02": "VAPI",   # Diu
    "DD03": "VAPI",   # Daman
}


# Special cases: Andaman & Nicobar uses West Bengal codes but should be excluded from WB
SPECIAL_CLUSTER_MAPPING = {
    "ANDAMAN&NICOBAR": {
        "rto_prefix": ["AN"],  # AN01, AN02 etc
        "exclude_from": "WEST BENGAL"  # These codes are in WB RTO master but separate cluster
    }
}


class RTOMapper:
    """Maps RTO Cluster names to RTO codes with mutually exclusive city/state handling"""

    def __init__(self, rto_master_file: str):
        """
        Initialize mapper with RTO master file.

        Args:
            rto_master_file: Path to the RTO Code master Excel file
        """
        self.rto_df = pd.read_excel(rto_master_file)
        self._build_cluster_to_codes_map()
        self._apply_cluster_overrides()
        self._build_city_state_exclusions()

    def _build_cluster_to_codes_map(self):
        """Build mapping from PO GRID MAPPING and RTO_CITY to list of RTO codes"""
        self.cluster_to_codes: Dict[str, List[str]] = {}
        self.city_to_codes: Dict[str, List[str]] = {}  # Additional mapping from RTO_CITY

        # Normalize RTO_CODE column to uppercase (handles typos like 'Gj17' -> 'GJ17')
        self.rto_df['RTO_CODE'] = self.rto_df['RTO_CODE'].apply(
            lambda x: str(x).strip().upper() if pd.notna(x) else x
        )

        # Group by PO GRID MAPPING (primary mapping — renamed from 'GRID MAPPING' in Feb master)
        mapping_col = 'PO GRID MAPPING'
        for cluster, group in self.rto_df.groupby(mapping_col):
            if pd.notna(cluster) and str(cluster).strip().upper() != 'INVALID':
                cluster_upper = str(cluster).strip().upper()
                # Normalize spacing: "BHUBANESHWAR & CUTTAK" -> "BHUBANESHWAR&CUTTAK"
                cluster_upper = cluster_upper.replace(" & ", "&")
                codes = group['RTO_CODE'].dropna().unique().tolist()
                self.cluster_to_codes[cluster_upper] = sorted(set(codes))

        # Also build city mapping from RTO_CITY column for cities not in GRID MAPPING
        # This handles cases like GUWAHATI (in RTO_CITY but mapped to ASSAM in GRID MAPPING)
        for city, group in self.rto_df.groupby('RTO_CITY'):
            if pd.notna(city):
                city_upper = str(city).strip().upper()
                # Only add if not already in cluster_to_codes (don't override state-level)
                if city_upper not in self.cluster_to_codes:
                    codes = group['RTO_CODE'].dropna().unique().tolist()
                    self.city_to_codes[city_upper] = sorted(set(codes))

        print(f"Built RTO mapping for {len(self.cluster_to_codes)} clusters, {len(self.city_to_codes)} cities")

    def _apply_cluster_overrides(self):
        """
        Apply RTO_CLUSTER_OVERRIDES: move RTO codes from their current cluster
        to the correct cluster as specified in the overrides.
        Must be called after _build_cluster_to_codes_map and before _build_city_state_exclusions.
        """
        if not RTO_CLUSTER_OVERRIDES:
            return

        moves = 0
        for rto_code, target_cluster in RTO_CLUSTER_OVERRIDES.items():
            target_upper = target_cluster.upper()

            # Remove from current cluster (in cluster_to_codes)
            for cluster, codes in self.cluster_to_codes.items():
                if rto_code in codes:
                    codes.remove(rto_code)
                    break

            # Remove from city_to_codes as well
            for city, codes in self.city_to_codes.items():
                if rto_code in codes:
                    codes.remove(rto_code)
                    break

            # Add to target cluster
            if target_upper in self.cluster_to_codes:
                if rto_code not in self.cluster_to_codes[target_upper]:
                    self.cluster_to_codes[target_upper].append(rto_code)
                    self.cluster_to_codes[target_upper].sort()
            elif target_upper in self.city_to_codes:
                if rto_code not in self.city_to_codes[target_upper]:
                    self.city_to_codes[target_upper].append(rto_code)
                    self.city_to_codes[target_upper].sort()
            else:
                # Target cluster doesn't exist yet - create it
                self.cluster_to_codes[target_upper] = [rto_code]

            moves += 1

        print(f"Applied {moves} RTO cluster overrides")

    def _build_city_state_exclusions(self):
        """
        Build exclusion mapping - for each state, collect RTOs of its cities.
        When getting RTOs for a state, these city RTOs will be excluded.
        """
        self.state_exclusions: Dict[str, Set[str]] = {}

        for state, cities in CITY_STATE_MAPPING.items():
            state_upper = state.upper()
            excluded_rtos: Set[str] = set()

            for city in cities:
                city_upper = city.upper()

                # Get city RTOs from cluster mapping (GRID MAPPING)
                if city_upper in self.cluster_to_codes:
                    excluded_rtos.update(self.cluster_to_codes[city_upper])

                # Also check city_to_codes mapping (RTO_CITY column)
                if city_upper in self.city_to_codes:
                    excluded_rtos.update(self.city_to_codes[city_upper])

                # Also check name variations
                for variant, normalized in RTO_CLUSTER_MANUAL_MAPPING.items():
                    if normalized.upper() == city_upper:
                        if variant in self.cluster_to_codes:
                            excluded_rtos.update(self.cluster_to_codes[variant])
                        if variant in self.city_to_codes:
                            excluded_rtos.update(self.city_to_codes[variant])

            if excluded_rtos:
                self.state_exclusions[state_upper] = excluded_rtos

        # Handle special cases (e.g., Andaman & Nicobar)
        for cluster, config in SPECIAL_CLUSTER_MAPPING.items():
            exclude_from = config.get("exclude_from", "").upper()
            rto_prefixes = config.get("rto_prefix", [])

            if exclude_from and rto_prefixes:
                # Find all RTOs with these prefixes
                special_rtos = set()
                for prefix in rto_prefixes:
                    for rto in self.rto_df['RTO_CODE'].dropna().unique():
                        if str(rto).startswith(prefix):
                            special_rtos.add(rto)

                if special_rtos:
                    if exclude_from not in self.state_exclusions:
                        self.state_exclusions[exclude_from] = set()
                    self.state_exclusions[exclude_from].update(special_rtos)

                    # Also add these RTOs to cluster_to_codes for the special cluster itself
                    cluster_upper = cluster.upper()
                    if cluster_upper not in self.cluster_to_codes:
                        self.cluster_to_codes[cluster_upper] = sorted(special_rtos)

        # Print summary
        total_exclusions = sum(len(rtos) for rtos in self.state_exclusions.values())
        print(f"Built city-state exclusions: {len(self.state_exclusions)} states, {total_exclusions} RTOs excluded")

    def normalize_cluster_name(self, cluster_name: str) -> str:
        """
        Normalize cluster name to match RTO master format.

        Args:
            cluster_name: Cluster name from CV Grid

        Returns:
            Normalized cluster name
        """
        if not cluster_name:
            return ""

        cluster_clean = str(cluster_name).strip().upper()

        # Normalize " & " -> "&" to match our internal keys (e.g., BHUBANESHWAR&CUTTAK)
        cluster_clean = cluster_clean.replace(" & ", "&")

        # Remove spaces for matching
        cluster_nospace = cluster_clean.replace(" ", "").replace("&", "AND")

        # Check manual mapping first
        if cluster_clean in RTO_CLUSTER_MANUAL_MAPPING:
            return RTO_CLUSTER_MANUAL_MAPPING[cluster_clean].upper()

        # Try direct match
        if cluster_clean in self.cluster_to_codes:
            return cluster_clean

        # Try without spaces
        for mapped_cluster in self.cluster_to_codes.keys():
            if mapped_cluster.replace(" ", "") == cluster_nospace:
                return mapped_cluster

        # Return as-is if no mapping found
        return cluster_clean

    def get_rto_codes(self, cluster_name: str, apply_exclusions: bool = True) -> Tuple[List[str], str]:
        """
        Get RTO codes for a given cluster name with mutually exclusive handling.

        For states with separate city clusters (e.g., ASSAM with GUWAHATI),
        the city RTOs are excluded from the state RTOs to create mutually exclusive sets.

        Args:
            cluster_name: Cluster name from CV Grid
            apply_exclusions: Whether to apply city-state exclusions (default: True)

        Returns:
            Tuple of (list of RTO codes, status)
            Status: "matched", "not_found"
        """
        if not cluster_name or pd.isna(cluster_name):
            return [], "not_found"

        normalized = self.normalize_cluster_name(cluster_name)
        original_cluster = cluster_name.upper().strip()

        # Find matching cluster - check cluster_to_codes first, then city_to_codes
        matched_cluster = None
        is_city = False

        if normalized in self.cluster_to_codes:
            matched_cluster = normalized
        elif normalized in self.city_to_codes:
            matched_cluster = normalized
            is_city = True
        else:
            # Try fuzzy matching in cluster_to_codes
            for mapped_cluster in self.cluster_to_codes.keys():
                if normalized in mapped_cluster or mapped_cluster in normalized:
                    matched_cluster = mapped_cluster
                    break

            # If not found, try fuzzy matching in city_to_codes
            if not matched_cluster:
                for mapped_city in self.city_to_codes.keys():
                    if normalized in mapped_city or mapped_city in normalized:
                        matched_cluster = mapped_city
                        is_city = True
                        break

        if not matched_cluster:
            return [], "not_found"

        # Get base RTO codes
        if is_city:
            rto_codes = set(self.city_to_codes[matched_cluster])
        else:
            rto_codes = set(self.cluster_to_codes[matched_cluster])

        # Apply exclusions for states (exclude city RTOs) - only for non-city lookups
        if apply_exclusions and not is_city and matched_cluster in self.state_exclusions:
            excluded = self.state_exclusions[matched_cluster]
            original_count = len(rto_codes)
            rto_codes = rto_codes - excluded
            if len(rto_codes) < original_count:
                # Log exclusion info (can be helpful for debugging)
                pass  # print(f"  {matched_cluster}: excluded {original_count - len(rto_codes)} city RTOs")

        return sorted(rto_codes), "matched"

    def get_exclusion_info(self, cluster_name: str) -> Dict:
        """
        Get information about what RTOs would be excluded for a cluster.

        Args:
            cluster_name: Cluster name

        Returns:
            Dict with exclusion details
        """
        normalized = self.normalize_cluster_name(cluster_name)

        info = {
            "cluster": normalized,
            "has_exclusions": normalized in self.state_exclusions,
            "excluded_count": 0,
            "excluded_rtos": [],
            "cities": []
        }

        if normalized in self.state_exclusions:
            info["excluded_rtos"] = sorted(self.state_exclusions[normalized])
            info["excluded_count"] = len(info["excluded_rtos"])

            # Get city names
            for state, cities in CITY_STATE_MAPPING.items():
                if state.upper() == normalized:
                    info["cities"] = cities
                    break

        return info

    def get_all_clusters(self) -> List[str]:
        """Get all available cluster names"""
        return list(self.cluster_to_codes.keys())


def build_rto_mapping_cache(rto_master_file: str, output_file: str = None):
    """
    Build and optionally save RTO mapping cache.

    Args:
        rto_master_file: Path to RTO master Excel file
        output_file: Optional path to save JSON cache
    """
    import json

    mapper = RTOMapper(rto_master_file)

    if output_file:
        cache_data = {
            "cluster_to_codes": mapper.cluster_to_codes,
            "manual_mapping": RTO_CLUSTER_MANUAL_MAPPING
        }
        with open(output_file, 'w') as f:
            json.dump(cache_data, f, indent=2)
        print(f"Saved RTO mapping cache to {output_file}")

    return mapper


def test_rto_mapper():
    """Test the RTO mapper with mutually exclusive RTO sets"""
    base_dir = Path(__file__).parent.parent
    rto_file = base_dir / "input" / "RTO Code master_Updated_01.08.26.xlsx"

    mapper = RTOMapper(str(rto_file))

    print("\n" + "=" * 80)
    print("RTO Mapper Test - Mutually Exclusive Sets")
    print("=" * 80)

    # Test state-city pairs to verify mutual exclusivity
    test_pairs = [
        ("ASSAM", "GUWAHATI"),
        ("MAHARASHTRA", "MUMBAI"),
        ("KARNATAKA", "BANGALORE"),
        ("GUJARAT", "AHMEDABAD"),
        ("WEST BENGAL", "KOLKATA"),
        ("TELANGANA", "HYDERABAD"),
        ("ANDHRA PRADESH", "VISAKHAPATNAM"),
    ]

    print("\nVerifying Mutually Exclusive RTO Sets:")
    print("-" * 80)

    for state, city in test_pairs:
        state_rtos, state_status = mapper.get_rto_codes(state)
        city_rtos, city_status = mapper.get_rto_codes(city)

        state_set = set(state_rtos)
        city_set = set(city_rtos)
        overlap = state_set & city_set

        print(f"\n{state} vs {city}:")
        print(f"  {state}: {len(state_rtos)} RTOs")
        print(f"  {city}: {len(city_rtos)} RTOs")
        print(f"  Overlap: {len(overlap)} RTOs")

        if overlap:
            print(f"  WARNING: Overlapping RTOs: {sorted(overlap)[:5]}...")
        else:
            print(f"  ✓ Mutually exclusive!")

    # Test Andaman & Nicobar special case
    print("\n" + "-" * 80)
    print("Special Case: Andaman & Nicobar")
    an_rtos, an_status = mapper.get_rto_codes("ANDAMAN&NICOBAR")
    wb_rtos, wb_status = mapper.get_rto_codes("WEST BENGAL")

    print(f"  Andaman & Nicobar: {len(an_rtos)} RTOs - {an_rtos}")
    print(f"  West Bengal: {len(wb_rtos)} RTOs (first 10): {wb_rtos[:10]}...")

    an_in_wb = set(an_rtos) & set(wb_rtos)
    if an_in_wb:
        print(f"  WARNING: AN codes found in WB: {an_in_wb}")
    else:
        print(f"  ✓ AN codes excluded from WB!")

    # Print exclusion summary
    print("\n" + "-" * 80)
    print("Exclusion Summary:")
    for state in sorted(mapper.state_exclusions.keys()):
        info = mapper.get_exclusion_info(state)
        print(f"  {state}: {info['excluded_count']} RTOs excluded (cities: {', '.join(info['cities'])})")


if __name__ == "__main__":
    test_rto_mapper()
