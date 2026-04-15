"""
CV Notes Rules Configuration

Contains global rules from CV Notes sheet that need to be applied during processing.
Rules are categorized as:
- applicable: Rules that can be implemented directly
- not_applicable: Rules that are manual/case-by-case (for reference only)

Reference: CV Grid_Nov 25 (3).xlsx -> CV Notes sheet
"""

# =============================================================================
# APPLICABLE RULES
# =============================================================================

# Rule #3: BHARAT BENZ is declined across the system
# Implementation: All rows should have Make = "!=BHARAT BENZ" to exclude Bharat Benz
# This follows the ICICI Master format notation where != means "not equal to"
BHARAT_BENZ_RULE = {
    "rule_id": 3,
    "description": "BHARAT BENZ is declined across the system",
    "make_exclusion": "!=BHARAT BENZ",  # Notation: != means exclude this make
    "applies_to": "all",  # Applies to all vehicle types
}

# Rule #14: Maruti in SCV = Maruti Super Carry only. Ecco and Omni are negative models
# Implementation: In SCV columns, if Make=Maruti, only Super Carry is valid
# Ecco and Omni should be declined
# Format in ICICI Master: Model = "MARUTI SUZUKI->SUPER CARRY"
MARUTI_SCV_RULE = {
    "rule_id": 14,
    "description": "Maruti in SCV = Maruti Super Carry only. Ecco and Omni are negative models",
    "applies_to": ["SCV <2450 GVW New", "SCV <2450 GVW Old", "SCV >= 2450 GVW New", "SCV >= 2450 GVW Old"],
    "maruti_make": "MARUTI SUZUKI",
    "maruti_valid_model": "SUPER CARRY",
    "model_format": "MARUTI SUZUKI->SUPER CARRY",  # Format: MAKE->MODEL
    "negative_models": ["ECCO", "OMNI"],
}

# SCV columns list for easy checking
SCV_COLUMNS = [
    "SCV <2450 GVW New",
    "SCV <2450 GVW Old",
    "SCV >= 2450 GVW New",
    "SCV >= 2450 GVW Old",
]

# Rule #7 (Feb 26): For AOTP policies, refer to CV_AOTP sheet.
# The >5 years and TATA/AL restriction from Nov Rule #6 has been REMOVED.
# All makes and all years apply for the 13 AOTP segments — TP rates come from CV_AOTP.
# For all other segments, TP rates are derived from CV_Comp as usual.
AOTP_GRID_RULE = {
    "rule_id": 7,
    "description": "For AOTP policies, refer to CV_AOTP sheet. Applies to all makes and all years.",
    "sheet_name": "CV_AOTP",
    "policy_type": "Third Party",
    # No 'years' restriction — applies to all years
    # No 'makes' restriction — applies to all makes
    "applies_to_columns": [
        "LCV 3.5-7.5T",
        "LCV 7.5-12T",
        "MHCV 12-20T Tanker",
        "MHCV 12-20T Tipper",
        "MHCV 12-20T Truck",
        "MHCV 20-40T Tanker",
        "MHCV 20-40T Tipper",
        "MHCV 20-40T Truck",
        "MHCV 20-40T Trailer",
        "MHCV >40T Tanker",
        "MHCV >40T Tipper/ Dumper",
        "MHCV >40T Trailer",
        "MHCV >40T Truck",
    ],
}

# AOTP Grid columns list
AOTP_GRID_COLUMNS = AOTP_GRID_RULE["applies_to_columns"]

# Rule #15: 0%/Decline = no amount released (0% = Decline)
# Implementation: Treat 0% same as Decline in processing logic
ZERO_EQUALS_DECLINE = {
    "rule_id": 15,
    "description": "0%/Decline = no amount released (0% = Decline)",
    "treatment": "0% commission is equivalent to decline",
}


# =============================================================================
# GLOBAL MAKE EXCLUSIONS
# =============================================================================

# List of makes to exclude from ALL generated rows
# These are applied using the != notation in the Make column
GLOBAL_MAKE_EXCLUSIONS = [
    "BHARAT BENZ",  # Rule #3: Declined across the system
]


def get_make_exclusion_string():
    """
    Generate the Make column value with exclusions.
    Format: !=MAKE1,MAKE2,MAKE3 (single != prefix, comma-separated makes)
    Format: !=MAKE1 (if single exclusion)

    Returns:
        str: The make exclusion string to use in Make column
    """
    if not GLOBAL_MAKE_EXCLUSIONS:
        return None

    # Single != prefix followed by comma-separated makes
    return f"!={','.join(GLOBAL_MAKE_EXCLUSIONS)}"


