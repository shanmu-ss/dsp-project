import pandas as pd
import numpy as np
import random
import argparse
import os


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
        print(f"Dropping column: {col_to_drop}")
        df = df.drop(columns=[col_to_drop])
    return df


def generate_errors(input_path, output_path, missing=0.1, invalid_range=0.1,
                    invalid_cat=0.1, wrong_type=0.1, duplicates=0.05,
                    format_err=0.1, drop_col=0.2):
    df = pd.read_csv(input_path)

    print("Injecting errors...")

    df = inject_missing_values(df, prob=missing)
    df = inject_invalid_ranges(df, prob=invalid_range)
    df = inject_invalid_categories(df, prob=invalid_cat)
    df = inject_wrong_types(df, prob=wrong_type)
    df = inject_duplicates(df, prob=duplicates)
    df = inject_format_errors(df, prob=format_err)
    df = remove_column(df, prob=drop_col)

    df.to_csv(output_path, index=False)

    print(f"Corrupted dataset saved to: {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Inject synthetic errors into a CSV dataset."
    )
    parser.add_argument("--input", default="data/goalscorers.csv",
                        help="Path to the input CSV file (default: data/goalscorers.csv)")
    parser.add_argument("--output", default="data/corrupted_goalscorers.csv",
                        help="Path to the output CSV file (default: data/corrupted_goalscorers.csv)")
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

    generate_errors(
        input_path=args.input,
        output_path=args.output,
        missing=args.missing,
        invalid_range=args.invalid_range,
        invalid_cat=args.invalid_cat,
        wrong_type=args.wrong_type,
        duplicates=args.duplicates,
        format_err=args.format_err,
        drop_col=args.drop_col,
    )