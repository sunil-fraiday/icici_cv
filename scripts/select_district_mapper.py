"""
Select District Mapper for CV Grid

Maps "Select District" cell values to specific districts and their RTO codes.
Uses the "Select District" sheet within the CV Grid file.
"""

import pandas as pd
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass


@dataclass
class SelectDistrictCondition:
    """Represents a Select District column condition"""
    cv_column: str  # Original CV Grid column name pattern
    rto_cluster: str  # State/cluster like "TN", "Karnataka", "Gujarat"
    make: Optional[str] = None  # Make filter like "TATA", "Eicher"
    age_range: Optional[str] = None  # Age range like "4-10", "6-10"
    case_type: Optional[str] = None  # "New", "Old", etc.
    districts: List[str] = None  # List of district names

    def __post_init__(self):
        if self.districts is None:
            self.districts = []


# RTO Cluster abbreviation mapping
RTO_CLUSTER_ABBREV = {
    "TN": "TAMIL NADU",
    "KA": "KARNATAKA",
    "UK": "UTTARAKHAND",
    "UK1": "UTTARAKHAND",
    "HR": "HARYANA",
    "HR1": "HARYANA",
    "GJ": "GUJARAT",
    "MH": "MAHARASHTRA",
    "AP": "ANDHRA PRADESH",
    "TS": "TELANGANA",
    "KL": "KERALA",
    "UP": "UTTAR PRADESH",
    "RJ": "RAJASTHAN",
    "MP": "MADHYA PRADESH",
    "WB": "WEST BENGAL",
    "OR": "ODISHA",
    "BR": "BIHAR",
    "JH": "JHARKHAND",
    "CG": "CHATTISGARH",
    "PB": "PUNJAB",
}

# District name corrections (Select District sheet -> RTO master spelling)
DISTRICT_NAME_CORRECTIONS = {
    # Haryana
    "AMBALACITY": "AMBALA",
    "GURUGRAM": "GURGAON",  # New official name -> RTO master old name
    "BHADURGARH": "BAHADURGARH",
    # Note: DHARUHERA and MANDIDABWALI are in Select District but map to 0% districts per manual
    # They will remain unmatched (or can be removed from Select District sheet)
    "FEROZEPURJHIRKA": "FEROZEPUR ZHIRKA",
    "CHARKHIDADRI": "CHARKHI DADRI",
    # Note: JAGADHRI (HR02) and JAGADHARI (HR58) are DIFFERENT RTO codes - do NOT merge
    "YAMUNANAGAR": "JAGADHARI",  # Yamunanagar uses JAGADHARI RTO (HR58)
    "SAMLAKHA": "SAMALKHA",
    "TAORU": "TAURU",
    # Karnataka
    "BELAGAVI": "BELGAUM",
    "HUBLI": "HUBLI DHARWAD",
    "UTTARAKANNADA": "KARWAR",  # Uttara Kannada district uses Karwar RTO
    "DAKSHINAKANNADA": "MANGALORE",  # Dakshina Kannada uses Mangalore RTO
    "CHIKKAMAGALURU": "CHICKMAGALUR",
    "CHAMARAJANAGAR": "CHAMRAJNAGAR",
    "DAVANAGERE": "DAVANGERE",
    "KALABURAGI": "GULBARGA",  # Kalaburagi was renamed from Gulbarga
    "KODAGU": "MADIKERI",  # Kodagu district uses Madikeri RTO
    "MYSURU": "MYSORE",
    "VIJAYAPURA": "BIJAPUR (KAR)",  # Vijayapura was renamed from Bijapur
    "TUMAKURU": "TUMKUR",
    "RAMANAGARA": "RAMANAGAR",
    # Gujarat
    "DEVBHUMIDWARKA": "DWARKA",
    "SABARKANTHA": "HIMMATNAGAR",  # Sabarkantha uses Himmatnagar RTO
    "ARAVALLI": "MODOSA",  # Aravalli uses Modosa RTO
    "PANCHMAHAL": "GODHRA",  # Panchmahal uses Godhra RTO
    "DANG": "THE DANGS",
    "TAPI": "VYARA/TAPI",  # Tapi district uses Vyara RTO (RTO master key is "VYARA/TAPI")
    "MEHSANA": "MEHASANA",  # Expanded sheet MEHSANA -> RTO master MEHASANA (GJ02)
    "CHHOTAUDEPUR": "CHHOTA UDAIPUR",  # Expanded sheet CHHOTAUDEPUR -> RTO master CHHOTA UDAIPUR (GJ34)
    # Andhra Pradesh
    "ANANTAPUR": "ANANTHAPUR",  # Expanded sheet ANANTAPUR -> RTO master ANANTHAPUR
    # Assam
    "MORIGAON": "MARIGAON",  # Expanded sheet MORIGAON -> RTO master MARIGAON
    "SIVASAGAR": "SIBSAGAR",  # Expanded sheet SIVASAGAR -> RTO master SIBSAGAR
    # Bihar
    "AURANGABAD": "AURANGABAD(BH)",  # Disambiguated from Maharashtra's Aurangabad
    "KAIMUR": "KAIMUR (BHABUA)",  # RTO master uses full name with old district name
    # Himachal Pradesh
    "BILASPUR": "BILASPUR (HP)",  # Disambiguated from Chhattisgarh's Bilaspur
    # Jammu & Kashmir
    "ANANTNAG": "ANANTHNAG",  # Expanded sheet ANANTNAG -> RTO master ANANTHNAG
    "BANDIPORA": "BANDIPUR",  # Expanded sheet BANDIPORA -> RTO master BANDIPUR
    "BANDIPURA": "BANDIPUR",  # Alternate spelling variant
    "RAJOURI": "RAJAURI",  # Expanded sheet RAJOURI -> RTO master RAJAURI
    "LEHLADAKH": "LEH",  # Expanded sheet LEHLADAKH -> RTO master LEH
    # Jharkhand
    "GIRIDIH": "GIRIDH",  # Expanded sheet GIRIDIH -> RTO master GIRIDH
    "HAZARIBAGH": "HAZARIBAG",  # Expanded sheet HAZARIBAGH -> RTO master HAZARIBAG
    "SAHEBGANJ": "SAHIBGANJ",  # Expanded sheet SAHEBGANJ -> RTO master SAHIBGANJ
    "SARAIKELAKHARSAWAN": "SERAIKELA-KHARSAWAN",  # Expanded sheet concatenated -> RTO master hyphenated
    # Maharashtra
    "RAIGAD": "RAIGARH(MH)",  # Disambiguated from Chhattisgarh's Raigarh
    # Odisha
    "ANUGUL": "ANGUL",  # Expanded sheet ANUGUL -> RTO master ANGUL
    "DEOGARH": "DEBAGARH",  # Expanded sheet DEOGARH -> RTO master DEBAGARH
    "NABARANGPUR": "NABARANGAPUR",  # Expanded sheet NABARANGPUR -> RTO master NABARANGAPUR
    "SONEPUR": "SONAPUR",  # Expanded sheet SONEPUR -> RTO master SONAPUR
    "SUNDARGARH": "SUNDERGARH",  # Expanded sheet SUNDARGARH -> RTO master SUNDERGARH
    # Rajasthan
    "JALORE": "JALOR",  # Expanded sheet JALORE -> RTO master JALOR
    "JHUNJHUNU": "JHUJHUNU",  # Expanded sheet JHUNJHUNU -> RTO master JHUJHUNU
    "SRIGANGANAGAR": "GANGANAGAR",  # Expanded sheet SRIGANGANAGAR -> RTO master GANGANAGAR
    # Tamil Nadu
    "THIRUVALLUR": "TIRUVALLUR",  # Expanded sheet THIRUVALLUR -> RTO master TIRUVALLUR
    "THIRUVARUR": "TIRUVARUR",  # Expanded sheet THIRUVARUR -> RTO master TIRUVARUR
    "VILUPPURAM": "VILLUPURAM",  # Expanded sheet VILUPPURAM -> RTO master VILLUPURAM
    # Telangana
    "JANGAON": "JANGOAN",  # Expanded sheet JANGAON -> RTO master JANGOAN
    "KOMARAMBHEEM": "KOMARAM BHEEM ASIFABAD",  # Expanded sheet truncated -> RTO master full name
    "NARAYANPET": "NARAYANAPET",  # Expanded sheet NARAYANPET -> RTO master NARAYANAPET
    "RANGAREDDY": "K.V.RANGAREDDY",  # Expanded sheet RANGAREDDY -> RTO master K.V.RANGAREDDY
    "JAYASHANKARBHUPALPALLY": "BHUPALPALLY",  # Expanded sheet long form -> RTO master short form
    # Uttar Pradesh
    "CHITRAKOOT": "CHITRAKOOT DHAM",  # Expanded sheet CHITRAKOOT -> RTO master CHITRAKOOT DHAM
    "SANTKABEERNAGAR": "SANT KABIR NAGAR",  # Expanded sheet concatenated -> RTO master spaced
    "SHRAVASTI": "SHRAWASTI",  # Expanded sheet SHRAVASTI -> RTO master SHRAWASTI
    "BAGHPAT": "BAGPAT",  # Expanded sheet BAGHPAT -> RTO master BAGPAT
    "SHAMLI": "SHAMALI",  # Expanded sheet SHAMLI -> RTO master SHAMALI
    # Uttarakhand
    "KOTDWARA": "KOTDWAR",
    "PAURI": "PAURI GARHWAL",
    "PAURIGARHWAL": "PAURI GARHWAL",
    # West Bengal (expanded sheet district name -> RTO master city name)
    # Note: These map to the MAIN RTO city only. Districts with multiple RTO offices
    # are handled by DISTRICT_SUB_CITIES below for sub-cluster resolution.
    "COOCHBEHAR": "COOCH BEHAR",
    "DAKSHINDINAJPUR": "BALURGHAT",      # South Dinajpur district -> Balurghat RTO
    "DINAJPURDAKSHIN": "BALURGHAT",      # Alternate spelling of South Dinajpur
    "DINAJPURUTTAR": "RAIGANJ",          # North Dinajpur -> Raiganj RTO (also Islampur)
    "MEDINIPUREAST": "EAST MIDNAPORE",   # East Medinipur
    "MEDINIPURWEST": "WEST MIDNAPORE",   # West Medinipur
    "PASCHIMBARDHAMAN": "BARDHAMAN",     # West Bardhaman -> Bardhaman RTO
    "PURBABARDHAMAN": "BARDHAMAN",       # East Bardhaman -> Bardhaman RTO
    "PURULIA": "PURULIYA",              # Purulia -> Puruliya RTO spelling
    "SOUTH24PARGANAS": "SOUTH 24 PARGANAS",
    "NORTH24PARGANAS": "BARASAT",        # North 24 Parganas -> Barasat RTO (main city)
    "MALDAH": "MALDA",                   # Maldah -> Malda RTO spelling
    "DARJEELING": "DARJILING",           # Standard spelling -> RTO master spelling
}

