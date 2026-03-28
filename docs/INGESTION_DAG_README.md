# Ingestion DAG — Technical Documentation

## Overview

The ingestion DAG (`airflow/dags/ingestion_dag.py`) simulates a continuous data ingestion pipeline that runs every minute. It reads raw CSV files containing international football goalscorer data, validates data quality using Great Expectations, and routes files to appropriate folders based on the validation results.

### Architecture

```
raw_data/          good_data/          bad_data/
  ├── data_0.csv     ├── data_5.csv      ├── bad_data_3.csv
  ├── data_1.csv     ├── good_data_8.csv
  └── ...            └── ...
```

### Task Dependency Chain

```
read_data >> validate_data >> [ save_statistics, send_alerts, split_and_save_data ]
```

`read_data` runs first. Its output is passed to `validate_data`. Once validation completes, three tasks run **in parallel**: `save_statistics`, `send_alerts`, and `split_and_save_data`. Each of these receives the same validation result dictionary.

### DAG Configuration

| Parameter  | Value         | Description                         |
| ---------- | ------------- | ----------------------------------- |
| Schedule   | `*/1 * * * *` | Runs every 1 minute                 |
| Start date | 2026-01-01    | Any past date (catchup is disabled) |
| Catchup    | `False`       | Does not backfill missed runs       |
| Executor   | LocalExecutor | Tasks run as local processes        |

---

## Task 1: `read_data`

### Purpose

Reads one random CSV file from the `raw_data` folder, returns its content, and deletes the file to prevent reprocessing.

### How It Works

1. **List available files**: Scans `/opt/airflow/data/raw_data/` for all files ending in `.csv`.
2. **Handle empty folder**: If no CSV files are found, the task raises an exception and the DAG run fails. This is intentional — there is nothing to process.
3. **Pick a random file**: Uses `random.choice()` to select one file from the list. Random selection is used because the ingestion order does not matter for this pipeline.
4. **Read the file**: Opens the selected file and reads its entire content as a string.
5. **Delete the file**: Removes the file from `raw_data/` immediately after reading so it is never processed twice by a future DAG run.
6. **Return the data**: Returns a dictionary via Airflow's XCom mechanism, which the next task (`validate_data`) receives automatically.

### Input

None. The task reads directly from the filesystem.

### Output (XCom)

```python
{
    "file_path": "data_12.csv",        # Original filename (not the full path)
    "content": "date,home_team,...\n"   # Raw CSV content as a string
}
```

### Key Design Decisions

- **Random selection** rather than alphabetical or chronological: simulates unpredictable real-world data arrival order.
- **Delete after read**: prevents duplicate processing. If the task fails after reading but before returning, the file is already deleted. This is acceptable because the raw data can be regenerated from the splitting script.
- **File path stores only the filename**, not the full path. This makes the downstream `split_and_save_data` task simpler since it constructs its own output paths.

### Error Scenarios

| Scenario                                    | Behavior                                                                           |
| ------------------------------------------- | ---------------------------------------------------------------------------------- |
| No CSV files in `raw_data/`                 | Task raises `Exception("No files found in raw_data folder")` and the DAG run fails |
| File is deleted between listing and reading | Task raises `FileNotFoundError` — unlikely since the DAG runs sequentially         |
| File contains invalid CSV                   | Task does not validate content — that is `validate_data`'s job                     |

### Code

```python
@task
def read_data():
    raw_data_folder = "/opt/airflow/data/raw_data"
    files = [f for f in os.listdir(raw_data_folder) if f.endswith(".csv")]

    if not files:
        raise Exception("No files found in raw_data folder")

    chosen_file = random.choice(files)
    file_path = os.path.join(raw_data_folder, chosen_file)

    with open(file_path, "r") as f:
        content = f.read()

    os.remove(file_path)

    return {"file_path": chosen_file, "content": content}
```

---

## Task 2: `validate_data`

### Purpose

Validates the ingested CSV data against a set of quality rules using Great Expectations v1.x (GX Core). Determines the criticality of any data quality issues and returns the results for downstream processing.

### How It Works

#### Step 1 — Parse CSV into DataFrame

The raw CSV string received from `read_data` is converted into a pandas DataFrame using `StringIO`:

```python
df = pd.read_csv(StringIO(data["content"]))
```

`StringIO` wraps the string so `pd.read_csv` can read it as if it were a file.

#### Step 2 — Create GX Context and Register Data

An in-memory Great Expectations context is created. No configuration files or directories are needed.

```python
context = gx.get_context()
data_source = context.data_sources.add_pandas("my_data_source")
data_asset = data_source.add_dataframe_asset("my_data_asset")
batch_definition = data_asset.add_batch_definition_whole_dataframe("my_batch")
batch = batch_definition.get_batch(batch_parameters={"dataframe": df})
```

