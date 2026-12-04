# PyFlow — Production-Grade Python ETL Framework

PyFlow is a modular, configurable, logged, and error-resilient ETL framework built for **Assignment 2: Python for Data Engineering — The Data Pipeline Builder**. It uses the datasets in [`Exports/`](Exports/) (`cleaned_gdp.csv`, `cleaned_COVID-19_2021.json`, and `cleaned_y_tripdata_2026-01.paraquet`) as its core dataset.

---

## Project Structure

```text
pyflow/
├── pyflow/
│   ├── __init__.py          # Public package exports
│   ├── __main__.py          # Enables `python -m pyflow`
│   ├── cli.py               # CLI tool (run, profile, parquet-to-csv)
│   ├── extractors.py        # CSV, JSON, Parquet, Excel, Compressed extractors & FileWatcher
│   ├── loaders.py           # FileLoader (CSV/JSON/Parquet/Excel) & SQLiteLoader
│   ├── pipeline.py          # PyFlowPipeline end-to-end orchestrator
│   ├── profiler.py          # Automated JSON + Markdown data profiling reports
│   ├── transformers.py      # Collections utilities & Pandas analytics transformations
│   ├── utils.py             # ConfigParser/Manager, exceptions, logging, decorators, DB context manager
│   └── validators.py        # Pre-load DataValidator & ValidationReport
├── config/
│   ├── pipeline_config.json # Core JSON pipeline config targeting Exports/
│   ├── pipeline_config.yaml # Core YAML pipeline config targeting Exports/
│   ├── csv_parser.py        # Standalone CSVParser prototype
│   ├── json_parser.py       # Standalone JSONParser prototype
│   └── paraquet_parser.py   # Standalone ParaquetParser prototype
├── tests/
│   ├── test_extractors.py
│   ├── test_transformers.py
│   ├── test_utils.py
│   └── test_validators_and_loaders.py
├── Exports/                 # Core datasets (tracked via Git LFS)
├── Pyflow/                  # Exploratory Jupyter notebooks
├── requirements.txt
└── README.md
```

---

## Module & Program Reference

### 1. `pyflow/utils.py` — Fundamentals, Config, Logging & Resilience
- **Configuration (`ConfigParser`, `ConfigManager`)**: Parses `.json`, `.yaml`, and `.yml` files (with a built-in YAML fallback if `PyYAML` is not installed) and supports dot-notation lookup with `PYFLOW_*` environment variable overrides.
- **Custom Exception Hierarchy**: `PyFlowError` -> `ConfigError`, `ExtractionError`, `FileFormatError`, `GitLFSPointerError`, `TransformationError`, `ValidationError`, `LoadError`, `DatabaseConnectionError`.
- **Decorators & Debugging**:
  - `@timer` logs function execution time.
  - `@retry(max_attempts, backoff_factor)` retries transient failures with exponential backoff.
  - `@debug_on_error(enabled=True)` drops into `pdb.post_mortem()` on failure.
- **Streaming & Comprehensions**:
  - `stream_csv_rows()` generator for low-memory CSV row iteration.
  - `analyze_email_domains()` comprehension-based email domain frequency analyzer.
- **Database & Logging**:
  - `DatabaseConnection` SQLite context manager with automatic commit/rollback/close.
  - `setup_logger()` configuring `RotatingFileHandler` + console logging.
  - `progress_iter()` wrapping `tqdm` with a stdlib logging fallback.

### 2. `pyflow/extractors.py` — Multi-Format Extraction & File Handling
- **`detect_file_encoding()`**: Detects BOM (`utf-8-sig`, `utf-16`), `chardet` (if installed), or UTF-8/CP1252/Latin-1.
- **`flatten_json()`**: Recursively flattens nested JSON dictionaries and lists.
- **`convert_parquet_to_csv()`**: Streams Parquet row batches into CSV using `pyarrow.parquet`.
- **Extractors (`ExtractorFactory.create`)**:
  - `CSVExtractor`: Chunked reading (`chunk_size`) and bad-line skipping (`on_bad_lines="skip"`).
  - `JSONExtractor`: Flat, nested (`flatten=True`), and JSON Lines (`lines=True`).
  - `ParquetExtractor`: Reads `.parquet` and `.paraquet` files via PyArrow.
  - `ExcelExtractor`: Reads and merges multiple sheets with a `source_sheet` column.
  - `CompressedExtractor`: Extracts `.gz` and `.zip` archives.
