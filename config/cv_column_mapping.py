"""
CV Grid Column Mapping Configuration

Maps CV Grid column names to output file fields.
Based on manual file: Nov_(GCV-Online)_Uploader_Pay-In.xlsx
"""

# Non-electric fuel types (used when excluding Electric from generic columns)
NON_ELECTRIC_FUEL_TYPES = "CNG,Diesel,LPG,Petrol,Petrol/CNG,Petrol/LPG"

# Default Vehicle Sub Types for different categories
VEHICLE_SUB_TYPES = {
    "GCV_3W": "Auto",
    "GCV_3W_ELECTRIC": "Auto,E-Rickshaw,ECART",
    "SCV": "Dumper,Pick Up/Delivery Van,Tipper,Trailer,Tractor,Tanker,Truck,Refrigerated Van,Bulker,DELIVERY VAN,GARBAGE CARRIER,CHICKEN CARRIER,E GARBAGE CARRIER,Container,Flatbed,Generator Van,Loader,Greater Than Six Seater",
    "LCV": "Dumper,Pick Up/Delivery Van,Tipper,Trailer,Tractor,Tanker,Truck,Refrigerated Van,Bulker,DELIVERY VAN,GARBAGE CARRIER,CHICKEN CARRIER,E GARBAGE CARRIER,Container,Flatbed,Generator Van,Loader,Greater Than Six Seater",
    "MHCV_TANKER": "Tanker",
    "MHCV_TIPPER": "Tipper,Dumper",
    "MHCV_TRUCK": "Truck",
    "MHCV_TRAILER": "Trailer",
    "TRACTOR": "Harvester,Agricultural Tractor",  # Misc sub-types for agricultural tractors (matches ICICI Master)
    "MISC_CE": "Construction Equipments,Agricultural Equipments,Trailer Only,Ambulance,Generator Van,HEARSE,Fire Brigade,TRACTOR / TRAILER,Recovery Van,Tractor Loader,Loader,Fork Lift Trucks,Excavators,Backhoe Loader,Motor Grader,Compactor,Road Rollers,Plane Loaders and Other,Road Sweeper,Bulldozer,Drilling Rigs,Transit Mixer,Jetting Machine,Towing Van,Compressors,Fire Vehicles,Others",  # Full CE sub-type list (excl. Crane, Agricultural Tractor, Harvester)
    "PCV_3W": "Auto",
    "PCV_3W_ELECTRIC": "Auto,E-Rickshaw,ECART",
    "SCHOOL_BUS": "Bus",
    "STAFF_BUS": "Bus",
    "PCV_TAXI": "Car",  # Taxi uses Car as vehicle sub type
    "PCV_2W": "Commercial Bike,Commercial Scooter",
}