This four-step chain registers the data with GX:

| Step | Object           | Purpose                                            |
| ---- | ---------------- | -------------------------------------------------- |
| 1    | Data Source      | Tells GX the data comes from pandas                |
| 2    | Data Asset       | Names the dataset                                  |
| 3    | Batch Definition | Specifies to validate the entire DataFrame at once |
| 4    | Batch            | Passes the actual DataFrame                        |

#### Step 3 — Define Expectation Suite

An Expectation Suite groups all validation rules together. Seven expectations are defined, mapping to the error types required by the project specification:

```python
suite = gx.ExpectationSuite(name="ingestion_suite")
suite = context.suites.add(suite)
```

| Expectation                     | Column      | Error Type   | What It Catches                                |
| ------------------------------- | ----------- | ------------ | ---------------------------------------------- |
| `ExpectColumnToExist`           | `date`      | Schema       | `date` column was removed entirely             |
| `ExpectColumnToExist`           | `scorer`    | Schema       | `scorer` column was removed entirely           |
| `ExpectColumnValuesToNotBeNull` | `date`      | Completeness | Empty/null values in the `date` field          |
| `ExpectColumnValuesToNotBeNull` | `home_team` | Completeness | Empty/null values in the `home_team` field     |
| `ExpectColumnValuesToBeInSet`   | `own_goal`  | Consistency  | Values other than `True`/`False` in `own_goal` |
| `ExpectColumnValuesToBeInSet`   | `penalty`   | Consistency  | Values other than `True`/`False` in `penalty`  |
| `ExpectColumnValuesToBeBetween` | `minute`    | Validity     | `minute` values outside the 0–120 range        |

