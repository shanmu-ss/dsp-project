import pandas as pd
import os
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
    split_dataset(
        input_path="data/corrupted_goalscorers.csv",
        output_dir="airflow_data/raw_data",
        n_files=30
    )