# =============================================================================
# District to Sub-Cities Mapping
# =============================================================================
# For districts containing MULTIPLE RTO cities/offices, this maps the
# expanded-sheet district name to ALL its RTO city names.
# Used by _resolve_sub_cluster_to_rto_codes() to get complete RTO coverage.
# Only districts with 2+ RTO offices need entries here; single-office
# districts are handled fine by DISTRICT_NAME_CORRECTIONS alone.
DISTRICT_SUB_CITIES: Dict[str, List[str]] = {
    # Gujarat
    "KACHCHH":          ["KACHCHH", "GANDHIDHAM"],  # GJ12 + GJ39
    # West Bengal
    "BANKURA":          ["BANKURA", "BISHNUPUR"],
    "BIRBHUM":          ["BIRBHUM", "BOLPUR", "RAMPURHAT"],
    "COOCHBEHAR":       ["COOCH BEHAR", "MATHABHANGA"],
    "DARJEELING":       ["DARJILING", "SILIGURI"],
    "DINAJPURUTTAR":    ["RAIGANJ", "ISLAMPUR"],
    "KOLKATA":          ["KOLKATA", "SALT LAKE", "ALIPORE", "BARRACKPORE",
                         "BARASAT", "BANGAON"],
    "MALDAH":           ["MALDA", "CHANCHAL"],
    "MEDINIPUREAST":    ["EAST MIDNAPORE", "TAMLUK", "CONTAI"],
    "MEDINIPURWEST":    ["WEST MIDNAPORE", "KHARAGPUR"],
    "PASCHIMBARDHAMAN": ["BARDHAMAN", "ASANSOL", "DURGAPUR", "KALNA"],
    "PURBABARDHAMAN":   ["BARDHAMAN", "ASANSOL", "DURGAPUR", "KALNA"],
    "PURULIA":          ["PURULIYA", "RAGHUNATHPUR"],
    "SOUTH24PARGANAS":  ["SOUTH 24 PARGANAS", "BARUIPUR", "DIAMOND HARBOUR"],
    "NORTH24PARGANAS":  ["BARASAT", "BARRACKPORE", "BANGAON", "KALYANI"],
    "MURSHIDABAD":      ["MURSHIDABAD", "JANGIPUR"],
    "NADIA":            ["NADIA", "KALYANI"],
}

# =============================================================================
# City Cluster District Exclusions
# =============================================================================
# District names in the expanded sheet that correspond to SEPARATE city-level
# CV Grid clusters (e.g. "SURAT", "AHMEDABAD").  When resolving a state
# sub-cluster (e.g. GJ1) these districts must be skipped so that the RTOs
# belonging to that city cluster are NOT double-counted.
#
# Example: GJ1 contains "SURAT" as a district → resolves to GJ05, GJ28.
# But SURAT is its own cluster in the CV Grid, so a CC rule scoped to GJ1
# should NOT apply to the SURAT cluster (it has its own specific rules).
CITY_CLUSTER_DISTRICT_EXCLUSIONS: set = {
    # Gujarat city clusters
    "SURAT", "AHMEDABAD", "BARODA", "VADODARA", "RAJKOT", "VAPI", "GANDHIDHAM",
    # West Bengal city cluster
    "KOLKATA",
    # Karnataka city clusters
    "BANGALORE", "MYSORE", "MANGALORE",
    # Maharashtra city clusters
    "MUMBAI", "PUNE", "NAGPUR", "NASHIK",
    # Tamil Nadu city clusters
    "CHENNAI", "COIMBATORE",
    # Telangana city cluster
    "HYDERABAD",
    # Andhra Pradesh city clusters
    "VISAKHAPATNAM", "VIJAYWADA",
    # Assam city cluster
    "GUWAHATI",
    # Rajasthan city cluster
    "JAIPUR",
    # Madhya Pradesh city cluster
    "INDORE",
    # Punjab city clusters
    "LUDHIANA", "CHANDIGARH",
    # Uttarakhand city cluster
    "DEHRADUN",
    # Jharkhand city cluster
    "RANCHI",
    # Bihar city cluster
    "PATNA",
    # Odisha city cluster
    "BHUBANESHWAR",
}

# Explicit legacy RTO codes that don't match the standard state prefix but belong to that state.
# These are pre-statehood codes retained in the RTO master.
# Only these exact codes are allowed through — not the entire prefix.
LEGACY_RTO_CODES: Dict[str, set] = {
    # Uttarakhand was carved out of UP in 2000. Six Uttarakhand districts still carry
    # UP-prefixed RTO codes in the master alongside their UK*/UA* equivalents.
    # UP04=UDHAM SINGH NAGAR, UP05=CHAMOLI, UP06=PAURI GARHWAL,
    # UP07=DEHRADUN, UP09=UTTARKASHI, UP10=HARIDWAR
    "UTTARAKHAND": {"UP04", "UP05", "UP06", "UP07", "UP09", "UP10"},
}

