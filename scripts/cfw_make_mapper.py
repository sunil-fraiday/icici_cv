"""
CFW Make/Model Mapper

Maps CV Grid make abbreviations to actual make names using a curated JSON mapping file.
The mapping file (cv/config/cfw_make_mapping.json) is the source of truth for make name expansions.
"""

import json
import pandas as pd
from pathlib import Path
from typing import Dict, List, Tuple, Optional


class CFWMakeMapper:
    """Maps CV Grid make names to CFW make names using a curated JSON mapping."""

    def __init__(self, cfw_file: str, mapping_file: str = None):
        """
        Initialize the mapper.

        Args:
            cfw_file: Path to cfw_mmv_complete_CV.csv (used for model lookups)
            mapping_file: Path to curated JSON mapping file. If not provided,
                          defaults to cv/config/cfw_make_mapping.json
        """
        self.cfw_file = cfw_file
        self.cfw_makes: Dict[str, List[str]] = {}  # CV make -> list of CFW makes

        # Resolve mapping file path
        if mapping_file is None:
            mapping_file = str(Path(__file__).parent.parent / "config" / "cfw_make_mapping.json")

        self._load_mapping(mapping_file)

    def _load_mapping(self, mapping_file: str):
        """Load curated make mapping from JSON file."""
        print(f"Loading CFW make mapping from {mapping_file}...")

        with open(mapping_file, 'r') as f:
            raw_mapping = json.load(f)

        # Build mapping (skip comment keys, uppercase all keys)
        for cv_make, cfw_makes in raw_mapping.items():
            if cv_make.startswith('_'):
                continue
            self.cfw_makes[cv_make.upper().strip()] = cfw_makes

        print(f"  Loaded mapping for {len(self.cfw_makes)} CV Grid makes")

    def _unique_upper(self, makes: list) -> str:
        """Uppercase all makes and return unique values, preserving order."""
        seen = set()
        result = []
        for m in makes:
            upper = m.upper().strip()
            if upper and upper not in seen:
                seen.add(upper)
                result.append(upper)
        return ','.join(result)

    def get_cfw_makes(self, cv_make: str) -> Tuple[str, str]:
        """
        Get CFW make names for a CV Grid make.

        Args:
            cv_make: Make name from CV Grid (e.g., "TATA", "M&M", "Eitcher")

        Returns:
            Tuple of (comma-separated CFW makes, status)
            Status is 'matched' or 'not_found'
        """
        if not cv_make:
            return '', 'not_found'

        # "All" is a literal value meaning "all makes" — pass through as-is
        if cv_make.strip().upper() == 'ALL':
            return 'All', 'matched'

        # Skip generic terms
        skip_terms = ['OTHERS', 'OTHER', 'ANY', 'NONE']
        cv_make_upper = cv_make.upper().strip()
        if cv_make_upper in skip_terms:
            return '', 'not_found'

        # Handle exclusion pattern (!=MAKE1,MAKE2,...)
        # Each excluded make is expanded to all its CFW variants.
        if cv_make_upper.startswith('!='):
            excluded_str = cv_make_upper[2:].strip()
            parts = [p.strip() for p in excluded_str.split(',') if p.strip()]
            all_expanded = []
            seen = set()
            any_matched = False
            for part in parts:
                if part in self.cfw_makes:
                    any_matched = True
                    for m in self.cfw_makes[part]:
                        upper = m.upper().strip()
                        if upper and upper not in seen:
                            seen.add(upper)
                            all_expanded.append(upper)
                else:
                    # Try normalized
                    norm = part.replace('&', ' AND ').replace('  ', ' ').strip()
                    if norm in self.cfw_makes:
                        any_matched = True
                        for m in self.cfw_makes[norm]:
                            upper = m.upper().strip()
                            if upper and upper not in seen:
                                seen.add(upper)
                                all_expanded.append(upper)
                    elif part not in seen:
                        seen.add(part)
                        all_expanded.append(part)
            if all_expanded:
                return f'!={",".join(all_expanded)}', ('matched' if any_matched else 'not_found')
            return cv_make, 'not_found'

        # Handle multi-make input (e.g. "TATA,ASHOK LEYLAND" from CC rules with
        # newline-separated manufacturers).  Expand each part individually and merge.
        if ',' in cv_make_upper:
            parts = [p.strip() for p in cv_make_upper.split(',') if p.strip()]
            all_expanded = []
            seen = set()
            any_matched = False
            for part in parts:
                expanded, status = self.get_cfw_makes(part)
                if status == 'matched':
                    any_matched = True
                for token in expanded.split(','):
                    token = token.strip()
                    if token and token not in seen:
                        seen.add(token)
                        all_expanded.append(token)
            if all_expanded:
                return ','.join(all_expanded), ('matched' if any_matched else 'not_found')

        # Direct lookup in our mapping
        if cv_make_upper in self.cfw_makes:
            return self._unique_upper(self.cfw_makes[cv_make_upper]), 'matched'

        # Try with normalized variations
        normalized = cv_make_upper.replace('&', ' AND ').replace('  ', ' ').strip()
        if normalized in self.cfw_makes:
            return self._unique_upper(self.cfw_makes[normalized]), 'matched'

        # Return original (uppercased) if not found in mapping
        return cv_make_upper, 'not_found'

    def get_models_for_make(self, make: str, sub_category: str = None) -> List[str]:
        """
        Get models for a specific make from CFW.

        Args:
            make: Make name
            sub_category: Optional sub-category filter

        Returns:
            List of model names
        """
        df = pd.read_csv(self.cfw_file, low_memory=False)

        mask = df['make'].str.upper() == make.upper()
        if sub_category:
            mask = mask & (df['sub_category'].str.contains(sub_category, case=False, na=False))

        return df[mask]['model'].dropna().unique().tolist()


def get_cfw_make_string(cv_make: str, mapper: CFWMakeMapper) -> str:
    """
    Get comma-separated CFW makes for output.

    Args:
        cv_make: Make from CV Grid
        mapper: CFWMakeMapper instance

    Returns:
        Comma-separated string of CFW makes
    """
    makes, status = mapper.get_cfw_makes(cv_make)
    return makes


# Test
if __name__ == "__main__":
    base_dir = Path(__file__).parent.parent
    cfw_file = base_dir / "input" / "cfw_mmv_complete_CV.csv"

    mapper = CFWMakeMapper(str(cfw_file))

    print("\n=== Test Mappings ===")
    test_makes = ['TATA', 'Eitcher', 'M&M', 'AL', 'MARUTI', 'BHARAT BENZ', 'Others',
                  'BAJAJ', 'PIAGGIO', 'FORCE', '!=BHARAT BENZ']

    for make in test_makes:
        cfw_makes, status = mapper.get_cfw_makes(make)
        print(f"{make:20s} -> {cfw_makes} [{status}]")