# CV Grid column to output mapping
# Each column maps to: Vehicle Type, Vehicle Sub Type, Gross Weight, Fuel Type, additional conditions
CV_COLUMN_MAPPING = {
    # GCV 3W (3 Wheeler Goods Carrying)
    # Note: GCV 3W has NO Gross Weight constraint (matches reference file)
    # Note: GCV 3W New/Old exclude Electric (Electric has separate column)
    "GCV 3W New": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["GCV_3W"],
        "gross_weight": None,  # GCV 3W has no gross weight constraint
        "fuel_type": NON_ELECTRIC_FUEL_TYPES,  # Exclude Electric (separate column exists)
        "case_type": "New",
        "seating_capacity": None,
    },
    "GCV 3W Old": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["GCV_3W"],
        "gross_weight": None,  # GCV 3W has no gross weight constraint
        "fuel_type": NON_ELECTRIC_FUEL_TYPES,  # Exclude Electric (separate column exists)
        "case_type": "Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "GCV 3W Electric": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["GCV_3W_ELECTRIC"],
        "gross_weight": None,  # GCV 3W has no gross weight constraint
        "fuel_type": "Electric",
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # SCV (Small Commercial Vehicle)
    # Note: SCV <2450 GVW covers vehicles with GVW less than 2450 kg
    "SCV <2450 GVW New": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCV"],
        "gross_weight": "0-2450",
        "fuel_type": None,
        "case_type": "New",
        "seating_capacity": None,
    },
    "SCV <2450 GVW Old": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCV"],
        "gross_weight": "0-2450",
        "fuel_type": None,
        "case_type": "Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "SCV >= 2450 GVW New": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCV"],
        "gross_weight": "2451-3500",
        "fuel_type": None,
        "case_type": "New",
        "seating_capacity": None,
    },
    "SCV >= 2450 GVW Old": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCV"],
        "gross_weight": "2451-3500",
        "fuel_type": None,
        "case_type": "Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # LCV (Light Commercial Vehicle)
    "LCV 3.5-7.5T": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["LCV"],
        "gross_weight": "3501-7500",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "LCV 7.5-12T": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["LCV"],
        "gross_weight": "7501-12000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # MHCV 12-20T (Medium/Heavy Commercial Vehicle)
    "MHCV 12-20T Tanker": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TANKER"],
        "gross_weight": "12001-20000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV 12-20T Tipper": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TIPPER"],
        "gross_weight": "12001-20000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV 12-20T Truck": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TRUCK"],
        "gross_weight": "12001-20000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # MHCV 20-40T
    "MHCV 20-40T Tanker": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TANKER"],
        "gross_weight": "20001-40000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV 20-40T Tipper": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TIPPER"],
        "gross_weight": "20001-40000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV 20-40T Truck": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TRUCK"],
        "gross_weight": "20001-40000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV 20-40T Trailer": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TRAILER"],
        "gross_weight": "20001-40000",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # MHCV >40T
    "MHCV >40T Tanker": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TANKER"],
        "gross_weight": "40001-99999",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV >40T Tipper/ Dumper": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TIPPER"],
        "gross_weight": "40001-99999",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV >40T Trailer": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TRAILER"],
        "gross_weight": "40001-99999",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "MHCV >40T Truck": {
        "vehicle_type": "Goods Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MHCV_TRUCK"],
        "gross_weight": "40001-99999",
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # Misc / CE
    # Note: vehicle_sub_type uses "Other than AG Tractor" (Vehicle Subtype Code from ICICI Master)
    # The full CE sub-type list is in ICICI Master's "Vehicle Sub Type" column but the
    # comparison uses "Vehicle Subtype Code" for "Other than GCV" segments.
    # Crane and Mobile Crane rows generated from cells like "Crane:0%,Mobile Crane:0%,Others:49%"
    # must be suppressed (exclude_vehicle_sub_types), since this is an "Excluding CRANES" segment.
    # The "Others" rows use "!=..." syntax which is remapped to column default by process_cv_grid.py.
    "MIsc D CE (Excluding CRANES)": {
        "vehicle_type": "Misc",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["MISC_CE"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
        "exclude_vehicle_sub_types": "Crane,Mobile Crane",  # Suppress 0% Crane/Mobile Crane rows
    },

    # Tractor
    # Note: Tractors are agricultural machines classified under Misc (not Goods Carrying Vehicle)
    # Vehicle Sub Type = "Harvester,Agricultural Tractor" as per ICICI Master & Nomenclature
    "Tractor New": {
        "vehicle_type": "Misc",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["TRACTOR"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New",
        "seating_capacity": None,
    },
    "Tractor Old": {
        "vehicle_type": "Misc",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["TRACTOR"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # PCV 3W (3 Wheeler Passenger Carrying)
    "PCV 3W Petrol/CNG New": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_3W"],
        "gross_weight": None,
        "fuel_type": "CNG,LPG,Petrol,Petrol/CNG,Petrol/LPG",
        "case_type": "New",
        "seating_capacity": None,
    },
    "PCV 3W Petrol/CNG Old": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_3W"],
        "gross_weight": None,
        "fuel_type": "CNG,LPG,Petrol,Petrol/CNG,Petrol/LPG",
        "case_type": "Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "PCV 3W Others (Diesel)": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_3W"],
        "gross_weight": None,
        "fuel_type": "Diesel",
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "PCV 3W Electric": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_3W_ELECTRIC"],
        "gross_weight": None,
        "fuel_type": "Electric",
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },

    # School Bus
    # Vehicle Sub Usage Type: "School Bus,Contract Bus School" as per manual file
    "School Bus <18": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCHOOL_BUS"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": "0-17",
        "vehicle_sub_usage_type": "School Bus,Contract Bus School",
    },
    "School Bus 18-36": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCHOOL_BUS"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": "18-36",
        "vehicle_sub_usage_type": "School Bus,Contract Bus School",
    },
    "School Bus >36": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["SCHOOL_BUS"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": "37-999",
        "vehicle_sub_usage_type": "School Bus,Contract Bus School",
    },

    # Staff Bus
    # Vehicle Sub Usage Type: "Contract Bus Staff" as per manual file
    "Staff Bus >18": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["STAFF_BUS"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": "19-999",
        "vehicle_sub_usage_type": "Contract Bus Staff",
    },

    # PCV Taxi
    # Note: PCVTAXI<=1000CC and PCVTAXI>1000CC exclude Electric (Electric has separate column)
    # Note: No global model exclusion — model restrictions come from cell values only
    #       (e.g. "Omni|Magic|Eeco:0%,OTHERS:50%" in complex_cell_value_mapping.json)
    "PCVTAXI_ELECTRIC": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_TAXI"],
        "gross_weight": None,
        "fuel_type": "Electric",
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
    "PCVTAXI<=1000CC": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_TAXI"],
        "gross_weight": None,
        "fuel_type": NON_ELECTRIC_FUEL_TYPES,  # Exclude Electric (separate column exists)
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
        "vehicle_cc": "0-1000",
    },
    "PCVTAXI>1000CC": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_TAXI"],
        "gross_weight": None,
        "fuel_type": NON_ELECTRIC_FUEL_TYPES,  # Exclude Electric (separate column exists)
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
        "vehicle_cc": "1001-9999",
    },

    # PCV 2W (2 Wheeler Passenger Carrying)
    "PCV(2W)": {
        "vehicle_type": "Passenger Carrying Vehicle",
        "vehicle_sub_type": VEHICLE_SUB_TYPES["PCV_2W"],
        "gross_weight": None,
        "fuel_type": None,
        "case_type": "New,Used,Renewal,Renewal Breakin",
        "seating_capacity": None,
    },
}

