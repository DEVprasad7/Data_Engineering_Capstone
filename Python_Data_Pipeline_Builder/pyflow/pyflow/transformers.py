"""Data transformation module for PyFlow covering Python collections and Pandas analytics."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import logging
import time
from typing import Any, Iterable

import numpy as np
import pandas as pd

from .utils import TransformationError, timer

logger = logging.getLogger("pyflow.transformers")


# ---------------------------------------------------------------------------
# Part B: Data Structures & Collections (Q8 - Q12)
# ---------------------------------------------------------------------------
def pickup_location_frequency(
    pickup_ids: Iterable[Any],
    top_n: int | None = 10,
) -> list[tuple[Any, int]]:
    """Q8: Count pickup location frequencies using collections.Counter."""
    counts = Counter(pickup_ids)
    return counts.most_common(top_n)


def hourly_fare_analysis(
    records: Iterable[tuple[int, float]],
) -> dict[int, dict[str, float]]:
    """Q9: Compute trip count, total fare, and average fare per hour using defaultdict."""
    grouped: dict[int, list[float]] = defaultdict(list)
    for hour, fare in records:
        grouped[int(hour)].append(float(fare))

    summary: dict[int, dict[str, float]] = {}
    for hour in sorted(grouped):
        fares = grouped[hour]
        total = sum(fares)
        count = len(fares)
        summary[hour] = {
            "count": float(count),
            "total_fare": round(total, 4),
            "avg_fare": round(total / count, 4) if count else 0.0,
        }
    return summary


class RollingBuffer:
    """Q10: Fixed-size rolling buffer backed by collections.deque."""

    def __init__(self, maxlen: int = 100) -> None:
        if maxlen <= 0:
            raise ValueError("maxlen must be a positive integer.")
        self._buffer: deque[float] = deque(maxlen=maxlen)

    def append(self, value: float) -> None:
        """Add a numeric value to the rolling buffer."""
        self._buffer.append(float(value))

    def extend(self, values: Iterable[float]) -> None:
        """Add multiple numeric values to the rolling buffer."""
        for val in values:
            self._buffer.append(float(val))

    @property
    def values(self) -> list[float]:
        """Return current buffer contents as a list."""
        return list(self._buffer)

    @property
    def rolling_sum(self) -> float:
        """Return the sum of values currently in the buffer."""
        return sum(self._buffer)

    @property
    def rolling_avg(self) -> float:
        """Return the arithmetic mean of values currently in the buffer."""
        return sum(self._buffer) / len(self._buffer) if self._buffer else 0.0

    def __len__(self) -> int:
        return len(self._buffer)


def benchmark_list_vs_set(
    n_items: int = 50_000,
    n_lookups: int = 2_000,
) -> dict[str, float]:
    """Q11: Benchmark membership lookup latency in a list vs a set."""
    items_list = list(range(n_items))
    items_set = set(items_list)
    probes = [i * (max(1, n_items // n_lookups)) for i in range(n_lookups)]

    t0 = time.perf_counter()
    list_hits = sum(1 for p in probes if p in items_list)
    list_sec = time.perf_counter() - t0

    t1 = time.perf_counter()
    set_hits = sum(1 for p in probes if p in items_set)
    set_sec = time.perf_counter() - t1

    speedup = list_sec / set_sec if set_sec > 0 else float("inf")
    return {
        "list_seconds": list_sec,
        "set_seconds": set_sec,
        "speedup": speedup,
        "hits": float(list_hits == set_hits),
    }


@dataclass(frozen=True)
class TripRecord:
    """Q12: Immutable, hashable TripRecord for O(1) set-based deduplication."""

    pickup_datetime: str
    dropoff_datetime: str
    pu_location_id: int
    do_location_id: int
    fare_amount: float

    @classmethod
    def from_mapping(cls, row: dict[str, Any]) -> "TripRecord":
        """Create a TripRecord from a dictionary or DataFrame row mapping."""
        return cls(
            pickup_datetime=str(row.get("tpep_pickup_datetime", row.get("pickup_datetime", ""))),
            dropoff_datetime=str(row.get("tpep_dropoff_datetime", row.get("dropoff_datetime", ""))),
            pu_location_id=int(row.get("PULocationID", row.get("pu_location_id", 0)) or 0),
            do_location_id=int(row.get("DOLocationID", row.get("do_location_id", 0)) or 0),
            fare_amount=float(row.get("fare_amount", 0.0) or 0.0),
        )


def deduplicate_trip_records(records: Iterable[TripRecord]) -> list[TripRecord]:
    """Deduplicate TripRecord objects while preserving first-seen order."""
    seen: set[TripRecord] = set()
    unique: list[TripRecord] = []
    for rec in records:
        if rec not in seen:
            seen.add(rec)
            unique.append(rec)
    return unique


# ---------------------------------------------------------------------------
# Part D & E: Pandas Deep Dive & DataTransformer (Q21 - Q29, Q32)
# ---------------------------------------------------------------------------
class DataTransformer:
    """Composable Pandas data transformer for cleaning, enrichment, and analytics."""

    @staticmethod
    @timer
    def optimize_memory(df: pd.DataFrame, category_threshold: float = 0.5) -> pd.DataFrame:
        """Q21: Downcast numeric dtypes and convert low-cardinality strings to category."""
        result = df.copy()
        before_mb = result.memory_usage(deep=True).sum() / (1024 * 1024)

        for col in result.columns:
            series = result[col]
            if pd.api.types.is_integer_dtype(series):
                result[col] = pd.to_numeric(series, downcast="integer")
            elif pd.api.types.is_float_dtype(series):
                result[col] = pd.to_numeric(series, downcast="float")
            elif pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                if len(result) > 0 and (series.nunique(dropna=True) / len(result)) < category_threshold:
                    result[col] = series.astype("category")

        after_mb = result.memory_usage(deep=True).sum() / (1024 * 1024)
        logger.info("Memory optimized: %.3f MB -> %.3f MB", before_mb, after_mb)
        return result

    @staticmethod
    @timer
    def handle_missing_values(
        df: pd.DataFrame,
        strategy: dict[str, str] | None = None,
        default_numeric: str = "median",
        default_categorical: str = "mode",
    ) -> pd.DataFrame:
        """Q22: Impute or drop missing values intelligently per column."""
        result = df.copy()
        strategy = strategy or {}

        for col in result.columns:
            if not result[col].isna().any():
                continue

            rule = strategy.get(col)
            if rule is None:
                rule = (
                    default_numeric
                    if pd.api.types.is_numeric_dtype(result[col])
                    else default_categorical
                )

            if rule == "drop":
                result = result.dropna(subset=[col])
            elif rule == "median" and pd.api.types.is_numeric_dtype(result[col]):
                result[col] = result[col].fillna(result[col].median())
            elif rule == "mean" and pd.api.types.is_numeric_dtype(result[col]):
                result[col] = result[col].fillna(result[col].mean())
            elif rule == "mode":
                modes = result[col].mode(dropna=True)
                if not modes.empty:
                    result[col] = result[col].fillna(modes.iloc[0])
            elif rule == "ffill":
                result[col] = result[col].ffill()
            elif rule == "bfill":
                result[col] = result[col].bfill()
            else:
                result[col] = result[col].fillna(rule)

        return result

    @staticmethod
    @timer
    def remove_outliers(
        df: pd.DataFrame,
        columns: list[str],
        method: str = "iqr",
        threshold: float = 1.5,
    ) -> pd.DataFrame:
        """Q23: Detect and remove outliers using IQR (default) or Z-score."""
        result = df.copy()
        if result.empty:
            return result

        mask = pd.Series(True, index=result.index)
        for col in columns:
            if col not in result.columns or not pd.api.types.is_numeric_dtype(result[col]):
                continue
            series = result[col]
            if method == "iqr":
                q1 = series.quantile(0.25)
                q3 = series.quantile(0.75)
                iqr = q3 - q1
                low = q1 - threshold * iqr
                high = q3 + threshold * iqr
                mask &= series.isna() | ((series >= low) & (series <= high))
            elif method == "zscore":
                std = series.std()
                if std and not np.isnan(std):
                    z = (series - series.mean()).abs() / std
                    mask &= series.isna() | (z <= threshold)
            else:
                raise TransformationError(f"Unsupported outlier detection method: '{method}'")

        removed = int((~mask).sum())
        logger.info("Removed %d outlier rows using %s.", removed, method)
        return result.loc[mask].reset_index(drop=True)

    @staticmethod
    def remove_duplicates(
        df: pd.DataFrame,
        subset: list[str] | None = None,
        keep: str = "first",
    ) -> pd.DataFrame:
        """Q24: Remove duplicate records from a DataFrame."""
        before = len(df)
        result = df.drop_duplicates(subset=subset, keep=keep).reset_index(drop=True)
        logger.info("Removed %d duplicate rows.", before - len(result))
        return result

    @staticmethod
    def merge_dataframes(
        left: pd.DataFrame,
        right: pd.DataFrame,
        on: str | list[str] | None = None,
        left_on: str | list[str] | None = None,
        right_on: str | list[str] | None = None,
        how: str = "inner",
    ) -> pd.DataFrame:
        """Q25: Merge two DataFrames with explicit join keys and strategy."""
        try:
            return pd.merge(
                left,
                right,
                on=on,
                left_on=left_on,
                right_on=right_on,
                how=how,  # type: ignore[arg-type]
            )
        except Exception as exc:
            raise TransformationError(f"Failed to merge DataFrames: {exc}") from exc

    @staticmethod
    def aggregate_data(
        df: pd.DataFrame,
        group_by: list[str],
        aggregations: dict[str, str | list[str]],
    ) -> pd.DataFrame:
        """Q26: Perform grouped multi-metric aggregations."""
        try:
            grouped = df.groupby(group_by, dropna=False, observed=False).agg(aggregations)
            if isinstance(grouped.columns, pd.MultiIndex):
                grouped.columns = ["_".join(map(str, col)).strip("_") for col in grouped.columns]
            return grouped.reset_index()
        except Exception as exc:
            raise TransformationError(f"Aggregation failed: {exc}") from exc

    @staticmethod
    def transform_datetime(
        df: pd.DataFrame,
        column: str,
        prefix: str | None = None,
        extract_parts: bool = True,
    ) -> pd.DataFrame:
        """Q27: Parse a datetime column and derive year, month, day, hour, and day_of_week."""
        if column not in df.columns:
            raise TransformationError(f"Datetime column '{column}' not found.")
        result = df.copy()
        result[column] = pd.to_datetime(result[column], errors="coerce")
        if extract_parts:
            pfx = prefix or column
            result[f"{pfx}_year"] = result[column].dt.year
            result[f"{pfx}_month"] = result[column].dt.month
            result[f"{pfx}_day"] = result[column].dt.day
            result[f"{pfx}_hour"] = result[column].dt.hour
            result[f"{pfx}_dayofweek"] = result[column].dt.day_of_week
        return result

    @staticmethod
    def rolling_window_analytics(
        df: pd.DataFrame,
        column: str,
        window: int = 3,
        group_by: str | None = None,
        output_column: str | None = None,
    ) -> pd.DataFrame:
        """Q28: Compute rolling mean analytics, optionally partitioned by group_by."""
        if column not in df.columns:
            raise TransformationError(f"Rolling target column '{column}' not found.")
        result = df.copy()
        out_col = output_column or f"{column}_rolling_{window}"
        if group_by and group_by in result.columns:
            result[out_col] = result.groupby(group_by, observed=False)[column].transform(
                lambda s: s.rolling(window=window, min_periods=1).mean()
            )
        else:
            result[out_col] = result[column].rolling(window=window, min_periods=1).mean()
        return result

    @staticmethod
    def query_filter(df: pd.DataFrame, expression: str) -> pd.DataFrame:
        """Q29: Filter a DataFrame using a Pandas query expression."""
        try:
            return df.query(expression).reset_index(drop=True)
        except Exception as exc:
            raise TransformationError(
                f"Query filter '{expression}' failed: {exc}"
            ) from exc