# =============================================================================
# CC Location Aliases
# =============================================================================
# Maps conceptual location names used in Council Call rto_location fields to
# explicit RTO code lists.  These names don't appear in the RTO master as
# individual city/district names, so a plain district lookup returns nothing.
#
# Derivation logic (based on RTO master GRID MAPPING column):
#   MUMBAI cluster   → MH01-MH05, MH43, MH46-MH48, MH55
#   PUNE cluster     → MH12, MH14
#   NAGPUR cluster   → MH31, MH40, MH49
#
# When a CC rule says "For Mumbai Surrounding", the intent is the MUMBAI
# grid-mapping cluster (separate from MAHARASHTRA cluster which spans the
# rest of Maharashtra).  Resolving to these RTO codes and then intersecting
# with the currently-processed cluster's RTO list will correctly:
#   - Return empty  for MAHARASHTRA cluster → rule is skipped
#   - Return populated  for MUMBAI cluster → rule is applied
CC_LOCATION_ALIASES: Dict[str, List[str]] = {
    # Mumbai metropolitan region (MUMBAI grid cluster)
    "FOR MUMBAI SURROUNDING": ["MH01", "MH02", "MH03", "MH04", "MH05", "MH06",
                               "MH43", "MH46", "MH47", "MH48", "MH55"],
    "MUMBAI SURROUNDING":     ["MH01", "MH02", "MH03", "MH04", "MH05", "MH06",
                               "MH43", "MH46", "MH47", "MH48", "MH55"],
    "MUMBAI AND SURROUNDING": ["MH01", "MH02", "MH03", "MH04", "MH05", "MH06",
                               "MH43", "MH46", "MH47", "MH48", "MH55"],
    # Pune cluster RTOs
    "PUNE ALL RTO":  ["MH12", "MH14"],
    "PUNE ALL":      ["MH12", "MH14"],
    "ALL PUNE RTO":  ["MH12", "MH14"],
    # Nagpur cluster RTOs
    "NAGPUR ALL RTO": ["MH31", "MH40", "MH49"],
    "NAGPUR ALL":     ["MH31", "MH40", "MH49"],
    # Delhi — CC rules use "DELHI" as a location name but no plain "DELHI" entry
    # exists in the RTO master (only "NEW DELHI", "NORTH DELHI", "EAST DELHI", etc.).
    # Map to all DL RTO codes so the CC rule covers all of Delhi.
    "DELHI":          ["DL01", "DL02", "DL03", "DL04", "DL05", "DL06", "DL07",
                       "DL08", "DL09", "DL10", "DL11", "DL12", "DL13", "DL14",
                       "DL15", "DL16", "DL17", "DL18"],
    "NEW DELHI":      ["DL01", "DL02", "DL03", "DL04", "DL05", "DL06", "DL07",
                       "DL08", "DL09", "DL10", "DL11", "DL12", "DL13", "DL14",
                       "DL15", "DL16", "DL17", "DL18"],
}

# Sub-cluster name to parent state mapping.
# When get_rto_codes_for_districts() is called with a sub-cluster name (e.g. "UP-EAST")
# instead of a full state name, STATE_TO_RTO_PREFIX lookup returns None and no prefix
# filtering is applied — allowing cross-state district name collisions (e.g. "HAMIRPUR"
# exists in both UP and HP, "RAMPUR" exists in both UP and HP) to slip through.
# This map resolves sub-cluster names to their parent state before the prefix lookup.
SUB_CLUSTER_TO_STATE = {
    "UP-EAST":  "UTTAR PRADESH",
    "UP-WEST":  "UTTAR PRADESH",
    "UP1-EAST": "UTTAR PRADESH",
    "UP2-EAST": "UTTAR PRADESH",
    "UP1-WEST": "UTTAR PRADESH",
    "UP2-WEST": "UTTAR PRADESH",
    "WB1":      "WEST BENGAL",
    "WB2":      "WEST BENGAL",
    "HR1":      "HARYANA",
    "HR2":      "HARYANA",
    "KA1":      "KARNATAKA",
    "KA2":      "KARNATAKA",
    "UK1":      "UTTARAKHAND",
    "UK2":      "UTTARAKHAND",
    "AP1":      "ANDHRA PRADESH",
    "AP2":      "ANDHRA PRADESH",
    # J&K sub-clusters
    "KASHMIR":  "JAMMUANDKASHMIR",
    "JAMMU":    "JAMMUANDKASHMIR",
    "JK1":      "JAMMUANDKASHMIR",
    "JK2":      "JAMMUANDKASHMIR",
    # Assam sub-clusters
    "ASSAM1":   "ASSAM",
    "ASSAM2":   "ASSAM",
    # Jharkhand sub-clusters
    "JH1":      "JHARKHAND",
    "JH2":      "JHARKHAND",
    "JH-1":     "JHARKHAND",  # Alternate notation used in CC rules
    # Gujarat sub-clusters
    "GJ1":      "GUJARAT",
    "GJ2":      "GUJARAT",
    # Himachal Pradesh sub-clusters
    "HP1":      "HIMACHAL PRADESH",
    "HP2":      "HIMACHAL PRADESH",
    # Odisha sub-clusters
    "OD1":      "ODISHA",
    "OD2":      "ODISHA",
    # Bihar sub-clusters
    "BH1":      "BIHAR",
    "BH2":      "BIHAR",
    # Rajasthan sub-clusters
    "RJ1":      "RAJASTHAN",
    "RJ2":      "RAJASTHAN",
    # Tamil Nadu sub-clusters
    "TN1":      "TAMIL NADU",
    "TN2":      "TAMIL NADU",
    # Telangana sub-clusters
    "TS1":      "TELANGANA",
    "TS2":      "TELANGANA",
    # Maharashtra sub-clusters
    "MH1":      "MAHARASHTRA",
    "MH2":      "MAHARASHTRA",
    # Delhi
    "DELHI":    "DELHI",
    # City-level cluster names (separate clusters in CV grid, map to parent state for RTO prefix)
    "BANGALORE":  "KARNATAKA",
    "BANGALORE1": "KARNATAKA",
    "MUMBAI":     "MAHARASHTRA",
    "MUMBAI1":    "MAHARASHTRA",
    "MUMBAI2":    "MAHARASHTRA",
    "PUNE":       "MAHARASHTRA",
    "PUNE1":      "MAHARASHTRA",
    "PUNE2":      "MAHARASHTRA",
    "NAGPUR":     "MAHARASHTRA",
    "JAIPUR":     "RAJASTHAN",
}

# State name to RTO prefix mapping (for filtering RTO codes)
STATE_TO_RTO_PREFIX = {
    "TAMIL NADU": "TN",
    "KARNATAKA": "KA",
    "UTTARAKHAND": ["UK", "UA"],  # Multiple prefixes
    "HARYANA": "HR",
    "GUJARAT": "GJ",
    "MAHARASHTRA": "MH",
    "ANDHRA PRADESH": "AP",
    "TELANGANA": ["TS", "AP"],  # Some Telangana uses AP prefix
    "KERALA": "KL",
    "UTTAR PRADESH": "UP",
    "RAJASTHAN": "RJ",
    "MADHYA PRADESH": "MP",
    "WEST BENGAL": "WB",
    "ODISHA": ["OD", "OR"],
    "BIHAR": "BR",
    "JHARKHAND": "JH",
    "CHATTISGARH": "CG",
    "CHHATTISGARH": "CG",
    "PUNJAB": "PB",
    "HIMACHALPRADESH": "HP",   # No-space form as it appears in CV Grid cluster names
    "HIMACHAL PRADESH": "HP",  # Standard spaced form
    "JAMMU AND KASHMIR": "JK",
    "JAMMUANDKASHMIR": "JK",   # No-space form as it appears in CV Grid cluster names
    "ASSAM": "AS",
    "ARUNACHAL PRADESH": "AR",
    "ARUNACHALPRADESH": "AR",
    "TAMILNADU": "TN",         # No-space form
    "ANDHRAPRADESH": "AP",     # No-space form
    "WESTBENGAL": "WB",        # No-space form
    "DELHI": "DL",
}

