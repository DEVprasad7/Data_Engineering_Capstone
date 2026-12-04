"""Orchestration workflow for PyFlow (Q35)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from .extractors import ExtractorFactory
from .loaders import FileLoader, SQLiteLoader
from .transformers import DataTransformer
from .utils import ConfigManager, PyFlowError, progress_iter, setup_logger, timer
from .validators import DataValidator


class PyFlowPipeline:
    """End-to-end Extract -> Transform -> Validate -> Load pipeline orchestrator."""

    def __init__(self, config_path: str | Path) -> None:
        self.config = ConfigManager(config_path)
        log_dir = self.config.resolve_path(self.config.get("log_dir", "logs"))
        log_level = self.config.get("log_level", "INFO")
        self.logger = setup_logger(
            name="pyflow",
            log_dir=log_dir,
            level=log_level,
        )
        self.output_dir = self.config.resolve_path(self.config.get("output_dir", "output"))
        db_rel = self.config.get("database.sqlite_path", "output/pyflow_warehouse.db")
        self.db_path = self.config.resolve_path(db_rel)
        self.file_loader = FileLoader(output_dir=self.output_dir)
        self.sqlite_loader = SQLiteLoader(db_path=self.db_path)

    def run_dataset(self, name: str, spec: dict[str, Any]) -> dict[str, Any]:
        """Execute Extract -> Transform -> Validate -> Load for a single dataset spec."""
        source_path = self.config.resolve_path(spec["path"])
        self.logger.info("Starting dataset '%s' from '%s'", name, source_path)

        # 1. Extract
        extractor = ExtractorFactory.create(source_path)
        df = extractor.extract()

        # 2. Transform
        df = DataTransformer.optimize_memory(df)
        if spec.get("drop_duplicates", True):
            df = DataTransformer.remove_duplicates(df)
        if "missing_strategy" in spec:
            df = DataTransformer.handle_missing_values(df, strategy=spec["missing_strategy"])
        if "query_filter" in spec and spec["query_filter"]:
            df = DataTransformer.query_filter(df, spec["query_filter"])
        if "rolling_window" in spec:
            rw = spec["rolling_window"]
            col = rw.get("column")
            if col and col in df.columns and pd.api.types.is_numeric_dtype(df[col]):
                df = DataTransformer.rolling_window_analytics(
                    df,
                    column=col,
                    window=int(rw.get("window", 3)),
                    group_by=rw.get("group_by"),
                )

        # 3. Validate before loading
        validator = DataValidator(
            required_columns=spec.get("required_columns", []),
            allow_empty=False,
        )
        report = validator.validate(df, raise_on_error=True)

        # 4. Load to files & SQLite
        export_formats = spec.get("export_formats", ["parquet"])
        exported_paths = self.file_loader.export_multiple(
            df, base_name=f"{name}_processed", formats=export_formats
        )
        rows_loaded = self.sqlite_loader.load(df, table_name=name)

        return {
            "dataset": name,
            "rows": report.row_count,
            "columns": report.column_count,
            "exported_files": [str(p) for p in exported_paths],
            "sqlite_rows": rows_loaded,
        }

    @timer
    def run_all(self, fail_fast: bool = False) -> dict[str, Any]:
        """Run all datasets configured under 'datasets' in the pipeline config."""
        datasets: dict[str, dict[str, Any]] = self.config.get("datasets", {})
        results: dict[str, Any] = {"succeeded": [], "failed": []}

        for name, spec in progress_iter(
            list(datasets.items()), desc="Running PyFlow datasets", total=len(datasets)
        ):
            try:
                summary = self.run_dataset(name, spec)
                results["succeeded"].append(summary)
            except PyFlowError as exc:
                self.logger.error("Dataset '%s' failed: %s", name, exc)
                results["failed"].append({"dataset": name, "error": str(exc)})
                if fail_fast:
                    raise
        return results