# Make name normalization mapping
MAKE_NORMALIZATION = {
    "M&M": "MAHINDRA AND MAHINDRA",
    "MAHINDRA": "MAHINDRA AND MAHINDRA",
    "TATA": "TATA MOTORS LTD",
    "AL": "ASHOK LEYLAND",
    "ASHOKLEYLAND": "ASHOK LEYLAND",
    "EICHER": "EICHER MOTORS",
    "EITCHER": "EICHER MOTORS",
    "PIAGGIO": "PIAGGIO",
    "BAJAJ": "BAJAJ",
    "MARUTI": "MARUTI SUZUKI",
}

# RTO Cluster name normalization
RTO_CLUSTER_NORMALIZATION = {
    "ANDHRAPRADESH": "ANDHRA PRADESH",
    "ARUNACHALPRADESH": "ARUNACHAL PRADESH",
    "HIMACHALPRADESH": "HIMACHAL PRADESH",
    "MADHYAPRADESH": "MADHYA PRADESH",
    "UTTARPRADESH": "UP-EAST",  # Default, may need splitting
    "WESTBENGAL": "WEST BENGAL",
    "TAMILNADU": "TAMIL NADU",
    "JAMMU&KASHMIR": "JAMMU AND KASHMIR",
    "ANDAMAN&NICOBAR": "WEST BENGAL",  # Maps to West Bengal as per RTO master
    "CHHATTISGARH": "CHATTISGARH",
    "VISHAKAPATTNAM": "VISAKHAPATNAM",
    "BHUBANESHWAR&CUTTAK": "ODISHA",
    "AHMEDABAD & GANDHINAGAR": "AHMEDABAD",
}

# Policy type mapping from cell value keywords
POLICY_TYPE_MAPPING = {
    "AOTP": "Third Party",
    "TP": "Third Party",
    "COMP": "Comprehensive",
    "OD": "Comprehensive",  # OD implies comprehensive
}