# Hardcoded sub-cluster RTO codes (for sub-clusters not in Select District sheet)
# These are derived from manual ICICI Master file analysis
SUB_CLUSTER_RTO_CODES = {
    # UP-East1 sub-cluster (17 RTO codes from manual)
    "UP-EAST1": [
        "UP28",  # AYODHYA
        "UP33",  # RAEBARELI
        "UP36",  # AMETHI
        "UP44",  # SULTANPUR
        "UP45",  # AMBEDKAR NAGAR
        "UP46",  # SHRAWASTI
        "UP47",  # BALRAMPUR
        "UP50",  # AZAMGARH
        "UP53",  # GORAKHPUR
        "UP54",  # MAU
        "UP55",  # SIDDHARTHNAGAR
        "UP58",  # SANT KABIR NAGAR
        "UP60",  # BALLIA
        "UP61",  # GHAZIPUR
        "UP62",  # JAUNPUR
        "UP73",  # KAUSHAMBI
        "UP91",  # HAMIRPUR
    ],
    # UP-West1 sub-cluster (placeholder - needs verification from manual)
    "UP-WEST1": [],
}

# =============================================================================
# CV Grid Column to Expanded Sheet Vehicle Body Type Mapping
# =============================================================================
# Maps CV grid column names (e.g., "MHCV >40T Truck") to the vehicle body type
# values used in the expanded sheet's "Make Model HP" column (column D).
# Used ONLY during sub-cluster resolution (_resolve_sub_cluster_to_rto_codes)
# to filter districts to only those applicable for the specific vehicle type.
#
# Without this, sub-cluster resolution returns ALL districts for a sub-cluster
# regardless of vehicle type — e.g., WB1 returns 22 districts (89 RTO codes)
# even for MHCV >40T Truck which only has 10 applicable districts.
#
# Only MHCV/LCV columns that have body-type granularity in the expanded sheet
# are listed here. SCV, Tractor, PCV, etc. don't have body type entries in
# column D — they use make-specific entries instead.
CV_COLUMN_TO_VEHICLE_BODY_TYPES: Dict[str, List[str]] = {
    # MHCV Truck columns -> "TRUCKS" in expanded sheet
    "MHCV 12-20T TRUCK":       ["TRUCKS"],
    "MHCV 20-40T TRUCK":       ["TRUCKS"],
    "MHCV >40T TRUCK":         ["TRUCKS"],
    # MHCV Tipper/Dumper columns -> "TIPPERS" + "DUMPERS"
    "MHCV 12-20T TIPPER":      ["TIPPERS", "DUMPERS"],
    "MHCV 20-40T TIPPER":      ["TIPPERS", "DUMPERS"],
    "MHCV >40T TIPPER/ DUMPER": ["TIPPERS", "DUMPERS"],
    "MHCV >40T TIPPER/DUMPER": ["TIPPERS", "DUMPERS"],
    # MHCV Tanker columns -> "TANKER"
    "MHCV 12-20T TANKER":      ["TANKER"],
    "MHCV 20-40T TANKER":      ["TANKER"],
    "MHCV >40T TANKER":        ["TANKER"],
    # MHCV Trailer columns -> "TRAILERS"
    "MHCV 20-40T TRAILER":     ["TRAILERS"],
    "MHCV >40T TRAILER":       ["TRAILERS"],
}


# CV Column to Segment mapping (for select district expanded sheet)
CV_COLUMN_TO_SEGMENT = {
    "SCV >= 2450 GVW": "GCVGVW<=3.5TON->2450KG",
    "SCV < 2450 GVW": "GCVGVW<=3.5TON-<=2450KG",
    "SCV <2450 GVW": "GCVGVW<=3.5TON-<=2450KG",
    "SCV >=2450 GVW": "GCVGVW<=3.5TON->2450KG",
    "LCV 3.5-7.5T": "GCVGVW>3.5TON&<=7.5TON",
    "LCV 7.5-12T": "GCVGVW>7.5TON&<=12TON",
    "MHCV 12-20T": "GCVGVW>12000KGSAND<=20000KGS",
    "MHCV 20-40T": "GCVGVW>20000KGSAND<=40000KGS",
    "MHCV >40T": "GCVGVW>40000KGS",
    "TRACTOR": "MISC-DGVW<=7.5TON(TRACTORS)",
    "PCV 3W Electric": "PCV(3W)_ELECTRIC",
    "PCV 3W": "PCV(3W)",
    "PCVTAXI": "PCVTAXI",
    # School Bus — specific size variants must come BEFORE generic "School Bus"
    # so the loop picks the most specific match first
    "School Bus >36": "PCVCC>36_SCHOOLBUS",
    "School Bus 18-36": "PCVCC>18&<=36_SCHOOLBUS",
    "School Bus <18": "PCVCC<=18_SCHOOLBUS",
    "School Bus": "PCVCC<=18_SCHOOLBUS",
}

# Make name mapping for expanded sheet
MAKE_NAME_EXPANDED = {
    "M&M": "M&M",
    "MAHINDRA AND MAHINDRA": "M&M",
    "MAHINDRA": "M&M",
    "TATA MOTORS LTD": "TATAMOTORS",
    "TATA": "TATAMOTORS",
    "ASHOK LEYLAND": "ASHOKLEYLAND",
    "AL": "ASHOKLEYLAND",
    "EICHER": "EICHER",
    "EICHER MOTORS": "EICHER",
    "MARUTI": "MARUTI",
    "SML ISUZU": "SMLISUZU",
}

# Sub-cluster name normalization (CV Grid format -> Expanded sheet format)
SUB_CLUSTER_NORMALIZATION = {
    # UP variations
    "UP-EAST1": "UP1-EAST",
    "UPEAST1": "UP1-EAST",
    "UP-EAST2": "UP2-EAST",
    "UPEAST2": "UP2-EAST",
    "UP-WEST1": "UP1-WEST",
    "UPWEST1": "UP1-WEST",
    "UP-WEST2": "UP2-WEST",
    "UPWEST2": "UP2-WEST",
    # Direct mappings (already correct format)
    "UP1-EAST": "UP1-EAST",
    "UP2-EAST": "UP2-EAST",
    "UP1-WEST": "UP1-WEST",
    "UP2-WEST": "UP2-WEST",
    # Other state sub-clusters
    "WB1": "WB1",
    "WB2": "WB2",
    "HR1": "HR1",
    "HR2": "HR2",
    "KA1": "KA1",
    "KA2": "KA2",
    "UK1": "UK1",
    "UK2": "UK2",
    "AP1": "AP1",
    "AP2": "AP2",
    "JH1": "JH1",
    "JH2": "JH2",
    "JH-1": "JH1",  # Normalize dash notation
    "GJ1": "GJ1",
    "GJ2": "GJ2",
    "HP1": "HP1",
    "HP2": "HP2",
    "OD1": "OD1",
    "OD2": "OD2",
    "BH1": "BH1",
    "BH2": "BH2",
    "RJ1": "RJ1",
    "RJ2": "RJ2",
    "TN1": "TN1",
    "TN2": "TN2",
    "TS1": "TS1",
    "TS2": "TS2",
    "MH1": "MH1",
    "MH2": "MH2",
    "DELHI": "DELHI",
}


def normalize_make(make_str: str) -> str:
    """Normalize make name to standard format"""
    make_map = {
        "M&M": "MAHINDRA AND MAHINDRA",
        "MAHINDRA": "MAHINDRA AND MAHINDRA",
        "TATA": "TATA MOTORS LTD",
        "AL": "ASHOK LEYLAND",
        "ASHOKLEYLAND": "ASHOK LEYLAND",
        "EICHER": "EICHER MOTORS",
        "EITCHER": "EICHER MOTORS",
        "SML ISUZU": "SML ISUZU",
        "SWARAJ": "SWARAJ MAZDA",
    }
    make_upper = make_str.strip().upper()
    return make_map.get(make_upper, make_str.strip().upper())


