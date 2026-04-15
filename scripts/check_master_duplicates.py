"""
Duplicate Check on Master File

Checks uniqueness of the condition columns + RTO Code*.
Any RTO code that appears more than once for the same condition
is written to a separate duplicates file.

Usage:
    python check_master_duplicates.py <master_file.xlsx>
    python check_master_duplicates.py <master_file.xlsx> --output <duplicates_file.xlsx>
"""

import sys
import argparse
import pandas as pd
from pathlib import Path


# Columns that define a "unique condition" (besides RTO Code*)
CONDITION_COLS = [
    "Start Date*",
    "End Date",
    "Insurer*",
    "Vehicle Type*",
    "Vehicle Sub Type",
    "Policy Type*",
    "Fuel Type",
    "Vehicle Usage Type",
    "Make",
    "Model",
    "Vehicle CC",
    "KWH",
    "Seating Capacity",
    "Gross Weight",
    "Gross Weight Category",
    "NCB",
    "Is NCB",
    "ZD/NZD",
    "CPA",
    "CPA Premium",
    "Years",
    "Case Type",
    "Booking Mode",
    "Fourth Year Renewal*",
    "Inspection Type",
    "Inspection Agency",
    "OD Tenure",
    "TP Tenure",
    "OD Discount",
    "Owner Type",
    "Vehicle Sub Usage Type",
    "GIBPL Retention",
    "Booking Code",
    "Is Rollover",
    "IMT 34",
    "Vehicle Permit Usage Types",
    "Kaali Peeli",
    "OLA / UBER",
    "Harvestor",
    "LPG Gas tanker",
    "Flat Beds",
    "Request ID",
    "Carrying Capacity",
    "Customer Name",
    "GCD Code",
    "GCD Type",
    "City Taxi Meter",
    "Source",
    "Sub Source",
    "IDV",
]

RTO_COL = "RTO Code*"


def check_duplicates(master_path: str, output_path: str = None) -> str:
    """
    Find duplicate rows in master file based on condition columns + RTO Code*.

    Args:
        master_path:  Path to master .xlsx file
        output_path:  Optional path for duplicates output file

    Returns:
        Path to duplicates file (empty sheet written if no duplicates found)
    """
    master_path = Path(master_path)
    if not master_path.exists():
        raise FileNotFoundError(f"Master file not found: {master_path}")

    print(f"Reading master file: {master_path}")
    df = pd.read_excel(master_path, sheet_name=0)
    print(f"  Loaded {len(df):,} rows × {len(df.columns)} columns")

    # ------------------------------------------------------------------ #
    # Skip needs_review rows                                               #
    # ------------------------------------------------------------------ #
    if "Status" in df.columns:
        needs_review_mask = df["Status"].astype(str).str.strip().str.lower() == "needs_review"
        skipped_nr = needs_review_mask.sum()
        df = df[~needs_review_mask].reset_index(drop=True)
        print(f"  Skipped {skipped_nr:,} needs_review rows → {len(df):,} rows remaining")

    # Verify columns exist; warn & skip missing ones
    available = set(df.columns)
    missing = [c for c in CONDITION_COLS if c not in available]
    if missing:
        print(f"  Warning: {len(missing)} condition columns not found and will be skipped:")
        for m in missing:
            print(f"    - {m}")

    key_cols = [RTO_COL] + [c for c in CONDITION_COLS if c in available]

    if RTO_COL not in available:
        raise ValueError(f"'{RTO_COL}' column not found in master file.")

    # ------------------------------------------------------------------ #
    # Normalise key columns for comparison                                 #
    # NaN vs empty string should be treated as the same value             #
    # ------------------------------------------------------------------ #
    df_key = df[key_cols].copy()
    df_key = df_key.fillna("").astype(str).apply(lambda col: col.str.strip())

    # ------------------------------------------------------------------ #
    # Find duplicates + add count column                                   #
    # ------------------------------------------------------------------ #
    # Compute group size per key (using the normalised df_key)
    df_key["_Duplicate_Count"] = df_key.groupby(key_cols)[key_cols[0]].transform("size")

    dup_mask = df_key.duplicated(subset=key_cols, keep=False)

    # Build duplicate dataframe with count prepended
    dup_df = df[dup_mask].copy()
    dup_df.insert(0, "_Duplicate_Count", df_key.loc[dup_mask, "_Duplicate_Count"].values)

    total_dup_rows = len(dup_df)
    unique_dup_groups = df_key[dup_mask].drop_duplicates(subset=key_cols).shape[0]

    print(f"\nDuplicate Check Results (needs_review rows excluded):")
    print(f"  Total rows checked         : {len(df):,}")
    print(f"  Duplicate rows found       : {total_dup_rows:,}")
    print(f"  Unique duplicate conditions: {unique_dup_groups:,}")

    # Sort so duplicate groups appear together (by RTO code + Description)
    sort_cols = [RTO_COL]
    if "Description*" in dup_df.columns:
        sort_cols.append("Description*")
    dup_df = dup_df.sort_values(sort_cols).reset_index(drop=True)

    # ------------------------------------------------------------------ #
    # Derive output path                                                   #
    # ------------------------------------------------------------------ #
    if output_path is None:
        stem = master_path.stem  # e.g. CV_Grid_20260402_070448_Master
        output_path = master_path.parent / f"{stem}_Duplicates.xlsx"
    output_path = Path(output_path)

    # ------------------------------------------------------------------ #
    # Write output                                                         #
    # ------------------------------------------------------------------ #
    print(f"\nWriting duplicates file: {output_path}")
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        if len(dup_df) > 0:
            dup_df.to_excel(writer, sheet_name="Duplicates", index=False)
        else:
            # Write an empty sheet with headers so the file is still valid
            pd.DataFrame(columns=["_Duplicate_Count"] + list(df.columns)).to_excel(
                writer, sheet_name="Duplicates", index=False
            )

        # Summary sheet
        summary_rows = []
        if len(dup_df) > 0:
            # Group by RTO + cluster + column to show where duplicates originate
            group_cols = [RTO_COL]
            if "_RTO_Cluster" in dup_df.columns:
                group_cols.append("_RTO_Cluster")
            if "_Column" in dup_df.columns:
                group_cols.append("_Column")

            summary = (
                dup_df.groupby(group_cols)
                .size()
                .reset_index(name="Duplicate_Row_Count")
                .sort_values("Duplicate_Row_Count", ascending=False)
            )
            summary.to_excel(writer, sheet_name="Summary", index=False)
            summary_rows = summary.head(10).to_dict("records")

    print(f"Done. Duplicates file saved to: {output_path}")

    if total_dup_rows == 0:
        print("\nNo duplicates found!")
    else:
        print(f"\nTop duplicate RTO codes (by count):")
        for row in summary_rows[:10]:
            parts = [f"{k}={v}" for k, v in row.items()]
            print(f"  {' | '.join(parts)}")

    return str(output_path)


def main():
    parser = argparse.ArgumentParser(
        description="Find duplicate rows in master CV Grid file."
    )
    parser.add_argument("master_file", help="Path to the master .xlsx file")
    parser.add_argument("--output", "-o", default=None, help="Output .xlsx path (optional)")
    args = parser.parse_args()

    check_duplicates(args.master_file, args.output)


if __name__ == "__main__":
    main()
