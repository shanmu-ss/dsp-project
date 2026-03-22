import pandas as pd
import numpy as np
import random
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
    if "player" in df.columns:
        mask = np.random.rand(len(df)) < prob
        df.loc[mask, "player"] = "###INVALID###"
    return df


def remove_column(df, prob=0.3):
    # schema error (file-level)
    if random.random() < prob:
        col_to_drop = random.choice(df.columns.tolist())
        print(f"Dropping column: {col_to_drop}")
        df = df.drop(columns=[col_to_drop])
    return df


def generate_errors(input_path, output_path):
    df = pd.read_csv(input_path)

    print("Injecting errors...")

    df = inject_missing_values(df, prob=0.1)
    df = inject_invalid_ranges(df, prob=0.1)
    df = inject_invalid_categories(df, prob=0.1)
    df = inject_wrong_types(df, prob=0.1)
    df = inject_duplicates(df, prob=0.05)
    df = inject_format_errors(df, prob=0.1)
    df = remove_column(df, prob=0.2)

    df.to_csv(output_path, index=False)

    print(f"Corrupted dataset saved to: {output_path}")


if __name__ == "__main__":
    input_file = "data/goalscorers.csv"
    output_file = "data/corrupted_goalscorers.csv"
    raw_data_dir = "airflow_data/raw_data"

    generate_errors(input_file, output_file)

    from split_data import split_dataset
    split_dataset(input_path=output_file, output_dir=raw_data_dir, n_files=30)
    print(f"Split files written to {raw_data_dir}")