class SelectDistrictMapper:
    """Maps Select District conditions to specific districts and RTO codes"""

    def __init__(self, cv_grid_file: str, rto_master_file: str = None):
        """
        Initialize mapper with CV Grid file containing Select District sheet.

        Args:
            cv_grid_file: Path to CV Grid Excel file
            rto_master_file: Optional path to RTO master file for district to RTO mapping
        """
        self.cv_grid_file = cv_grid_file
        self.conditions: List[SelectDistrictCondition] = []
        self.district_to_rto: Dict[str, List[str]] = {}
        self.grid_to_rto: Dict[str, List[str]] = {}  # PO GRID MAPPING -> RTO codes
        self.expanded_df: Optional[pd.DataFrame] = None

        # Load Select District sheet
        self._load_select_district_sheet()

        # Load expanded sheet for sub-cluster lookups
        self._load_expanded_sheet()

        # Load RTO master for district to RTO mapping
        if rto_master_file:
            self._load_rto_master(rto_master_file)

    def _load_expanded_sheet(self):
        """Load the select district expanded sheet for sub-cluster lookups"""
        try:
            expanded_file = Path(self.cv_grid_file).parent / "select district expanded.xlsx"
            if expanded_file.exists():
                self.expanded_df = pd.read_excel(expanded_file, sheet_name='Export')
                # Normalize column names
                self.expanded_df.columns = [str(c).strip() for c in self.expanded_df.columns]
                # Normalize values
                for col in ['Segment', 'RTO Cluster', 'District', 'Make Model HP', 'RTO Sub Cluster']:
                    if col in self.expanded_df.columns:
                        self.expanded_df[col] = self.expanded_df[col].astype(str).str.strip().str.upper()
                print(f"Loaded select district expanded sheet with {len(self.expanded_df)} rows")
            else:
                print(f"  Note: select district expanded.xlsx not found at {expanded_file}")
        except Exception as e:
            print(f"Warning: Could not load select district expanded sheet: {e}")

    def get_districts_from_expanded(
        self,
        cv_column: str,
        rto_cluster: str,
        sub_cluster: str,
        make: str = None
    ) -> Tuple[List[str], str]:
        """
        Get districts from expanded sheet based on sub-cluster.

        Args:
            cv_column: CV Grid column name (e.g., "SCV >= 2450 GVW")
            rto_cluster: RTO cluster name (e.g., "WESTBENGAL")
            sub_cluster: Sub-cluster code (e.g., "WB1")
            make: Make filter (e.g., "M&M", "TATA MOTORS LTD")

        Returns:
            Tuple of (list of district names, status)
        """
        if self.expanded_df is None:
            return [], "expanded_sheet_not_loaded"

        # Normalize inputs
        rto_cluster_clean = rto_cluster.upper().strip().replace(" ", "")
        sub_cluster_clean = sub_cluster.upper().strip()

        # Normalize sub-cluster name (e.g., UP-EAST1 -> UP1-EAST)
        sub_cluster_clean = SUB_CLUSTER_NORMALIZATION.get(sub_cluster_clean, sub_cluster_clean)

        # Map CV column to segment
        cv_column_base = cv_column.upper().strip()
        # Remove New/Old suffix for matching
        for suffix in [' NEW', ' OLD', ' ELECTRIC']:
            if cv_column_base.endswith(suffix):
                cv_column_base = cv_column_base[:-len(suffix)].strip()

        segment = None
        for col_pattern, seg in CV_COLUMN_TO_SEGMENT.items():
            if col_pattern.upper() in cv_column_base or cv_column_base in col_pattern.upper():
                segment = seg
                break

        if not segment:
            # Try partial matching on segment column
            return [], "segment_not_mapped"

        # Filter expanded dataframe
        df = self.expanded_df.copy()

        # Filter by cluster (handle spaces)
        df = df[df['RTO Cluster'].str.replace(" ", "") == rto_cluster_clean]

        # Filter by sub-cluster
        df = df[df['RTO Sub Cluster'] == sub_cluster_clean]

        # Filter by segment (literal string match - regex=False to handle parens/special chars)
        df = df[df['Segment'].str.contains(segment.replace(" ", ""), case=False, na=False, regex=False)]

        # Filter by make if provided
        if make:
            make_clean = MAKE_NAME_EXPANDED.get(make.upper().strip(), make.upper().strip())
            df = df[df['Make Model HP'].str.contains(make_clean, case=False, na=False)]

        if len(df) == 0:
            return [], "not_found"

        # Get unique districts
        districts = df['District'].unique().tolist()
        # Filter out invalid values
        districts = [d for d in districts if d and d != 'NAN' and d.strip()]

        if districts:
            return districts, "matched"
        return [], "not_found"

    def _load_select_district_sheet(self):
        """Load and parse the Select District sheet"""
        try:
            df = pd.read_excel(self.cv_grid_file, sheet_name='Select District')
            print(f"Loaded Select District sheet with {len(df.columns)} columns")

            for col in df.columns:
                condition = self._parse_column_header(col)
                if condition:
                    # Get non-null districts from this column
                    districts = df[col].dropna().tolist()
                    districts = [str(d).strip().upper() for d in districts if str(d).strip()]
                    condition.districts = districts
                    self.conditions.append(condition)
                    print(f"  Parsed: {col} -> {len(districts)} districts")

        except Exception as e:
            print(f"Warning: Could not load Select District sheet: {e}")

    def _parse_column_header(self, header: str) -> Optional[SelectDistrictCondition]:
        """
        Parse column header like:
        - "Tractor New(TN)"
        - "LCV 7.5-12T(TN)"
        - "LCV 7.5-12T(Karnataka (TATA age 4-10))"
        - "LCV 7.5-12T(KA (Eicher All Ages))"
        - "SCV <2450 GVW (KA-TATA All Ages)"
        - "SCV <2450 GVW OLD(UK1)"
        - "MISC-DGVW<=7.5TON(CE)(Karnataka)"
        """
        header = str(header).strip()
        if not header:
            return None

        condition = SelectDistrictCondition(cv_column=header, rto_cluster="")

        # Extract case type (New/Old) before parentheses
        case_match = re.search(r'\b(New|OLD)\b', header, re.IGNORECASE)
        if case_match:
            case_type = case_match.group(1).upper()
            if case_type == "NEW":
                condition.case_type = "New"
            elif case_type == "OLD":
                condition.case_type = "Used,Renewal,Renewal Breakin"

        # Try different patterns to extract cluster/state

        # Pattern 1: Simple abbreviation in parentheses - "Tractor New(TN)"
        match = re.search(r'\(([A-Z]{2}[0-9]?)\)$', header)
        if match:
            abbrev = match.group(1).upper()
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(abbrev, abbrev)
            # Extract CV column name (everything before the parentheses)
            cv_col_match = re.match(r'^(.+?)\s*(?:New|OLD)?\s*\([A-Z]{2}', header, re.IGNORECASE)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()
            return condition

        # Pattern 2: State name in parentheses with conditions - "LCV 7.5-12T(Karnataka (TATA age 4-10))"
        match = re.search(r'\(([A-Za-z]+)\s*\(([^)]+)\)\)$', header)
        if match:
            state = match.group(1).upper()
            inner = match.group(2)
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(state, state)

            # Parse inner conditions (make, age)
            # "TATA age 4-10" or "Eicher All Ages"
            make_match = re.search(r'(TATA|M&M|MAHINDRA|EICHER|AL|ASHOKLEYLAND|SML ISUZU|SWARAJ|Others)', inner, re.IGNORECASE)
            if make_match:
                make = make_match.group(1)
                if make.upper() != "OTHERS":
                    condition.make = normalize_make(make)

            age_match = re.search(r'age\s*(\d+)\s*[-–]\s*(\d+)', inner, re.IGNORECASE)
            if age_match:
                condition.age_range = f"{age_match.group(1)}-{age_match.group(2)}"

            # Extract CV column
            cv_col_match = re.match(r'^(.+?)\s*\([A-Za-z]+\s*\(', header)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()

            return condition

        # Pattern 3: Abbreviation with conditions - "LCV 7.5-12T(KA (Eicher All Ages))"
        # Also handles nested parens: "LCV 7.5-12T(KA (Others(SML Isuzu and Swaraj) All Ages))"
        match = re.search(r'\(([A-Z]{2})\s*\((.+)\)\)$', header)
        if match:
            abbrev = match.group(1).upper()
            inner = match.group(2)
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(abbrev, abbrev)

            # Parse inner conditions - look for known makes
            make_match = re.search(r'(TATA|M&M|MAHINDRA|EICHER|AL|ASHOKLEYLAND|SML ISUZU|SWARAJ|Others)', inner, re.IGNORECASE)
            if make_match:
                make = make_match.group(1)
                if make.upper() != "OTHERS":
                    condition.make = normalize_make(make)
                # For "Others", mark it specially so we can match it later
                else:
                    condition.make = None  # Others condition - matches when no specific make is required

            age_match = re.search(r'age\s*(\d+)\s*[-–]\s*(\d+)', inner, re.IGNORECASE)
            if age_match:
                condition.age_range = f"{age_match.group(1)}-{age_match.group(2)}"

            cv_col_match = re.match(r'^(.+?)\s*\([A-Z]{2}\s*\(', header)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()

            return condition

        # Pattern 4: Dash-separated - "SCV <2450 GVW (KA-TATA All Ages)"
        match = re.search(r'\(([A-Z]{2})-([A-Za-z&]+)\s*([^)]*)\)$', header)
        if match:
            abbrev = match.group(1).upper()
            make = match.group(2)
            extra = match.group(3)
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(abbrev, abbrev)

            if make.upper() != "OTHERS":
                condition.make = normalize_make(make)

            if "All Ages" not in extra:
                age_match = re.search(r'(\d+)\s*[-–]\s*(\d+)', extra)
                if age_match:
                    condition.age_range = f"{age_match.group(1)}-{age_match.group(2)}"

            # Extract CV column (everything before the parentheses)
            cv_col_match = re.match(r'^(.+?)\s*(?:New|OLD)?\s*\([A-Z]{2}-', header, re.IGNORECASE)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()

            return condition

        # Pattern 5: Gujarat/state with years - "LCV 7.5-12T((Gujarat) 6-10 Yrs)"
        match = re.search(r'\(\(([A-Za-z]+)\)\s*(\d+)\s*[-–]\s*(\d+)\s*[Yy]rs?\)$', header)
        if match:
            state = match.group(1).upper()
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(state, state)
            condition.age_range = f"{match.group(2)}-{match.group(3)}"

            cv_col_match = re.match(r'^(.+?)\s*\(\(', header)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()

            return condition

        # Pattern 6: State name at end - "MISC-DGVW<=7.5TON(CE)(Karnataka)"
        match = re.search(r'\(([A-Za-z]+)\)$', header)
        if match:
            state = match.group(1).upper()
            condition.rto_cluster = RTO_CLUSTER_ABBREV.get(state, state)

            # Check for sub-type like (CE), (TRACTORS)
            sub_match = re.search(r'\(([A-Z]+)\)\([A-Za-z]+\)$', header)
            if sub_match:
                # This might indicate a vehicle subtype
                pass

            cv_col_match = re.match(r'^(.+?)\s*\([A-Za-z]+\)$', header)
            if cv_col_match:
                condition.cv_column = cv_col_match.group(1).strip()

            return condition

        # Fallback - just use the header as is
        return condition

    def _load_rto_master(self, rto_master_file: str):
        """Load RTO master for district to RTO code mapping"""
        try:
            df = pd.read_excel(rto_master_file)
            # Build district to RTO codes mapping using RTO_CITY column
            for _, row in df.iterrows():
                rto_city = str(row.get('RTO_CITY', '')).strip().upper()
                rto_code = str(row.get('RTO_CODE', '')).strip()
                grid_map = str(row.get('GRID MAPPING', row.get('PO GRID MAPPING', ''))).strip().upper()

                if rto_city and rto_code and rto_city != 'NAN':
                    if rto_city not in self.district_to_rto:
                        self.district_to_rto[rto_city] = []
                    if rto_code not in self.district_to_rto[rto_city]:
                        self.district_to_rto[rto_city].append(rto_code)

                # Also build grid mapping -> RTO codes index (PO GRID MAPPING column)
                # This ensures RTOs like KA54 (city="BANGALORE RURAL", grid="BANGALORE")
                # are included when resolving location name "BANGALORE".
                if grid_map and rto_code and grid_map != 'NAN':
                    if grid_map not in self.grid_to_rto:
                        self.grid_to_rto[grid_map] = []
                    if rto_code not in self.grid_to_rto[grid_map]:
                        self.grid_to_rto[grid_map].append(rto_code)

            print(f"Loaded district to RTO mapping for {len(self.district_to_rto)} districts/cities")
            print(f"Loaded grid mapping to RTO mapping for {len(self.grid_to_rto)} grid clusters")
        except Exception as e:
            print(f"Warning: Could not load RTO master for district mapping: {e}")

    def find_matching_condition(
        self,
        cv_column: str,
        rto_cluster: str,
        make: str = None,
        years: str = None,
        case_type: str = None
    ) -> Optional[SelectDistrictCondition]:
        """
        Find a matching Select District condition.

        Args:
            cv_column: CV Grid column name (e.g., "LCV 7.5-12T", "SCV <2450 GVW")
            rto_cluster: RTO cluster name (e.g., "KARNATAKA", "TAMIL NADU")
            make: Make filter (e.g., "TATA MOTORS LTD")
            years: Age range (e.g., "4-10")
            case_type: Case type (e.g., "New")

        Returns:
            Matching SelectDistrictCondition or None
        """
        cv_column_clean = cv_column.strip().upper()
        rto_cluster_clean = rto_cluster.strip().upper()

        # Normalize make for comparison
        make_clean = None
        is_exclusion_pattern = False  # True if make starts with "!=" (e.g., "!=ASHOK LEYLAND,TATA,...")
        if make:
            make_clean = make.strip().upper()
            # Check if this is an exclusion pattern (i.e., "Others" expanded make)
            is_exclusion_pattern = make_clean.startswith("!=")

        best_match = None
        best_score = 0

        for cond in self.conditions:
            score = 0

            # Check CV column match (partial match)
            cond_cv = cond.cv_column.upper().replace(" ", "")
            cv_clean = cv_column_clean.replace(" ", "")
            if cond_cv in cv_clean or cv_clean in cond_cv:
                score += 10
            else:
                # Try more flexible matching
                # Extract main category (e.g., "LCV 7.5-12T" from "LCV 7.5-12T Old")
                cv_parts = re.split(r'\s+(New|Old|Electric)\s*', cv_column_clean, flags=re.IGNORECASE)
                if cv_parts:
                    cv_base = cv_parts[0].replace(" ", "")
                    if cond_cv in cv_base or cv_base in cond_cv:
                        score += 10
                    else:
                        continue  # No column match, skip
                else:
                    continue

            # Check RTO cluster match
            cond_cluster = cond.rto_cluster.upper()
            if cond_cluster == rto_cluster_clean:
                score += 5
            elif rto_cluster_clean in cond_cluster or cond_cluster in rto_cluster_clean:
                score += 3
            else:
                continue  # No cluster match, skip

            # Check make match
            # Special case: if input make is an exclusion pattern ("!=..."), it represents "Others"
            # Match it ONLY with conditions that have make=None (Others conditions)
            # Skip conditions where cond.make is in the exclusion list
            if is_exclusion_pattern:
                if cond.make is None:
                    # Exclusion pattern matches "Others" condition (which has make=None)
                    score += 3
                elif cond.make and cond.make.upper() in make_clean:
                    # This make is in the exclusion list - skip it
                    continue
                # else: condition has make that's not in exclusion list - allow to continue
            elif cond.make and make_clean:
                if cond.make.upper() in make_clean or make_clean in cond.make.upper():
                    score += 3
                else:
                    continue  # Make doesn't match, skip
            elif cond.make and not make_clean:
                continue  # Condition requires make but none provided

            # Check age range match
            if cond.age_range and years:
                cond_ages = cond.age_range.split("-")
                years_parts = years.split("-")
                if len(cond_ages) == 2 and len(years_parts) == 2:
                    try:
                        cond_start = float(cond_ages[0])
                        cond_end = float(cond_ages[1])
                        year_start = float(years_parts[0])
                        year_end = float(years_parts[1])
                        # Check if ranges overlap
                        if year_start <= cond_end and year_end >= cond_start:
                            score += 2
                    except ValueError:
                        pass

            # Check case type match
            if cond.case_type and case_type:
                if cond.case_type.upper() in case_type.upper() or case_type.upper() in cond.case_type.upper():
                    score += 1

            if score > best_score:
                best_score = score
                best_match = cond

        return best_match if best_score >= 15 else None  # Require at least column + cluster match

    def get_districts_for_condition(
        self,
        cv_column: str,
        rto_cluster: str,
        make: str = None,
        years: str = None,
        case_type: str = None
    ) -> Tuple[List[str], str]:
        """
        Get list of districts for a Select District condition.

        Returns:
            Tuple of (list of district names, status)
            Status: "matched" or "not_found"
        """
        condition = self.find_matching_condition(cv_column, rto_cluster, make, years, case_type)
        if condition and condition.districts:
            return condition.districts, "matched"
        return [], "not_found"

    def _resolve_sub_cluster_to_rto_codes(self, sub_cluster: str, cv_column: str = None) -> List[str]:
        """
        Resolve a sub-cluster code (e.g., "WB1", "WB2") to its RTO codes.

        Uses the expanded sheet to find all districts belonging to the sub-cluster,
        then resolves each district to RTO codes via district_to_rto and grid_to_rto.

        When cv_column is provided and maps to a vehicle body type (e.g.,
        "MHCV >40T Truck" -> "TRUCKS"), the expanded sheet is further filtered
        by the "Make Model HP" column to return only districts applicable to
        that vehicle type.  This prevents over-broadening — e.g., WB1 has 22
        districts overall but only 10 for TRUCKS.

        Args:
            sub_cluster: Sub-cluster code (e.g., "WB1")
            cv_column: Optional CV Grid column name (e.g., "MHCV >40T Truck")
                       Used to filter by vehicle body type in the expanded sheet.

        Returns:
            Sorted list of RTO codes, or empty list if resolution fails
        """
        if self.expanded_df is None or sub_cluster not in SUB_CLUSTER_TO_STATE:
            return []

        parent_state = SUB_CLUSTER_TO_STATE[sub_cluster]
        sub_cluster_norm = SUB_CLUSTER_NORMALIZATION.get(sub_cluster, sub_cluster)

        # Find the parent cluster name in the expanded sheet (e.g., "WESTBENGAL")
        # Use the state name without spaces (matches expanded sheet format)
        rto_cluster_nospace = parent_state.upper().replace(" ", "")

        # Get unique districts for this sub-cluster from the expanded sheet
        df = self.expanded_df
        mask = (
            (df['RTO Cluster'].str.replace(" ", "") == rto_cluster_nospace) &
            (df['RTO Sub Cluster'] == sub_cluster_norm)
        )
        sub_df = df[mask]
        if len(sub_df) == 0:
            return []

        # --- Vehicle body type filtering (column D) ---
        # If cv_column maps to specific vehicle body types, filter the expanded
        # sheet rows to only those matching the body type.  This narrows the
        # district list to what's actually applicable for the vehicle type.
        body_types = None
        if cv_column:
            cv_col_upper = cv_column.upper().strip()
            # Remove trailing "New"/"Old" to match the mapping keys
            for suffix in (' NEW', ' OLD'):
                if cv_col_upper.endswith(suffix):
                    cv_col_upper = cv_col_upper[:-len(suffix)].strip()
            body_types = CV_COLUMN_TO_VEHICLE_BODY_TYPES.get(cv_col_upper)

        if body_types and 'Make Model HP' in sub_df.columns:
            filtered_df = sub_df[sub_df['Make Model HP'].isin(body_types)]
            if len(filtered_df) > 0:
                districts = filtered_df['District'].unique().tolist()
            else:
                # No rows for this body type — fall back to all districts
                districts = sub_df['District'].unique().tolist()
        else:
            districts = sub_df['District'].unique().tolist()

        districts = [d for d in districts if d and d != 'NAN' and d.strip()]

        # Exclude city cluster districts — they have their own separate CV Grid clusters
        # (e.g. SURAT is a standalone cluster in the CV Grid, so GJ1 should not include it)
        districts = [d for d in districts if d.upper() not in CITY_CLUSTER_DISTRICT_EXCLUSIONS]

        if not districts:
            return []

        # Resolve each district to RTO codes using the district_to_rto mapping.
        # District names in expanded sheet may differ from RTO master city names,
        # so we apply name corrections and sub-city expansion.
        rto_codes = set()
        for dist in districts:
            dist_upper = dist.upper().strip()
            # Skip generic state-level entries (e.g., "WESTBENGAL" in the expanded
            # sheet means the whole state, which would over-broaden the result)
            if dist_upper in ('WESTBENGAL', 'NAN', '') or dist_upper == rto_cluster_nospace:
                continue

            # Check if this district has multiple RTO cities (DISTRICT_SUB_CITIES)
            if dist_upper in DISTRICT_SUB_CITIES:
                for city in DISTRICT_SUB_CITIES[dist_upper]:
                    city_upper = city.upper().strip()
                    if city_upper in self.district_to_rto:
                        rto_codes.update(self.district_to_rto[city_upper])
                    elif city_upper in self.grid_to_rto:
                        # Fallback: some RTOs have city name only in PO GRID MAPPING
                        # (e.g., GJ39 has RTO_CITY="GUJARAT" but grid="GANDHIDHAM")
                        rto_codes.update(self.grid_to_rto[city_upper])
                continue  # Sub-cities fully cover this district

            # Single-city district: use correction and standard lookup
            corrected = DISTRICT_NAME_CORRECTIONS.get(dist_upper, dist_upper)

            # Try exact match in district_to_rto
            if corrected in self.district_to_rto:
                rto_codes.update(self.district_to_rto[corrected])
            elif dist_upper in self.district_to_rto:
                rto_codes.update(self.district_to_rto[dist_upper])
            else:
                # Try no-space match
                dist_nospace = corrected.replace(" ", "")
                for key in self.district_to_rto.keys():
                    if key.replace(" ", "") == dist_nospace:
                        rto_codes.update(self.district_to_rto[key])
                        break

        # Filter by state prefix to avoid cross-state leakage
        prefixes = STATE_TO_RTO_PREFIX.get(parent_state)
        if prefixes:
            if isinstance(prefixes, str):
                prefixes = [prefixes]
            rto_codes = {c for c in rto_codes if any(c.startswith(p) for p in prefixes)}

        return sorted(rto_codes)

    def get_rto_codes_for_districts(self, districts: List[str], rto_cluster: str = None, cv_column: str = None) -> List[str]:
        """
        Convert district names to RTO codes.

        Checks CC_LOCATION_ALIASES first for conceptual location names like
        "For Mumbai Surrounding" or "Pune All RTO" that don't appear in the
        RTO master as individual city rows.

        Args:
            districts: List of district names
            rto_cluster: Optional RTO cluster/state name to filter codes (e.g., "HARYANA")
            cv_column: Optional CV Grid column name (e.g., "MHCV >40T Truck").
                       Passed to sub-cluster resolution to filter by vehicle body type.

        Returns:
            List of RTO codes
        """
        rto_codes = []
        unmatched = []

        for district in districts:
            district_upper = district.upper().strip()
            matched = False

            # --- Check CC_LOCATION_ALIASES first (conceptual names like "For Mumbai Surrounding") ---
            # Strip common trailing qualifiers that don't affect meaning (e.g., " only", " rto only")
            alias_key = re.sub(r'\s+(only|all\s+rto|rto\s+only)\s*$', '', district_upper, flags=re.IGNORECASE).strip()
            if alias_key in CC_LOCATION_ALIASES:
                rto_codes.extend(CC_LOCATION_ALIASES[alias_key])
                matched = True
            elif district_upper in CC_LOCATION_ALIASES:
                rto_codes.extend(CC_LOCATION_ALIASES[district_upper])
                matched = True

            # --- Check if alias_key is a sub-cluster code (e.g., "WB1", "GJ1", "HP1") ---
            # Sub-cluster codes like WB1, WB2 are used in CC rules (e.g., "WB1 RTO only")
            # but don't appear as city/district names in the RTO master.
            # Resolve them by looking up districts from the expanded sheet, then
            # resolving each district to RTO codes via the district_to_rto mapping.
            if not matched and alias_key in SUB_CLUSTER_TO_STATE:
                sub_codes = self._resolve_sub_cluster_to_rto_codes(alias_key, cv_column=cv_column)
                if sub_codes:
                    rto_codes.extend(sub_codes)
                    matched = True
                    vt_note = ""
                    if cv_column:
                        cv_col_upper = cv_column.upper().strip()
                        for sfx in (' NEW', ' OLD'):
                            if cv_col_upper.endswith(sfx):
                                cv_col_upper = cv_col_upper[:-len(sfx)].strip()
                        bt = CV_COLUMN_TO_VEHICLE_BODY_TYPES.get(cv_col_upper)
                        if bt:
                            vt_note = f" (filtered by {','.join(bt)})"
                    print(f"  Resolved sub-cluster '{alias_key}' -> {len(sub_codes)} RTO codes{vt_note}")

            if matched:
                continue

            # Apply district name corrections first
            corrected_name = DISTRICT_NAME_CORRECTIONS.get(district_upper, district_upper)

            # Also strip trailing "only" before RTO master lookup (e.g. "Chandrapur only" -> "CHANDRAPUR")
            corrected_name_clean = re.sub(r'\s+only\s*$', '', corrected_name, flags=re.IGNORECASE).strip()
            if corrected_name_clean != corrected_name:
                corrected_name = corrected_name_clean

            # Try exact match first
            if corrected_name in self.district_to_rto:
                rto_codes.extend(self.district_to_rto[corrected_name])
                matched = True
            elif district_upper in self.district_to_rto:
                rto_codes.extend(self.district_to_rto[district_upper])
                matched = True
            else:
                # Try exact match without spaces
                district_nospace = corrected_name.replace(" ", "")
                for key in self.district_to_rto.keys():
                    if key.replace(" ", "") == district_nospace:
                        rto_codes.extend(self.district_to_rto[key])
                        matched = True
                        break

            if not matched:
                # Fallback: try PO GRID MAPPING lookup.
                # Handles cases where RTO_CITY differs from the grid name
                # (e.g. KA54 has city="BANGALORE RURAL" but grid="BANGALORE").
                if corrected_name in self.grid_to_rto:
                    rto_codes.extend(self.grid_to_rto[corrected_name])
                    matched = True
                elif district_upper in self.grid_to_rto:
                    rto_codes.extend(self.grid_to_rto[district_upper])
                    matched = True

            if not matched:
                # Last-resort fallback: if the district string contains spaces and doesn't
                # match as a whole, try splitting it into individual space-separated tokens
                # and resolving each one.  This handles CC rule rto_location values like
                # "Udaipur Jodhpur" which the parser delivers as a single string because
                # the CC sheet uses a space rather than a comma as separator.
                # We only accept the split if EVERY token resolves to at least one RTO code
                # (to avoid silently ignoring multi-word city names like "Sawai Madhopur").
                parts = district_upper.split()
                if len(parts) > 1:
                    part_codes_all = []
                    all_resolved = True
                    for part in parts:
                        part_corrected = DISTRICT_NAME_CORRECTIONS.get(part, part)
                        part_codes: List[str] = []
                        if part_corrected in self.district_to_rto:
                            part_codes.extend(self.district_to_rto[part_corrected])
                        elif part in self.district_to_rto:
                            part_codes.extend(self.district_to_rto[part])
                        elif part_corrected in self.grid_to_rto:
                            part_codes.extend(self.grid_to_rto[part_corrected])
                        elif part in self.grid_to_rto:
                            part_codes.extend(self.grid_to_rto[part])
                        if part_codes:
                            part_codes_all.extend(part_codes)
                        else:
                            all_resolved = False
                            break
                    if all_resolved and part_codes_all:
                        rto_codes.extend(part_codes_all)
                        matched = True

            if not matched:
                unmatched.append(district_upper)
            else:
                # Even if city lookup matched, also merge grid-mapped RTOs to catch
                # RTOs like KA54 whose city name differs from the grid name.
                grid_key = corrected_name if corrected_name in self.grid_to_rto else (
                    district_upper if district_upper in self.grid_to_rto else None
                )
                if grid_key:
                    for code in self.grid_to_rto[grid_key]:
                        if code not in rto_codes:
                            rto_codes.append(code)

        # Filter by state if provided
        if rto_cluster:
            cluster_upper = rto_cluster.upper().strip()
            # Resolve sub-cluster names (e.g. "UP-EAST") to their parent state
            # ("UTTAR PRADESH") so that the prefix filter works correctly.
            # Without this, sub-cluster names return None from STATE_TO_RTO_PREFIX
            # and no filtering is applied, allowing cross-state district collisions.
            resolved_state = SUB_CLUSTER_TO_STATE.get(cluster_upper, cluster_upper)
            prefixes = STATE_TO_RTO_PREFIX.get(resolved_state, None)

            if prefixes:
                if isinstance(prefixes, str):
                    prefixes = [prefixes]
                # Also allow explicit legacy codes for this state (e.g. UP04-UP10 for UTTARAKHAND)
                legacy_allowed = LEGACY_RTO_CODES.get(cluster_upper, set())
                # Filter to only codes matching the state prefixes OR in the explicit legacy allowlist
                rto_codes = [code for code in rto_codes if
                             any(code.startswith(p) for p in prefixes) or code in legacy_allowed]

        if unmatched:
            print(f"  Warning: {len(unmatched)} districts not matched: {unmatched[:5]}...")

        return sorted(set(rto_codes))