- **`FileWatcher`**: Polls a directory for new or modified files and invokes a callback.

### 3. `pyflow/transformers.py` — Collections & Pandas Deep Dive
- **Python Collections**:
  - `pickup_location_frequency()` using `collections.Counter`.
  - `hourly_fare_analysis()` using `collections.defaultdict`.
  - `RollingBuffer` fixed-size sliding window using `collections.deque`.
  - `benchmark_list_vs_set()` comparing `list` vs `set` lookup speed.
  - `TripRecord` frozen dataclass + `deduplicate_trip_records()` for $O(1)$ set deduplication.
- **Pandas Transformations (`DataTransformer`)**:
  - `optimize_memory()`: Downcasts numeric columns and converts low-cardinality strings to `category`.
  - `handle_missing_values()`: Per-column imputation (`median`, `mean`, `mode`, `ffill`, `bfill`, `drop`, or constant).
  - `remove_outliers()`: IQR and Z-score outlier filtering.
  - `remove_duplicates()`, `merge_dataframes()`, `aggregate_data()`.
  - `transform_datetime()`: Extracts year, month, day, hour, and day of week.
  - `rolling_window_analytics()`: Grouped or ungrouped rolling means.
  - `query_filter()`: Safe Pandas `.query()` filtering.

### 4. `pyflow/validators.py` — Pre-Load Data Validation
- **`DataValidator` & `ValidationReport`**: Validates non-empty DataFrames, required columns, null-ratio thresholds, non-negative numeric columns (e.g., `fare_amount`), expected dtypes, and duplicate ratios before loading.

### 5. `pyflow/loaders.py` — Multi-Format & Database Loading
- **`FileLoader`**: Exports validated DataFrames to CSV, JSON, Parquet, or Excel (`export_multiple`).
- **`SQLiteLoader`**: Loads validated DataFrames into SQLite tables via `DatabaseConnection`.

### 6. `pyflow/pipeline.py`, `pyflow/profiler.py` & `pyflow/cli.py`
- **`PyFlowPipeline`**: Orchestrates Extract -> Transform -> Validate -> Load across all datasets in `config/pipeline_config.json` or `config/pipeline_config.yaml`.
- **`DataProfiler`**: Generates automated JSON and Markdown profiling reports.
- **`cli.py` (`python -m pyflow`)**: Provides `run`, `profile`, and `parquet-to-csv` subcommands.

---

## Setup & Usage (with `.venv`)

This workspace uses the root `.venv` virtual environment:

```bash
# 1. Activate the virtual environment (from repository root)
source .venv/bin/activate

# 2. (Optional) Install extra dev/format packages into .venv
uv pip install -r Python_Data_Pipeline_Builder/pyflow/requirements.txt

# 3. Ensure Git LFS datasets in Exports/ are hydrated
git lfs install
git lfs pull
```

### Running the Pipeline & CLI

```bash
cd Python_Data_Pipeline_Builder/pyflow

# Run the full ETL pipeline against Exports/
../../.venv/bin/python -m pyflow run --config config/pipeline_config.json

# Generate a data profiling report for any dataset
../../.venv/bin/python -m pyflow profile Exports/cleaned_gdp.csv --output-dir output/profiles

# Convert a Parquet file to CSV
../../.venv/bin/python -m pyflow parquet-to-csv ../Dataset/yellow_tripdata_2026-01.parquet output/yellow_tripdata.csv
```

### Running Unit Tests & Type Checks

```bash
cd Python_Data_Pipeline_Builder/pyflow

# Run unit tests using .venv (works with both unittest and pytest)
PYTHONPATH=. ../../.venv/bin/python -m unittest discover -s tests -v

# Optional: if pytest and mypy are installed in .venv
../../.venv/bin/pytest -v
../../.venv/bin/mypy pyflow
```

---

## Git & Git LFS Setup

Large data files (`*.csv`, `*.parquet`, `*.paraquet`, `*.json`, `*.xlsx`, `*.gz`, `*.zip`) are tracked via Git LFS in `.gitattributes`. Virtual environments (`.venv/`), caches (`__pycache__/`, `.pytest_cache/`, `.mypy_cache/`), logs (`logs/`, `*.log`), and local SQLite databases (`*.db`, `*.sqlite`) are excluded via `.gitignore`.
