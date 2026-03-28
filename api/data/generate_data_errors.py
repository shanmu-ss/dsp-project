import pandas as pd
import numpy as np
import random
import argparse
import os
import glob


def inject_missing_values(df, prob=0.1):
    for col in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, col] = np.nan
    return df


def inject_invalid_ranges(df, prob=0.1):
    if "minute" in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, "minute"] = np.random.choice([-10, 999], size=mask.sum())
    return df


def inject_invalid_categories(df, prob=0.1):
    if "team" in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, "team"] = "INVALID_TEAM"
    return df


def inject_wrong_types(df, prob=0.1):
    if "minute" in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, "minute"] = "wrong_type"
    return df


def inject_duplicates(df, prob=0.1):
    num_duplicates = int(len(df) * prob)
    duplicates = df.sample(num_duplicates)
    df = pd.concat([df, duplicates], ignore_index=True)
    return df


def inject_format_errors(df, prob=0.1):
    if "scorer" in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, "scorer"] = "###INVALID###"
    return df


def remove_column(df, prob=0.3):
    # schema error (file-level)
    if random.random() < prob:
        col_to_drop = random.choice(df.columns.tolist())
        print(f"  Dropping column: {col_to_drop}")
        df = df.drop(columns=[col_to_drop])
    return df


def generate_errors(input_path, output_path, missing=0.1, invalid_range=0.1,
                    invalid_cat=0.1, wrong_type=0.1, duplicates=0.05,
                    format_err=0.1, drop_col=0.2):
    """Inject errors into a single CSV file."""
    df = pd.read_csv(input_path)

    df = inject_missing_values(df, prob=missing)
    df = inject_invalid_ranges(df, prob=invalid_range)
    df = inject_invalid_categories(df, prob=invalid_cat)
    df = inject_wrong_types(df, prob=wrong_type)
    df = inject_duplicates(df, prob=duplicates)
    df = inject_format_errors(df, prob=format_err)
    df = remove_column(df, prob=drop_col)

    df.to_csv(output_path, index=False)


def corrupt_directory(input_dir, corrupt_ratio=0.5, **error_kwargs):
    """
    Corrupt a fraction of CSV files in a directory (in-place).
    Files not selected remain clean.
    """
    csv_files = sorted(glob.glob(os.path.join(input_dir, "*.csv")))

    if not csv_files:
        print(f"No CSV files found in {input_dir}")
        return

    n_to_corrupt = max(1, int(len(csv_files) * corrupt_ratio))
    files_to_corrupt = random.sample(csv_files, n_to_corrupt)
    clean_files = [f for f in csv_files if f not in files_to_corrupt]

    print(f"Total files: {len(csv_files)}")
    print(f"Corrupting: {n_to_corrupt} files ({corrupt_ratio:.0%})")
    print(f"Leaving clean: {len(clean_files)} files")
    print()

    for fpath in files_to_corrupt:
        fname = os.path.basename(fpath)
        print(f"✗ Corrupting: {fname}")
        generate_errors(fpath, fpath, **error_kwargs)

    print()
    for fpath in clean_files:
        print(f"✓ Clean: {os.path.basename(fpath)}")

    print(f"\nDone. {n_to_corrupt} files corrupted, {len(clean_files)} left clean.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Inject synthetic errors into CSV file(s)."
    )

    # Mode: single file or directory
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", default=None,
                       help="Path to a single input CSV file")
    group.add_argument("--input-dir", default=None,
                       help="Directory of CSV files to partially corrupt")

    parser.add_argument("--output", default=None,
                        help="Output path (single file mode only, default: overwrite input)")
    parser.add_argument("--corrupt-ratio", type=float, default=0.5,
                        help="Fraction of files to corrupt in directory mode (default: 0.5)")

    # Error probabilities
    parser.add_argument("--missing", type=float, default=0.1,
                        help="Probability of missing values (default: 0.1)")
    parser.add_argument("--invalid-range", type=float, default=0.1,
                        help="Probability of invalid ranges (default: 0.1)")
    parser.add_argument("--invalid-cat", type=float, default=0.1,
                        help="Probability of invalid categories (default: 0.1)")
    parser.add_argument("--wrong-type", type=float, default=0.1,
                        help="Probability of wrong types (default: 0.1)")
    parser.add_argument("--duplicates", type=float, default=0.05,
                        help="Probability of duplicates (default: 0.05)")
    parser.add_argument("--format-err", type=float, default=0.1,
                        help="Probability of format errors (default: 0.1)")
    parser.add_argument("--drop-col", type=float, default=0.2,
                        help="Probability of dropping a column (default: 0.2)")

    args = parser.parse_args()

    error_kwargs = dict(
        missing=args.missing,
        invalid_range=args.invalid_range,
        invalid_cat=args.invalid_cat,
        wrong_type=args.wrong_type,
        duplicates=args.duplicates,
        format_err=args.format_err,
        drop_col=args.drop_col,
    )

    if args.input_dir:
        corrupt_directory(args.input_dir, corrupt_ratio=args.corrupt_ratio, **error_kwargs)
    else:
        output = args.output or args.input
        print(f"Injecting errors into: {args.input}")
        generate_errors(args.input, output, **error_kwargs)
        print(f"Corrupted file saved to: {output}")