def test_select_district_mapper():
    """Test the Select District mapper"""
    base_dir = Path(__file__).parent.parent
    cv_grid_file = base_dir / "input" / "CV Grid_Nov 25 (3).xlsx"
    rto_file = base_dir / "input" / "Copy of RTO Code master Vertical & GEO and Cluster mapping.xlsx"

    mapper = SelectDistrictMapper(str(cv_grid_file), str(rto_file))

    print("\n" + "=" * 80)
    print("Select District Mapper Test")
    print("=" * 80)

    # Test cases based on actual CV Grid patterns
    test_cases = [
        ("Tractor New", "TAMIL NADU", None, None, "New"),
        ("LCV 7.5-12T", "TAMIL NADU", None, None, None),
        ("LCV 7.5-12T", "KARNATAKA", "TATA MOTORS LTD", "4-10", None),
        ("LCV 7.5-12T", "KARNATAKA", "EICHER MOTORS", None, None),
        ("SCV <2450 GVW", "KARNATAKA", "TATA MOTORS LTD", None, None),
        ("SCV <2450 GVW", "KARNATAKA", "MAHINDRA AND MAHINDRA", None, None),
        ("SCV <2450 GVW", "UTTARAKHAND", None, None, "New"),
        ("SCV <2450 GVW Old", "UTTARAKHAND", None, None, None),
        ("LCV 7.5-12T", "GUJARAT", None, "6-10", None),
    ]

    for cv_col, cluster, make, years, case_type in test_cases:
        print(f"\nQuery: {cv_col} | {cluster} | Make={make} | Years={years} | Case={case_type}")
        districts, status = mapper.get_districts_for_condition(cv_col, cluster, make, years, case_type)
        print(f"  Status: {status}")
        print(f"  Districts ({len(districts)}): {', '.join(districts[:10])}{'...' if len(districts) > 10 else ''}")

        if districts:
            rto_codes = mapper.get_rto_codes_for_districts(districts)
            print(f"  RTO Codes ({len(rto_codes)}): {', '.join(rto_codes[:10])}{'...' if len(rto_codes) > 10 else ''}")


if __name__ == "__main__":
    test_select_district_mapper()
