import pandas as pd
import os
import argparse
import numpy as np


def split_dataset(input_path, output_dir, n_files=20):
    df = pd.read_csv(input_path)

    os.makedirs(output_dir, exist_ok=True)

    # shuffle dataset
    df = df.sample(frac=1).reset_index(drop=True)

    chunks = np.array_split(df, n_files)

    for i, chunk in enumerate(chunks):
        file_path = os.path.join(output_dir, f"data_{i}.csv")
        chunk.to_csv(file_path, index=False)

    print(f"Created {n_files} files in {output_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Split a CSV dataset into multiple smaller files."
    )
    parser.add_argument("--input", default="data/corrupted_goalscorers.csv",
                        help="Path to the input CSV file (default: data/corrupted_goalscorers.csv)")
    parser.add_argument("--output-dir", default="raw_data",
                        help="Output directory for split files (default: raw_data)")
    parser.add_argument("--n-files", type=int, default=30,
                        help="Number of files to split into (default: 30)")

    args = parser.parse_args()

    split_dataset(
        input_path=args.input,
        output_dir=args.output_dir,
        n_files=args.n_files,
    )