def is_scv_column(column_name: str) -> bool:
    """
    Check if the column is an SCV (Small Commercial Vehicle) column.

    Args:
        column_name: CV Grid column name

    Returns:
        bool: True if it's an SCV column
    """
    return column_name in SCV_COLUMNS


def get_maruti_model_for_scv() -> str:
    """
    Get the model string for Maruti in SCV columns.
    Rule #14: Maruti in SCV = Maruti Super Carry only.

    Format follows ICICI Master: "MARUTI SUZUKI->SUPER CARRY"

    Returns:
        str: The model string in MAKE->MODEL format
    """
    return MARUTI_SCV_RULE["model_format"]


def apply_maruti_scv_rule(make: str, model: str, column_name: str) -> tuple:
    """
    Apply Rule #14: Maruti in SCV = Super Carry only.

    If the column is SCV and make contains Maruti, set model to Super Carry.

    Args:
        make: Current make value (may be None or specific make)
        model: Current model value
        column_name: CV Grid column name

    Returns:
        tuple: (updated_make, updated_model)
    """
    if not is_scv_column(column_name):
        return make, model

    # Check if make IS Maruti (positive match only, not an exclusion like !=MARUTI...)
    if make and "MARUTI" in make.upper() and not make.strip().startswith('!'):
        # For Maruti in SCV, set model to Super Carry
        return make, get_maruti_model_for_scv()

    return make, model


def is_aotp_grid_column(column_name: str) -> bool:
    """
    Check if the column is covered by AOTP Grid (LCV/MHCV segments).

    Args:
        column_name: CV Grid column name

    Returns:
        bool: True if it's an AOTP Grid column
    """
    return column_name in AOTP_GRID_COLUMNS


def get_aotp_makes() -> str:
    """
    DEPRECATED: No longer restricted to TATA & AL (Feb 26 rule change).
    AOTP Grid now applies to all makes. Returns None.
    Kept for backward compatibility only.
    """
    return AOTP_GRID_RULE.get("makes", None)


def get_aotp_years() -> str:
    """
    DEPRECATED: No longer restricted to >5 years (Feb 26 rule change).
    AOTP Grid now applies to all years. Returns None.
    Kept for backward compatibility only.
    """
    return AOTP_GRID_RULE.get("years", None)


def get_aotp_policy_type() -> str:
    """
    Get the policy type for AOTP Grid rows.

    Returns:
        str: "Third Party"
    """
    return AOTP_GRID_RULE["policy_type"]


# =============================================================================
# NOT APPLICABLE RULES (for reference)
# =============================================================================

NOT_APPLICABLE_RULES = [
    {
        "rule_id": 2,
        "description": "Any segment not mentioned in the grid will be evaluated separately for specific locations",
        "reason": "Manual evaluation - cannot be automated",
    },
    {
        "rule_id": 4,
        "description": "Current PO is analyzed and approved basis running(Current) discount, any change in discount will lead to change in PO",
        "reason": "Business process guideline - not a rule to code",
    },
    {
        "rule_id": 9,
        "description": "Hazardous segment (milk tanker, water tanker, chemical tanker) is declined, U/W opinion on case-by-case basis",
        "reason": "Requires underwriter judgment",
    },
    {
        "rule_id": 13,
        "description": "Strategic Fleet calls to be taken on case to case basis",
        "reason": "Manual decision",
    },
]


# =============================================================================
# RULES WITH DOUBTS (need clarification)
# =============================================================================

RULES_WITH_DOUBTS = [
    {
        "rule_id": 5,
        "description": "For Cranes - SI > 1 Cr. PO will be applicable wherever there is any PO%age mentioned in the grid",
        "doubts": [
            "SI = Sum Insured?",
            "What happens if SI <= 1 Cr - is it 0% or Decline?",
            "Does this apply to a separate Cranes segment?",
        ],
    },
    {
        "rule_id": 10,
        "description": "OLA & UBER/TOURIST TAXI, Self-driven Rental vehicles is declined in PCV Taxi. Kolkata = only city meter taxi doable",
        "doubts": [
            "How to identify OLA/UBER from input data?",
            "How to identify self-driven rental vehicles?",
            "What is 'city meter taxi' - how to identify in data?",
        ],
    },
]
