"""Automated data profiling report generator for PyFlow (Bonus Q42)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .utils import timer


class DataProfiler:
    """Generate structured JSON and Markdown profiling reports for DataFrames."""

    @staticmethod
    @timer
    def profile(df: pd.DataFrame, dataset_name: str = "dataset") -> dict[str, Any]:
        """Compute schema, missingness, duplicates, memory, and numeric summary stats."""
        memory_bytes = int(df.memory_usage(deep=True).sum())
        columns_info: dict[str, Any] = {}

        for col in df.columns:
            series = df[col]
            col_profile: dict[str, Any] = {
                "dtype": str(series.dtype),
                "non_null": int(series.notna().sum()),
                "null_count": int(series.isna().sum()),
                "null_pct": round(float(series.isna().mean() * 100), 2) if len(df) else 0.0,
                "unique_count": int(series.nunique(dropna=True)),
            }
            if pd.api.types.is_numeric_dtype(series) and not series.dropna().empty:
                col_profile.update(
                    {
                        "min": float(series.min()),
                        "max": float(series.max()),
                        "mean": round(float(series.mean()), 4),
                        "median": round(float(series.median()), 4),
                        "std": round(float(series.std()), 4) if len(series.dropna()) > 1 else 0.0,
                    }
                )
            columns_info[str(col)] = col_profile

        return {
            "dataset_name": dataset_name,
            "row_count": len(df),
            "column_count": len(df.columns),
            "duplicate_rows": int(df.duplicated().sum()),
            "memory_mb": round(memory_bytes / (1024 * 1024), 4),
            "columns": columns_info,
        }

    @classmethod
    def save_reports(
        cls,
        df: pd.DataFrame,
        output_dir: str | Path,
        dataset_name: str = "dataset",
    ) -> tuple[Path, Path]:
        """Write both JSON and Markdown profiling reports to *output_dir*."""
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        summary = cls.profile(df, dataset_name=dataset_name)

        json_path = out / f"{dataset_name}_profile.json"
        json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        md_lines = [
            f"# Data Profile Report: {dataset_name}",
            "",
            f"- **Rows:** {summary['row_count']}",
            f"- **Columns:** {summary['column_count']}",
            f"- **Duplicate Rows:** {summary['duplicate_rows']}",
            f"- **Memory Usage:** {summary['memory_mb']} MB",
            "",
            "## Column Summary",
            "",
            "| Column | Dtype | Nulls | Null % | Unique |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
        for col_name, info in summary["columns"].items():
            md_lines.append(
                f"| `{col_name}` | `{info['dtype']}` | {info['null_count']} | "
                f"{info['null_pct']}% | {info['unique_count']} |"
            )

        md_path = out / f"{dataset_name}_profile.md"
        md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
        return json_path, md_path