These expectations correspond directly to the error types that the data error generation script (Issue #7) injects into clean data.

#### Step 4 — Run Validation via Checkpoint

A Validation Definition pairs the data with the rules, and a Checkpoint executes the validation:

```python
validation_definition = gx.ValidationDefinition(
    name="ingestion_validation",
    data=batch_definition,
    suite=suite,
)
validation_definition = context.validation_definitions.add(validation_definition)

checkpoint = gx.Checkpoint(
    name="ingestion_checkpoint",
    validation_definitions=[validation_definition],
)
checkpoint = context.checkpoints.add(checkpoint)
results = checkpoint.run(batch_parameters={"dataframe": df})
```

This is the GX Core v1.x workflow required by the project specification. The three components (Expectation Suite, Validation Definition, Checkpoint) must all be used.

#### Step 5 — Extract Results and Determine Criticality

```python
result_detail = list(results.run_results.values())[0]
stats = result_detail.statistics
```

The statistics object contains:

| Field                       | Description                     | Example |
| --------------------------- | ------------------------------- | ------- |
| `evaluated_expectations`    | Total number of rules checked   | 7       |
| `unsuccessful_expectations` | Number of rules that failed     | 3       |
| `success_percent`           | Percentage of rules that passed | 57.14   |

Criticality is determined by the failure percentage:

```python
invalid_percent = 100 - success_percent

if failed == 0:
    criticality = "none"        # All rules passed
elif invalid_percent > 50:
    criticality = "high"        # More than half the rules failed
elif invalid_percent >= 10:
    criticality = "medium"      # 10–50% of rules failed
else:
    criticality = "low"         # Less than 10% of rules failed
```

This matches the project specification:

| Criticality | Condition                     | Action                             |
| ----------- | ----------------------------- | ---------------------------------- |
| `none`      | 0 failures                    | No alert, file goes to `good_data` |
| `low`       | >0% and <10% failed           | No alert (avoid alert fatigue)     |
| `medium`    | 10–50% failed                 | Teams notification sent            |
| `high`      | >50% failed or missing column | Teams notification sent            |

### Input (from `read_data` via XCom)

```python
{
    "file_path": "data_12.csv",
    "content": "date,home_team,away_team,team,scorer,own_goal,penalty\n..."
}
```

### Output (XCom — sent to 3 downstream tasks)

```python
{
    "file_path": "data_12.csv",
    "content": "date,home_team,...\n...",
    "criticality": "medium",
    "total_expectations": 7,
    "failed_expectations": 3,
    "success_percent": 57.14
}
```

### Dependencies

- `great-expectations==1.3.0` (installed in the Airflow container)
- `pandas` (included with Airflow)

### Code

```python
@task
def validate_data(data):
    df = pd.read_csv(StringIO(data["content"]))
    context = gx.get_context()

    data_source = context.data_sources.add_pandas("my_data_source")
    data_asset = data_source.add_dataframe_asset("my_data_asset")
    batch_definition = data_asset.add_batch_definition_whole_dataframe("my_batch")
    batch = batch_definition.get_batch(batch_parameters={"dataframe": df})

    suite = gx.ExpectationSuite(name="ingestion_suite")
    suite = context.suites.add(suite)

    suite.add_expectation(gx.expectations.ExpectColumnToExist(column="date"))
    suite.add_expectation(gx.expectations.ExpectColumnToExist(column="scorer"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="date"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="home_team"))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(
        column="own_goal", value_set=[True, False]))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(
        column="penalty", value_set=[True, False]))
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(
        column="minute", min_value=0, max_value=120))

    validation_definition = gx.ValidationDefinition(
        name="ingestion_validation",
        data=batch_definition,
        suite=suite,
    )
    validation_definition = context.validation_definitions.add(validation_definition)

    checkpoint = gx.Checkpoint(
        name="ingestion_checkpoint",
        validation_definitions=[validation_definition],
    )
    checkpoint = context.checkpoints.add(checkpoint)
    results = checkpoint.run(batch_parameters={"dataframe": df})

    result_detail = list(results.run_results.values())[0]
    stats = result_detail.statistics
    total = stats["evaluated_expectations"]
    failed = stats["unsuccessful_expectations"]
    success_percent = stats["success_percent"]

    invalid_percent = 100 - success_percent

    if failed == 0:
        criticality = "none"
    elif invalid_percent > 50:
        criticality = "high"
    elif invalid_percent >= 10:
        criticality = "medium"
    else:
        criticality = "low"

    return {
        "file_path": data["file_path"],
        "content": data["content"],
        "criticality": criticality,
        "total_expectations": total,
        "failed_expectations": failed,
        "success_percent": success_percent,
    }
```

---

## Task 3: `split_and_save_data`

### Purpose

Routes the ingested file to the appropriate folder based on validation results. Clean data goes to `good_data/`, problematic data goes to `bad_data/`, and mixed files are split into two separate files.

### How It Works

#### Step 1 — Parse Data and Prepare Folders

The task receives the validation result dictionary, extracts the CSV content, and ensures the output folders exist:

```python
content = validation_result["content"]
criticality = validation_result["criticality"]

good_data_folder = "/opt/airflow/data/good_data"
bad_data_folder = "/opt/airflow/data/bad_data"

os.makedirs(good_data_folder, exist_ok=True)
os.makedirs(bad_data_folder, exist_ok=True)

df = pd.read_csv(StringIO(content))
file_name = validation_result["file_path"]
```

#### Step 2 — Route Based on Criticality

There are three routing scenarios:

**Scenario A — No issues (`criticality == "none"`)**

The entire file is clean. Save it directly to `good_data/`:

```python
if criticality == "none":
    df.to_csv(os.path.join(good_data_folder, file_name), index=False)
```

**Scenario B — All rows are bad (`success_percent == 0`)**

Every validation rule failed. Save the entire file to `bad_data/`:

```python
elif validation_result["success_percent"] == 0:
    df.to_csv(os.path.join(bad_data_folder, file_name), index=False)
```

**Scenario C — Mixed results (some good, some bad)**

This is the most complex case. The task performs row-level analysis to identify which specific rows have problems:

```python
# Start by flagging rows with any null values
bad_mask = df.isnull().any(axis=1)

# Flag rows where minute is non-numeric or outside 0-120
if "minute" in df.columns:
    minute_numeric = pd.to_numeric(df["minute"], errors="coerce")
    bad_minute = minute_numeric.isna() | (minute_numeric < 0) | (minute_numeric > 120)
    bad_mask = bad_mask | bad_minute

# Flag rows where own_goal is not a valid boolean
if "own_goal" in df.columns:
    bad_own_goal = ~df["own_goal"].isin([True, False, "True", "False", 1, 0, 1.0, 0.0])
    bad_mask = bad_mask | bad_own_goal

# Flag rows where penalty is not a valid boolean
if "penalty" in df.columns:
    bad_penalty = ~df["penalty"].isin([True, False, "True", "False", 1, 0, 1.0, 0.0])
    bad_mask = bad_mask | bad_penalty
```

The `bad_mask` is a boolean Series where `True` means the row has at least one problem. The DataFrame is then split:

```python
good_df = df[~bad_mask]    # Rows WITHOUT problems
bad_df = df[bad_mask]       # Rows WITH problems

if not good_df.empty:
    good_df.to_csv(os.path.join(good_data_folder, f"good_{file_name}"), index=False)
if not bad_df.empty:
    bad_df.to_csv(os.path.join(bad_data_folder, f"bad_{file_name}"), index=False)
```

Note the filename convention: split files are prefixed with `good_` or `bad_` to distinguish them from whole files.

### Input (from `validate_data` via XCom)

```python
{
    "file_path": "data_12.csv",
    "content": "date,home_team,...\n...",
    "criticality": "medium",
    "total_expectations": 7,
    "failed_expectations": 3,
    "success_percent": 57.14
}
```

### Output

No XCom output. The task writes files directly to the filesystem:

| Scenario           | Output Location              | Filename              |
| ------------------ | ---------------------------- | --------------------- |
| All clean          | `good_data/data_12.csv`      | Same as original      |
| All bad            | `bad_data/data_12.csv`       | Same as original      |
| Mixed — clean rows | `good_data/good_data_12.csv` | Prefixed with `good_` |
| Mixed — bad rows   | `bad_data/bad_data_12.csv`   | Prefixed with `bad_`  |

### Row-Level Checks

The task performs these checks on each individual row to determine if it belongs in `good_data` or `bad_data`:

| Check            | Column      | What Makes a Row "Bad"                                      |
| ---------------- | ----------- | ----------------------------------------------------------- |
| Null check       | All columns | Any column in the row is null/empty                         |
| Numeric range    | `minute`    | Value is non-numeric, below 0, or above 120                 |
| Boolean validity | `own_goal`  | Value is not True, False, 1, 0, or their string equivalents |
| Boolean validity | `penalty`   | Value is not True, False, 1, 0, or their string equivalents |

### Important Notes

- The `good_data/` folder is where the **Prediction DAG** reads from. Only validated, clean data reaches the prediction pipeline.
- The `bad_data/` folder serves as a quarantine. These files can be inspected later for debugging or reprocessing.
- The task does **not** delete or move files from `good_data` — that responsibility belongs to the training DAG (Defense 2).
- If a split produces an empty good or bad DataFrame, that file is simply not written.

### Code

```python
@task
def split_and_save_data(validation_result):
    content = validation_result["content"]
    criticality = validation_result["criticality"]

    good_data_folder = "/opt/airflow/data/good_data"
    bad_data_folder = "/opt/airflow/data/bad_data"

    os.makedirs(good_data_folder, exist_ok=True)
    os.makedirs(bad_data_folder, exist_ok=True)

    df = pd.read_csv(StringIO(content))
    file_name = validation_result["file_path"]

    if criticality == "none":
        df.to_csv(os.path.join(good_data_folder, file_name), index=False)

    elif validation_result["success_percent"] == 0:
        df.to_csv(os.path.join(bad_data_folder, file_name), index=False)

    else:
        bad_mask = df.isnull().any(axis=1)

        if "minute" in df.columns:
            minute_numeric = pd.to_numeric(df["minute"], errors="coerce")
            bad_minute = minute_numeric.isna() | (minute_numeric < 0) | (minute_numeric > 120)
            bad_mask = bad_mask | bad_minute

        if "own_goal" in df.columns:
            bad_own_goal = ~df["own_goal"].isin(
                [True, False, "True", "False", 1, 0, 1.0, 0.0])
            bad_mask = bad_mask | bad_own_goal

        if "penalty" in df.columns:
            bad_penalty = ~df["penalty"].isin(
                [True, False, "True", "False", 1, 0, 1.0, 0.0])
            bad_mask = bad_mask | bad_penalty

        good_df = df[~bad_mask]
        bad_df = df[bad_mask]

        if not good_df.empty:
            good_df.to_csv(
                os.path.join(good_data_folder, f"good_{file_name}"), index=False)
        if not bad_df.empty:
            bad_df.to_csv(
                os.path.join(bad_data_folder, f"bad_{file_name}"), index=False)
```

---

## Data Flow Summary

```
                         ┌─────────────────────┐
                         │      raw_data/       │
                         │  data_0.csv          │
                         │  data_1.csv          │
                         │  ...                 │
                         └────────┬────────────┘
                                  │
                          ┌───────▼───────┐
                          │   read_data   │
                          │ Pick 1 random │
                          │ file, delete  │
                          └───────┬───────┘
                                  │ XCom: {file_path, content}
                          ┌───────▼────────┐
                          │ validate_data  │
                          │ GX v1.x:      │
                          │ 7 expectations │
                          └───────┬────────┘
                                  │ XCom: {file_path, content,
                                  │  criticality, stats}
                    ┌─────────────┼─────────────┐
                    │             │             │
           ┌────────▼──────┐ ┌───▼────────┐ ┌──▼──────────────┐
           │save_statistics│ │send_alerts │ │split_and_save   │
           │  → PostgreSQL │ │ → Teams    │ │ → good_data/    │
           │               │ │(med/high)  │ │ → bad_data/     │
           └───────────────┘ └────────────┘ └─────────────────┘
```
