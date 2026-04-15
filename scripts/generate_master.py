"""
Generate Master File from Enriched File

Takes an enriched CV Grid output file and expands each row so there is
ONE ROW PER RTO CODE.  Everything else is identical to the enriched file.

Usage:
    python generate_master.py <enriched_file.xlsx>
    python generate_master.py <enriched_file.xlsx> --output <output_file.xlsx>
"""

import sys
import argparse
import pandas as pd
from pathlib import Path


def generate_master(enriched_path: str, output_path: str = None) -> str:
    """
    Expand enriched file so each row has exactly one RTO code.

    Args:
        enriched_path: Path to enriched .xlsx file
        output_path:   Optional output path. If None, derives from input name.

    Returns:
        Path to the generated master file.
    """
    enriched_path = Path(enriched_path)
    if not enriched_path.exists():
        raise FileNotFoundError(f"Enriched file not found: {enriched_path}")

    print(f"Reading enriched file: {enriched_path}")
    df = pd.read_excel(enriched_path, sheet_name=0)
    print(f"  Loaded {len(df):,} rows × {len(df.columns)} columns")

    rto_col = "RTO Code*"
    if rto_col not in df.columns:
        raise ValueError(f"Column '{rto_col}' not found. Available: {list(df.columns)}")

    # ------------------------------------------------------------------ #
    # Expand: one row per RTO code                                         #
    # ------------------------------------------------------------------ #
    rows = []
    skipped = 0

    for _, row in df.iterrows():
        raw = str(row[rto_col]).strip() if pd.notna(row[rto_col]) else ""
        if not raw or raw.lower() == "nan":
            # No RTO codes — keep the row as-is (blank RTO)
            rows.append(row.to_dict())
            skipped += 1
            continue

        codes = [c.strip() for c in raw.split(",") if c.strip()]
        if not codes:
            rows.append(row.to_dict())
            skipped += 1
            continue

        for code in codes:
            new_row = row.to_dict()
            new_row[rto_col] = code
            rows.append(new_row)

    master_df = pd.DataFrame(rows, columns=df.columns)
    print(f"  Expanded to {len(master_df):,} rows ({skipped} rows had no RTO codes)")

    # ------------------------------------------------------------------ #
    # Derive output path if not provided                                   #
    # ------------------------------------------------------------------ #
    if output_path is None:
        stem = enriched_path.stem                          # e.g. CV_Grid_20260402_070448_enriched
        stem_master = stem.replace("_enriched", "_Master")
        if "_enriched" not in stem:
            stem_master = stem + "_Master"
        output_path = enriched_path.parent / f"{stem_master}.xlsx"

    output_path = Path(output_path)

    # ------------------------------------------------------------------ #
    # Write output                                                         #
    # ------------------------------------------------------------------ #
    print(f"Writing master file: {output_path}")
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        master_df.to_excel(writer, sheet_name="Master Data", index=False)

    print(f"Done. Master file saved to: {output_path}")
    return str(output_path)


def main():
    parser = argparse.ArgumentParser(description="Expand enriched CV Grid file to one row per RTO code.")
    parser.add_argument("enriched_file", help="Path to the enriched .xlsx file")
    parser.add_argument("--output", "-o", default=None, help="Output .xlsx path (optional)")
    args = parser.parse_args()

    generate_master(args.enriched_file, args.output)


if __name__ == "__main__":
    main()
